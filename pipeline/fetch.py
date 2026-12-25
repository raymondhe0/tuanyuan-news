"""抓当天的行情、新闻头条、日历，写进 data/<交易日>/。

用法:
  python3 -m pipeline.fetch                 # 最近一个已收盘的交易日
  python3 -m pipeline.fetch --date 2026-12-11

输出:
  data/<交易日>/market.json     行情数字（生成网页用，进仓库）
  data/<交易日>/headlines.json  新闻头条（不进仓库）
  data/<交易日>/materials.md    给 Claude 读的材料（不进仓库）

退出码: 0 正常；2 核心行情拿不到，不要出简报。
最后几行打印 SESSION=<交易日> 和 STATUS=new / already_written。
"""
import argparse
import csv
import html
import io
import json
import re
import sys
from datetime import date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from time import sleep
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import requests

from . import config, history

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent.parent
WEEKDAYS = "一二三四五六日"
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
MARKET_CLOSE = time(16, 10)  # 留 10 分钟让收盘价落定


def http_get(url: str, timeout: int = 20) -> bytes:
    response = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"}, timeout=timeout)
    response.raise_for_status()
    return response.content


# ── 行情 ──────────────────────────────────────────────────────────────

def all_symbols() -> list[str]:
    symbols = list(config.CORE_SYMBOLS)
    for group in (config.SECTORS, config.STOCKS, config.EXTRA):
        symbols += [symbol for symbol, _ in group]
    return list(dict.fromkeys(symbols))


def download_closes(symbols: list[str], attempts: int = 3) -> dict[str, list[tuple[date, float]]]:
    """一年的日线收盘价。Yahoo 偶尔会漏掉个别品种，漏掉的单独再要，最多试 attempts 轮。"""
    import yfinance as yf

    closes: dict[str, list[tuple[date, float]]] = {}
    wanted = list(symbols)
    for attempt in range(attempts):
        if attempt:
            sleep(3 * attempt)
        frame = yf.download(wanted, period="1y", interval="1d", auto_adjust=False, progress=False,
                            threads=attempt == 0, group_by="column")["Close"]
        for symbol in wanted:
            series = frame[symbol].dropna() if symbol in frame else []
            if len(series):
                closes[symbol] = [(index.date(), float(value)) for index, value in series.items()]
        wanted = [symbol for symbol in symbols if symbol not in closes]
        if not wanted:
            break
    return closes


def download_long_history(symbols: list[str]) -> dict[str, list[tuple[date, float]]]:
    """能拿到的全部日线收盘价，给历史对照用。"""
    import yfinance as yf

    series = {}
    for symbol in symbols:
        closes = yf.download(symbol, period="max", interval="1d", auto_adjust=False, progress=False)["Close"]
        closes = closes[symbol] if symbol in getattr(closes, "columns", []) else closes
        series[symbol] = [(index.date(), float(value)) for index, value in closes.dropna().items()]
    return series


def completed_session(bars: list[tuple[date, float]], now_et: datetime) -> date:
    """最近一个已经收盘的交易日。盘中运行时，当天那根没走完的不算。"""
    last = bars[-1][0]
    if last == now_et.date() and now_et.time() < MARKET_CLOSE:
        return bars[-2][0]
    return last


def summarize(bars: list[tuple[date, float]], session: date) -> dict | None:
    bars = [bar for bar in bars if bar[0] <= session]
    if len(bars) < 30:
        return None
    closes = [close for _, close in bars]
    last, prev = closes[-1], closes[-2]

    def change(back: int) -> float | None:
        return round((last / closes[-1 - back] - 1) * 100, 2) if len(closes) > back else None

    year_start = [close for day, close in bars if day.year < session.year]
    high = max(closes)
    history = [{"date": day.isoformat(), "close": round(close, 2),
                "pct": round((close / closes[i - 1] - 1) * 100, 2)}
               for i, (day, close) in enumerate(bars) if i >= len(bars) - 7 and i > 0]
    return {
        "date": bars[-1][0].isoformat(),
        "last": round(last, 2), "prev": round(prev, 2),
        "d1": change(1), "w1": change(5), "m1": change(21),
        "ytd": round((last / year_start[-1] - 1) * 100, 2) if year_start else None,
        "hi52": round(high, 2), "from_hi": round((last / high - 1) * 100, 2),
        "spark": [round(close, 2) for close in closes[-60:]],
        "history": history,
    }


