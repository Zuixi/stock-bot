"""CPU 基准：Strategy Engine 截面评估（2000 股）与 2 年回测 + 3x3 高原（Tier 1，无 DB）。

尺寸与随机种子是基线契约 —— 改动本常量即失效基线，须随 commit 刷新
benchmarks/baseline.json。
"""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from app.schemas.strategy import FactorRules, RegimeOverlayRules, StrategyConfig, UniverseRules
from app.services.strategy_backtest import run_portfolio_backtest
from app.services.strategy_engine import StockSnapshotRow, evaluate_snapshot

pytest.importorskip("pytest_benchmark")

# ── 基线契约：尺寸与种子（改动即失基线，须刷新 baseline.json） ──────────
_EVAL_UNIVERSE_SIZE = 2000
_BACKTEST_TRADING_DAYS = 504  # ~2 个交易年
_BACKTEST_POOL_SIZE = 60
_REBALANCE_DAYS = 20
_SEED = 20260909

_INDUSTRIES = (
    "食品饮料",
    "家用电器",
    "电子",
    "医药生物",
    "有色金属",
    "基础化工",
    "电力设备",
    "银行",
)


def _synthetic_snapshot(n: int, seed: int) -> tuple[list[StockSnapshotRow], dict[str, list[float]]]:
    rng = random.Random(seed)
    as_of = date(2026, 10, 20)
    rows: list[StockSnapshotRow] = []
    returns_by_sym: dict[str, list[float]] = {}
    for i in range(n):
        sym = f"{600000 + i:06d}"
        exch = "Shanghai_Stocks" if i % 2 == 0 else "Shenzen_Stocks"
        suffix = ".SH" if exch == "Shanghai_Stocks" else ".SZ"
        rows.append(
            StockSnapshotRow(
                symbol=sym,
                ts_code=f"{sym}{suffix}",
                name=f"样本股份{i}",
                exchange=exch,
                list_date=as_of - timedelta(days=365 + (i % 1500)),
                is_st=(i % 47 == 0),
                sw_l1=_INDUSTRIES[i % len(_INDUSTRIES)],
                close=round(rng.uniform(6.0, 120.0), 2),
                change_pct=round(rng.uniform(-4.5, 4.5), 2),
                pe_ttm=round(rng.uniform(6.0, 55.0), 2),
                pb=round(rng.uniform(0.8, 8.0), 2),
                dv_ratio=round(rng.uniform(0.2, 5.0), 2),
                avg_amount_yi=round(rng.uniform(0.2, 12.0), 2),
                roe=round(rng.uniform(3.0, 28.0), 2),
                report_ann_date=date(2026, 8, 25),
                trend_r2=round(rng.uniform(0.05, 0.90), 3),
                ma_bullish=(i % 3 != 0),
                annual_volatility=round(rng.uniform(0.15, 0.50), 4),
                total_return_60d=round(rng.uniform(-0.20, 0.35), 4),
                has_upcoming_unlock=(i % 31 == 0),
                is_regulatory_anomaly=(i % 73 == 0),
                ocf_to_net_profit=round(rng.uniform(0.3, 1.8), 2),
                pledge_ratio_pct=round(rng.uniform(0.0, 35.0), 1) if i % 11 == 0 else None,
                has_non_std_audit=(i % 97 == 0),
            )
        )
        if i < 40:
            returns_by_sym[sym] = [rng.uniform(-0.03, 0.03) for _ in range(60)]
    return rows, returns_by_sym


