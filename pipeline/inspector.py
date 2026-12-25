"""检查员：写稿之外的另一个 Claude 进程，由脚本启动，只能读文件和联网查，不能改稿。

它按 VERIFY.md 查完后交回一份固定格式的报告。发不发由 `must_fix` 决定，不由写稿的会话决定：
稿子里每个来源链接都要有检查结果，漏查一个就当没通过。

用法:
  python3 -m pipeline.inspector 2026-12-24   # 只检查，打印报告，不改稿
"""
import json
import subprocess
import sys
from pathlib import Path

from . import config

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 45 * 60
TOOLS = "Read,WebSearch,WebFetch"
MAX_UNCONFIRMED = 5
MAX_NOTE = 76                     # build.py 限 80 字，留一点余量

SCHEMA = {
    "type": "object",
    "required": ["checked", "sources", "findings"],
    "additionalProperties": False,
    "properties": {
        "checked": {"type": "integer", "minimum": 1, "description": "实际查过多少处事实"},
        "sources": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["url", "status", "evidence"],
            "properties": {
                "url": {"type": "string", "description": "照抄稿子里的链接，一个字符都不改"},
                "status": {"enum": ["supports", "mismatch", "unreachable"]},
                "evidence": {"type": "string", "description": "原文里支持或推翻稿子的那句话；打不开就写试了什么"}}}},
        "findings": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["level", "field", "quote", "problem", "evidence", "fix", "reader_note"],
            "properties": {
                "level": {"enum": ["must", "should", "unconfirmed"]},
                "field": {"type": "string"},
                "quote": {"type": "string", "description": "稿子原句"},
                "problem": {"type": "string"},
                "evidence": {"type": "string", "description": "查到的事实和出处链接"},
                "fix": {"type": "string"},
                "reader_note": {"type": "string", "description": "level 是 unconfirmed 时，给读者看的一句话，60 字以内；其他写空字符串"}}}},
    },
}


def source_urls(content: dict) -> list[str]:
    """稿子里引用的全部链接，去重，保持顺序。"""
    blocks = [content.get("puzzle"), *(content.get("arcs") or []), *(content.get("stories") or []), content.get("lesson")]
    urls = [source.get("url") for block in blocks for source in (block or {}).get("sources") or []]
    return list(dict.fromkeys(url for url in urls if url))


def must_fix(content: dict, report: dict) -> list[str]:
    """不改就不能发的问题。空列表表示通过。"""
    results = {}
    for source in report["sources"]:
        # 同一个链接报了两次时，按差的那次算
        if results.get(source["url"], {}).get("status", "supports") == "supports":
            results[source["url"]] = source
    problems = []
    for url in source_urls(content):
        source = results.get(url)
        if source is None:
            problems.append(f"来源没有检查结果：{url}")
        elif source["status"] == "mismatch":
            problems.append(f"来源不支持稿子的说法：{url} · {source['evidence']}")
        elif source["status"] == "unreachable":
            problems.append(f"来源打不开，换一个能打开的：{url} · {source['evidence']}")
    for f in report["findings"]:
        if f["level"] == "must":
            problems.append(f"{f['field']} · {f['quote']} · {f['problem']} · {f['evidence']} · 建议：{f['fix']}")
    return problems


def suggestions(report: dict) -> list[str]:
    return [f"{f['field']} · {f['quote']} · {f['problem']} · {f['evidence']} · 建议：{f['fix']}"
            for f in report["findings"] if f["level"] != "must"]


def verification(report: dict, checked: int, fixed: int) -> dict:
    """写进内容文件的核对记录。只由脚本根据检查员的报告生成。"""
    notes = [f["reader_note"].strip() or f["problem"].strip() for f in report["findings"] if f["level"] == "unconfirmed"]
    notes = [note if len(note) <= MAX_NOTE else note[:MAX_NOTE - 1] + "…" for note in notes]
    if len(notes) > MAX_UNCONFIRMED:
        rest = len(notes) - MAX_UNCONFIRMED + 1
        notes = notes[:MAX_UNCONFIRMED - 1] + [f"另外还有 {rest} 处没能确认"]
    return {"independent": True, "checked": max(checked, fixed), "fixed": fixed, "unconfirmed": notes}


def prompt(session: str, urls: list[str], previous: list[str] | None = None) -> str:
    parts = [f"你是检查员。先读 VERIFY.md，按它检查 content/{session}.json。",
             f"行情以 data/{session}/market.json 和 data/{session}/materials.md 为准。",
             "下面每个链接都要亲自打开，并在 sources 里各报一条结果：", *[f"- {url}" for url in urls]]
    if previous:
        parts += ["", "这是复查。上一轮检查员提了下面这些问题，写稿员已经改过。先逐条确认真的改对了，",
                  "再查改动过的句子有没有带进新错。没改好的照样报 must：", *[f"- {item}" for item in previous]]
    return "\n".join(parts)


def parse(stdout: str) -> dict | None:
    """取出检查员的报告。格式不对、会话出错都返回 None。"""
    try:
        result = json.loads(stdout)
        report = result["structured_output"]
        if result.get("is_error") or report["checked"] < 1:
            return None
        for source in report["sources"]:
            source["url"], source["evidence"]
            if source["status"] not in ("supports", "mismatch", "unreachable"):
                return None
        for finding in report["findings"]:
            if any(key not in finding for key in SCHEMA["properties"]["findings"]["items"]["required"]):
                return None
        return report
    except (ValueError, KeyError, TypeError):
        return None


def inspect(session: str, content: dict, previous: list[str] | None = None) -> dict | None:
    """开一个新进程检查一遍。拿不到合格的报告就再试一次，还不行返回 None。"""
    cmd = ["claude", "-p", "--model", config.INSPECTOR_MODEL, "--output-format", "json",
           "--json-schema", json.dumps(SCHEMA, ensure_ascii=False),
           "--restricted", "--tools", TOOLS, "--allowedTools", TOOLS, "--strict-mcp-config"]
    for _ in range(2):
        try:
            result = subprocess.run(cmd, cwd=ROOT, input=prompt(session, source_urls(content), previous),
                                    capture_output=True, text=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            print("检查员超时", flush=True)
            continue
        report = parse(result.stdout) if result.returncode == 0 else None
        if report:
            return report
        print(f"检查员没交回合格的报告，退出码 {result.returncode}：{(result.stderr or result.stdout)[-500:]}", flush=True)
    return None


def main() -> int:
    session = sys.argv[1]
    content = json.loads((ROOT / "content" / f"{session}.json").read_text(encoding="utf-8"))
    report = inspect(session, content)
    if report is None:
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=1))
    problems = must_fix(content, report)
    print(f"查了 {report['checked']} 处，必须改 {len(problems)} 处")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
