"""CPU 基准：情绪工作台纯量化计算引擎（Tier 1 纯计算域，无 DB/Redis）。

覆盖 O(N log W) 滑动分位、条件前瞻回测、12 指标 NumPy Spearman Rank IC 与个股情绪序列。
尺寸与随机种子是基线契约 —— 改动本常量即失效基线，须随 commit 刷新
benchmarks/baseline.json。
"""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from app.services import industry_registry as registry
from app.services import sentiment_quant_engine as quant

pytest.importorskip("pytest_benchmark")

_SEED = 20260909
_START_DATE = date(2021, 1, 4)


def _trading_days(n: int) -> list[date]:
    return [_START_DATE + timedelta(days=i) for i in range(n)]


@pytest.mark.bench
def test_bench_rolling_percentiles_1200d(benchmark) -> None:
    rng = random.Random(_SEED)
    vals: list[float | None] = [
        None if i % 29 == 0 else rng.uniform(10.0, 95.0) for i in range(1200)
    ]
    res = benchmark(quant.compute_rolling_percentiles, vals, 252, 20)
    assert len(res) == 1200


@pytest.mark.bench
def test_bench_conditional_backtest_1200d(benchmark) -> None:
    rng = random.Random(_SEED)
    ds = _trading_days(1200)
    closes = [3000.0 + i * 0.4 + rng.uniform(-35.0, 35.0) for i in range(1200)]
    triggers = [(ds[i], f"{rng.uniform(5.0, 15.0):.1f}分") for i in range(0, 1140, 12)]
    scen = benchmark(
        quant.compute_conditional_backtest,
        triggers,
        ds,
        closes,
        key="cold_p15",
        label="极冷",
        description="bench",
    )
    assert len(scen.horizons) == 4


@pytest.mark.bench
def test_bench_leading_indicators_ic_12x500(benchmark) -> None:
    rng = random.Random(_SEED)
    ds = _trading_days(500)
    closes = [3200.0 + i * 0.5 + rng.uniform(-25.0, 25.0) for i in range(500)]
    keys = [c.metric_key for c in registry.COMPOSITE_CONSTITUENTS][:11] + ["erp_10y"]
    series_by_key = {k: [(d, rng.uniform(-10.0, 90.0)) for d in ds] for k in keys}
    out = benchmark(quant.compute_leading_indicators, series_by_key, ds, closes)
    assert len(out) >= 12


@pytest.mark.bench
def test_bench_stock_sentiment_series_250d(benchmark) -> None:
    rng = random.Random(_SEED)
    ds = _trading_days(250)
    rows = [
        {
            "trade_date": d,
            "close": 20.0 + i * 0.05 + rng.uniform(-0.8, 0.8),
            "pct_chg": rng.uniform(-4.5, 4.5),
            "amount": rng.uniform(1e7, 8e7),
            "turnover_rate_f": rng.uniform(0.6, 5.5),
            "volume_ratio": rng.uniform(0.5, 2.8),
            "pe_ttm": rng.uniform(15.0, 45.0),
        }
        for i, d in enumerate(ds)
    ]
    series, *_ = benchmark(quant.build_stock_sentiment_series, rows)
    assert len(series) == 250
