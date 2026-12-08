"""A 股交易异常波动 / 严重异常波动纯计算口径（无 DB/网络/时钟，仅价格口径）。"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from app.services._market_common import OptFloat, OptStr

NEAR_RATIO, WINDOW_DAYS = 0.8, 3
SEVERE_COUNT_DAYS, SEVERE_COUNT_TIMES = 10, 3
SEVERE_10D_PCT, SEVERE_10D_DOWN_PCT, SEVERE_30D_PCT, SEVERE_30D_DOWN_PCT = (
    100.0,
    -50.0,
    200.0,
    -70.0,
)
DIRECTIONS: tuple[str, ...] = ("up", "down")
_ST_RE = re.compile(r"^S?\*?ST")


@dataclass(frozen=True)
class BoardRule:
    board: str
    threshold_pct: float
    st_threshold_pct: OptFloat
    price_limit_pct: float
    st_price_limit_pct: OptFloat


RULES: dict[str, BoardRule] = {
    "主板": BoardRule("主板", 20.0, 12.0, 10.0, 5.0),
    "创业板": BoardRule("创业板", 30.0, None, 20.0, None),
    "科创板": BoardRule("科创板", 30.0, None, 20.0, None),
    "北交所": BoardRule("北交所", 40.0, None, 30.0, None),
}
BENCHMARKS: dict[tuple[str, str], tuple[str, str]] = {
    ("Shanghai_Stocks", "主板"): ("000001.SH", "上证综指"),
    ("Shanghai_Stocks", "科创板"): ("000688.SH", "科创50"),
    ("Shenzen_Stocks", "主板"): ("399001.SZ", "深证成指"),
    ("Shenzen_Stocks", "创业板"): ("399006.SZ", "创业板指"),
    ("Beijing_Stocks", "北交所"): ("899050.BJ", "北证50"),
}
_MAIN_BENCHMARK: dict[str, tuple[str, str]] = {
    "Shanghai_Stocks": ("000001.SH", "上证综指"),
    "Shenzen_Stocks": ("399001.SZ", "深证成指"),
    "Beijing_Stocks": ("899050.BJ", "北证50"),
}


@dataclass(frozen=True)
class ResolvedRule:
    board: str
    is_st: bool
    threshold_pct: float
    price_limit_pct: float
    benchmark_code: str
    benchmark_name: str


@dataclass(frozen=True)
class DeviationEvent:
    start: int
    end: int
    value: float


@dataclass(frozen=True)
class NextTrigger:
    price: float
    needed_pct: float
    partial_pct: float
    limit_pct: float
    feasible: bool


def is_st_name(name: OptStr) -> bool:
    return bool(name) and bool(_ST_RE.match(str(name).strip()))


def board_rule(board: OptStr) -> BoardRule:
    return RULES.get(board or "", RULES["主板"])


def benchmark_for(exchange: OptStr, board: OptStr) -> tuple[str, str]:
    hit = BENCHMARKS.get((exchange or "", board or ""))
    return (
        hit if hit is not None else _MAIN_BENCHMARK.get(exchange or "", ("000001.SH", "上证综指"))
    )


def resolve_rule(exchange: OptStr, board: OptStr, name: OptStr) -> ResolvedRule:
    r = board_rule(board)
    st = r.board == "主板" and is_st_name(name)
    th = r.st_threshold_pct if (st and r.st_threshold_pct is not None) else r.threshold_pct
    lim = r.st_price_limit_pct if (st and r.st_price_limit_pct is not None) else r.price_limit_pct
    code, lbl = benchmark_for(exchange, r.board if board in RULES else "主板")
    return ResolvedRule(r.board, st, float(th), float(lim), code, lbl)


def pct_change(close: float, pre_close: float) -> OptFloat:
    return None if not pre_close or pre_close <= 0 else (close / pre_close - 1.0) * 100.0


def daily_deviation(stock_pct: OptFloat, index_pct: OptFloat) -> OptFloat:
    return None if (stock_pct is None or index_pct is None) else stock_pct - index_pct


def window_sum(values: Sequence[OptFloat], window: int = WINDOW_DAYS) -> OptFloat:
    if window <= 0 or len(values) < window:
        return None
    tail = values[-window:]
    return None if any(v is None for v in tail) else float(sum(v for v in tail if v is not None))


def status_of(dev: OptFloat, threshold_pct: float, *, direction: str = "up") -> str:
    if dev is None:
        return "watch"
    s = dev if direction == "up" else -dev
    return (
        "triggered"
        if s >= threshold_pct
        else ("near" if s >= threshold_pct * NEAR_RATIO else "watch")
    )


def find_events(
    devs: Sequence[OptFloat],
    threshold_pct: float,
    *,
    direction: str = "up",
    window: int = WINDOW_DAYS,
    lookback: int | None = None,
) -> list[DeviationEvent]:
    n, sign, events, last_end = len(devs), (1.0 if direction == "up" else -1.0), [], -1
    for end in range(window - 1, n):
        start = end - window + 1
        if start <= last_end:
            continue
        val = window_sum(devs[: end + 1], window)
        if (
            val is None
            or sign * val < threshold_pct
            or (lookback is not None and end < n - lookback)
        ):
            continue
        events.append(DeviationEvent(start, end, val))
        last_end = end
    return events


def count_events(events: Sequence[DeviationEvent], n: int, days: int) -> int:
    return 0 if n <= 0 else sum(1 for e in events if e.end >= n - days)


def severe_flags(
    devs: Sequence[OptFloat], events: Sequence[DeviationEvent], *, direction: str = "up"
) -> tuple[str, ...]:
    n, flags = len(devs), []
    if count_events(events, n, SEVERE_COUNT_DAYS) >= SEVERE_COUNT_TIMES:
        flags.append(f"{SEVERE_COUNT_DAYS}日{SEVERE_COUNT_TIMES}次")
    for win, up, dn in (
        (10, SEVERE_10D_PCT, SEVERE_10D_DOWN_PCT),
        (30, SEVERE_30D_PCT, SEVERE_30D_DOWN_PCT),
    ):
        if (val := window_sum(devs, win) if win <= n else None) is None:
            continue
        lim = up if direction == "up" else dn
        if (val >= lim) if direction == "up" else (val <= lim):
            flags.append(f"{win}日累计{'+' if direction == 'up' else ''}{lim:.0f}%")
    return tuple(flags)


def next_day_trigger(
    close: float,
    devs: Sequence[OptFloat],
    threshold_pct: float,
    price_limit_pct: float,
    *,
    direction: str = "up",
) -> NextTrigger | None:
    if len(devs) < 2 or any(v is None for v in devs[-2:]):
        return None
    partial = float(sum(v for v in devs[-2:] if v is not None))
    needed = (1.0 if direction == "up" else -1.0) * threshold_pct - partial
    price = close * (1.0 + needed / 100.0)
    rnd = ROUND_CEILING if direction == "up" else ROUND_FLOOR
    return NextTrigger(
        float(Decimal(str(price)).quantize(Decimal("0.01"), rounding=rnd)),
        round(needed, 2),
        round(partial, 2),
        price_limit_pct,
        abs(needed) <= price_limit_pct + 1e-9 and price > 0,
    )