def fetch_treasury(session: date) -> list[dict]:
    """财政部的 2 年和 10 年国债利率，最近一年，从早到晚。"""
    rows = []
    for year in (session.year - 1, session.year):
        text = http_get(config.TREASURY_CURVE.format(year=year)).decode("utf-8", "replace")
        for row in csv.DictReader(io.StringIO(text)):
            day = datetime.strptime(row["Date"], "%m/%d/%Y").date()
            if session - timedelta(days=366) <= day <= session and row.get("2 Yr") and row.get("10 Yr"):
                rows.append({"date": day.isoformat(), "y2": float(row["2 Yr"]), "y10": float(row["10 Yr"])})
    return sorted(rows, key=lambda r: r["date"])


def treasury_summary(rows: list[dict], session: date) -> dict | None:
    """用财政部的数算 10 年期利率这一格，免得数值用一家、涨跌用另一家。财政部当天的数还没出就返回 None，照旧用 Yahoo。"""
    if not rows or rows[-1]["date"] != session.isoformat():
        return None
    return summarize([(date.fromisoformat(row["date"]), row["y10"]) for row in rows], session)


# ── 新闻头条 ──────────────────────────────────────────────────────────

def strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def parse_feed(xml_bytes: bytes, source: str, since: datetime) -> list[dict]:
    """从一份 RSS 里取 since 之后发布的条目。"""
    root = ElementTree.fromstring(xml_bytes)
    items = []
    for item in root.iter("item"):
        title = strip_tags(item.findtext("title"))
        published_raw = item.findtext("pubDate")
        if not title or not published_raw:
            continue
        try:
            published = parsedate_to_datetime(published_raw)
        except (TypeError, ValueError):
            continue
        if published.tzinfo is None:
            published = published.replace(tzinfo=ZoneInfo("UTC"))
        if published < since:
            continue
        items.append({
            "source": source, "title": title, "link": (item.findtext("link") or "").strip(),
            "published": published.astimezone(ET).isoformat(timespec="minutes"),
            "summary": strip_tags(item.findtext("description"))[:220],
        })
    items.sort(key=lambda entry: entry["published"], reverse=True)
    return items[:config.MAX_ITEMS_PER_FEED]


def dedupe(items: list[dict]) -> list[dict]:
    seen, unique = set(), []
    for entry in items:
        key = re.sub(r"\W+", "", entry["title"].rsplit(" - ", 1)[0].lower())[:70]
        if key not in seen:
            seen.add(key)
            unique.append(entry)
    return unique


def fetch_headlines(since: datetime) -> tuple[list[dict], list[str]]:
    headlines, missing = [], []
    for source, url in config.FEEDS:
        try:
            headlines += parse_feed(http_get(url), source, since)
        except Exception as error:  # 单个源挂了不影响其他源
            missing.append(f"新闻源 {source}：{type(error).__name__}")
    return dedupe(headlines), missing


# ── 日历 ──────────────────────────────────────────────────────────────

def market_cap(text: str) -> float:
    try:
        return float(re.sub(r"[$,]", "", text or ""))
    except ValueError:
        return 0.0


def filter_earnings(rows: list[dict]) -> list[dict]:
    watched = {symbol for symbol, _ in config.STOCKS + config.EXTRA}
    kept = [row for row in rows
            if row.get("symbol") not in config.EXCLUDED_TICKERS
            and (market_cap(row.get("marketCap")) >= config.EARNINGS_MIN_MARKET_CAP or row.get("symbol") in watched)]
    kept.sort(key=lambda row: -market_cap(row.get("marketCap")))
    return [{"symbol": row["symbol"], "name": row.get("name", ""),
             "time": {"time-pre-market": "盘前", "time-after-hours": "盘后"}.get(row.get("time"), "时间未公布"),
             "eps_forecast": row.get("epsForecast", "")}
            for row in kept[:config.EARNINGS_MAX_PER_DAY]]


def filter_econ(rows: list[dict]) -> list[dict]:
    def clean(value):
        return strip_tags(value).replace("\xa0", "").strip()

    kept = []
    for row in rows:
        name, country = clean(row.get("eventName")), row.get("country", "")
        if any(key in name for key in config.ECON_EXCLUDE):
            continue
        domestic = country == "United States" and any(key in name for key in config.ECON_KEYWORDS)
        foreign = country in config.FOREIGN_COUNTRIES and any(key in name for key in config.FOREIGN_KEYWORDS)
        if domestic or foreign:
            kept.append({"time_et": clean(row.get("gmt")), "country": country, "event": name,
                         "consensus": clean(row.get("consensus")), "previous": clean(row.get("previous"))})
    return kept