def _synthetic_backtest_inputs() -> tuple[
    list[date],
    dict[str, dict[date, float]],
    dict[date, float],
    dict[date, str],
    dict[date, list[StockSnapshotRow]],
    StrategyConfig,
]:
    rng = random.Random(_SEED)
    dates: list[date] = []
    cur = date(2024, 10, 8)
    while len(dates) < _BACKTEST_TRADING_DAYS:
        if cur.weekday() < 5:
            dates.append(cur)
        cur += timedelta(days=1)

    states = ("中性", "修复", "亢奋", "退潮", "冰点")
    regime_by_date = {d: states[(i // 35) % len(states)] for i, d in enumerate(dates)}

    benchmark_prices: dict[date, float] = {}
    b_val = 3200.0
    for d in dates:
        b_val *= 1.0 + rng.uniform(-0.012, 0.013)
        benchmark_prices[d] = round(b_val, 2)

    pool_syms = [f"{600000 + i:06d}" for i in range(_BACKTEST_POOL_SIZE)]
    price_by_symbol: dict[str, dict[date, float]] = {}
    for sym in pool_syms:
        px = rng.uniform(10.0, 60.0)
        series: dict[date, float] = {}
        for d in dates:
            px *= 1.0 + rng.uniform(-0.025, 0.026)
            series[d] = round(px, 3)
        price_by_symbol[sym] = series

    candidates_by_date: dict[date, list[StockSnapshotRow]] = {}
    for i in range(0, len(dates), _REBALANCE_DAYS):
        rd = dates[i]
        day_rows: list[StockSnapshotRow] = []
        for idx, sym in enumerate(pool_syms):
            day_rows.append(
                StockSnapshotRow(
                    symbol=sym,
                    ts_code=f"{sym}.SH",
                    name=f"回测样本{idx}",
                    exchange="Shanghai_Stocks",
                    list_date=date(2018, 1, 1),
                    is_st=False,
                    sw_l1=_INDUSTRIES[idx % len(_INDUSTRIES)],
                    close=price_by_symbol[sym][rd],
                    change_pct=round(rng.uniform(-3.0, 3.0), 2),
                    pe_ttm=round(rng.uniform(8.0, 40.0), 2),
                    pb=round(rng.uniform(1.0, 6.0), 2),
                    dv_ratio=round(rng.uniform(0.5, 4.5), 2),
                    avg_amount_yi=round(rng.uniform(0.8, 10.0), 2),
                    roe=round(rng.uniform(8.0, 26.0), 2),
                    report_ann_date=rd - timedelta(days=30),
                    trend_r2=round(rng.uniform(0.15, 0.85), 3),
                    ma_bullish=(idx % 4 != 0),
                    annual_volatility=round(rng.uniform(0.18, 0.42), 4),
                    total_return_60d=round(rng.uniform(-0.15, 0.25), 4),
                    has_upcoming_unlock=False,
                    is_regulatory_anomaly=False,
                    ocf_to_net_profit=round(rng.uniform(0.6, 1.5), 2),
                )
            )
        candidates_by_date[rd] = day_rows

    cfg = StrategyConfig(
        universe=UniverseRules(min_avg_amount_yi=1.0),
        factors=FactorRules(max_pe_ttm=35.0, min_roe=12.0, min_trend_r2=0.25),
        regime=RegimeOverlayRules(max_holdings=8, max_single_weight=0.20, max_industry_weight=0.35),
    )
    return dates, price_by_symbol, benchmark_prices, regime_by_date, candidates_by_date, cfg


@pytest.mark.bench
def test_bench_strategy_evaluate_2000_stocks(benchmark) -> None:
    rows, returns_by_sym = _synthetic_snapshot(_EVAL_UNIVERSE_SIZE, _SEED)
    cfg = StrategyConfig(
        universe=UniverseRules(min_avg_amount_yi=1.0),
        factors=FactorRules(max_pe_ttm=35.0, min_roe=12.0, min_ocf_to_net_profit=0.8),
        regime=RegimeOverlayRules(max_holdings=10),
    )
    bench_weights = {ind: 100.0 / len(_INDUSTRIES) for ind in _INDUSTRIES}
    held = [f"{600000 + i:06d}" for i in range(5)]

    out = benchmark(
        evaluate_snapshot,
        rows,
        cfg,
        as_of=date(2026, 10, 20),
        regime_state="修复",
        regime_available=True,
        regime_duration_days=6,
        sentiment_pct=48.0,
        regime_as_of="2026-10-20",
        returns_60d_by_symbol=returns_by_sym,
        benchmark_industry_weights=bench_weights,
        held_symbols=held,
    )
    assert out.data_available is True
    assert len(out.signals) > 0


@pytest.mark.bench
def test_bench_strategy_backtest_2y_plateau(benchmark) -> None:
    dates, px, bench_px, regimes, cands, cfg = _synthetic_backtest_inputs()
    out = benchmark(
        run_portfolio_backtest,
        dates,
        px,
        bench_px,
        regimes,
        cands,
        cfg,
        benchmark="000300.SH",
        oos_ratio=0.33,
        rebalance_days=_REBALANCE_DAYS,
        pit_verified=True,
    )
    assert out.insufficient_sample is False
    assert out.sample_count == _BACKTEST_TRADING_DAYS
    assert len(out.plateau) == 9
