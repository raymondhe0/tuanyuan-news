"""把 content/*.json（Claude 写的内容）和 data/<日期>/market.json（行情）生成整个网站到 docs/。

用法:
  python3 -m pipeline.build                         # 检查所有内容文件并生成网站
  python3 -m pipeline.build --check 2026-12-11      # 只检查这一期，不生成

内容文件有任何一处不合格就整体不生成，退出码 1。
"""
import argparse
import hashlib
import html
import json
import re
import shutil
import sys
from datetime import date, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlparse

from . import config

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
WEEKDAYS = "一二三四五六日"
VERDICTS = ("对", "错", "部分对", "无法判断", "未到期")
TAG_KINDS = ("topic", "good", "bad", "warn")
CALENDAR_DAYS = 14  # 日历最多往后写几天
CELL_EVENTS = 4  # 月历一格最多几行，再多就写“还有几件”
PCT_FIELDS = ("d1", "w1", "m1", "ytd", "from_hi")
TOKEN = re.compile(r"\{\{([^:{}|]+):(\w+)(\|abs)?\}\}")
TERM = re.compile(r"\[\[([^\[\]|]+)(?:\|([^\[\]|]+))?\]\]")

# 每段文字的字数上限。写不下说明该删，不是该放宽。
LIMITS = {
    "headline": 30, "summary": 90, "mood_note": 70, "tile": 44, "story.title": 32, "story.what": 190,
    "story.chain": 36, "story.extra": 120, "impact.point": 44, "long_view": 110, "movers_note": 40,
    "lesson.title": 26, "lesson.intro": 90, "lesson.more": 100, "lesson.takeaway": 34,
    "calendar.time": 8, "calendar.title": 20, "calendar.why": 48, "watch.title": 24, "watch.side": 60, "watch.next": 44,
    "judgment": 50, "glossary.def": 44, "history.note": 70, "correction": 140, "unconfirmed": 80,
    "promise": 60, "puzzle.title": 32, "puzzle.lead": 120, "gap.label": 30, "why.claim": 36, "why.for": 100, "why.against": 100,
    "slogan": 16, "quiz.question": 40, "quiz.setup": 130, "quiz.answer": 150, "puzzle.test": 120, "you_title": 32,
    "arc.name": 26, "arc.now": 80, "arc.event": 34, "arc.next": 70, "arcs_title": 32,
    "lesson.step": 44, "lesson.fair": 120, "lesson.question": 50, "take.label": 8, "take.text": 50,
}


def load_curriculum() -> dict:
    return json.loads((ROOT / "curriculum.json").read_text(encoding="utf-8"))


def curriculum_lessons(curriculum: dict) -> dict[str, dict]:
    return {lesson["id"]: {**lesson, "stage": stage["name"]} for stage in curriculum["stages"] for lesson in stage["lessons"]}


def new_layout(content: dict) -> bool:
    """这一期用新版式吗：从 LAYOUT_SINCE 起，不平静的日子都用；更早的只要写了 puzzle 也算。"""
    return "puzzle" in content or (not content.get("quiet") and str(content.get("date", "")) >= config.LAYOUT_SINCE)


def strings(value) -> list[str]:
    """内容里所有给读者看的文字，不含链接。"""
    if isinstance(value, dict):
        return [text for key, item in value.items() if key not in ("url", "corrections", "verification") for text in strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in strings(item)]
    return [value] if isinstance(value, str) else []


def source_tier(source: dict) -> str:
    """来源等级：primary 原始文件 / major 主流媒体 / other 其他。"""
    host = (urlparse(str(source.get("url", ""))).hostname or "").lower().removeprefix("www.")

    def matches(domains) -> bool:
        return any(host == domain or host.endswith("." + domain) for domain in domains)

    if source.get("primary") is True or host.endswith(".gov") or matches(config.PRIMARY_DOMAINS):
        return "primary"
    return "major" if matches(config.MAJOR_DOMAINS) or source.get("agency") in config.WIRE_AGENCIES else "other"


def asset_version() -> str:
    """样式和脚本内容的指纹，拼在网址后面。改了样式，读者的浏览器就不会继续用旧的缓存。"""
    digest = hashlib.sha256()
    for asset in sorted(STATIC.iterdir()):
        digest.update(asset.read_bytes())
    return digest.hexdigest()[:10]


class ContentError(Exception):
    pass


# ── 数字和文字 ────────────────────────────────────────────────────────

def format_pct(value: float, digits: int = 1, signed: bool = True) -> str:
    if not signed:
        return f"{abs(value):.{digits}f}%"
    sign = "+" if value > 0 else ("−" if value < 0 else "")
    return f"{sign}{abs(value):.{digits}f}%"


def direction(value: float) -> str:
    return "up" if value > 0 else ("down" if value < 0 else "flat")


def arrow(value: float) -> str:
    return "▲" if value > 0 else ("▼" if value < 0 else "–")


def token_value(symbol: str, field: str, absolute: bool, market: dict) -> str:
    """{{代码:字段}} 换成行情里的数字。找不到就报错，不猜。"""
    data = market["symbols"].get(symbol)
    if data is None:
        raise ContentError(f"引用了行情里没有的代码 {symbol}")
    if field == "last":
        return config.VALUE_FORMATS.get(symbol, "{:,.2f}").format(data["last"])
    if field in PCT_FIELDS:
        if data[field] is None:
            raise ContentError(f"{symbol} 没有 {field} 这个数")
        return format_pct(data[field], signed=not absolute)
    raise ContentError(f"不认识的字段 {symbol}:{field}，可用 last {' '.join(PCT_FIELDS)}")


def visible_length(text: str) -> int:
    """读者看到的字数：引用按 6 个字算，名词标记只算显示的字。"""
    text = TOKEN.sub("000000", text)
    return len(TERM.sub(lambda match: match.group(1), text))


def rich(text: str, market: dict) -> str:
    """内容文件里的文字 → 安全的 HTML。先转义，再换数字引用和名词标记。"""
    out = html.escape(text, quote=False)
    out = TOKEN.sub(lambda m: token_value(m.group(1), m.group(2), bool(m.group(3)), market), out)
    return TERM.sub(lambda m: f'<span class="term" data-term="{html.escape(m.group(2) or m.group(1))}">{m.group(1)}</span>', out)


def plain(text: str, market: dict) -> str:
    """去掉标记的纯文字，用在网页标题和简介里。"""
    out = TOKEN.sub(lambda m: token_value(m.group(1), m.group(2), bool(m.group(3)), market), text)
    return TERM.sub(lambda m: m.group(1), out)


# ── 检查内容文件 ──────────────────────────────────────────────────────

