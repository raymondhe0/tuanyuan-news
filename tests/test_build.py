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
def _bad_figure(c): c["lesson"]["figure"][0]["rows"][0]["value"] = 140


@pytest.mark.parametrize("mutate, expected", [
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
])
def test_bad_content_is_caught(content, market, mutate, expected):
    mutate(content)
    errors = build.validate(content, market, set())
    assert any(expected in error for error in errors), errors


def test_bad_verdict_is_caught(content, market):
    content["judgments"]["reviews"] = [{"id": "2026-12-04#1", "verdict": "差不多", "note": "利率没破 5%。"}]
    errors = build.validate(content, market, {"2026-12-04#1"})
    assert any("verdict 只能是" in error for error in errors), errors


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
    content["judgments"]["reviews"] = [{"id": "2026-12-11#1", "verdict": "对", "note": "利率收在 4.9%，没有回到 5%。"}]
    return content, market


def test_build_site(tmp_path, content, market):
    import copy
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
    assert (out / "lessons/index.html").read_text(encoding="utf-8").count("<li>") == 2
    assert (out / "archive/index.html").read_text(encoding="utf-8").index("第二期的标题") > 0
    for page in out.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        assert "{{" not in text and "[[" not in text, page
        assert "GOOGL" not in text, page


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
