"""Deterministic mock series for industry workbenches (dev/demo)."""

from __future__ import annotations

import calendar
import random
from datetime import date, timedelta
from typing import Any

from app.services import industry_registry as reg

_PRICE = [
    float(x)
    for x in (
        "16.8 16.5 15.8 15.2 14.9 14.6 14.3 14.2 14.6 15.4 16.9 18.4 "
        "19.9 21.1 21.6 21.2 20.3 19.1 17.9 16.6 15.6 15.1 15.5 16.6 "
        "17.3 16.4 15.3 14.4 13.8 13.2 12.9 12.5 12.3 12.6 13.1 13.5 13.85"
    ).split()
]
_COST = [
    float(x)
    for x in (
        "16.3 16.2 16.1 16.0 15.9 15.9 15.8 15.7 15.6 15.5 15.3 15.1 "
        "15.0 14.9 14.8 14.7 14.6 14.5 14.4 14.3 14.2 14.2 14.1 14.1 "
        "14.0 14.0 13.9 13.9 13.8 13.8 13.7 13.7 13.6 13.6 13.5 13.5 13.4"
    ).split()
]
_CORN = [
    float(x)
    for x in (
        "2.42 2.44 2.46 2.45 2.43 2.38 2.35 2.33 2.32 2.34 2.38 2.42 "
        "2.45 2.48 2.50 2.51 2.52 2.53 2.54 2.55 2.56 2.57 2.58 2.59 "
        "2.60 2.60 2.61 2.62 2.63 2.46 2.47 2.48 2.50 2.52 2.50 2.47 2.43"
    ).split()
]
_SOW = [
    int(x)
    for x in (
        "4220 4205 4190 4180 4160 4140 4120 4100 4080 4060 4045 4030 "
        "4020 4005 3990 3980 3975 3970 3968 3972 3980 3995 4010 4030 "
        "4045 4055 4060 4055 4048 4040 4030 4018 4005 3992 3988 3984 3982"
    ).split()
]
_MONTHS = len(_PRICE)
_WOBBLE_SCALE = 0.004


def _monthly_periods(today: date, count: int) -> list[date]:
    periods, y, m = [], today.year, today.month
    for _ in range(count):
        periods.append(date(y, m, calendar.monthrange(y, m)[1]))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return list(reversed(periods))


def _wobble_series(base: list[float], rng: random.Random, scale: float, n: int) -> list[float]:
    return [round(b * (1 + rng.gauss(0, scale)), 3) for b in base[: n - 1]] + [round(base[-1], 3)]


def _mock_row(ik: str, m: reg.MetricDef, freq: str, period: date, val: float) -> dict[str, Any]:
    return {
        "industry_key": ik,
        "stock_id": 0,
        "metric_key": m.key,
        "source": "mock",
        "source_tier": m.tier,
        "freq": freq,
        "period": period,
        "value": val,
        "unit": m.unit or None,
        "extra": None,
    }


def build_pig_mock_points(industry_key: str = "pig", months: int = _MONTHS) -> list[dict[str, Any]]:
    months = max(1, min(months, _MONTHS))
    cfg, today, rng = reg.PIG_INDUSTRY, date.today(), random.Random(42)  # noqa: S311
    rows: list[dict[str, Any]] = []

    def add(mk: str, freq: str, period: date, val: float | None) -> None:
        if val is not None and (m := cfg.metric(mk)) is not None:
            rows.append(_mock_row(industry_key, m, freq, period, val))

    for p, pr, co, cn, sw in zip(
        _monthly_periods(today, months),
        _PRICE[-months:],
        _COST[-months:],
        _CORN[-months:],
        _SOW[-months:],
        strict=True,
    ):
        for mk, val in (
            ("hog_price", pr),
            ("industry_cost_avg", co),
            ("corn_price", cn),
            ("sow_inventory", float(sw)),
        ):
            add(mk, "monthly", p, val)

    daily_days = 45
    daily_specs = [
        ("hog_price", _PRICE[-1], 2),
        ("corn_price", _CORN[-1], 3),
        ("soybean_meal_price", 3.08, 3),
        ("pork_wholesale", 19.6, 2),
        ("lh_future_main", 14850.0, 0),
    ]
    for mk, base, digits in daily_specs:
        series = _wobble_series([base] * daily_days, rng, _WOBBLE_SCALE, daily_days)
        for i in range(daily_days):
            add(mk, "daily", today - timedelta(days=daily_days - 1 - i), round(series[i], digits))

    for wk in range(26):
        add(
            "piglet_price_15kg",
            "weekly",
            today - timedelta(days=7 * (25 - wk)),
            round(30.2 - 0.07 * wk, 2),
        )

    for yp, msy, psy, fcr in [
        (date(2024, 12, 31), 2.05, 23.2, 2.75),
        (date(2025, 12, 31), 2.06, 23.4, 2.73),
        (today, 2.08, 23.6, 2.72),
    ]:
        for mk, val in (("msy", msy), ("psy", psy), ("feed_meat_ratio", fcr)):
            add(mk, "yearly", yp, val)
    return rows


def build_generic_mock_points(
    cfg: reg.IndustryConfig, months: int = 12, *, days: int = 45, weeks: int = 26
) -> list[dict[str, Any]]:
    rng, today = random.Random(42), date.today()  # noqa: S311
    rows: list[dict[str, Any]] = []
    for m in cfg.metrics:
        if m.mock_base is None:
            continue
        if m.freq == "daily":
            periods = [today - timedelta(days=days - 1 - i) for i in range(days)]
        elif m.freq == "weekly":
            periods = [today - timedelta(weeks=weeks - 1 - i) for i in range(weeks)]
        else:
            periods = _monthly_periods(today, max(1, months))
        series = _wobble_series([m.mock_base] * len(periods), rng, _WOBBLE_SCALE, len(periods))
        rows.extend(
            _mock_row(cfg.key, m, m.freq, p, v) for p, v in zip(periods, series, strict=True)
        )
    return rows


def build_industry_mock_points(cfg: reg.IndustryConfig, months: int = 37) -> list[dict[str, Any]]:
    return (
        build_pig_mock_points(cfg.key, months=months)
        if cfg.key == "pig"
        else build_generic_mock_points(cfg, months=months)
    )
