"""Reusable pure-function factor library (spec §S2.1)."""

from __future__ import annotations

import math
from typing import Any

from app.services.cycle_engine import count_consecutive_negative as count_consecutive_negative

__all__ = (
    "annualized_volatility count_consecutive_negative downside_volatility drawdown latest "
    "latest_bool ma_bullish max_drawdown mom moving_average percentile_rank stock_feature_row "
    "trend_reversals trend_slope yoy zscore"
).split()

GROUP_MOMENTUM, GROUP_TREND, GROUP_RISK, GROUP_VALUATION = "momentum", "trend", "risk", "valuation"
TRADING_DAYS_PER_YEAR = 252


def _valid(series: list[float | None]) -> list[float]:
    return [f for v in series if v is not None and not math.isnan(f := float(v))]


def _pstdev(vals: list[float]) -> float:
    n = len(vals)
    if not n:
        return 0.0
    m = sum(vals) / n
    return math.sqrt(sum((v - m) ** 2 for v in vals) / n)


def latest(series: list[float | None]) -> float | None:
    vals = _valid(series)
    return vals[-1] if vals else None


def latest_bool(series: list[bool | None]) -> bool | None:
    return next((v for v in reversed(series) if v is not None), None)


def _pct_change(series: list[float | None], lag: int) -> list[float | None]:
    if lag <= 0:
        raise ValueError("lag 必须为正整数")
    out: list[float | None] = [None] * len(series)
    for i in range(lag, len(series)):
        cur, base = series[i], series[i - lag]
        if cur is not None and base is not None and float(base) != 0.0:
            out[i] = (float(cur) - float(base)) / abs(float(base))
    return out


def yoy(series: list[float | None], periods_per_year: int = 12) -> list[float | None]:
    return _pct_change(series, periods_per_year)


def mom(series: list[float | None], lag: int = 1) -> list[float | None]:
    return _pct_change(series, lag)


def _rolling(
    series: list[float | None],
    window: int,
    min_samples: int | None,
    fn: Any,
    *,
    need_cur: bool = True,
) -> list[float | None]:
    if window <= 0:
        raise ValueError("window 必须为正整数")
    need = window if min_samples is None else min_samples
    out: list[float | None] = [None] * len(series)
    for i, cur in enumerate(series):
        if need_cur and cur is None:
            continue
        vals = _valid(series[max(0, i - window + 1) : i + 1])
        if len(vals) >= need:
            out[i] = fn(vals, None if cur is None else float(cur))
    return out


def percentile_rank(
    series: list[float | None], window: int, *, min_samples: int | None = None
) -> list[float | None]:
    return _rolling(
        series, window, min_samples, lambda vs, c: sum(v <= (c or 0.0) for v in vs) / len(vs)
    )


def zscore(
    series: list[float | None], window: int, *, min_samples: int | None = None
) -> list[float | None]:
    def _calc(vs: list[float], c: float | None) -> float | None:
        sd = _pstdev(vs)
        return None if sd == 0.0 or c is None else (c - sum(vs) / len(vs)) / sd

    return _rolling(series, window, min_samples, _calc)


def moving_average(
    series: list[float | None], window: int, *, min_samples: int | None = None
) -> list[float | None]:
    return _rolling(series, window, min_samples, lambda vs, _: sum(vs) / len(vs), need_cur=False)


def ma_bullish(
    series: list[float | None],
    short_window: int,
    long_window: int,
    *,
    min_samples: int | None = None,
) -> list[bool | None]:
    if short_window >= long_window:
        raise ValueError("short_window 必须小于 long_window")
    short = moving_average(series, short_window, min_samples=min_samples)
    long = moving_average(series, long_window, min_samples=min_samples)
    return [None if s is None or lo is None else s > lo for s, lo in zip(short, long, strict=True)]


