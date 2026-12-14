"""漏发检查：最近一个该出简报的交易日，content/ 里有没有它。

用法:
  python3 -m pipeline.watchdog                       # 按现在的美东时间检查
  python3 -m pipeline.watchdog --now 2026-12-15T22:30 --since 2026-12-14

输出一行：OK <日期> / MISSING=<日期> / NOT_ENABLED / HOLIDAYS_EXPIRED。
退出码：0 正常或没启用；3 漏发；4 休市日表过期。
只用标准库，不联网，GitHub Actions 上不用装任何东西。
"""
import argparse
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config

ROOT = Path(__file__).resolve().parent.parent
ET = ZoneInfo("America/New_York")
DUE = time(20, 0)  # 美东晚上 8 点以后，当天那一期才算“该出了”


def expected_session(now_et: datetime) -> date:
    """到 now_et 为止，最近一个该有简报的交易日。"""
    day = now_et.date() if now_et.time() >= DUE else now_et.date() - timedelta(days=1)
    while day.weekday() >= 5 or day.isoformat() in config.MARKET_HOLIDAYS:
        day -= timedelta(days=1)
    return day


def check(now_et: datetime, since: str, content_dir: Path) -> tuple[int, str]:
    if not since:
        return 0, "NOT_ENABLED"
    if now_et.year > config.HOLIDAYS_THROUGH:
        return 4, "HOLIDAYS_EXPIRED"
    session = expected_session(now_et)
    if session < date.fromisoformat(since) or (content_dir / f"{session.isoformat()}.json").exists():
        return 0, f"OK {session.isoformat()}"
    return 3, f"MISSING={session.isoformat()}"


def main() -> int:
    parser = argparse.ArgumentParser(description="检查最近一个交易日的简报出了没有")
    parser.add_argument("--now", help="当作现在的美东时间，YYYY-MM-DDTHH:MM；不填就是此刻")
    parser.add_argument("--since", default=config.PUBLISH_SINCE, help="从哪个交易日起要求每天都有；默认取 config.PUBLISH_SINCE")
    args = parser.parse_args()
    now_et = datetime.fromisoformat(args.now).replace(tzinfo=ET) if args.now else datetime.now(ET)
    code, line = check(now_et, args.since, ROOT / "content")
    print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
