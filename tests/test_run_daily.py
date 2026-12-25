import copy
import json

import pytest

from pipeline import inspector, run_daily


def test_parse_fetch():
    out = "行情 37 个\n材料：x\nSESSION=2026-12-14\nSTATUS=new\n"
    assert run_daily.parse_fetch(out) == ("2026-12-14", "new")
    assert run_daily.parse_fetch("ERROR 标普 500 行情拿不到") == (None, None)


SESSION = "2026-12-14"


def report_for(content, findings=(), status="supports"):
    return {"checked": 40, "findings": list(findings),
            "sources": [{"url": u, "status": status, "evidence": "原文"} for u in inspector.source_urls(content)]}


def finding(level, **extra):
    return {"level": level, "field": "summary", "quote": "原句", "problem": "数字不对", "evidence": "出处",
            "fix": "改法", "reader_note": "", **extra}


@pytest.fixture
def desk(tmp_path, monkeypatch, content):
    """假的编辑部：reports 是检查员依次交的报告，fixes 记下写稿员收到的退稿。"""
    (tmp_path / "content").mkdir()
    (tmp_path / "data" / SESSION).mkdir(parents=True)
    draft = copy.deepcopy(content)
    draft["verification"] = {"independent": True, "checked": 999, "fixed": 0}   # 写稿员自己打的勾，不算数
    path = tmp_path / "content" / f"{SESSION}.json"
    path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")

    class Desk:
        check = writer_works = True

        def saved(self):
            return json.loads(path.read_text(encoding="utf-8"))

    desk = Desk()
    desk.path, desk.draft, desk.reports, desk.fixes, desk.seen = path, draft, [], [], []

    def fake_inspect(session, content, previous=None):
        desk.seen.append(previous)
        return desk.reports.pop(0)

    monkeypatch.setattr(run_daily, "ROOT", tmp_path)
    monkeypatch.setattr(run_daily, "build_check", lambda session: desk.check)
    def fake_writer(prompt):
        desk.fixes.append(prompt)
        if desk.writer_works:
            changed = desk.saved()
            changed["headline"] = f"改过 {len(desk.fixes)} 次"
            path.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(run_daily, "ask_claude", fake_writer)
    monkeypatch.setattr(inspector, "inspect", fake_inspect)
    return desk


def test_clean_report_passes_and_script_fills_the_record(desk):
    desk.reports = [report_for(desk.draft)]
    assert run_daily.inspect_and_fix(SESSION) == []
    assert desk.saved()["verification"] == {"independent": True, "checked": 40, "fixed": 0, "unconfirmed": []}
    assert desk.fixes == []


def test_problem_goes_back_to_writer_then_is_rechecked(desk):
    desk.reports = [report_for(desk.draft, [finding("must")]), report_for(desk.draft)]
    assert run_daily.inspect_and_fix(SESSION) == []
    assert len(desk.fixes) == 1 and "数字不对" in desk.fixes[0]
    assert "数字不对" in desk.seen[1][0]                       # 复查的人知道要盯哪几处
    assert desk.saved()["verification"]["fixed"] == 1


def test_writer_cannot_approve_its_own_draft(desk):
    # 反例：稿子里写着 independent true，检查员一直说有错，就是不能发
    bad = [finding("must")]
    desk.reports = [report_for(desk.draft, bad) for _ in range(run_daily.config.MAX_FIX_ROUNDS + 1)]
    assert "仍有 1 处必须改" in run_daily.inspect_and_fix(SESSION)[0]
    assert len(desk.fixes) == run_daily.config.MAX_FIX_ROUNDS


def test_blocks_without_a_report_or_when_build_check_fails(desk):
    desk.reports = [None]
    assert run_daily.inspect_and_fix(SESSION) == ["检查员没交回合格的报告"]
    desk.check = False
    assert run_daily.inspect_and_fix(SESSION) == ["build --check 没通过"]
    desk.path.write_text("{写了一半", encoding="utf-8")
    assert run_daily.inspect_and_fix(SESSION) == ["内容文件没写出来，或者不是合格的 JSON"]


def test_stops_when_writer_changed_nothing(desk):
    desk.writer_works = False
    desk.reports = [report_for(desk.draft, [finding("must")])]
    assert "一处都没改" in run_daily.inspect_and_fix(SESSION)[0]


def test_suggestions_get_one_revision_but_do_not_block(desk):
    desk.reports = [report_for(desk.draft, [finding("should")])] * 2
    assert run_daily.inspect_and_fix(SESSION) == []
    assert len(desk.fixes) == 1


def test_blocked_draft_leaves_content_folder(desk, tmp_path):
    run_daily.set_aside(SESSION)
    assert not desk.path.exists()
    assert (tmp_path / "data" / SESSION / "blocked.json").exists()
