from datetime import date, datetime

from pipeline import config, watchdog

ET = watchdog.ET


def _at(text):
    return datetime.fromisoformat(text).replace(tzinfo=ET)


def test_expected_session_waits_for_the_evening_and_skips_weekends_and_holidays():
    assert watchdog.expected_session(_at("2026-12-14T19:00")) == date(2026, 12, 11)   # 周一傍晚，还没到点
    assert watchdog.expected_session(_at("2026-12-14T22:30")) == date(2026, 12, 14)
    assert watchdog.expected_session(_at("2026-12-13T23:00")) == date(2026, 12, 11)   # 周日
    assert watchdog.expected_session(_at("2026-12-25T23:00")) == date(2026, 12, 24)   # 圣诞节休市


def test_check(tmp_path):
    (tmp_path / "2026-12-14.json").write_text("{}")
    assert watchdog.check(_at("2026-12-14T22:30"), "", tmp_path) == (0, "NOT_ENABLED")
    assert watchdog.check(_at("2026-12-14T22:30"), "2026-12-14", tmp_path) == (0, "OK 2026-12-14")
    assert watchdog.check(_at("2026-12-15T22:30"), "2026-12-14", tmp_path) == (3, "MISSING=2026-12-15")
    assert watchdog.check(_at("2026-12-15T22:30"), "2026-12-16", tmp_path) == (0, "OK 2026-12-15")  # 启用日之前的不管
    assert watchdog.check(_at(f"{config.HOLIDAYS_THROUGH + 1}-01-05T22:30"), "2026-12-14", tmp_path) == (4, "HOLIDAYS_EXPIRED")


def test_holidays_are_weekdays_and_cover_the_declared_year():
    days = [date.fromisoformat(day) for day in config.MARKET_HOLIDAYS]
    assert all(day.weekday() < 5 for day in days)
    assert max(day.year for day in days) == config.HOLIDAYS_THROUGH