def validate(content: dict, market: dict, known_judgments: set[str], taught: dict[str, str] | None = None,
             lessons: dict[str, dict] | None = None, open_arcs: set[str] | None = None) -> list[str]:
    """taught: 更早各期讲过的课（编号 → 日期）。lessons: 课程大纲（编号 → 课）。open_arcs: 上一期还没完结的剧情线。"""
    errors: list[str] = []
    terms_used: set[str] = set()
    taught = taught or {}
    lessons = curriculum_lessons(load_curriculum()) if lessons is None else lessons
    quiet = content.get("quiet", False)
    if quiet not in (True, False):
        errors.append("quiet 只能是 true 或 false")
    if quiet is True:
        for symbol, limit in config.QUIET_MAX_MOVE.items():
            if abs(market["symbols"][symbol]["d1"]) > limit:
                errors.append(f"quiet：{symbol} 当天动了 {market['symbols'][symbol]['d1']:+.2f}%，超过 {limit}%，不能算平静的一天")

    def text(value, where: str, limit_key: str | None = None):
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{where}：必须是非空文字")
            return
        if limit_key and visible_length(value) > LIMITS[limit_key]:
            errors.append(f"{where}：{visible_length(value)} 字，上限 {LIMITS[limit_key]}")
        for match in TOKEN.finditer(value):
            try:
                rendered = token_value(match.group(1), match.group(2), bool(match.group(3)), market)
            except ContentError as error:
                errors.append(f"{where}：{error}")
                continue
            if rendered.endswith("%") and value[match.end():match.end() + 1] in ("%", "％"):
                errors.append(f"{where}：{match.group(0)} 本身已经带 %，后面不要再写 %")
        terms_used.update(match.group(2) or match.group(1) for match in TERM.finditer(value))
        if "{{" in TOKEN.sub("", value) or "[[" in TERM.sub("", value):
            errors.append(f"{where}：有写坏的 {{{{…}}}} 或 [[…]]")

    def items(value, where: str, low: int, high: int) -> list:
        if not isinstance(value, list) or not low <= len(value) <= high:
            errors.append(f"{where}：要 {low}–{high} 条，现在是 {len(value) if isinstance(value, list) else '非列表'}")
            return []
        return value

    def check_sources(value, where: str) -> None:
        for j, source in enumerate(items(value, where, 1, 4), 1):
            text(source.get("name"), f"{where}[{j}].name")
            if not str(source.get("url", "")).startswith(("https://", "http://")):
                errors.append(f"{where}[{j}].url 必须是 http(s) 链接")
            if "agency" in source and source["agency"] not in config.WIRE_AGENCIES:
                errors.append(f"{where}[{j}].agency 只能是 {config.WIRE_AGENCIES}")
        if isinstance(value, list) and value and all(source_tier(source) == "other" for source in value):
            errors.append(f"{where}：没有一个是原始文件或主流媒体。换更可靠的出处；找不到，这件事就不该写")

    def heading(value, where: str, limit_key: str) -> None:
        text(value, where, limit_key)
        if isinstance(value, str) and value.strip(" ：:。") in config.EMPTY_TITLES:
            errors.append(f"{where}：“{value}”是空标题，要写成一句说出结论的话")

    fresh = new_layout(content)
    if content.get("date") != market["session_date"]:
        errors.append(f"date 是 {content.get('date')}，行情是 {market['session_date']}")
    text(content.get("headline"), "headline", "headline")
    text(content.get("summary"), "summary", "summary")
    text(content.get("mood_note"), "mood_note", "mood_note")
    if "stories_title" in content:
        text(content["stories_title"], "stories_title")

    tiles = content.get("tiles", {})
    for symbol, name, *_ in config.TILES:
        if not quiet or symbol in tiles:
            text(tiles.get(symbol), f"tiles[{symbol}]（{name}）", "tile")

    for i, story in enumerate(items(content.get("stories", [] if quiet or fresh else None), "stories", 0 if quiet or fresh else 1,
                                         1 if quiet else 2 if fresh else 3), 1):
        where = f"stories[{i}]"
        text(story.get("title"), f"{where}.title", "story.title")
        text(story.get("what"), f"{where}.what", "story.what")
        for j, step in enumerate(items(story.get("chain"), f"{where}.chain", 3, 5), 1):
            text(step, f"{where}.chain[{j}]", "story.chain")
        for j, tag in enumerate(items(story.get("tags"), f"{where}.tags", 1, 3), 1):
            text(tag.get("text"), f"{where}.tags[{j}].text")
            if tag.get("kind", "topic") not in TAG_KINDS:
                errors.append(f"{where}.tags[{j}].kind 只能是 {TAG_KINDS}")
        for j, extra in enumerate(items(story.get("extras", []), f"{where}.extras", 0, 2), 1):
            text(extra.get("label"), f"{where}.extras[{j}].label")
            text(extra.get("text"), f"{where}.extras[{j}].text", "story.extra")
        if "chart" in story:
            chart = story["chart"]
            text(chart.get("label"), f"{where}.chart.label")
            if chart.get("symbol") not in market["symbols"]:
                errors.append(f"{where}.chart.symbol {chart.get('symbol')} 不在行情里")
        check_sources(story.get("sources"), f"{where}.sources")
        if "lesson" in story and story["lesson"] not in taught and story["lesson"] != content.get("lesson", {}).get("id"):
            errors.append(f"{where}.lesson {story['lesson']} 还没讲过，不能链接过去")

    if fresh:
        text(content.get("promise"), "promise", "promise")
        heading(content.get("you_title"), "you_title", "you_title")
        puzzle = content.get("puzzle") or {}
        heading(puzzle.get("title"), "puzzle.title", "puzzle.title")
        if isinstance(puzzle.get("title"), str) and isinstance(content.get("headline"), str):
            if SequenceMatcher(None, puzzle["title"], content["headline"]).ratio() > 0.7:
                errors.append("puzzle.title：和 headline 几乎一样。大标题提出问题，这里写更进一步的话，比如最说得通的解释")
        for j, paragraph in enumerate(items(puzzle.get("lead"), "puzzle.lead", 1, 3), 1):
            text(paragraph, f"puzzle.lead[{j}]", "puzzle.lead")
        if "gap" in puzzle:
            gap = puzzle["gap"]
            text(gap.get("label"), "puzzle.gap.label", "gap.label")
            text(gap.get("unit"), "puzzle.gap.unit")
            numbers = [gap.get("expected"), gap.get("actual")]
            if not all(isinstance(n, (int, float)) and not isinstance(n, bool) and n >= 0 for n in numbers) or max(numbers) == 0:
                errors.append("puzzle.gap 的 expected 和 actual 要是不小于 0 的数字，不能都是 0")
        for j, why in enumerate(items(puzzle.get("explanations"), "puzzle.explanations", 2, 3), 1):
            text(why.get("claim"), f"puzzle.explanations[{j}].claim", "why.claim")
            text(why.get("for"), f"puzzle.explanations[{j}].for", "why.for")
            text(why.get("against"), f"puzzle.explanations[{j}].against", "why.against")
        text(puzzle.get("slogan"), "puzzle.slogan", "slogan")
        quiz = puzzle.get("quiz") or {}
        text(quiz.get("question"), "puzzle.quiz.question", "quiz.question")
        text(quiz.get("setup"), "puzzle.quiz.setup", "quiz.setup")
        text(quiz.get("answer"), "puzzle.quiz.answer", "quiz.answer")
        text(puzzle.get("test"), "puzzle.test", "puzzle.test")
        check_sources(puzzle.get("sources"), "puzzle.sources")

        heading(content.get("arcs_title"), "arcs_title", "arcs_title")
        seen: set[str] = set()
        for i, arc in enumerate(items(content.get("arcs"), "arcs", 2, 4), 1):
            where = f"arcs[{i}]"
            if not re.fullmatch(r"[a-z0-9-]+", str(arc.get("id", ""))) or arc["id"] in seen:
                errors.append(f"{where}.id 要用小写字母、数字和连字符，不能重复")
            seen.add(arc.get("id"))
            if arc.get("closed", False) not in (True, False):
                errors.append(f"{where}.closed 只能是 true 或 false")
            heading(arc.get("name"), f"{where}.name", "arc.name")
            text(arc.get("now"), f"{where}.now", "arc.now")
            text(arc.get("next"), f"{where}.next", "arc.next")
            days = []
            for j, event in enumerate(items(arc.get("events"), f"{where}.events", 2, 4), 1):
                text(event.get("text"), f"{where}.events[{j}].text", "arc.event")
                try:
                    days.append(date.fromisoformat(str(event.get("date"))))
                except ValueError:
                    errors.append(f"{where}.events[{j}].date 要写成 YYYY-MM-DD")
            if days != sorted(days):
                errors.append(f"{where}.events 要按日期从早到晚排")
            if days and days[-1] > date.fromisoformat(market["session_date"]):
                errors.append(f"{where}.events 只写已经发生的事，还没发生的写进 next")
            check_sources(arc.get("sources"), f"{where}.sources")
        for arc_id in sorted((open_arcs or set()) - seen):
            errors.append(f"arcs：上一期的剧情线 {arc_id} 不见了。接着写；结束了就再写一次，并标 \"closed\": true")

        for i, item in enumerate(items(content.get("take"), "take", 2, 3), 1):
            text(item.get("label"), f"take[{i}].label", "take.label")
            text(item.get("text"), f"take[{i}].text", "take.text")
        if "watch" in content:
            errors.append("watch：新版式不再单列清单，把值得跟的事写进 arcs")
        lesson_now = content.get("lesson") or {}
        text(lesson_now.get("fair"), "lesson.fair", "lesson.fair")
        text(lesson_now.get("question"), "lesson.question", "lesson.question")
        for j, step in enumerate(items(lesson_now.get("steps", []), "lesson.steps", 0, 6), 1):
            text(step.get("when"), f"lesson.steps[{j}].when")
            text(step.get("text"), f"lesson.steps[{j}].text", "lesson.step")
        if "sources" in lesson_now:
            check_sources(lesson_now["sources"], "lesson.sources")
        everything = "\n".join(strings(content))
        for phrase in config.BANNED_PHRASES:
            if phrase in everything:
                errors.append(f"出现了“{phrase}”：空话就删掉，指代就换成东西本来的名字")
        for ticker in config.EXCLUDED_TICKERS:
            if re.search(rf"\b{ticker}\b", json.dumps(content.get("arcs", []), ensure_ascii=False)):
                errors.append(f"arcs 里出现了 {ticker}，不能有它")

    skip_impact = quiet and "impact" not in content
    for i, block in enumerate(items([] if skip_impact else content.get("impact"), "impact", 0 if skip_impact else 2, 2), 1):
        text(block.get("name"), f"impact[{i}].name")
        if block.get("wind") not in range(-3, 4):
            errors.append(f"impact[{i}].wind 要是 −3 到 3 的整数（负数逆风，正数顺风）")
        for j, point in enumerate(items(block.get("points"), f"impact[{i}].points", 1, 2), 1):
            text(point, f"impact[{i}].points[{j}]", "impact.point")
        for j, point in enumerate(items(block.get("more", []), f"impact[{i}].more", 0, 1), 1):
            text(point, f"impact[{i}].more[{j}]", "impact.point")
    if not quiet or "long_view" in content:
        text(content.get("long_view"), "long_view", "long_view")
    if not quiet or "movers_note" in content:
        text(content.get("movers_note"), "movers_note", "movers_note")

    if "history" in content:
        history = content["history"]
        available = {fact["id"] for fact in market.get("history", [])}
        for fact_id in items(history.get("facts"), "history.facts", 1, 2):
            if fact_id not in available:
                errors.append(f"history.facts 里的 {fact_id} 不在今天的历史对照里（可用：{sorted(available) or '没有'}）")
        text(history.get("note"), "history.note", "history.note")
        if isinstance(history.get("note"), str) and re.search(r"\d", history["note"]):
            errors.append("history.note 里不能写数字，数字由脚本画在表里")

    lesson = content.get("lesson", {})
    if quiet and "lesson" not in content:
        lesson = None
    if lesson is not None:
        text(lesson.get("title"), "lesson.title", "lesson.title")
        text(lesson.get("intro"), "lesson.intro", "lesson.intro")
        text(lesson.get("takeaway"), "lesson.takeaway", "lesson.takeaway")
        if lesson.get("id") not in lessons:
            errors.append(f"lesson.id {lesson.get('id')} 不在课程大纲 curriculum.json 里")
        elif lesson["id"] in taught:
            errors.append(f"lesson.id {lesson['id']} 在 {taught[lesson['id']]} 已经讲过")
        for earlier in lesson.get("builds_on", []):
            if earlier not in taught:
                errors.append(f"lesson.builds_on 里的 {earlier} 还没讲过")
    lesson = lesson or {}
    if "more" in lesson:
        text(lesson["more"], "lesson.more", "lesson.more")
    for i, group in enumerate(items(lesson.get("figure", []), "lesson.figure", 0, 2), 1):
        text(group.get("title"), f"lesson.figure[{i}].title")
        text(group.get("note"), f"lesson.figure[{i}].note")
        for j, row in enumerate(items(group.get("rows"), f"lesson.figure[{i}].rows", 2, 4), 1):
            text(row.get("label"), f"lesson.figure[{i}].rows[{j}].label")
            value, top = row.get("value"), row.get("of")
            if not (isinstance(value, (int, float)) and isinstance(top, (int, float)) and 0 <= value <= top and top > 0):
                errors.append(f"lesson.figure[{i}].rows[{j}] 的 value 要在 0 和 of 之间")

    for i, event in enumerate(items(content.get("calendar"), "calendar", 1, 15), 1):
        try:
            ahead = (date.fromisoformat(str(event.get("date"))) - date.fromisoformat(market["session_date"])).days
            if not 0 < ahead <= CALENDAR_DAYS:
                errors.append(f"calendar[{i}].date {event['date']} 要在这一期之后的 {CALENDAR_DAYS} 天以内")
        except ValueError:
            errors.append(f"calendar[{i}].date 要写成 YYYY-MM-DD")
        text(event.get("time"), f"calendar[{i}].time", "calendar.time")
        text(event.get("title"), f"calendar[{i}].title", "calendar.title")
        text(event.get("why"), f"calendar[{i}].why", "calendar.why")

    for i, item in enumerate(items(content.get("watch", [] if quiet or fresh else None), "watch", 0 if quiet or fresh else 1, 3), 1):
        text(item.get("title"), f"watch[{i}].title", "watch.title")
        text(item.get("pro"), f"watch[{i}].pro", "watch.side")
        text(item.get("con"), f"watch[{i}].con", "watch.side")
        text(item.get("next"), f"watch[{i}].next", "watch.next")
        blob = json.dumps(item, ensure_ascii=False)
        for ticker in config.EXCLUDED_TICKERS:
            if re.search(rf"\b{ticker}\b", blob):
                errors.append(f"watch[{i}] 里出现了 {ticker}，清单不能有它")

    judgments = content.get("judgments", {})
    for i, judgment in enumerate(items(judgments.get("new"), "judgments.new", 0 if quiet else 1, 2), 1):
        text(judgment.get("text"), f"judgments.new[{i}].text", "judgment")
    for i, review in enumerate(judgments.get("reviews", []), 1):
        if review.get("id") not in known_judgments:
            errors.append(f"judgments.reviews[{i}].id {review.get('id')} 在之前各期里找不到")
        if review.get("verdict") not in VERDICTS:
            errors.append(f"judgments.reviews[{i}].verdict 只能是 {VERDICTS}")
        text(review.get("note"), f"judgments.reviews[{i}].note", "judgment")

    glossary = {}
    for i, entry in enumerate(items(content.get("glossary"), "glossary", 0, 10), 1):
        text(entry.get("term"), f"glossary[{i}].term")
        text(entry.get("def"), f"glossary[{i}].def", "glossary.def")
        glossary[entry.get("term")] = entry.get("def")
    for term in sorted(terms_used - set(glossary)):
        errors.append(f"正文用了 [[{term}]]，但 glossary 里没有它的解释")
    for term in sorted(set(glossary) - terms_used):
        errors.append(f"glossary 里的“{term}”正文没用到，删掉或在正文里标出来")

    for i, note in enumerate(content.get("missing", []), 1):
        text(note, f"missing[{i}]")

    for i, correction in enumerate(content.get("corrections", []), 1):
        text(correction.get("text"), f"corrections[{i}].text", "correction")
        try:
            if date.fromisoformat(str(correction.get("date"))) < date.fromisoformat(str(content.get("date"))):
                errors.append(f"corrections[{i}].date 不能早于这一期的日期")
        except ValueError:
            errors.append(f"corrections[{i}].date 要写成 YYYY-MM-DD")

    if "rewritten" in content:
        try:
            if date.fromisoformat(str(content["rewritten"])) < date.fromisoformat(str(content.get("date"))):
                errors.append("rewritten 不能早于这一期的日期")
        except ValueError:
            errors.append("rewritten 要写成 YYYY-MM-DD")

    check = content.get("verification")
    if not isinstance(check, dict):
        errors.append("verification：没有核对记录。先按 VERIFY.md 做独立核对，再把结果记在这里")
    else:
        if check.get("independent") not in (True, False):
            errors.append("verification.independent 只能是 true（另一个会话核对的）或 false（只有自己核对）")
        checked, fixed = check.get("checked"), check.get("fixed")
        if not (isinstance(checked, int) and isinstance(fixed, int) and 0 <= fixed <= checked and checked > 0):
            errors.append("verification 的 checked、fixed 要是整数，checked 大于 0，fixed 不超过 checked")
        for i, note in enumerate(items(check.get("unconfirmed", []), "verification.unconfirmed", 0, 5), 1):
            text(note, f"verification.unconfirmed[{i}]", "unconfirmed")
    return errors


