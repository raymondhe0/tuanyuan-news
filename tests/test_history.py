from datetime import date, timedelta

from pipeline import config, history


def _dates(n):
    return [date(2000, 1, 3) + timedelta(days=i) for i in range(n)]


def test_forward_stats_counts_only_complete_windows():
    closes = [100, 110, 99, 120, 60]
    assert history.forward_stats(closes, [0, 1, 2, 3], 2) == {"n": 3, "up_share": 33, "median": -1.0}
    assert history.forward_stats(closes, [4], 2) is None


def test_decluster_keeps_first_of_each_run():
    assert history.decluster([3, 4, 5, 20, 22, 40], 5) == [3, 20, 40]


def test_move_fact_counts_past_drops_and_ignores_today():
    # 平时每天不动；第 10、50 天各跌 4%，最后一天再跌 4%
    closes, price = [], 100.0
    for i in range(80):
        price *= 0.96 if i in (10, 50, 79) else 1.0
        closes.append(price)
    fact = history.move_fact("x_day", "某指数", _dates(80), closes, 1, 1.5, 0.5)
    assert fact["label"] == "某指数：单日跌 4% 以上" and fact["now"] == -4.0
    assert fact["count"] == 2 and fact["last"] == _dates(80)[50].isoformat()
    assert fact["after"]["m1"] == {"n": 2, "up_share": 0, "median": 0.0}  # 之后 21 天没动（第 50 天那次之后也没到第 79 天）
    assert fact["after"]["y1"] is None  # 没有 252 天的后续数据


def test_move_fact_is_none_on_an_ordinary_day():
    closes = [100.0 + i * 0.01 for i in range(80)]
    assert history.move_fact("x_day", "某指数", _dates(80), closes, 1, 1.5, 0.5) is None


def test_drawdown_fact_counts_episodes_and_deeper_ones():
    # 三段下跌：跌 12% 后创新高；跌 25% 后创新高；现在跌 11%（进行中，不算进历史）
    closes = [100, 88, 101, 75.75, 102, 90.78]
    fact = history.drawdown_fact("x_drawdown", "某指数", _dates(6), closes)
    assert fact["label"] == "某指数：离历史最高点跌 10% 以上" and fact["now"] == -11.0
    assert fact["count"] == 2 and fact["deeper"] == {"level": 15, "count": 1}
    assert history.drawdown_fact("x_drawdown", "某指数", _dates(3), [100, 99, 98]) is None


def test_build_facts_needs_long_history_ending_on_the_session():
    symbol, name, since, *_ = config.HISTORY_INDEXES[0]
    days = [date(since, 1, 2) + timedelta(days=i) for i in range(3000)]
    closes = [100.0] * 2998 + [100.0, 90.0]
    facts = history.build_facts({symbol: list(zip(days, closes))}, days[-1])
    assert [fact["id"] for fact in facts] == ["spx_day", "spx_week", "spx_drawdown"]
    assert history.build_facts({symbol: list(zip(days, closes))[:100]}, days[99]) == []
    assert history.build_facts({symbol: list(zip(days, closes))}, days[-1] + timedelta(days=1)) == []
