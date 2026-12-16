import json

import pytest

from pipeline import build


def test_real_issue_passes(content, market):
    assert build.validate(content, market, set()) == []


def _four_stories(c): c["stories"].append(c["stories"][0])
def _short_chain(c): c["stories"][0]["chain"] = c["stories"][0]["chain"][:2]
def _unknown_symbol(c): c["summary"] = "标普 {{ZZZZ:d1}}"
def _unknown_field(c): c["summary"] = "标普 {{^GSPC:d9}}"
def _broken_marker(c): c["summary"] = "标普 {{^GSPC:d1"
def _term_without_def(c): c["summary"] = "看 [[久期]]"
def _unused_glossary(c): c["glossary"].append({"term": "久期", "def": "债券对利率的敏感度。"})
def _long_headline(c): c["headline"] = "长" * 60
def _script_url(c): c["stories"][0]["sources"][0]["url"] = "javascript:alert(1)"
def _excluded_ticker(c): c["watch"][0]["pro"] = "GOOGL 的云业务增长很快。"
def _wind_out_of_range(c): c["impact"][0]["wind"] = 5
def _unknown_review(c): c["judgments"]["reviews"] = [{"id": "2026-01-01#1", "verdict": "对", "note": "利率没破 5%。"}]
def _wrong_date(c): c["date"] = "2026-12-10"
def _missing_tile(c): del c["tiles"]["GC=F"]
def _no_judgment(c): c["judgments"]["new"] = []
def _empty_text(c): c["lesson"]["takeaway"] = "  "
def _bad_chart(c): c["stories"][0]["chart"]["symbol"] = "ZZZZ"
def _weak_sources(c): c["stories"][1]["sources"] = [{"name": "某博客", "url": "https://example-blog.com/a"}]
def _bad_agency(c): c["stories"][1]["sources"][0]["agency"] = "某自媒体"
def _unknown_lesson(c): c["lesson"]["id"] = "no-such-lesson"
def _builds_on_untaught(c): c["lesson"]["builds_on"] = ["pe"]
def _story_links_untaught_lesson(c): c["stories"][0]["lesson"] = "pe"
def _unknown_fact(c): c["history"]["facts"] = ["spx_day"]
def _digits_in_history_note(c): c["history"]["note"] = "之后一年有 73% 的时候上涨。"
def _no_verification(c): del c["verification"]
def _fixed_more_than_checked(c): c["verification"]["fixed"] = 999
def _early_correction(c): c["corrections"][0]["date"] = "2026-12-01"
def _quiet_on_a_big_day(c): c["quiet"] = True
def _double_percent_rate(c): c["tiles"]["^TNX"] = "收在 {{^TNX:last}}%。"   # 2026-12-14 VM 试跑真出过
def _double_percent_move(c): c["summary"] = "标普 500 跌 {{^GSPC:d1|abs}}％。"
def _event_already_past(c): c["calendar"][0]["date"] = "2026-12-11"
def _event_too_far(c): c["calendar"][0]["date"] = "2027-02-14"
def _event_date_as_words(c): c["calendar"][0]["date"] = "12/14 盘后"
def _event_without_time(c): del c["calendar"][0]["time"]
def _bad_figure(c): c["lesson"]["figure"][0]["rows"][0]["value"] = 140