def upcoming_weekdays(session: date, count: int) -> list[date]:
    days, day = [], session
    while len(days) < count:
        day += timedelta(days=1)
        if day.weekday() < 5:
            days.append(day)
    return days


def calendar_date_problems(calendar: list[dict]) -> list[str]:
    """经济日历的日期对不对：拿一个固定在某个星期几公布的数据来对。"""
    anchor, weekday = config.ECON_WEEKDAY_ANCHOR
    wrong = [day["date"] for day in calendar
             if any(anchor in row["event"] for row in day["econ"]) and date.fromisoformat(day["date"]).weekday() != weekday]
    return [f"经济日历的日期可疑：{anchor} 落在了 {'、'.join(wrong)}（应该是周{WEEKDAYS[weekday]}），日历里的日期都要另外核实"] if wrong else []


def fetch_calendar(session: date) -> tuple[list[dict], list[str]]:
    calendar, missing = [], []
    for day in upcoming_weekdays(session, config.CALENDAR_DAYS_AHEAD):
        entry = {"date": day.isoformat(), "earnings": [], "econ": []}
        for key, url, picker, shift in (("earnings", config.NASDAQ_EARNINGS, filter_earnings, 0),
                                        ("econ", config.NASDAQ_ECON, filter_econ, config.NASDAQ_ECON_QUERY_SHIFT_DAYS)):
            try:
                data = json.loads(http_get(url.format(date=(day + timedelta(days=shift)).isoformat())))["data"]
                entry[key] = picker(data.get("rows") or [])
            except Exception as error:
                missing.append(f"日历 {key} {day}：{type(error).__name__}")
        calendar.append(entry)
    missing += calendar_date_problems(calendar)
    return calendar, missing


# ── 之前各期留下的东西 ────────────────────────────────────────────────

def previous_issues(session: date) -> list[dict]:
    issues = []
    for path in sorted((ROOT / "content").glob("*.json")):
        if path.stem < session.isoformat():
            issues.append(json.loads(path.read_text(encoding="utf-8")))
    return issues


def load_curriculum() -> dict:
    return json.loads((ROOT / "curriculum.json").read_text(encoding="utf-8"))


def open_judgments(issues: list[dict]) -> list[dict]:
    """还没有结论的判断。判断的编号是 <日期>#<序号>。"""
    reviewed = {review["id"] for issue in issues for review in issue.get("judgments", {}).get("reviews", [])
                if review["verdict"] != "未到期"}
    pending = []
    for issue in issues:
        for index, judgment in enumerate(issue.get("judgments", {}).get("new", []), 1):
            judgment_id = f'{issue["date"]}#{index}'
            if judgment_id not in reviewed:
                pending.append({"id": judgment_id, "text": judgment["text"]})
    return pending


# ── 写材料 ────────────────────────────────────────────────────────────



def signed(value: float | None) -> str:
    return "—" if value is None else f"{value:+.2f}%"


def stats_text(stats: dict | None) -> str:
    return "数据不够" if stats is None else f"{stats['up_share']}% 的时候上涨，通常 {stats['median']:+.1f}%（{stats['n']} 次）"


def history_lines(facts: list[dict]) -> list[str]:
    out = ["", "## 历史对照（脚本用长期日线算的，只看指数价格，不含分红）",
           "想用哪条，就把它的编号写进内容文件的 `history.facts`，页面会自动画出数字。你只写一句不带数字的读法。"]
    if not facts:
        return out + ["- 今天的涨跌不算大，没有够得上条件的对照。不用写 `history`。"]
    for fact in facts:
        out.append(f"- `{fact['id']}` {fact['label']}（这次 {fact['now']:+.1f}%）：{fact['since']} 年以来 {fact['count']} 次，"
                   f"平均一年 {fact['per_year']} 次，上一次 {fact['last'] or '没有'}。")
        if fact.get("deeper"):
            out.append(f"  - 其中 {fact['deeper']['count']} 次继续跌到 {fact['deeper']['level']}% 以上。")
        for key, _, label in config.HISTORY_HORIZONS:
            out.append(f"  - {label}：这种情况之后 {stats_text(fact['after'][key])}；平时任意一天 {stats_text(fact['usual'][key])}")
    return out


