import json

import pytest

from pipeline import inspector


def report(content, **extra):
    return {"checked": 10, "findings": [],
            "sources": [{"url": u, "status": "supports", "evidence": "原文"} for u in inspector.source_urls(content)], **extra}


def test_all_sources_supported_passes(content):
    assert inspector.source_urls(content)
    assert inspector.must_fix(content, report(content)) == []


def test_skipped_source_blocks(content):
    # 反例：检查员漏查一个链接，不能当作没问题
    r = report(content)
    skipped = r["sources"].pop()["url"]
    assert inspector.must_fix(content, r) == [f"来源没有检查结果：{skipped}"]


@pytest.mark.parametrize("status, words", [("mismatch", "不支持"), ("unreachable", "打不开")])
def test_bad_source_blocks(content, status, words):
    r = report(content)
    r["sources"][0]["status"] = status
    assert words in inspector.must_fix(content, r)[0]


def test_same_link_reported_twice_counts_the_worse_one(content):
    r = report(content)
    r["sources"].append({**r["sources"][0], "status": "mismatch"})
    assert len(inspector.must_fix(content, r)) == 1


def test_parse_rejects_broken_reports(content):
    good = report(content)
    assert inspector.parse(json.dumps({"is_error": False, "structured_output": good})) == good
    assert inspector.parse("") is None
    assert inspector.parse(json.dumps({"result": "没问题"})) is None
    assert inspector.parse(json.dumps({"is_error": True, "structured_output": good})) is None
    assert inspector.parse(json.dumps({"structured_output": {**good, "findings": [{"level": "must"}]}})) is None


def test_unconfirmed_notes_are_short_and_none_is_hidden():
    findings = [{"level": "unconfirmed", "reader_note": "字" * 200, "problem": ""} for _ in range(7)]
    record = inspector.verification({"findings": findings}, checked=30, fixed=2)
    assert len(record["unconfirmed"]) == 5 and all(len(n) <= 80 for n in record["unconfirmed"])
    assert record["unconfirmed"][-1] == "另外还有 3 处没能确认"


def test_inspector_cannot_edit_or_run_commands():
    assert set(inspector.TOOLS.split(",")) == {"Read", "WebSearch", "WebFetch"}
