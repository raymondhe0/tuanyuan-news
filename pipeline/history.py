"""历史对照：今天这种情况，过去出现过多少次，之后怎样。

全部由长期日线收盘价算出来，不靠记忆。只看指数价格，不含分红。
这里的函数只做计算，不联网；数据由 fetch.py 传进来。
"""
from datetime import date
from statistics import median

from . import config


def forward_stats(closes: list[float], indexes: list[int], days: int) -> dict | None:
    """从 indexes 里的每一天起，过 days 个交易日后的涨跌：多少次、上涨的比例、中位数。"""
    returns = [closes[i + days] / closes[i] - 1 for i in indexes if i + days < len(closes)]
    if not returns:
        return None
    return {"n": len(returns), "up_share": round(sum(r > 0 for r in returns) / len(returns) * 100),
            "median": round(median(returns) * 100, 1)}


def after_and_usual(closes: list[float], events: list[int], first: int) -> tuple[dict, dict]:
    after = {key: forward_stats(closes, events, days) for key, days, _ in config.HISTORY_HORIZONS}
    usual = {key: forward_stats(closes, list(range(first, len(closes))), days) for key, days, _ in config.HISTORY_HORIZONS}
    return after, usual


def decluster(indexes: list[int], gap: int) -> list[int]:
    """连着几天都满足条件只算一次：留下第一天，之后 gap 个交易日内的不再算。"""
    kept: list[int] = []
    for index in indexes:
        if not kept or index - kept[-1] > gap:
            kept.append(index)
    return kept


def floor_to(value: float, step: float) -> float:
    return int(value / step + 1e-9) * step


def move_fact(fact_id: str, name: str, dates: list[date], closes: list[float], window: int,
              min_move: float, step: float) -> dict | None:
    """最近 window 个交易日的涨跌够大时：过去同样大（或更大）的涨跌出现过多少次，之后怎样。"""
    if len(closes) <= window + 1:
        return None
    now = (closes[-1] / closes[-1 - window] - 1) * 100
    if abs(now) < min_move:
        return None
    level = floor_to(abs(now), step)
    sign = 1 if now > 0 else -1
    # 不算今天，也不算紧挨着今天的那几天（它们和今天是同一回事）
    hits = [i for i in range(window, len(closes) - 1 - window)
            if sign * (closes[i] / closes[i - window] - 1) * 100 >= level]
    events = decluster(hits, window)
    after, usual = after_and_usual(closes, events, window)
    span = "单日" if window == 1 else f"{window} 个交易日"
    return {
        "id": fact_id, "kind": "move",
        "label": f"{name}：{span}{'涨' if sign > 0 else '跌'} {level:g}% 以上",
        "now": round(now, 1), "since": dates[0].year, "count": len(events),
        "per_year": round(len(events) / max((dates[-1] - dates[0]).days / 365.25, 1), 1),
        "last": dates[events[-1]].isoformat() if events else None,
        "after": after, "usual": usual,
    }


def drawdown_fact(fact_id: str, name: str, dates: list[date], closes: list[float]) -> dict | None:
    """离历史最高点跌到某一档时：过去跌到这一档有多少次，其中多少次继续跌到下一档，之后怎样。"""
    peak, drawdowns = closes[0], []
    for close in closes:
        peak = max(peak, close)
        drawdowns.append((close / peak - 1) * 100)
    now = drawdowns[-1]
    reached = [level for level in config.HISTORY_DRAWDOWN_LEVELS if -now >= level]
    if not reached:
        return None
    level = reached[-1]
    deeper = next((other for other in config.HISTORY_DRAWDOWN_LEVELS if other > level), None)

    # 一段下跌 = 两次创新高之间。每段里第一次跌到 level 的那天算一次。
    episodes, crossed, worst = [], None, 0.0
    for i, drawdown in enumerate(drawdowns):
        if drawdown == 0:
            if crossed is not None:
                episodes.append((crossed, worst))
            crossed, worst = None, 0.0
            continue
        worst = min(worst, drawdown)
        if crossed is None and -drawdown >= level:
            crossed = i
    # 循环结束时 crossed 还没清掉的，是今天还在进行的这一段，不算进历史
    events = [index for index, _ in episodes]
    after, usual = after_and_usual(closes, events, 0)
    return {
        "id": fact_id, "kind": "drawdown",
        "label": f"{name}：离历史最高点跌 {level}% 以上",
        "now": round(now, 1), "since": dates[0].year, "count": len(events),
        "per_year": round(len(events) / max((dates[-1] - dates[0]).days / 365.25, 1), 1),
        "last": dates[events[-1]].isoformat() if events else None,
        "deeper": ({"level": deeper, "count": sum(-low >= deeper for _, low in episodes)} if deeper else None),
        "after": after, "usual": usual,
    }


def build_facts(series: dict[str, list[tuple[date, float]]], session: date) -> list[dict]:
    """series: 代码 → [(日期, 收盘价)]，越长越好。只返回今天够得上条件的那些。"""
    facts = []
    for symbol, name, since_year, day_min, week_min in config.HISTORY_INDEXES:
        bars = [(day, close) for day, close in series.get(symbol, []) if day.year >= since_year and day <= session]
        if len(bars) < 2520 or bars[-1][0] != session:  # 不到十年的数据不算，也不拿旧数据充数
            continue
        dates, closes = [day for day, _ in bars], [close for _, close in bars]
        prefix = config.HISTORY_PREFIX[symbol]
        candidates = (
            move_fact(f"{prefix}_day", name, dates, closes, 1, day_min, 0.5),
            move_fact(f"{prefix}_week", name, dates, closes, 5, week_min, 1.0),
            drawdown_fact(f"{prefix}_drawdown", name, dates, closes),
        )
        facts += [fact for fact in candidates if fact]
    return facts