def trend_slope(
    series: list[float | None], window: int, *, normalize: bool = True
) -> list[float | None]:
    if window <= 0:
        raise ValueError("window 必须为正整数")
    out: list[float | None] = [None] * len(series)
    for i in range(len(series)):
        win = series[max(0, i - window + 1) : i + 1]
        pts = [(t, float(v)) for t, v in enumerate(win) if v is not None]
        if (n := len(pts)) < 2:
            continue
        mt, my = sum(t for t, _ in pts) / n, sum(y for _, y in pts) / n
        if (vt := sum((t - mt) ** 2 for t, _ in pts)) == 0.0:
            continue
        slope = sum((t - mt) * (y - my) for t, y in pts) / vt
        out[i] = slope if not normalize else (slope / abs(my) if my != 0.0 else None)
    return out


def trend_reversals(series: list[float | None]) -> int:
    vals = _valid(series)
    signs = [1 if b > a else -1 for a, b in zip(vals, vals[1:], strict=False) if b != a]
    return sum(a != b for a, b in zip(signs, signs[1:], strict=False))


def drawdown(series: list[float | None]) -> list[float | None]:
    out: list[float | None] = [None] * len(series)
    peak: float | None = None
    for i, v in enumerate(series):
        if v is None:
            continue
        f = float(v)
        peak = f if peak is None else max(peak, f)
        if peak != 0.0:
            out[i] = (f - peak) / abs(peak)
    return out


def max_drawdown(series: list[float | None], window: int | None = None) -> float:
    vals = _valid(series)
    if not vals:
        return 0.0
    tail: list[float | None] = vals[-window:] if window else vals  # type: ignore[assignment]
    dd = [d for d in drawdown(tail) if d is not None]
    return min(dd) if dd else 0.0


def _rolling_vol(
    series: list[float | None],
    window: int,
    periods_per_year: int,
    min_samples: int | None,
    *,
    downside_only: bool = False,
) -> list[float | None]:
    if window <= 1:
        raise ValueError("window 必须大于 1（波动率需要至少两个价格点）")
    scale = math.sqrt(periods_per_year)

    def _calc(vs: list[float], _: float | None) -> float | None:
        rets = [(b - a) / abs(a) for a, b in zip(vs, vs[1:], strict=False) if a != 0.0]
        if downside_only:
            rets = [r for r in rets if r < 0]
        return _pstdev(rets) * scale if len(rets) >= 2 else None

    return _rolling(series, window, min_samples, _calc, need_cur=False)


def annualized_volatility(
    series: list[float | None],
    window: int,
    *,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
    min_samples: int | None = None,
) -> list[float | None]:
    return _rolling_vol(series, window, periods_per_year, min_samples, downside_only=False)


def downside_volatility(
    series: list[float | None],
    window: int,
    *,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
    min_samples: int | None = None,
) -> list[float | None]:
    return _rolling_vol(series, window, periods_per_year, min_samples, downside_only=True)


def stock_feature_row(
    closes: list[float | None],
    volumes: list[float | None],
    *,
    window: int,
    include_extra: list[tuple[str, list[float | None]]] | None = None,
) -> dict[str, Any]:
    cv, vt = _valid(closes), _valid(volumes)[-window:]
    ctail, vtail, sw = closes[-window:], volumes[-window:], max(1, window // 4)
    return {
        "total_return": (cv[-1] - cv[0]) / abs(cv[0]) if len(cv) >= 2 and cv[0] != 0.0 else None,
        "return_percentile": latest(percentile_rank(closes, window)),
        "annual_volatility": latest(annualized_volatility(closes, window)),
        "max_drawdown": max_drawdown(ctail),
        "downside_vol": latest(downside_volatility(closes, window)),
        "trend_slope": latest(trend_slope(closes, window)),
        "ma_bullish": latest_bool(ma_bullish(closes, sw, window)) if sw < window else None,
        "trend_reversals": trend_reversals(ctail),
        "avg_volume": sum(vt) / len(vt) if vt else None,
        "volume_volatility": latest(annualized_volatility(vtail, window)),
        "extra": {k: latest(s) for k, s in (include_extra or [])} or None,
    }