@pytest.mark.parametrize("mutate, expected", [
    (_event_already_past, "calendar[1].date 2026-12-11 要在这一期之后的 14 天以内"),
    (_event_too_far, "calendar[1].date 2027-02-14 要在"),
    (_event_date_as_words, "calendar[1].date 要写成 YYYY-MM-DD"),
    (_event_without_time, "calendar[1].time：必须是非空文字"),
    (_four_stories, "stories：要 1–3 条"),
    (_short_chain, "chain：要 3–5 条"),
    (_unknown_symbol, "行情里没有的代码 ZZZZ"),
    (_unknown_field, "不认识的字段"),
    (_broken_marker, "写坏的"),
    (_term_without_def, "glossary 里没有它的解释"),
    (_unused_glossary, "正文没用到"),
    (_long_headline, "headline：60 字，上限 30"),
    (_script_url, "必须是 http(s) 链接"),
    (_excluded_ticker, "清单不能有它"),
    (_wind_out_of_range, "wind 要是"),
    (_unknown_review, "在之前各期里找不到"),
    (_wrong_date, "行情是 2026-12-11"),
    (_missing_tile, "tiles[GC=F]"),
    (_no_judgment, "judgments.new：要 1–2 条"),
    (_empty_text, "lesson.takeaway：必须是非空文字"),
    (_bad_figure, "value 要在 0 和 of 之间"),
    (_bad_chart, "chart.symbol ZZZZ 不在行情里"),
    (_weak_sources, "没有一个是原始文件或主流媒体"),
    (_bad_agency, "agency 只能是"),
    (_unknown_lesson, "不在课程大纲"),
    (_builds_on_untaught, "builds_on 里的 pe 还没讲过"),
    (_story_links_untaught_lesson, "lesson pe 还没讲过"),
    (_unknown_fact, "spx_day 不在今天的历史对照里"),
    (_digits_in_history_note, "history.note 里不能写数字"),
    (_no_verification, "没有核对记录"),
    (_fixed_more_than_checked, "fixed 不超过 checked"),
    (_early_correction, "不能早于这一期的日期"),
    (_quiet_on_a_big_day, "不能算平静的一天"),
    (_double_percent_rate, "{{^TNX:last}} 本身已经带 %"),
    (_double_percent_move, "{{^GSPC:d1|abs}} 本身已经带 %"),
])
def test_bad_content_is_caught(content, market, mutate, expected):
    mutate(content)
    errors = build.validate(content, market, set())
    assert any(expected in error for error in errors), errors


def test_bad_verdict_is_caught(content, market):
    content["judgments"]["reviews"] = [{"id": "2026-12-04#1", "verdict": "差不多", "note": "利率没破 5%。"}]
    errors = build.validate(content, market, {"2026-12-04#1"})
    assert any("verdict 只能是" in error for error in errors), errors


def test_lesson_cannot_be_taught_twice(content, market):
    errors = build.validate(content, market, set(), {"rates-vs-growth": "2026-12-04"})
    assert any("在 2026-12-04 已经讲过" in error for error in errors), errors


@pytest.mark.parametrize("source, tier", [
    ({"url": "https://www.federalreserve.gov/a"}, "primary"), ({"url": "https://www.bls.gov/a.pdf"}, "primary"),
    ({"url": "https://example.com/ir", "primary": True}, "primary"), ({"url": "https://www.cnbc.com/a"}, "major"),
    ({"url": "https://uk.finance.yahoo.com/a"}, "major"), ({"url": "https://adn.com/a", "agency": "美联社"}, "major"),
    ({"url": "https://notreuters.com/a"}, "other"), ({"url": "https://reuters.com.evil.io/a"}, "other"),
    ({"url": "https://cryptobriefing.com/a"}, "other"),
])
def test_source_tier(source, tier):
    assert build.source_tier(source) == tier


def _quiet_issue(content, market):
    """把一期改成平静的一天：只留必须有的东西。"""
    for symbol in ("^GSPC", "^NDX"):
        market["symbols"][symbol]["d1"] = 0.1
    for key in ("stories", "stories_title", "impact", "long_view", "history", "movers_note", "lesson", "watch", "tiles", "corrections"):
        content.pop(key, None)
    content.update(quiet=True, judgments={"new": [], "reviews": []}, glossary=[],
                   calendar=[{"date": "2026-12-15", "time": "8:30", "title": "生产者物价", "why": "工厂出厂价。"}])
    return content, market


