"""把已经发布的旧一期按新版式重写。不提交、不推送。

  备好材料 → 写稿员（/rewrite-brief）→ 核对没动不该动的 → 检查员 ⇄ 写稿员改 → 再核对一次

重写不能当事后诸葛亮：当时留下的判断、对答案的结论、讲的是哪一课、已有的更正，一个字都不能变，由 `locked_changes` 检查；
不能用那天之后的消息，由检查员按 VERIFY.md 查。没过就把原稿放回去。
要从最早的一期往后写，后一期的连续剧情才能接着前一期。已经重写过的会跳过，所以中断后可以直接重跑。

用法:
  python3 -m pipeline.rewrite                          # 所有还没重写的旧各期，从早到晚
  python3 -m pipeline.rewrite 2026-12-11 2026-12-14    # 只写这几期
"""
import json
import sys
from datetime import date
from pathlib import Path

from . import build, fetch, run_daily

ROOT = Path(__file__).resolve().parent.parent
NO_HEADLINES = "当天的新闻头条没有存下来。从 `original.json` 里的事和来源出发，再联网查；只用这一天晚上之前已经公开的消息"


def dump(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def locked_changes(old: dict, new: dict, today: str) -> list[str]:
    """重写时不许动的东西被动了，就列出来。"""
    problems = []
    if new.get("date") != old["date"]:
        problems.append("date 变了")
    if new.get("judgments") != old["judgments"]:
        problems.append("judgments 变了：当时留下的判断和结论要原样照抄")
    if (new.get("lesson") or {}).get("id") != (old.get("lesson") or {}).get("id"):
        problems.append("lesson.id 变了：讲过的课要保持原来那一课")
    kept = old.get("corrections", [])
    if new.get("corrections", [])[:len(kept)] != kept:
        problems.append("corrections 里原有的更正变了或少了")
    if new.get("rewritten") != today:
        problems.append(f"rewritten 要写成 {today}")
    return problems


def restore_corrections(old: dict, new: dict) -> dict:
    """原有的更正由脚本放回去，新加的排在后面。写稿员曾把新更正插进旧更正中间（2026-12-25 真出过）。"""
    kept = old.get("corrections", [])
    merged = kept + [item for item in new.get("corrections", []) if item not in kept]
    return {**new, "corrections": merged} if merged else new


def prepare(session: str, treasury: list[dict]) -> dict:
    """存一份原稿，10 年期利率换成财政部的数，写材料。返回原稿。"""
    folder, day = ROOT / "data" / session, date.fromisoformat(session)
    old = json.loads((ROOT / "content" / f"{session}.json").read_text(encoding="utf-8"))
    dump(folder / "original.json", old)
    market = json.loads((folder / "market.json").read_text(encoding="utf-8"))
    official = fetch.treasury_summary([row for row in treasury if row["date"] <= session], day)
    if official:
        market["symbols"]["^TNX"] = official
        (folder / "market.json").write_text(json.dumps(market, ensure_ascii=False, indent=1), encoding="utf-8")
    materials = fetch.write_materials(day, market, [], market.get("calendar", []), fetch.previous_issues(day),
                                      [*market.get("missing", []), NO_HEADLINES], fetch.load_curriculum())
    (folder / "materials.md").write_text(materials, encoding="utf-8")
    return old


def rewrite(session: str, treasury: list[dict], today: str) -> list[str]:
    path, market_path = ROOT / "content" / f"{session}.json", ROOT / "data" / session / "market.json"
    before = path.read_text(encoding="utf-8"), market_path.read_text(encoding="utf-8")
    old = prepare(session, treasury)
    run_daily.ask_claude(f"/rewrite-brief {session} {today}")

    def locked() -> list[str]:
        new = run_daily.load_content(path)
        if new is None:
            return ["稿子不是合格的 JSON"]
        new = restore_corrections(old, new)
        dump(path, new)
        return locked_changes(old, new, today)

    problems = locked() or run_daily.inspect_and_fix(session) or locked()
    if problems:
        broken = run_daily.load_content(path)
        if broken is not None:
            dump(ROOT / "data" / session / "blocked.json", broken)
        path.write_text(before[0], encoding="utf-8")
        market_path.write_text(before[1], encoding="utf-8")
    return problems


def main() -> int:
    today = date.today().isoformat()
    wanted = sys.argv[1:] or [content["date"] for content, _ in build.load_issues(ROOT) if not build.new_layout(content)]
    treasury = fetch.fetch_treasury(date.fromisoformat(max(wanted))) if wanted else []
    for session in sorted(wanted):
        run_daily.log(f"重写 {session}")
        problems = rewrite(session, treasury, today)
        if problems:
            # 后一期要接着这一期写，所以停下，不跳过
            run_daily.log(f"{session} 没重写成，原稿已放回：" + "；".join(problems))
            return 1
        run_daily.log(f"{session} 重写好了")
    return 0


if __name__ == "__main__":
    sys.exit(main())
