"""无人值守跑一期：在 VM 上由 cron 每个交易日调用一次。

  git pull → fetch → claude -p "/daily-brief"（写稿、独立核对、生成网页）→ 把关 → 提交推送

Claude 只写内容、生成网页，不碰 git。提交和推送由这个脚本做，而且只在两关都过了才做：
内容文件通过 `build --check`，并且 `verification.independent` 是 true（独立核对做过了）。
过不了就不发，文件留在 VM 上。当晚 GitHub 上的漏发检查会开 issue，GitHub 发邮件给仓库主人。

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

from . import config

ROOT = Path(__file__).resolve().parent.parent
FETCH_RETRY_WAIT = 600            # fetch 失败后等 10 分钟再试一次
CLAUDE_TIMEOUT = 90 * 60          # 写一期最多 90 分钟
CLAUDE_PROMPT = "/daily-brief"


def log(message: str) -> None:
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}", flush=True)


def run(cmd: list[str], timeout: int | None = None) -> subprocess.CompletedProcess:
    log("$ " + " ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    for stream in (result.stdout, result.stderr):
        if stream.strip():
            print(stream.rstrip(), flush=True)
    return result


def parse_fetch(stdout: str) -> tuple[str | None, str | None]:
    session = re.search(r"^SESSION=(\S+)$", stdout, re.M)
    status = re.search(r"^STATUS=(\S+)$", stdout, re.M)
    return (session.group(1) if session else None, status.group(1) if status else None)


def publish_blockers(content: dict | None, check_passed: bool) -> list[str]:
    """发布前的两关。返回没过的原因，空列表表示可以发。"""
    if content is None:
        return ["内容文件没写出来"]
    reasons = []
    if not check_passed:
        reasons.append("build --check 没通过")
    if (content.get("verification") or {}).get("independent") is not True:
        reasons.append("verification.independent 不是 true，独立核对没做或没记上")
    return reasons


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

    try:
        run(["claude", "-p", "--model", config.CLAUDE_MODEL, CLAUDE_PROMPT], timeout=CLAUDE_TIMEOUT)
    except subprocess.TimeoutExpired:
        log(f"claude 超过 {CLAUDE_TIMEOUT // 60} 分钟没跑完，已中止")

    content_path = ROOT / "content" / f"{session}.json"
    content = json.loads(content_path.read_text(encoding="utf-8")) if content_path.exists() else None
    check_passed = content is not None and run([sys.executable, "-m", "pipeline.build", "--check", session]).returncode == 0
    blockers = publish_blockers(content, check_passed)
    if blockers:
        log("没发布：" + "；".join(blockers))
        return 1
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