def test_quiet_day_needs_very_little(content, market):
    content, market = _quiet_issue(content, market)
    assert build.validate(content, market, set()) == []
    market["symbols"]["^NDX"]["d1"] = -1.4
    assert any("不能算平静的一天" in error for error in build.validate(content, market, set()))


def test_tokens_come_from_market(market):
    assert build.rich("{{^GSPC:w1}}", market) == "−3.2%"
    assert build.rich("跌 {{^GSPC:w1|abs}}", market) == "跌 3.2%"
    assert build.rich("{{^GSPC:last}}", market) == "7,066.17"
    assert build.rich("{{NVDA:last}}", market) == "127.53"
    assert build.rich("{{META:d1}}", market) == "+5.8%"


def test_rich_escapes_html_and_marks_terms(market):
    out = build.rich('<script>alert(1)</script> [[物价|CPI]] 和 [[估值]]', market)
    assert "<script>" not in out and "&lt;script&gt;" in out
    assert '<span class="term" data-term="CPI">物价</span>' in out
    assert '<span class="term" data-term="估值">估值</span>' in out


def test_visible_length_ignores_markup():
    assert build.visible_length("看 [[物价指数|CPI]]") == 6
    assert build.visible_length("跌 {{^GSPC:w1|abs}}") == 8


@pytest.mark.parametrize("vix, label", [(12, "平静"), (15, "正常"), (19.9, "正常"), (23.25, "紧张"), (30, "恐慌"), (55, "恐慌")])
def test_mood_labels(vix, label):
    name, position, cuts = build.mood(vix)
    assert name == label
    assert 0 <= position <= 100
    assert cuts == pytest.approx([16.67, 33.33, 66.67], abs=0.01)


def _write_issue(root, content, market):
    day = content["date"]
    (root / "content").mkdir(exist_ok=True)
    (root / "data" / day).mkdir(parents=True, exist_ok=True)
    (root / "content" / f"{day}.json").write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    (root / "data" / day / "market.json").write_text(json.dumps(market, ensure_ascii=False), encoding="utf-8")


def _second_issue(content, market):
    content["date"] = market["session_date"] = "2026-12-14"
    content["headline"] = "第二期的标题"
    content["corrections"] = []
    content["calendar"] = content["calendar"][1:]  # 第一条就是 12/14 当天的事，已经过去
    content["lesson"].update(id="policy-rate", title="第二课的标题", builds_on=["rates-vs-growth"])
    content["stories"][0]["lesson"] = "rates-vs-growth"
    content["judgments"]["reviews"] = [{"id": "2026-12-11#1", "verdict": "对", "note": "利率收在 4.9%，没有回到 5%。"}]
    return content, market