def arc_lines(issues: list[dict]) -> list[str]:
    """上一次写到哪：把还没完结的剧情线原样给写稿员，让他接着写。"""
    out = ["", "### 连续剧情，上次写到这里（接着更新，`id` 不能改；结束了也要再写一次并标 `closed`）"]
    last = next((issue for issue in reversed(issues) if issue.get("arcs")), None)
    if last is None:
        return out + ["- 还没有写过。这一期开头，按 `WRITING.md` 的“连续剧情”一节来定。"]
    for arc in last["arcs"]:
        if not arc.get("closed"):
            out += [f"（{last['date']} 写的）", "```json", json.dumps(arc, ensure_ascii=False, indent=1), "```"]
    return out


def curriculum_lines(curriculum: dict, issues: list[dict]) -> list[str]:
    taught = {issue["lesson"]["id"]: issue["date"] for issue in issues if issue.get("lesson")}
    out = ["", "### 课程大纲（`lesson.id` 从没讲过的里面选；优先选靠前的阶段，并且要和今天的新闻有关）"]
    for stage in curriculum["stages"]:
        out.append(f"**{stage['name']}**")
        for lesson in stage["lessons"]:
            mark = f"已讲（{taught[lesson['id']]}）" if lesson["id"] in taught else "没讲"
            out.append(f"- `{lesson['id']}` {lesson['title']}｜{mark}")
    return out


def write_materials(session: date, market: dict, headlines: list[dict], calendar: list[dict],
                    issues: list[dict], missing: list[str], curriculum: dict) -> str:
    names = {symbol: name for symbol, name, *_ in config.TILES}
    names[config.MOOD_SYMBOL] = "VIX 恐慌指数"
    for group in (config.SECTORS, config.STOCKS, config.EXTRA):
        names.update(dict(group))
    out = [f"# 材料：{session.isoformat()}（周{WEEKDAYS[session.weekday()]}）收盘",
           f"抓取时间（美东）：{market['fetched_at']}", ""]

    if missing:
        out += ["## 没拿到的数据（简报里要如实说明）"] + [f"- {item}" for item in missing] + [""]

    out += ["## 行情", "写文字时用 `{{代码:字段}}` 引用下面的数字，字段有 last d1 w1 m1 ytd from_hi。", "",
            "| 代码 | 名称 | 收盘 | 当天 | 一周 | 一月 | 今年 | 离一年高点 |", "|---|---|---|---|---|---|---|---|"]
    for symbol, data in market["symbols"].items():
        out.append(f"| {symbol} | {names.get(symbol, '')} | {data['last']} | {signed(data['d1'])} | {signed(data['w1'])} "
                   f"| {signed(data['m1'])} | {signed(data['ytd'])} | {signed(data['from_hi'])} |")
    out += ["", "### 最近 7 个交易日每天的涨跌（这些数字没有引用写法，要用就照抄）"]
    for symbol in config.CORE_SYMBOLS + ["NVDA", "SMH"]:
        if symbol in market["symbols"]:
            days = "，".join(f"{h['date'][5:]} {h['pct']:+.2f}%" for h in market["symbols"][symbol]["history"])
            out.append(f"- {symbol} {names.get(symbol, '')}：{days}")
    if market.get("treasury"):
        out += ["", "### 国债利率（财政部）"]
        out += [f"- {row['date']}：2 年 {row['y2']}%，10 年 {row['y10']}%" for row in market["treasury"]["rows"]]

    out += history_lines(market.get("history", []))

    out += ["", f"## 新闻头条（{len(headlines)} 条，上一个交易日收盘之后发布的）",
            "只有标题和摘要。选出最重要的两三件事后，要联网查细节和原始出处。"]
    by_source: dict[str, list[dict]] = {}
    for entry in headlines:
        by_source.setdefault(entry["source"], []).append(entry)
    for source, entries in by_source.items():
        out += ["", f"### {source}"]
        for entry in entries:
            # Google 新闻的链接是很长的跳转地址，不放进材料
            link = "" if "news.google.com" in entry["link"] else f"  <{entry['link']}>"
            out.append(f"- [{entry['published'][5:16].replace('T', ' ')}] {entry['title']}{link}")

    out += ["", "## 接下来 5 个工作日的日历（Nasdaq，时间为美东）"]
    for day in calendar:
        day_date = date.fromisoformat(day["date"])
        out.append(f"### {day['date']} 周{WEEKDAYS[day_date.weekday()]}")
        for row in day["earnings"]:
            out.append(f"- 财报：{row['symbol']} {row['name']}（{row['time']}）")
        for row in day["econ"]:
            country = "" if row["country"] == "United States" else f"[{row['country']}] "
            tentative = "（暂定，以央行公告为准）" if country else ""
            out.append(f"- {row['time_et']}{tentative} {country}{row['event']}｜预期 {row['consensus'] or '—'}｜前值 {row['previous'] or '—'}")
        if not day["earnings"] and not day["econ"]:
            out.append("- （没有筛到重要事件）")

    out += ["", "## 之前各期"]
    if issues:
        last = issues[-1]
        out += [f"上一期（{last['date']}）的标题：{last['headline']}"]
        pending = open_judgments(issues)
        out += ["", "### 还没对答案的判断（到期的要在本期给结论）"]
        out += [f"- `{item['id']}` {item['text']}" for item in pending] or ["- （没有）"]
    else:
        out.append("这是第一期。")
    out += arc_lines(issues)
    out += curriculum_lines(curriculum, issues)
    return "\n".join(out) + "\n"


