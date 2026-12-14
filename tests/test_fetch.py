from datetime import date, datetime, timedelta

import pytest

from pipeline import config, fetch

ET = fetch.ET


def _bars(n, end, start_price=100.0, step=1.0):
    days, day = [], end
    while len(days) < n:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return [(d, start_price + i * step) for i, d in enumerate(reversed(days))]


def test_completed_session_drops_unfinished_bar():
    bars = _bars(40, date(2026, 12, 14))
    assert fetch.completed_session(bars, datetime(2026, 12, 14, 13, 0, tzinfo=ET)) == date(2026, 12, 11)
    assert fetch.completed_session(bars, datetime(2026, 12, 14, 16, 30, tzinfo=ET)) == date(2026, 12, 14)
    assert fetch.completed_session(bars, datetime(2026, 12, 15, 9, 0, tzinfo=ET)) == date(2026, 12, 14)


def test_summarize_numbers():
    bars = _bars(300, date(2026, 12, 11))
    out = fetch.summarize(bars, date(2026, 12, 11))
    assert out["date"] == "2026-12-11" and out["last"] == 399.0 and out["prev"] == 398.0
    assert out["d1"] == round((399 / 398 - 1) * 100, 2)
    assert out["w1"] == round((399 / 394 - 1) * 100, 2)
    assert out["m1"] == round((399 / 378 - 1) * 100, 2)
    assert out["from_hi"] == 0.0 and len(out["spark"]) == 60 and len(out["history"]) == 7
    last_2025 = max(close for day, close in bars if day.year == 2025)
    assert out["ytd"] == round((399 / last_2025 - 1) * 100, 2)


def test_summarize_ignores_bars_after_session_and_needs_history():
    bars = _bars(300, date(2026, 12, 14))
    assert fetch.summarize(bars, date(2026, 12, 11))["date"] == "2026-12-11"
    assert fetch.summarize(bars[:10], date(2026, 12, 11)) is None


RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Fed raises rates &amp; signals more - Reuters</title><link>https://example.com/a</link>
<pubDate>Fri, 11 Dec 2026 21:30:00 GMT</pubDate><description>&lt;p&gt;The Fed &lt;b&gt;hiked&lt;/b&gt;.&lt;/p&gt;</description></item>
<item><title>Old story</title><link>https://example.com/b</link><pubDate>Mon, 07 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>No date</title><link>https://example.com/c</link></item>
</channel></rss>"""


def test_parse_feed_keeps_only_recent_items():
    since = datetime(2026, 12, 10, 16, 0, tzinfo=ET)
    items = fetch.parse_feed(RSS, "测试源", since)
    assert [item["title"] for item in items] == ["Fed raises rates & signals more - Reuters"]
    assert items[0]["summary"] == "The Fed hiked ." and items[0]["published"].startswith("2026-12-11T16:30")


def test_dedupe_ignores_publisher_suffix():
    items = [{"title": "Fed raises rates - Reuters"}, {"title": "Fed Raises Rates"}, {"title": "Oil falls"}]
    assert [item["title"] for item in fetch.dedupe(items)] == ["Fed raises rates - Reuters", "Oil falls"]


def test_filter_econ():
    rows = [
        {"country": "United States", "eventName": "Core CPI", "gmt": "08:30", "consensus": "0.2%", "previous": "&nbsp;"},
        {"country": "United States", "eventName": "FOMC Member Bowman Speaks", "gmt": "07:00"},
        {"country": "United States", "eventName": "Atlanta Fed GDPNow", "gmt": "11:30"},
        {"country": "United States", "eventName": "3-Month Bill Auction", "gmt": "11:30"},
        {"country": "Japan", "eventName": "BoJ Interest Rate Decision", "gmt": "22:00", "consensus": "1.50%", "previous": "1.25%"},
        {"country": "India", "eventName": "Interest Rate Decision", "gmt": "01:00"},
        {"country": "Japan", "eventName": "Industrial Production", "gmt": "23:30"},
    ]
    kept = fetch.filter_econ(rows)
    assert [row["event"] for row in kept] == ["Core CPI", "BoJ Interest Rate Decision"]
    assert kept[0]["previous"] == "" and kept[1]["consensus"] == "1.50%"


def test_filter_earnings():
    rows = [{"symbol": f"BIG{i}", "name": "Big", "marketCap": f"${(60 + i) * 1_000_000_000:,}", "time": "time-pre-market"}
            for i in range(8)]
    rows += [
        {"symbol": "TINY", "name": "Tiny", "marketCap": "$1,000,000", "time": "time-after-hours"},
        {"symbol": "GOOGL", "name": "Alphabet", "marketCap": "$3,000,000,000,000", "time": "time-after-hours"},
        {"symbol": "PLTR", "name": "Palantir", "marketCap": "N/A", "time": "time-not-supplied"},
    ]
    kept = fetch.filter_earnings(rows)
    symbols = [row["symbol"] for row in kept]
    assert len(kept) == config.EARNINGS_MAX_PER_DAY and symbols[0] == "BIG7"
    assert "GOOGL" not in symbols and "TINY" not in symbols
    assert fetch.filter_earnings(rows[8:]) == [
        {"symbol": "PLTR", "name": "Palantir", "time": "时间未公布", "eps_forecast": ""}]


def test_calendar_date_problems_catch_a_shifted_calendar():
    def day(when, events):
        return {"date": when, "earnings": [], "econ": [{"event": event} for event in events]}
    assert fetch.calendar_date_problems([day("2026-12-17", ["Initial Jobless Claims"]), day("2026-12-18", ["PPI"])]) == []
    problems = fetch.calendar_date_problems([day("2026-12-18", ["Initial Jobless Claims"])])
    assert len(problems) == 1 and "2026-12-18" in problems[0] and "周四" in problems[0]


def test_materials_list_history_and_syllabus(market):
    curriculum = {"stages": [{"name": "甲", "about": "", "lessons": [{"id": "a", "title": "课 A", "about": ""}, {"id": "b", "title": "课 B", "about": ""}]}]}
    issues = [{"date": "2026-12-10", "headline": "旧标题", "lesson": {"id": "a", "title": "x"}, "judgments": {"new": [], "reviews": []}}]
    text = fetch.write_materials(date(2026, 12, 11), market, [], market["calendar"], issues, [], curriculum)
    assert "`spx_week` 标普 500：5 个交易日跌 3% 以上（这次 -3.2%）：1950 年以来 463 次" in text
    assert "- `a` 课 A｜已讲（2026-12-10）" in text and "- `b` 课 B｜没讲" in text
    assert "### 2026-12-15 周二" in text and "PPI｜预期 -0.2%" in text


def test_upcoming_weekdays_skip_weekend():
    assert fetch.upcoming_weekdays(date(2026, 12, 11), 3) == [date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)]


def test_open_judgments():
    issues = [
        {"date": "2026-12-10", "judgments": {"new": [{"text": "甲"}, {"text": "乙"}], "reviews": []}},
        {"date": "2026-12-11", "judgments": {"new": [{"text": "丙"}], "reviews": [
            {"id": "2026-12-10#1", "verdict": "对", "note": ""}, {"id": "2026-12-10#2", "verdict": "未到期", "note": ""}]}},
    ]
    assert fetch.open_judgments(issues) == [{"id": "2026-12-10#2", "text": "乙"}, {"id": "2026-12-11#1", "text": "丙"}]


def test_excluded_tickers_are_not_configured_anywhere():
    configured = {symbol for symbol, *_ in config.TILES + config.SECTORS + config.STOCKS + config.EXTRA}
    assert not configured & set(config.EXCLUDED_TICKERS)


def test_network_is_blocked_in_tests():
    with pytest.raises(AssertionError, match="不许发网络请求"):
        fetch.http_get("https://example.com")
