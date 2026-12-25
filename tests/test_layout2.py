"""新版式：今天的矛盾、连续剧情、带走什么。每条检查都配一个故意写错的反例。"""
import json
from datetime import date
from pathlib import Path

import pytest

from pipeline import build, fetch, inspector

LAYOUT = json.loads((Path(__file__).parent / "fixtures" / "layout2.json").read_text(encoding="utf-8"))


@pytest.fixture
def fresh(content):
    layout = json.loads(json.dumps(LAYOUT))
    content["lesson"].update(layout.pop("lesson_extra"))
    content.update(layout)
    del content["watch"]
    content["stories"] = content["stories"][:1]
    content.pop("stories_title", None)
    used = {m.group(2) or m.group(1) for text in build.strings({k: v for k, v in content.items() if k != "glossary"})
            for m in build.TERM.finditer(text)}
    content["glossary"] = [entry for entry in content["glossary"] if entry["term"] in used]
    return content


def test_new_layout_passes(fresh, market):
    assert build.validate(fresh, market, set()) == []


def test_old_issues_keep_the_old_layout(content):
    assert not build.new_layout(content)


def test_new_layout_is_required_from_the_start_date(content, market):
    content["date"] = market["session_date"] = build.config.LAYOUT_SINCE
    errors = build.validate(content, market, set())
    assert any("puzzle.title" in e for e in errors) and any("arcs：要 2–4 条" in e for e in errors)
    content["quiet"] = True
    assert not build.new_layout(content)


def _no_promise(c): del c["promise"]
def _empty_title(c): c["you_title"] = "对你意味着什么"
def _one_explanation(c): c["puzzle"]["explanations"].pop()
def _no_counter(c): c["puzzle"]["explanations"][0]["against"] = ""
def _long_slogan(c): c["puzzle"]["slogan"] = "长" * 17
def _no_answer(c): del c["puzzle"]["quiz"]["answer"]
def _bad_gap(c): c["puzzle"]["gap"]["actual"] = "3.4%"
def _weak_puzzle_source(c): c["puzzle"]["sources"] = [{"name": "某博客", "url": "https://example-blog.com/a"}]
def _future_event(c): c["arcs"][0]["events"][1]["date"] = "2026-12-20"
def _events_out_of_order(c): c["arcs"][0]["events"].reverse()
def _same_arc_twice(c): c["arcs"][1]["id"] = "rates"
def _arc_without_source(c): c["arcs"][0]["sources"] = []
def _ticker_in_arc(c): c["arcs"][0]["now"] = "GOOGL 在涨。"
def _watch_again(c): c["watch"] = []
def _no_question(c): del c["lesson"]["question"]
def _no_fair(c): del c["lesson"]["fair"]
def _one_take(c): c["take"].pop()
def _pointing_back(c): c["puzzle"]["test"] = "看前者还是后者。"
def _same_title(c): c["headline"], c["puzzle"]["title"] = "特朗普说会签芯片管制法，英伟达仍收涨", "特朗普说会签芯片管制法，英伟达却收涨"   # 2026-12-24 试写真出过
def _three_stories(c): c["stories"] = c["stories"] * 3


@pytest.mark.parametrize("mutate, expected", [
    (_no_promise, "promise：必须是非空文字"), (_empty_title, "是空标题"), (_one_explanation, "puzzle.explanations：要 2–3 条"),
    (_no_counter, "explanations[1].against"), (_long_slogan, "puzzle.slogan：17 字，上限 16"), (_no_answer, "puzzle.quiz.answer"),
    (_bad_gap, "要是不小于 0 的数字"), (_weak_puzzle_source, "puzzle.sources：没有一个是原始文件或主流媒体"),
    (_future_event, "只写已经发生的事"), (_events_out_of_order, "要按日期从早到晚排"), (_same_arc_twice, "不能重复"),
    (_arc_without_source, "arcs[1].sources：要 1–4 条"), (_ticker_in_arc, "arcs 里出现了 GOOGL"), (_watch_again, "不再单列清单"),
    (_no_question, "lesson.question"), (_no_fair, "lesson.fair"), (_one_take, "take：要 2–3 条"),
    (_pointing_back, "出现了“前者”"), (_same_title, "和 headline 几乎一样"), (_three_stories, "stories：要 0–2 条"),
])
def test_bad_new_layout_is_caught(fresh, market, mutate, expected):
    mutate(fresh)
    errors = build.validate(fresh, market, set())
    assert any(expected in error for error in errors), errors


def test_open_arc_cannot_vanish(fresh, market):
    errors = build.validate(fresh, market, set(), open_arcs={"rates", "mideast"})
    assert [e for e in errors if "剧情线" in e] == ['arcs：上一期的剧情线 mideast 不见了。接着写；结束了就再写一次，并标 "closed": true']


def test_page_answers_first_and_pays_off_last(fresh, market):
    taught = {fresh["lesson"]["id"]: {"date": fresh["date"], "title": "课", "number": 1, "stage": "甲", "takeaway": ""}}
    page = build.render_issue(fresh, market, 1, "", None, None, {}, taught, [])
    order = [page.index(f'id="{name}"') for name in ("gist", "puzzle", "you", "arcs", "stories", "lesson", "numbers", "next", "take")]
    assert order == sorted(order)
    assert page.index('class="mood"') > page.index('id="numbers"')
    assert "实际比预期高 0.1 个百分点，这个差距才是新消息" in page and 'style="width:97.1%"' in page
    assert '<body class="">' in page and "值得留意的方向" not in page
    assert page.index("先猜，再看答案") < page.index("跌了。好消息只比预期好一点")


def test_inspector_must_open_every_new_source(fresh):
    urls = inspector.source_urls(fresh)
    assert {"https://www.bea.gov/example", "https://www.federalreserve.gov/example", "https://www.cnbc.com/example"} <= set(urls)


def test_materials_hand_over_open_arcs(fresh):
    fresh["arcs"][1]["closed"] = True
    text = "\n".join(fetch.arc_lines([fresh, {"date": "2026-12-14", "quiet": True}]))
    assert '"id": "rates"' in text and "ai-chips" not in text
    assert "还没有写过" in "\n".join(fetch.arc_lines([]))


def _treasury_rows(last):
    return [{"date": date.fromordinal(last.toordinal() - 39 + i).isoformat(), "y2": 4.8, "y10": 5.02} for i in range(39)] + [
        {"date": last.isoformat(), "y2": 4.86, "y10": 5.03}]


def test_ten_year_rate_uses_one_source():
    day = date(2026, 12, 23)
    official = fetch.treasury_summary(_treasury_rows(day), day)
    assert round((official["last"] - official["prev"]) * 100) == 1      # Yahoo 的前一天是 5.01，会算成 2
    assert fetch.treasury_summary(_treasury_rows(day), date(2026, 12, 24)) is None
