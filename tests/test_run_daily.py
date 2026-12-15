from pipeline import run_daily


def test_parse_fetch():
    out = "行情 37 个\n材料：x\nSESSION=2026-12-14\nSTATUS=new\n"
    assert run_daily.parse_fetch(out) == ("2026-12-14", "new")
    assert run_daily.parse_fetch("ERROR 标普 500 行情拿不到") == (None, None)


def test_publishes_only_when_checked_and_independently_verified():
    verified = {"verification": {"independent": True, "checked": 46, "fixed": 12}}
    assert run_daily.publish_blockers(verified, check_passed=True) == []


def test_blocks_without_independent_verification():
    # 反例：第 5 步填的临时值（independent false）不能发出去
    placeholder = {"verification": {"independent": False, "checked": 1, "fixed": 0}}
    assert run_daily.publish_blockers(placeholder, check_passed=True)
    assert run_daily.publish_blockers({}, check_passed=True)


def test_blocks_when_check_fails_or_content_missing():
    verified = {"verification": {"independent": True}}
    assert run_daily.publish_blockers(verified, check_passed=False) == ["build --check 没通过"]
    assert run_daily.publish_blockers(None, check_passed=False) == ["内容文件没写出来"]