def test_build_site(tmp_path, content, market, monkeypatch):
    import copy
    monkeypatch.setattr(build.config, "PUBLISH_SINCE", "")  # 这个测试看的是每日发布没启用时的页面
    _write_issue(tmp_path, copy.deepcopy(content), copy.deepcopy(market))
    _write_issue(tmp_path, *_second_issue(content, market))
    out = build.build(tmp_path, tmp_path / "docs")

    first = (out / "2026/12/11/index.html").read_text(encoding="utf-8")
    second = (out / "2026/12/14/index.html").read_text(encoding="utf-8")
    home = (out / "index.html").read_text(encoding="utf-8")
    assert "第 1 期" in first and "第 2 期" in second
    assert 'href="../../../2026/12/14/index.html">后一期' in first
    assert 'href="../../../2026/12/11/index.html">‹ 前一期' in second
    assert "第二期的标题" in home and 'href="2026/12/11/index.html">‹ 前一期' in home
    assert '<a href="index.html" aria-current="page">今日</a>' in home and 'aria-current' not in first
    assert "数据截至 2026-12-14 美股收盘" in home and 'property="og:title"' in home
    assert f'assets/style.css?v={build.asset_version()}"' in home and len(build.asset_version()) == 10
    assert first.count('<figure class="schart">') == 3 and '<body class="skim">' in home
    assert "回头看" in second and "利率收在 4.9%" in second and "回头看" not in first
    assert (out / "CNAME").read_text() == "news.tuanyuanmoney.com\n"

    judgments = (out / "judgments/index.html").read_text(encoding="utf-8")
    assert "已有结论 1 条：对 1" in judgments and judgments.count("待检验") == 3
    lessons = (out / "lessons/index.html").read_text(encoding="utf-8")
    assert lessons.count('<li class="done">') == 2 and lessons.count('<li class="todo">') == 43 and "已讲 2 课" in lessons
    assert "第 1 课 · 利率和物价" in first and "第 2 课 · 利率和物价" in second
    assert 'href="../../../2026/12/11/index.html#lesson">先读：为什么一加息' in second
    assert 'href="../../../2026/12/11/index.html#lesson">相关的课：' in second and 'href="#lesson">相关的课：' in first
    assert '<details class="fix"><summary><b>更正</b>这一期发布后改了 4 处' in first and 'class="fix"' not in second
    assert "<em>有更正</em>" in (out / "archive/index.html").read_text(encoding="utf-8")
    assert first.count('<div class="hist">') == 2 and "1950 年以来出现过 <b>463</b> 次" in first
    assert "由另一个不知道写作过程的会话逐条查了 62 处事实" in first
    assert first.count('<small class="tier">原始文件</small>') == 3
    assert "data-latest" not in home  # 每日发布没启用时不提示漏发
    assert (out / "archive/index.html").read_text(encoding="utf-8").index("第二期的标题") > 0
    import re
    links, rows = set(re.findall(r'href="#(d-[\d-]+)"', second)), set(re.findall(r'<li id="(d-[\d-]+)"', second))
    assert links == rows == {"d-2026-12-15", "d-2026-12-16", "d-2026-12-17"}  # 月历上每个链接，清单里都有那一天
    for page in out.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        assert "{{" not in text and "[[" not in text, page
        assert "GOOGL" not in text, page


def test_quiet_day_page_and_stale_notice(tmp_path, content, market, monkeypatch):
    import copy
    _write_issue(tmp_path, copy.deepcopy(content), copy.deepcopy(market))
    quiet, quiet_market = _quiet_issue(content, market)
    quiet["date"] = quiet_market["session_date"] = "2026-12-14"
    _write_issue(tmp_path, quiet, quiet_market)
    monkeypatch.setattr(build.config, "PUBLISH_SINCE", "2026-12-14")
    out = build.build(tmp_path, tmp_path / "docs")
    home = (out / "index.html").read_text(encoding="utf-8")
    assert "平静的一天。" in home and 'id="stories"' not in home and 'id="lesson"' not in home and 'id="watch"' not in home
    assert 'href="#stories"' not in home and 'id="numbers"' in home and 'id="next"' in home
    assert 'data-latest="2026-12-14"' in home and "2026-12-25" in home
    assert "data-latest" not in (out / "2026/12/14/index.html").read_text(encoding="utf-8")
    assert "<em>平静的一天</em>" in (out / "archive/index.html").read_text(encoding="utf-8")
    assert "已讲 1 课" in (out / "lessons/index.html").read_text(encoding="utf-8")


def test_review_cannot_point_at_its_own_issue(tmp_path, content, market):
    content["judgments"]["reviews"] = [{"id": "2026-12-11#1", "verdict": "对", "note": "利率没破 5%。"}]
    _write_issue(tmp_path, content, market)
    with pytest.raises(build.ContentError, match="在之前各期里找不到"):
        build.build(tmp_path, tmp_path / "docs")


def test_bad_content_builds_nothing_and_keeps_old_site(tmp_path, content, market):
    _write_issue(tmp_path, content, market)
    out = build.build(tmp_path, tmp_path / "docs")
    before = (out / "index.html").read_text(encoding="utf-8")
    content["stories"] = []
    _write_issue(tmp_path, content, market)
    with pytest.raises(build.ContentError):
        build.build(tmp_path, out)
    assert (out / "index.html").read_text(encoding="utf-8") == before