# ── 小部件 ────────────────────────────────────────────────────────────

def sparkline(values: list[float], width: int = 132, height: int = 40, pad: int = 3) -> str:
    low, high = min(values), max(values)
    span = (high - low) or 1
    points = [(pad + i * (width - 2 * pad) / (len(values) - 1), pad + (height - 2 * pad) * (1 - (v - low) / span))
              for i, v in enumerate(values)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    end_x, end_y = points[-1]
    return (f'<svg class="spark" viewBox="0 0 {width} {height}" preserveAspectRatio="none" role="img" aria-label="近三个月走势">'
            f'<polygon class="sp-area" points="{pad},{height} {line} {width - pad},{height}"/>'
            f'<polyline class="sp-line" points="{line}"/><circle class="sp-dot" cx="{end_x:.1f}" cy="{end_y:.1f}" r="2.6"/></svg>')


def story_chart(chart: dict | None, market: dict) -> str:
    """一件事配的走势图：某个品种近三个月的线，标出起点、终点和期间涨跌。"""
    if not chart:
        return ""
    symbol = chart["symbol"]
    values = market["symbols"][symbol]["spark"]
    value_format = config.VALUE_FORMATS.get(symbol, "{:,.2f}")
    width, height, pad_x, pad_top, pad_bottom = 360, 110, 6, 10, 8
    low, high = min(values), max(values)
    span = (high - low) or 1
    points = [(pad_x + i * (width - 2 * pad_x) / (len(values) - 1),
               pad_top + (height - pad_top - pad_bottom) * (1 - (v - low) / span)) for i, v in enumerate(values)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    end_x, end_y = points[-1]
    change = (values[-1] / values[0] - 1) * 100
    return (f'<figure class="schart"><figcaption><b>{html.escape(chart["label"])}</b><span>近三个月 '
            f'<span class="{direction(change)}">{format_pct(change)}</span></span></figcaption>'
            f'<svg viewBox="0 0 {width} {height}" preserveAspectRatio="none" role="img" '
            f'aria-label="{html.escape(chart["label"])}近三个月走势">'
            f'<polygon class="sp-area" points="{pad_x},{height} {line} {width - pad_x},{height}"/>'
            f'<polyline class="sp-line" points="{line}"/><circle class="sp-dot" cx="{end_x:.1f}" cy="{end_y:.1f}" r="3.2"/></svg>'
            f'<div class="schart-ends"><span>三个月前 {value_format.format(values[0])}</span>'
            f'<span>现在 <b>{value_format.format(values[-1])}</b></span></div></figure>')


def history_card(fact: dict) -> str:
    """一条历史对照。所有数字都来自 market.json，不经过写作的人。"""
    def cell(stats: dict | None) -> str:
        if stats is None:
            return "<td>数据不够</td><td>数据不够</td>"
        return f'<td>{stats["up_share"]}%</td><td class="{direction(stats["median"])}">{format_pct(stats["median"])}</td>'

    heads = "".join(f"<th>{label}上涨的比例</th><th>{label}通常涨跌</th>" for _, _, label in config.HISTORY_HORIZONS)
    after = "".join(cell(fact["after"][key]) for key, _, _ in config.HISTORY_HORIZONS)
    usual = "".join(cell(fact["usual"][key]) for key, _, _ in config.HISTORY_HORIZONS)
    last = ""
    if fact["last"]:
        last_day = date.fromisoformat(fact["last"])
        last = f"上一次是 {last_day.year} 年 {last_day.month} 月。"
    deeper = ""
    if fact.get("deeper"):
        deeper = (f'<p class="hist-line">这 {fact["count"]} 次里，有 <b>{fact["deeper"]["count"]}</b> 次继续跌到 '
                  f'{fact["deeper"]["level"]}% 以上，其余的没跌到那么深就回到了新高。</p>')
    few = '<p class="hist-few">次数太少，只能当参考，不能当规律。</p>' if fact["count"] < config.HISTORY_FEW else ""
    return f'''<div class="hist">
      <h3>{html.escape(fact["label"])}<small>这次 {format_pct(fact["now"])}</small></h3>
      <p class="hist-line">{fact["since"]} 年以来出现过 <b>{fact["count"]}</b> 次，平均一年 {fact["per_year"]:g} 次。{last}</p>
      {deeper}{few}
      <div class="hist-table more"><table><thead><tr><th></th>{heads}</tr></thead><tbody>
        <tr><th>这种情况之后</th>{after}</tr>
        <tr><th>平时任意一天</th>{usual}</tr>
      </tbody></table></div>
    </div>'''


def mood(vix: float) -> tuple[str, float, list[float]]:
    """VIX → 心情名称、指针位置（百分比）、三个分界的位置。"""
    low, *cuts, high = config.MOOD_SCALE
    label = config.MOOD_LABELS[sum(vix >= cut for cut in cuts)]
    position = max(0.0, min(100.0, (vix - low) / (high - low) * 100))
    return label, position, [(cut - low) / (high - low) * 100 for cut in cuts]


def mood_trend(values: list[float]) -> str:
    """VIX 近三个月的走势。背景按心情的分界分色，标出最高的那天和现在。"""
    floor, *cuts, _ = config.MOOD_SCALE
    low, high = min(floor, min(values)), max(values) * 1.2
    def top(value: float) -> float:
        return (high - value) / (high - low) * 100
    def left(index: int) -> float:
        return index / (len(values) - 1) * 100
    edges = [low, *(cut for cut in cuts if cut < high), high]
    bands = "".join(f'<rect class="b{n}" x="0" y="{top(upper):.2f}" width="100" height="{top(lower) - top(upper):.2f}"/>'
                    for n, (lower, upper) in enumerate(zip(edges, edges[1:]), 1))
    ticks = "".join(f'<span style="top:{top(cut):.2f}%">{cut}</span>' for cut in edges[1:-1])
    line = " ".join(f"{left(i):.2f},{top(value):.2f}" for i, value in enumerate(values))
    peak = max(range(len(values)), key=values.__getitem__)
    peak_mark = (f'<i class="dot" style="left:{left(peak):.2f}%;top:{top(values[peak]):.2f}%"></i>'
                 f'<b class="peak" style="left:{max(12, min(88, left(peak))):.2f}%;top:{top(values[peak]):.2f}%">最高 {values[peak]:.1f}</b>'
                 if peak != len(values) - 1 else "")
    return (f'<figure class="vix"><figcaption>VIX 近三个月怎么走到这里</figcaption>'
            f'<div class="vix-plot"><div class="vix-y" aria-hidden="true">{ticks}</div><div class="vix-area">'
            f'<svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="VIX 近三个月走势：从 {values[0]:.1f} 到 '
            f'{values[-1]:.1f}，最高 {values[peak]:.1f}">{bands}<polyline points="{line}"/></svg>{peak_mark}'
            f'<i class="dot now" style="left:100%;top:{top(values[-1]):.2f}%"></i></div></div>'
            f'<div class="vix-ends"><span>三个月前 {values[0]:.1f}</span><span>现在 <b>{values[-1]:.1f}</b></span></div></figure>')


def calendar_events(content: dict, market: dict, earlier: list[tuple[dict, dict]]) -> dict[str, list[dict]]:
    """日期 → 那天的事。之后的日子用这一期写的；已经过去的日子，用那天之前最近一期写的预告。"""
    days: dict[str, list[dict]] = {}
    for issue, numbers in [*earlier, (content, market)]:
        listed: dict[str, list[dict]] = {}
        for event in issue["calendar"]:
            if issue is content or event["date"] <= content["date"]:
                listed.setdefault(event["date"], []).append(
                    {"time": html.escape(event["time"]), "name": html.escape(plain(event["title"], numbers), quote=False),
                     "title": rich(event["title"], numbers), "why": rich(event["why"], numbers)})
        days.update(listed)
    return days


def month_table(session: str, events: dict[str, list[dict]]) -> str:
    """月历：这一期所在的整个月，一周一行。事情排到了下个月，就接着往下画。
    格子里只写时间和事件名；还没到的日子点一下，跳到下面清单里那一天。"""
    today = date.fromisoformat(session)
    first = today.replace(day=1)
    next_month = (first + timedelta(days=31)).replace(day=1)
    last = max(next_month - timedelta(days=1), *(date.fromisoformat(day) for day in events))
    start = first - timedelta(days=first.weekday())
    weeks = (last - start).days // 7 + 1
    grid = [[start + timedelta(days=7 * week + n) for n in range(7)] for week in range(weeks)]
    busy = {day.weekday() for week in grid for day in week if day.isoformat() in events}

    def cell(day: date) -> str:
        key = day.isoformat()
        state = ["we"] if day.weekday() > 4 else []
        state += ["now"] if day == today else ["past"] if day < today else []
        state += ["out"] if day.month != today.month else []
        label = f"{day.month}/{day.day}" if day.day == 1 or day == start else str(day.day)
        closed = '<span class="shut">休市</span>' if key in config.MARKET_HOLIDAYS else ""
        mark = "<small>本期</small>" if day == today else ""
        todo = events.get(key, [])
        shown = todo if len(todo) <= CELL_EVENTS else todo[:CELL_EVENTS - 1]
        inner = "".join(f'<li><time>{event["time"]}</time> {event["name"]}</li>' for event in shown)
        if len(todo) > len(shown):
            inner += f'<li class="rest">还有 {len(todo) - len(shown)} 件</li>'
        if inner:
            inner = f"<ul>{inner}</ul>"
            if day > today:
                inner = f'<a href="#d-{key}" aria-label="{day.month} 月 {day.day} 日，{len(todo)} 件事，看详情">{inner}</a>'
        return (f'<td class="{" ".join(state)}"><span class="d"><time datetime="{key}">{label}</time>{mark}</span>{closed}'
                + inner + "</td>")

    cols = "".join(f'<col class="{"slim" if n > 4 and n not in busy else "day"}">' for n in range(7))
    heads = "".join(f'<th scope="col">{name}</th>' for name in WEEKDAYS)
    rows = "".join(f'<tr>{"".join(cell(day) for day in week)}</tr>' for week in grid)
    return (f'<table class="month"><caption>{today.year} 年 {today.month} 月</caption><colgroup>{cols}</colgroup>'
            f'<thead><tr>{heads}</tr></thead><tbody>{rows}</tbody></table>')


def wind_badge(wind: int) -> str:
    if wind == 0:
        return '<span class="wind flat">中性 <i></i><i></i><i></i></span>'
    kind, word = ("down", "逆风") if wind < 0 else ("up", "顺风")
    bars = "".join(f'<i class="{"on" if n < abs(wind) else ""}"></i>' for n in range(3))
    return f'<span class="wind {kind}" aria-label="{word}，强度 {abs(wind)}/3">{word} {bars}</span>'


def date_label(day: str) -> str:
    parsed = date.fromisoformat(day)
    return f"{parsed.year} 年 {parsed.month} 月 {parsed.day} 日 周{WEEKDAYS[parsed.weekday()]}"


def issue_path(day: str) -> str:
    return f"{day[:4]}/{day[5:7]}/{day[8:]}/"


# ── 页面 ──────────────────────────────────────────────────────────────

def page(title: str, body: str, root: str, description: str, active: str = "", stamp: str = "",
         body_class: str = "", latest: str = "") -> str:
    """latest: 首页填最新一期的日期。每日发布启用后，页面脚本用它提示“之后的还没出”。"""
    stale = (f' data-latest="{latest}" data-holidays="{",".join(config.MARKET_HOLIDAYS)}"'
             if latest and config.PUBLISH_SINCE else "")
    def nav(label: str, href: str, key: str) -> str:
        current = ' aria-current="page"' if key == active else ""
        return f'<a href="{root}{href}"{current}>{label}</a>'

    return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(description)}">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(description)}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="{config.SITE_NAME}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@600;900&amp;display=swap" rel="stylesheet">
<link rel="stylesheet" href="{root}assets/style.css?v={asset_version()}">
</head>
<body class="{body_class}"{stale}>
<div id="stale" hidden></div>
<div class="wrap">
  <header class="top">
    <div class="top-row">
      <a class="brand" href="{root}index.html">{config.SITE_NAME}<small>{config.SITE_TAGLINE}</small></a>
      <nav class="site-nav" aria-label="站内">{nav("今日", "index.html", "home")}{nav("往期", "archive/index.html", "archive")}{nav("课程", "lessons/index.html", "lessons")}{nav("判断记录", "judgments/index.html", "judgments")}</nav>
    </div>
  </header>
</div>
{body}
<div class="wrap">
<footer>
  {stamp}<p>行情：Yahoo Finance、美国财政部。日历：Nasdaq。新闻来源见每条下方。</p>
  <p>个人学习笔记，由 AI 整理，可能有错，不构成投资建议。</p>
</footer>
</div>
<div id="tip" role="tooltip"></div>
<script src="{root}assets/app.js?v={asset_version()}"></script>
</body>
</html>
'''


def puzzle_section(puzzle: dict, r, source_line) -> str:
    """今天的矛盾：预期和实际的差距图、几种解释和各自的弱点、口号、让读者先猜的题、以后怎么检验。"""
    gap_box = ""
    if puzzle.get("gap"):
        gap = puzzle["gap"]
        expected, actual, unit = gap["expected"], gap["actual"], html.escape(gap["unit"])
        top, difference = max(expected, actual), round(abs(actual - expected), 4)
        step = " 个百分点" if unit == "%" else unit
        said = f"实际比预期{'高' if actual > expected else '低'} {difference:g}{step}，这个差距才是新消息。" if difference else "实际和预期一样，没有新消息。"
        gap_box = (f'<div class="gapbar"><h3>{r(gap["label"])}</h3>'
                   f'<div>大家原本以为 <b>{expected:g}{unit}</b><i style="width:{expected / top * 100:.1f}%"></i></div>'
                   f'<div>实际公布 <b>{actual:g}{unit}</b><i class="real" style="width:{actual / top * 100:.1f}%"></i></div><p>{said}</p></div>')
    lead = "".join(f"<p>{r(paragraph)}</p>" for paragraph in puzzle["lead"])
    whys = "".join(f'<li><b>{r(why["claim"])}</b><p>{r(why["for"])}</p><p class="more"><b>说不通的地方：</b>{r(why["against"])}</p></li>'
                   for why in puzzle["explanations"])
    quiz = puzzle["quiz"]
    return f'''<section id="puzzle">
  <h2>{r(puzzle["title"])}</h2>
  {gap_box}
  <div class="box">{lead}
    <ol class="whys">{whys}</ol>
    <p class="slogan">{r(puzzle["slogan"])}</p>
    <p><b>以后怎么分辨：</b>{r(puzzle["test"])}</p>
    <p class="src">来源：{source_line(puzzle["sources"])}</p>
  </div>
  <div class="box quiz"><h3>轮到你：{r(quiz["question"])}</h3><p>{r(quiz["setup"])}</p>
    <details class="guess"><summary>先猜，再看答案</summary><p>{r(quiz["answer"])}</p></details></div>
</section>'''


def arcs_section(content: dict, r, source_line) -> str:
    """连续剧情：每条线走到哪一步、最近几件事、下一个转折点。"""
    def day(value: str) -> str:
        when = date.fromisoformat(value)
        return f'<time datetime="{value}">{when.month}/{when.day}</time>'

    def timeline(arc: dict) -> str:
        return "".join(f'<li>{day(event["date"])}<span>{r(event["text"])}</span></li>' for event in arc["events"])

    arcs = "".join(
        f'<article class="arc" id="arc-{arc["id"]}"><h3>{r(arc["name"])}{"<small>完结</small>" if arc.get("closed") else ""}</h3><p>{r(arc["now"])}</p>'
        f'<ol class="more">{timeline(arc)}</ol>'
        f'<p class="next"><b>{"结局：" if arc.get("closed") else "下一个转折点："}</b>{r(arc["next"])}</p>'
        f'<p class="src">来源：{source_line(arc["sources"])}</p></article>' for arc in content["arcs"])
    return f'''<section id="arcs">
  <h2>{r(content["arcs_title"])}</h2>
  <p class="sec-sub">这些事会影响市场好几个月，每期只更新走到哪一步。</p>
  <div class="arcs">{arcs}</div>
</section>'''


def take_section(take: list[dict], r) -> str:
    rows = "".join(f'<p><b>{r(item["label"])}：</b>{r(item["text"])}</p>' for item in take)
    return f'<section id="take"><h2>读完这一期，你带走这{"零一两三"[len(take)]}样</h2><div class="box">{rows}</div></section>'


def render_issue(content: dict, market: dict, number: int, root: str, previous: str | None, following: str | None,
                 reviews_by_id: dict[str, dict], taught: dict[str, dict], earlier: list[tuple[dict, dict]], is_home: bool = False) -> str:
    """taught: 全站讲过的课，编号 → {"date", "title", "number"}。earlier: 更早各期，月历里过去的日子从这里取。"""
    def r(text: str) -> str:
        return rich(text, market)

    symbols = market["symbols"]
    day = content["date"]

    def pager_link(target: str | None, label: str) -> str:
        return f'<a href="{root}{issue_path(target)}index.html">{label}</a>' if target else f"<span>{label}</span>"

    vix = symbols[config.MOOD_SYMBOL]["last"]
    mood_label, mood_position, cuts = mood(vix)
    widths = [cuts[0], cuts[1] - cuts[0], cuts[2] - cuts[1], 100 - cuts[2]]
    gauge_labels = "".join(f"<span>{label}</span>" for label in config.MOOD_LABELS)

    tiles = []
    for symbol, name, sub, value_format, mode in config.TILES:
        data = symbols[symbol]
        if mode == "bp":
            change = round((data["last"] - data["prev"]) * 100)
            change_text = f"{arrow(change)} {abs(change)} 个基点"
        else:
            change = data["d1"]
            change_text = f"{arrow(change)} {format_pct(change, 2)}"
        tiles.append(
            f'<article class="tile"><div class="tile-top"><div><h3>{name}</h3><p class="tile-sub">{sub}</p></div>'
            f'<span class="chg {direction(change)}">{change_text}</span></div>'
            f'<div class="tile-mid"><span class="tile-val">{value_format.format(data["last"])}</span>{sparkline(data["spark"])}</div>'
            + (f'<p class="tile-cap">{r(content["tiles"][symbol])}</p>' if symbol in content.get("tiles", {}) else "")
            + "</article>")

    def source_line(entries: list[dict]) -> str:
        return " · ".join(f'<a href="{html.escape(source["url"])}" rel="noopener">{html.escape(source["name"])}</a>'
                          f'{tier_marks[source_tier(source)]}' for source in entries)

    fresh = new_layout(content)
    stories = []
    def lesson_link(lesson_id: str, label: str) -> str:
        there = taught[lesson_id]
        href = "#lesson" if there["date"] == day else f'{root}{issue_path(there["date"])}index.html#lesson'
        return f'<a class="lesson-ref" href="{href}">{label}：{html.escape(there["title"])}</a>'

    tier_marks = {"primary": '<small class="tier">原始文件</small>', "major": "", "other": ""}
    for index, story in enumerate(content.get("stories", []), 1):
        tags = "".join(f'<span class="tag {tag.get("kind", "topic")}">{html.escape(tag["text"])}</span>' for tag in story["tags"])
        chain = "".join(f"<li>{r(step)}</li>" for step in story["chain"])
        extras = "".join(f'<p class="more"><span class="lab">{html.escape(extra["label"])}</span>{r(extra["text"])}</p>'
                         for extra in story.get("extras", []))
        sources = source_line(story["sources"])
        related = f'<p class="more">{lesson_link(story["lesson"], "相关的课")}</p>' if story.get("lesson") else ""
        stories.append(f'''<article class="story">
      <div class="story-head"><span class="rank">{index}</span><div><h3>{r(story["title"])}</h3><div class="tags">{tags}</div></div></div>
      <div class="story-body">
        <div><p><span class="lab">发生了什么</span>{r(story["what"])}</p>{extras}{related}</div>
        <div><span class="lab">怎么传到股价</span><ol class="chain">{chain}</ol>{story_chart(story.get("chart"), market)}</div>
      </div>
      <p class="src">来源：{sources}</p>
    </article>''')

    impact = []
    for block in content.get("impact", []):
        points = "".join(f"<li>{r(point)}</li>" for point in block["points"])
        points += "".join(f'<li class="more">{r(point)}</li>' for point in block.get("more", []))
        impact.append(f'<div class="imp"><h3>{html.escape(block["name"])}{wind_badge(block["wind"])}</h3><ul>{points}</ul></div>')

    sector_rows = sorted(((symbols[s]["d1"], name) for s, name in config.SECTORS if s in symbols), reverse=True)
    biggest = max((abs(value) for value, _ in sector_rows), default=1) or 1
    sectors = []
    for value, name in sector_rows:
        width = abs(value) / biggest * 50
        left = 50 if value >= 0 else 50 - width
        sectors.append(f'<div class="bar-row"><span class="bar-name">{name}</span><span class="bar-track">'
                       f'<span class="bar {direction(value)}" style="left:{left:.1f}%;width:{width:.1f}%"></span></span>'
                       f'<span class="bar-val {direction(value)}">{format_pct(value, 2)}</span></div>')
    stock_rows = sorted(((symbols[s]["d1"], s, name) for s, name in config.STOCKS if s in symbols), reverse=True)
    stocks = "".join(
        f'<tr><td><b>{name}</b> <span class="tk">{s}</span></td><td class="num {direction(d1)}">{format_pct(d1)}</td>'
        f'<td class="num {direction(symbols[s]["w1"])}">{format_pct(symbols[s]["w1"])}</td>'
        f'<td class="num {direction(symbols[s]["from_hi"])}">{format_pct(symbols[s]["from_hi"], 0)}</td></tr>'
        for d1, s, name in stock_rows)

    lesson = content.get("lesson") or {}
    figure = ""
    if lesson.get("figure"):
        groups = []
        for group in lesson["figure"]:
            rows = "".join(f'<div class="calc-row"><span>{html.escape(row["label"])}</span>'
                           f'<span><i style="width:{row["value"] / row["of"] * 100:.0f}%"></i></span><span>{row["value"]:g}</span></div>'
                           for row in group["rows"])
            groups.append(f'<div><h4>{r(group["title"])}</h4>{rows}<em>{r(group["note"])}</em></div>')
        figure = f'<div class="calc">{"".join(groups)}</div>'
    lesson_more = f'<p class="more">{r(lesson["more"])}</p>' if lesson.get("more") else ""
    builds_on = "".join(f'<p class="more">{lesson_link(earlier, "先读")}</p>' for earlier in lesson.get("builds_on", []))

    lesson_steps = ('<ol class="days">' + "".join(f'<li><b>{html.escape(step["when"])}</b><span>{r(step["text"])}</span></li>'
                                                  for step in lesson["steps"]) + "</ol>") if lesson.get("steps") else ""
    lesson_fair = f'<p><b>公平地说：</b>{r(lesson["fair"])}</p>' if lesson.get("fair") else ""
    lesson_question = f'<p class="ask">想一想：{r(lesson["question"])}</p>' if lesson.get("question") else ""
    lesson_sources = f'<p class="src">来源：{source_line(lesson["sources"])}</p>' if lesson.get("sources") else ""

    events = calendar_events(content, market, earlier)
    month = month_table(day, events)
    def agenda_day(when: str) -> str:
        there = date.fromisoformat(when)
        rows = "".join(f'<div><b><time>{event["time"]}</time>{event["title"]}</b><p>{event["why"]}</p></div>' for event in events[when])
        return (f'<li id="d-{when}"><time datetime="{when}">周{WEEKDAYS[there.weekday()]}<small>{there.month}/{there.day}</small></time>'
                f'<div class="evs">{rows}</div></li>')

    agenda = "".join(agenda_day(when) for when in sorted(events) if when > day)

    watch = "".join(
        f'<div class="w"><h3>{r(item["title"])}</h3><div class="pc"><div class="pro"><b>看好的理由</b>{r(item["pro"])}</div>'
        f'<div class="con"><b>反面的理由</b>{r(item["con"])}</div></div><p class="see"><b>接下来看：</b>{r(item["next"])}</p></div>'
        for item in content.get("watch", []))

    judgments = content["judgments"]
    new_items = "".join(f"<li>{r(judgment['text'])}</li>" for judgment in judgments["new"])
    review_items = ""
    if judgments.get("reviews"):
        rows = "".join(
            f'<li><span class="verdict v-{VERDICTS.index(review["verdict"])}">{review["verdict"]}</span>'
            f'<span><b>{r(reviews_by_id[review["id"]]["text"])}</b><br>{r(review["note"])}'
            f' <small>（{review["id"][:10]} 留下）</small></span></li>' for review in judgments["reviews"])
        review_items = f'<b>回头看</b><ul class="reviews">{rows}</ul>'

    glossary = "".join(f"<div><dt>{html.escape(entry['term'])}</dt><dd>{r(entry['def'])}</dd></div>" for entry in content["glossary"])
    glossary_section = f'''<section id="glossary">
  <h2>本期名词</h2>
  <p class="sec-sub">正文里带虚线的词，点一下也能看到解释。</p>
  <dl class="gloss">{glossary}</dl>
</section>''' if glossary else ""

    missing = content.get("missing", [])
    missing_box = ('<div class="gap"><b>今天没拿到的：</b>' + "；".join(html.escape(note) for note in missing) + "</div>") if missing else ""
    default_title = f"{'另外' if fresh else '今天最重要的'}{'一二三'[max(len(stories), 1) - 1]}件事"
    stories_title = content.get("stories_title", default_title)
    quiet = content.get("quiet", False)
    quiet_box = '<div class="quiet"><b>平静的一天。</b>今天没有需要你知道的大事，下面是例行的数字。没事的日子，什么都不做通常就是对的。</div>' if quiet else ""
    corrections = content.get("corrections", [])
    corrections_box = (f'<details class="fix"><summary><b>更正</b>这一期发布后改了 {len(corrections)} 处，点开看改了什么</summary><ul>' + "".join(
        f'<li><time>{html.escape(item["date"])}</time>{r(item["text"])}</li>' for item in corrections) + "</ul></details>") if corrections else ""

    rewritten = (f'<p class="fine">这一期在 {html.escape(content["rewritten"])} 用新的写法重写过，只用当天已经公开的消息。'
                 "当时留下的判断没有改。</p>") if content.get("rewritten") else ""

    facts = {fact["id"]: fact for fact in market.get("history", [])}
    history = content.get("history")
    history_section = f'''<section id="history">
  <h2>历史上这种情况</h2>
  <p class="sec-sub">脚本用几十年的日线算的，不是印象。“通常涨跌”是中位数：一半的时候比它好，一半比它差。</p>
  <div class="hists">{"".join(history_card(facts[fact_id]) for fact_id in history["facts"])}</div>
  <div class="long"><b>怎么读：</b>{r(history["note"])}</div>
  <p class="fine">只算指数价格，不含分红。过去怎样不代表这次也会怎样。</p>
</section>''' if history else ""

    check = content["verification"]
    who = "由另一个不知道写作过程的会话" if check["independent"] else "只由写的会话自己（没有独立核对）"
    unconfirmed = ("没能确认的：" + "".join(f"<span>{r(note)}</span>" for note in check["unconfirmed"])) if check.get("unconfirmed") else ""
    verification_line = (f'<p class="checked"><b>发布前的核对：</b>{who}逐条查了 {check["checked"]} 处事实，'
                         f'改了 {check["fixed"]} 处。{unconfirmed}</p>')

    chips = [("#gist", "一句话", True), ("#puzzle", "今天的矛盾", True), ("#you", "对你", bool(impact)), ("#arcs", "连续剧情", True),
             ("#stories", "另外的事", bool(stories)), ("#lesson", "今日一课", bool(lesson)), ("#numbers", "体温表", True),
             ("#next", "日历", True), ("#take", "带走什么", True)] if fresh else [("#gist", "一句话", True), ("#numbers", "体温表", True), ("#stories", "大事", bool(stories)),
             ("#you", "对你", bool(impact)), ("#history", "历史", bool(history)), ("#movers", "谁涨谁跌", True),
             ("#lesson", "今日一课", bool(lesson)), ("#next", "日历", True), ("#watch", "清单", bool(watch))]
    chip_links = "".join('<a href="%s"%s>%s</a>' % (href, ' class="on"' if href == "#gist" else "", label)
                         for href, label, present in chips if present)
    long_view = f'<div class="long"><b>拉长一点看：</b>{r(content["long_view"])}</div>' if content.get("long_view") else ""
    movers_note = r(content["movers_note"]) if content.get("movers_note") else "当天 11 个行业和大科技股的涨跌。"
    log_new = f"<b>本期留下</b><ol>{new_items}</ol>" if new_items else ""

    stories_section = f'''<section id="stories">
  <h2>{html.escape(stories_title)}</h2>
  <p class="sec-sub">每件事都画出它怎么一步步传到股价。</p>
  <div class="stories">{"".join(stories)}</div>
</section>''' if stories else ""
    you_section = f'''<section id="you">
  <h2>{r(content.get("you_title", "对你意味着什么"))}</h2>
  <p class="sec-sub">按“主要持有大盘和科技股”的情况来说。</p>
  <div class="impact">{"".join(impact)}</div>
  {long_view}
</section>''' if impact else ""
    lesson_section = f'''<section class="lesson" id="lesson">
  <p class="eyebrow">今日一课 · 第 {taught[lesson["id"]]["number"]} 课 · {html.escape(taught[lesson["id"]]["stage"])}</p>
  <h2>{r(lesson["title"])}</h2>
  <div class="lesson-grid">
    <div><p>{r(lesson["intro"])}</p>{lesson_steps}{lesson_more}{lesson_fair}<p class="takeaway">{r(lesson["takeaway"])}</p>{lesson_question}{builds_on}{lesson_sources}
      <p class="more"><a class="lesson-ref" href="{root}lessons/index.html">看整份课程大纲</a></p></div>
    {figure}
  </div>
</section>''' if lesson else ""
    watch_section = f'''<section id="watch">
  <h2>值得留意的方向</h2>
  <p class="sec-sub">新闻里冒出来、值得多看两眼的地方。每条都写正反两面。</p>
  <div class="watch">{watch}</div>
  <p class="fine">这是研究清单，不是买卖建议。公开新闻出来时，价格往往已经反应过了。</p>
</section>''' if watch else ""
    log_section = f'''<section id="log">
  <h2>判断留档</h2>
  <p class="sec-sub">每期留下一两条可以检验的话，之后回来对答案，对错都记。</p>
  <div class="log">{review_items}{log_new}</div>
</section>''' if review_items or log_new else ""

    mood_box = f'''<div class="mood">
    <div class="mood-head"><b>市场心情：{mood_label}</b><span>恐慌指数 VIX = {vix:.1f}</span></div>
    <div class="gauge" style="--c1:{cuts[0]:.1f}%;--c2:{cuts[1]:.1f}%;--c3:{cuts[2]:.1f}%"><i style="left:{mood_position:.1f}%">现在</i></div>
    <div class="gauge-lab" style="grid-template-columns:{" ".join(f"{w:.1f}%" for w in widths)}">{gauge_labels}</div>
    {mood_trend(symbols[config.MOOD_SYMBOL]["spark"])}
    <p class="mood-note more">{r(content["mood_note"])}</p>
  </div>'''
    numbers_section = f'''<section id="numbers">
  <h2>市场体温表</h2>
  <p class="sec-sub">六个数字看全局。右上角是当天的变化，曲线是近三个月。</p>
  <div class="tiles">{"".join(tiles)}</div>
  {mood_box if fresh else ""}
</section>'''
    movers_section = f'''<section id="movers">
  <h2>谁涨谁跌</h2>
  <p class="sec-sub">{movers_note}</p>
  <div class="two">
    <div class="panel"><h3>11 个行业，当天涨跌</h3>{"".join(sectors)}</div>
    <div class="panel"><h3>大科技股</h3>
      <table><thead><tr><th>公司</th><th>当天</th><th>一周</th><th>离一年高点</th></tr></thead><tbody>{stocks}</tbody></table>
    </div>
  </div>
</section>'''
    next_section = f'''<section id="next">
  <h2>接下来看什么</h2>
  <p class="sec-sub">时间为美东时间。月历看哪天有事，下面看为什么重要；点有事的日子会跳到那一天。</p>
  {month}
  <ol class="cal">{agenda}</ol>
</section>'''
    promise = f'<p class="promise">{r(content["promise"])}</p>' if fresh else ""
    if fresh:
        # 最重要的在前，后面删掉也不影响；结尾兑现开头的承诺
        sections = [puzzle_section(content["puzzle"], r, source_line), you_section, arcs_section(content, r, source_line),
                    stories_section, lesson_section, history_section, numbers_section, movers_section, next_section,
                    log_section, take_section(content["take"], r), glossary_section]
    else:
        sections = [numbers_section, stories_section, you_section, history_section, movers_section, lesson_section,
                    next_section, watch_section, log_section, glossary_section]

    body = f'''<div class="wrap">
  <div class="dateline">
    <span><b>{date_label(day)}</b> · 第 {number} 期 · 美股收盘后</span>
    <span class="pager">{pager_link(previous, "‹ 前一期")}{pager_link(following, "后一期 ›")}</span>
  </div>
</div>
<div class="toc">
  <div class="toc-in">
    <nav class="chips" aria-label="本期目录">
      {chip_links}
    </nav>
    <div class="mode" role="group" aria-label="读法">
      <button type="button" id="m-skim" aria-pressed="{"false" if fresh else "true"}">速读</button><button type="button" id="m-full" aria-pressed="{"true" if fresh else "false"}">完整</button>
    </div>
  </div>
</div>
<div class="wrap">
<main>

<section class="hero" id="gist">
  {corrections_box}
  {rewritten}
  <h1>{r(content["headline"])}</h1>
  <p>{r(content["summary"])}</p>
  {promise}
  {"" if fresh else mood_box}
  {quiet_box}
  {missing_box}
</section>

{"".join(section + chr(10) * 2 for section in sections if section)}
{verification_line}

</main>
</div>'''
    stamp = f'<p>数据截至 {day} 美股收盘，抓取于美东时间 {market["fetched_at"][:16].replace("T", " ")}。</p>'
    return page(f"{plain(content['headline'], market)} · {config.SITE_NAME}", body, root, plain(content["summary"], market),
                "home" if is_home else "", stamp, "" if fresh else "skim", latest=day if is_home else "")


def list_page(title: str, intro: str, inner: str, root: str, active: str) -> str:
    body = f'''<div class="wrap"><main class="plain">
<section><h1 class="page-title">{title}</h1><p class="sec-sub">{intro}</p>{inner}</section>
</main></div>'''
    return page(f"{title} · {config.SITE_NAME}", body, root, intro, active)


# ── 生成整个网站 ──────────────────────────────────────────────────────

def load_issues(root_dir: Path) -> list[tuple[dict, dict]]:
    issues = []
    for path in sorted((root_dir / "content").glob("*.json")):
        market_path = root_dir / "data" / path.stem / "market.json"
        if not market_path.exists():
            raise ContentError(f"{path.name} 没有对应的行情文件 {market_path}")
        issues.append((json.loads(path.read_text(encoding="utf-8")), json.loads(market_path.read_text(encoding="utf-8"))))
    return issues


def check_all(issues: list[tuple[dict, dict]], only: str | None = None) -> dict[str, list[str]]:
    """逐期检查。known 和 taught 只包含更早各期的判断编号和讲过的课，所以不能回看还没发生的判断，也不能重复讲课。"""
    problems, known, taught, open_arcs = {}, set(), {}, set()
    lessons = curriculum_lessons(load_curriculum())
    for content, market in issues:
        day = content.get("date", "?")
        if only is None or only == day:
            errors = validate(content, market, known, taught, lessons, open_arcs)
            if errors:
                problems[day] = errors
        known |= {f"{day}#{n}" for n in range(1, len(content.get("judgments", {}).get("new", [])) + 1)}
        if (content.get("lesson") or {}).get("id"):
            taught.setdefault(content["lesson"]["id"], day)
        if content.get("arcs"):      # 平静的一天可以不写，剧情线留给下一期接
            open_arcs = {arc.get("id") for arc in content["arcs"] if not arc.get("closed")}
    return problems


def build(root_dir: Path = ROOT, out_dir: Path | None = None) -> Path:
    out_dir = out_dir or root_dir / "docs"
    issues = load_issues(root_dir)
    if not issues:
        raise ContentError("content/ 里还没有任何一期")
    problems = check_all(issues)
    if problems:
        raise ContentError("\n".join(f"[{day}] {error}" for day, errors in problems.items() for error in errors))

    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "assets").mkdir(parents=True)
    for asset in STATIC.iterdir():
        shutil.copy(asset, out_dir / "assets" / asset.name)
    (out_dir / "CNAME").write_text(config.SITE_DOMAIN + "\n", encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    days = [content["date"] for content, _ in issues]
    judgments_by_id = {f"{content['date']}#{n}": judgment for content, _ in issues
                       for n, judgment in enumerate(content["judgments"]["new"], 1)}

    curriculum = load_curriculum()
    syllabus = curriculum_lessons(curriculum)
    taught: dict[str, dict] = {}
    for content, market in issues:
        if content.get("lesson"):
            lesson = content["lesson"]
            taught[lesson["id"]] = {"date": content["date"], "title": plain(lesson["title"], market), "number": len(taught) + 1,
                                    "stage": syllabus[lesson["id"]]["stage"], "takeaway": rich(lesson["takeaway"], market)}

    for index, (content, market) in enumerate(issues):
        previous = days[index - 1] if index > 0 else None
        following = days[index + 1] if index + 1 < len(days) else None
        target = out_dir / issue_path(content["date"])
        target.mkdir(parents=True)
        (target / "index.html").write_text(
            render_issue(content, market, index + 1, "../../../", previous, following, judgments_by_id, taught, issues[:index]),
            encoding="utf-8")
    latest_content, latest_market = issues[-1]
    (out_dir / "index.html").write_text(
        render_issue(latest_content, latest_market, len(issues), "", days[-2] if len(days) > 1 else None, None, judgments_by_id,
                     taught, issues[:-1], is_home=True), encoding="utf-8")

    def first_market(content: dict) -> dict:
        return next(market for other, market in issues if other is content)

    archive = "".join(
        f'<li><a href="../{issue_path(content["date"])}index.html"><time>{date_label(content["date"])}</time>'
        f'<b>{rich(content["headline"], first_market(content))}</b>'
        f'{"<em>平静的一天</em>" if content.get("quiet") else ""}{"<em>有更正</em>" if content.get("corrections") else ""}</a></li>'
        for content, _ in reversed(issues))
    (out_dir / "archive").mkdir()
    (out_dir / "archive" / "index.html").write_text(
        list_page("往期", f"一共 {len(issues)} 期，最新的在上面。", f'<ul class="archive">{archive}</ul>', "../", "archive"), encoding="utf-8")

    stages = ""
    for stage in curriculum["stages"]:
        rows = ""
        for lesson in stage["lessons"]:
            done = taught.get(lesson["id"])
            if done:
                rows += (f'<li class="done"><a href="../{issue_path(done["date"])}index.html#lesson"><time>第 {done["number"]} 课 · {done["date"]}</time>'
                         f'<b>{html.escape(done["title"])}</b><span>{done["takeaway"]}</span></a></li>')
            else:
                rows += f'<li class="todo"><div><time>还没讲</time><b>{html.escape(lesson["title"])}</b><span>{html.escape(lesson["about"])}</span></div></li>'
        count = sum(lesson["id"] in taught for lesson in stage["lessons"])
        stages += (f'<h2 class="stage">{html.escape(stage["name"])}<small>{count} / {len(stage["lessons"])}</small></h2>'
                   f'<p class="sec-sub">{html.escape(stage["about"])}</p><ul class="archive syllabus">{rows}</ul>')
    progress = f'<div class="progress"><i style="width:{len(taught) / len(syllabus) * 100:.1f}%"></i></div>'
    (out_dir / "lessons").mkdir()
    (out_dir / "lessons" / "index.html").write_text(
        list_page("课程", f"一共 {len(syllabus)} 课，分 {len(curriculum['stages'])} 个阶段，已讲 {len(taught)} 课。"
                  "每课都挑一天真实的新闻来讲，所以讲的顺序不完全按大纲，但每一课在大纲里的位置是固定的。",
                  progress + stages, "../", "lessons"), encoding="utf-8")

    final = {}
    for content, _ in issues:
        for review in content["judgments"].get("reviews", []):
            final[review["id"]] = (review, content["date"])
    rows, tally = "", {verdict: 0 for verdict in VERDICTS}
    for judgment_id, judgment in sorted(judgments_by_id.items(), reverse=True):
        market = next(market for content, market in issues if content["date"] == judgment_id[:10])
        if judgment_id in final and final[judgment_id][0]["verdict"] != "未到期":
            review, when = final[judgment_id]
            tally[review["verdict"]] += 1
            status = (f'<span class="verdict v-{VERDICTS.index(review["verdict"])}">{review["verdict"]}</span>'
                      f'<small>{rich(review["note"], market)}（{when} 对的答案）</small>')
        else:
            status = '<span class="verdict v-4">待检验</span>'
        rows += (f'<li><time>{judgment_id[:10]}</time><div><b>{rich(judgment["text"], market)}</b>{status}</div></li>')
    settled = sum(tally[v] for v in ("对", "错", "部分对"))
    score = f"已有结论 {settled} 条：对 {tally['对']}，部分对 {tally['部分对']}，错 {tally['错']}。" if settled else "还没有到期的判断。"
    (out_dir / "judgments").mkdir()
    (out_dir / "judgments" / "index.html").write_text(
        list_page("判断记录", f"每期留下的判断和后来的结果，对错都记。{score}", f'<ul class="judgments">{rows}</ul>', "../", "judgments"),
        encoding="utf-8")
    return out_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="检查内容文件并生成网站")
    parser.add_argument("--check", metavar="YYYY-MM-DD", help="只检查这一期，不生成")
    args = parser.parse_args()
    try:
        if args.check:
            problems = check_all(load_issues(ROOT), only=args.check)
            if problems:
                raise ContentError("\n".join(f"[{day}] {error}" for day, errors in problems.items() for error in errors))
            print(f"OK {args.check} 检查通过")
        else:
            out_dir = build()
            print(f"OK 已生成 {out_dir}")
    except ContentError as error:
        print(f"内容不合格，没有生成：\n{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
