"""重写旧各期：不许动当时的判断，没过就放回原稿。"""
import copy
import json

import pytest

from pipeline import build, rewrite

TODAY = "2026-12-25"


def _judgment(c): c["judgments"]["new"][0]["text"] = "事后改得更准的判断"
def _verdict(c): c["judgments"]["reviews"].append({"id": "2026-12-10#1", "verdict": "对", "note": "x"})
def _lesson(c): c["lesson"]["id"] = "pe"
def _correction_gone(c): c["corrections"] = c["corrections"][1:]
def _not_marked(c): del c["rewritten"]
def _date(c): c["date"] = "2026-12-14"


@pytest.mark.parametrize("mutate, expected", [
    (_judgment, "judgments"), (_verdict, "judgments"), (_lesson, "lesson.id"), (_correction_gone, "corrections"),
    (_not_marked, "rewritten"), (_date, "date"),
])
def test_locked_parts_cannot_change(content, mutate, expected):
    new = {**copy.deepcopy(content), "rewritten": TODAY}
    assert rewrite.locked_changes(content, new, TODAY) == []
    new["headline"] = "换个标题可以"
    new["corrections"].append({"date": TODAY, "text": "新加的更正可以"})
    assert rewrite.locked_changes(content, new, TODAY) == []
    mutate(new)
    assert any(expected in problem for problem in rewrite.locked_changes(content, new, TODAY))


def test_corrections_are_put_back_in_order(content):
    added = {"date": TODAY, "text": "新的更正"}
    messy = {**content, "corrections": [content["corrections"][0], added, *content["corrections"][2:]]}      # 插队，还丢了一条
    assert rewrite.restore_corrections(content, messy)["corrections"] == [*content["corrections"], added]


@pytest.fixture
def site(tmp_path, monkeypatch, content, market):
    day = content["date"]
    (tmp_path / "content").mkdir()
    (tmp_path / "data" / day).mkdir(parents=True)
    (tmp_path / "content" / f"{day}.json").write_text(json.dumps(content), encoding="utf-8")
    (tmp_path / "data" / day / "market.json").write_text(json.dumps(market), encoding="utf-8")
    monkeypatch.setattr(rewrite, "ROOT", tmp_path)
    monkeypatch.setattr(rewrite.fetch, "previous_issues", lambda day: [])
    return tmp_path


def _writer(site, day, change):
    def ask(prompt):
        path = site / "content" / f"{day}.json"
        new = {**json.loads(path.read_text(encoding="utf-8")), "rewritten": TODAY}
        change(new)
        path.write_text(json.dumps(new), encoding="utf-8")
    return ask


def test_blocked_rewrite_puts_the_original_back(site, monkeypatch, content):
    day = content["date"]
    original = (site / "content" / f"{day}.json").read_text(encoding="utf-8")
    monkeypatch.setattr(rewrite.run_daily, "ask_claude", _writer(site, day, _judgment))
    monkeypatch.setattr(rewrite.run_daily, "inspect_and_fix", lambda session: pytest.fail("动了判断就不该送去检查"))
    assert "judgments" in rewrite.rewrite(day, [], TODAY)[0]
    assert (site / "content" / f"{day}.json").read_text(encoding="utf-8") == original
    assert (site / "data" / day / "blocked.json").exists()


def test_good_rewrite_stays(site, monkeypatch, content):
    day = content["date"]
    monkeypatch.setattr(rewrite.run_daily, "ask_claude", _writer(site, day, lambda c: c.update(headline="新标题")))
    monkeypatch.setattr(rewrite.run_daily, "inspect_and_fix", lambda session: [])
    assert rewrite.rewrite(day, [], TODAY) == []
    assert json.loads((site / "content" / f"{day}.json").read_text(encoding="utf-8"))["headline"] == "新标题"


def test_rewritten_date_is_checked_and_shown(content, market):
    content["rewritten"] = "2026-12-01"
    assert any("rewritten 不能早于" in e for e in build.validate(content, market, set()))
    content["rewritten"] = TODAY
    assert build.validate(content, market, set()) == []
    taught = {content["lesson"]["id"]: {"date": content["date"], "title": "课", "number": 1, "stage": "甲", "takeaway": ""}}
    assert "当时留下的判断没有改" in build.render_issue(content, market, 1, "", None, None, {}, taught, [])