# ── 主流程 ────────────────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(description="抓行情、头条、日历")
    parser.add_argument("--date", help="指定交易日 YYYY-MM-DD；不填就是最近一个已收盘的交易日")
    args = parser.parse_args()

    now_et = datetime.now(ET)
    closes = download_closes(all_symbols())
    benchmark = closes.get("^GSPC")
    if not benchmark:
        print("ERROR 标普 500 行情拿不到，无法确定交易日", file=sys.stderr)
        return 2
    session = date.fromisoformat(args.date) if args.date else completed_session(benchmark, now_et)
    sessions = [day for day, _ in benchmark if day <= session]
    if not sessions or sessions[-1] != session:
        print(f"ERROR {session} 不是交易日或没有行情", file=sys.stderr)
        return 2
    previous_session = sessions[-2]

    missing, symbols = [], {}
    for symbol in all_symbols():
        summary = summarize(closes.get(symbol, []), session)
        if summary is None:
            missing.append(f"行情 {symbol}")
        else:
            if summary["date"] != session.isoformat() and symbol in config.CORE_SYMBOLS:
                missing.append(f"行情 {symbol} 只到 {summary['date']}")
            symbols[symbol] = summary
    core_missing = [symbol for symbol in config.CORE_SYMBOLS if symbol not in symbols]
    if core_missing:
        print(f"ERROR 核心行情缺失：{core_missing}，不要出简报", file=sys.stderr)
        return 2

    try:
        rows = fetch_treasury(session)
        treasury = {"rows": rows[-6:]} if rows else None
        official = treasury_summary(rows, session)
        if official:
            symbols["^TNX"] = official
        else:
            missing.append("财政部当天的 10 年期利率还没公布，体温表用的是 Yahoo 的数，可能差 1 个基点")
    except Exception as error:
        treasury = None
        missing.append(f"国债利率（财政部）：{type(error).__name__}")

    try:
        facts = history.build_facts(download_long_history([symbol for symbol, *_ in config.HISTORY_INDEXES]), session)
    except Exception as error:
        facts = []
        missing.append(f"历史对照：{type(error).__name__}")

    since = datetime.combine(previous_session, time(16, 0), tzinfo=ET)
    headlines, feed_missing = fetch_headlines(since)
    calendar, calendar_missing = fetch_calendar(session)
    missing += feed_missing + calendar_missing

    market = {"session_date": session.isoformat(), "previous_session": previous_session.isoformat(),
              "fetched_at": now_et.isoformat(timespec="minutes"), "symbols": symbols, "treasury": treasury,
              "history": facts, "calendar": calendar, "missing": missing}
    out_dir = ROOT / "data" / session.isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "market.json").write_text(json.dumps(market, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "headlines.json").write_text(json.dumps(headlines, ensure_ascii=False, indent=1), encoding="utf-8")
    issues = previous_issues(session)
    (out_dir / "materials.md").write_text(
        write_materials(session, market, headlines, calendar, issues, missing, load_curriculum()), encoding="utf-8")

    already = (ROOT / "content" / f"{session.isoformat()}.json").exists()
    print(f"行情 {len(symbols)} 个，头条 {len(headlines)} 条，缺失 {len(missing)} 项")
    for item in missing:
        print(f"  缺：{item}")
    print(f"材料：{out_dir / 'materials.md'}")
    print(f"SESSION={session.isoformat()}")
    print(f"STATUS={'already_written' if already else 'new'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
