"""无人值守跑一期：在 VM 上由 cron 每个交易日调用一次。

  git pull → fetch → 写稿员（/daily-brief）→ 检查员（inspector）⇄ 写稿员改（/fix-brief）→ 提交推送

写稿员和检查员是两个互相看不见的 Claude 进程。写稿员只写内容，检查员只读不写，都不碰 git。
提交和推送由这个脚本做，而且只在两关都过了才做：内容文件通过 `build --check`，
并且检查员最后一次检查没有“必须改”的问题、每个来源都打开过。核对记录由脚本填，写稿员填的不算。
过不了就不发，稿子移到 data/<日期>/blocked.json，免得跟着下一期上线。当晚 GitHub 上的漏发检查会开 issue，GitHub 发邮件给仓库主人。

用法:
  python3 -m pipeline.run_daily            # cron 用这个
  python3 -m pipeline.run_daily --no-push  # 试跑：跑完整个流程，但不提交不推送

退出码：0 发布了或今天不用发；1 没发布（原因在输出里）。
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from . import config, inspector

ROOT = Path(__file__).resolve().parent.parent
FETCH_RETRY_WAIT = 600            # fetch 失败后等 10 分钟再试一次
CLAUDE_TIMEOUT = 90 * 60          # 写一期最多 90 分钟
CLAUDE_PROMPT = "/daily-brief"


def log(message: str) -> None:
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}", flush=True)


def run(cmd: list[str], timeout: int | None = None) -> subprocess.CompletedProcess:
    log("$ " + " ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    for stream in (result.stdout, result.stderr):
        if stream.strip():
            print(stream.rstrip(), flush=True)
    return result


def parse_fetch(stdout: str) -> tuple[str | None, str | None]:
    session = re.search(r"^SESSION=(\S+)$", stdout, re.M)
    status = re.search(r"^STATUS=(\S+)$", stdout, re.M)
    return (session.group(1) if session else None, status.group(1) if status else None)


def ask_claude(prompt: str) -> None:
    try:
        run(["claude", "-p", "--model", config.CLAUDE_MODEL, prompt], timeout=CLAUDE_TIMEOUT)
    except subprocess.TimeoutExpired:
        log(f"claude 超过 {CLAUDE_TIMEOUT // 60} 分钟没跑完，已中止")


def load_content(path: Path) -> dict | None:
    """读内容文件。没写出来或写坏了都返回 None。"""
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
        return content if isinstance(content, dict) else None
    except (OSError, ValueError):
        return None


def build_check(session: str) -> bool:
    return run([sys.executable, "-m", "pipeline.build", "--check", session]).returncode == 0


def fix_prompt(session: str, problems: list[str], suggestions: list[str]) -> str:
    lines = [f"/fix-brief {session}", "", "必须改：", *[f"- {p}" for p in problems or ["没有"]],
             "", "建议改，或没能确认：", *[f"- {p}" for p in suggestions or ["没有"]]]
    return "\n".join(lines)


def inspect_and_fix(session: str) -> list[str]:
    """检查、退回去改、再检查。返回最后还没过的原因，空列表表示可以发。"""
    path = ROOT / "content" / f"{session}.json"
    previous, checked, fixed = None, 0, 0
    for round_no in range(config.MAX_FIX_ROUNDS + 1):
        content = load_content(path)
        if content is None:
            return ["内容文件没写出来，或者不是合格的 JSON"]
        if not build_check(session):
            return ["build --check 没通过"]
        log(f"检查员开始第 {round_no + 1} 次检查，来源 {len(inspector.source_urls(content))} 个")
        report = inspector.inspect(session, content, previous)
        if report is None:
            return ["检查员没交回合格的报告"]
        (ROOT / "data" / session / f"inspection-{round_no + 1}.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        problems, suggestions = inspector.must_fix(content, report), inspector.suggestions(report)
        checked = max(checked, report["checked"])
        log(f"检查员查了 {report['checked']} 处：必须改 {len(problems)}，建议或没能确认 {len(suggestions)}")
        for item in problems + suggestions:
            print(f"  - {item}", flush=True)
        # 只有建议时，也给写稿员改一次的机会；之后只剩建议就放行
        if not problems and (round_no > 0 or not suggestions):
            content["verification"] = inspector.verification(report, checked, fixed)
            path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return [] if build_check(session) else ["填完核对记录后 build --check 没通过"]
        if round_no == config.MAX_FIX_ROUNDS:
            return [f"改了 {config.MAX_FIX_ROUNDS} 轮，检查员仍有 {len(problems)} 处必须改"]
        fixed = max(fixed, len(problems))      # 没改好的会重复出现，不能累加
        previous = problems + suggestions
        ask_claude(fix_prompt(session, problems, suggestions))
        if problems and load_content(path) == content:
            return [f"写稿员一处都没改，检查员有 {len(problems)} 处必须改"]
    raise AssertionError("走不到这里")


def set_aside(session: str) -> None:
    """没通过的稿子移出 content/，免得下一次被当成“已经写过”，或跟着下一期上线。"""
    path = ROOT / "content" / f"{session}.json"
    if path.exists():
        target = ROOT / "data" / session / "blocked.json"
        path.replace(target)
        log(f"稿子移到 {target.relative_to(ROOT)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="无人值守跑一期简报")
    parser.add_argument("--no-push", action="store_true", help="试跑：不提交、不推送")
    args = parser.parse_args()

    if run(["git", "pull", "--ff-only"]).returncode != 0:
        log("没发布：git pull 失败")
        return 1

    fetch = run([sys.executable, "-m", "pipeline.fetch"])
    if fetch.returncode != 0:
        log(f"fetch 退出码 {fetch.returncode}，{FETCH_RETRY_WAIT // 60} 分钟后再试一次")
        time.sleep(FETCH_RETRY_WAIT)
        fetch = run([sys.executable, "-m", "pipeline.fetch"])
        if fetch.returncode != 0:
            log("没发布：核心行情两次都拿不到")
            return 1
    session, status = parse_fetch(fetch.stdout)
    if status == "already_written":
        log(f"{session} 已经写过（周末、节假日或重复运行），今天不用发")
        return 0
    if not session or status != "new":
        log("没发布：看不懂 fetch 的输出")
        return 1

    ask_claude(CLAUDE_PROMPT)
    blockers = inspect_and_fix(session)
    if blockers:
        log("没发布：" + "；".join(blockers))
        set_aside(session)
        return 1
    content = load_content(ROOT / "content" / f"{session}.json")
    if run([sys.executable, "-m", "pipeline.build"]).returncode != 0:
        log("没发布：生成网站失败")
        return 1
    if args.no_push:
        log(f"{session} 两关都过了。试跑模式，不提交不推送")
        return 0

    paths = [f"content/{session}.json", f"data/{session}/market.json", "docs"]
    headline = content.get("headline", "")
    steps = [["git", "add", "--", *paths],
             ["git", "commit", "-m", f"brief: {session} {headline}"],
             ["git", "push", "origin", "HEAD"]]
    for step in steps:
        if run(step).returncode != 0:
            log(f"没发布：{step[1]} 失败")
            return 1
    log(f"已发布 {session}：{headline}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