def test_content_without_market_file_is_refused(tmp_path, content, market):
    _write_issue(tmp_path, content, market)
    (tmp_path / "data" / "2026-12-11" / "market.json").unlink()
    with pytest.raises(build.ContentError, match="没有对应的行情文件"):
        build.build(tmp_path, tmp_path / "docs")


def _cell(table, day):
    """月历里某一天的那一格。"""
    return next(cell for cell in table.split("<td")[1:] if f'datetime="{day}"' in cell)


def test_month_table_puts_events_on_their_day():
    event = {"time": "8:30", "name": "零售销售", "title": "零售销售", "why": "还在不在花钱。"}
    table = build.month_table("2026-12-15", {"2026-12-16": [event], "2026-12-14": [event]})
    assert table.count("<tr>") == 1 + 5 and table.count("<td") == 35  # 11/30 到 1/3，五周
    assert "零售销售" in _cell(table, "2026-12-16") and "零售销售" not in _cell(table, "2026-12-17")
    assert 'class="now"' in _cell(table, "2026-12-15") and 'class="past"' in _cell(table, "2026-12-14")
    assert "休市" in _cell(table, "2026-12-25") and "休市" not in _cell(table, "2026-12-24")
    assert table.count('class="slim"') == 2
    weekend = build.month_table("2026-12-15", {"2026-12-20": [event]})
    assert weekend.count('class="slim"') == 1  # 周日有事，那一列就不收窄


def test_crowded_day_is_cut_short_but_links_to_everything():
    def day(count): return [{"time": "盘后", "name": f"第{n}件", "title": "", "why": ""} for n in range(1, count + 1)]
    four = _cell(build.month_table("2026-12-15", {"2026-12-17": day(4)}), "2026-12-17")
    assert "第4件" in four and "还有" not in four
    seven = _cell(build.month_table("2026-12-15", {"2026-12-17": day(7)}), "2026-12-17")
    assert "第3件" in seven and "第4件" not in seven and "还有 4 件" in seven and 'href="#d-2026-12-17"' in seven
    past = _cell(build.month_table("2026-12-15", {"2026-12-14": day(1)}), "2026-12-14")
    assert "第1件" in past and "href" not in past  # 过去的日子不在清单里，不能链过去


def test_month_table_runs_into_next_month():
    event = {"time": "8:30", "name": "就业报告", "title": "就业报告", "why": "多了多少工作。"}
    table = build.month_table("2026-12-30", {"2027-01-08": [event]})
    assert "就业报告" in _cell(table, "2027-01-08") and ">1/1<" in _cell(table, "2027-01-01")


def test_past_days_show_what_was_expected_before_them(content, market):
    import copy
    first, first_market = copy.deepcopy(content), copy.deepcopy(market)
    second, second_market = _second_issue(content, market)
    second["calendar"][0]["title"] = "第二期写的"  # 12/15
    days = build.calendar_events(second, second_market, [(first, first_market)])
    assert [event["title"] for event in days["2026-12-14"]] == ["甲骨文财报"]  # 已经过去，来自第一期
    assert [event["title"] for event in days["2026-12-15"]] == ["第二期写的"]  # 还没到，只看这一期
    assert len(days["2026-12-17"]) == 3


def test_mood_trend_marks_peak_and_bands():
    calm = build.mood_trend([12.0, 14.0, 13.0])
    assert "最高 14.0" in calm and "现在 <b>13.0</b>" in calm and calm.count("<rect") == 2  # 最高 14 × 1.2 刚过 15
    wild = build.mood_trend([14.0, 35.9, 25.4])
    assert wild.count("<rect") == 4 and "最高 35.9" in wild
    assert "最高" not in build.mood_trend([14.0, 20.0, 25.4]).split("</svg>")[1]  # 现在就是最高，不重复标
