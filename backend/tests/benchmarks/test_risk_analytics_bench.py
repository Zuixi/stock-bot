"""CPU 基准：组合风控分析纯计算引擎（Tier 1 纯计算域，无 DB/Redis）。

覆盖 20 持仓 × 250 交易日组合风控（三线止损、VaR/CVaR、Beta、60D 相关性矩阵、
Effective N、Euler MCR%、DTL、水下曲线与越线检测）、What-If 试算与 4 情景压力测试。
尺寸与随机种子是基线契约 —— 改动本常量即失效基线，须随 commit 刷新
benchmarks/baseline.json。
"""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from app.services import risk_analytics as ra

pytest.importorskip("pytest_benchmark")

_SEED = 20260909
_START_DATE = date(2025, 1, 2)
_SECTORS = ("银行", "食品饮料", "电子", "医药生物", "电力设备", "计算机")


def _trading_days(n: int) -> list[date]:
    return [_START_DATE + timedelta(days=i) for i in range(n)]


def _make_quotes(
    rng: random.Random,
    days: list[date],
    base_price: float,
    drift: float = 0.0004,
    vol: float = 0.022,
    amount_base: float = 80_000_000.0,
) -> tuple[ra.QuoteBar, ...]:
    bars: list[ra.QuoteBar] = []
    price = base_price
    for d in days:
        ret = drift + rng.gauss(0.0, vol)
        price = max(1.0, price * (1.0 + ret))
        spread = price * rng.uniform(0.008, 0.025)
        bars.append(
            ra.QuoteBar(
                trade_date=d,
                close=round(price, 4),
                high=round(price + spread, 4),
                low=round(max(0.01, price - spread), 4),
                amount=amount_base * rng.uniform(0.6, 1.6),
                adj_factor=1.0,
            )
        )
    return tuple(bars)


def _build_fixture(
    n_positions: int = 20, n_days: int = 250
) -> tuple[list[ra.PositionInput], tuple[ra.QuoteBar, ...], ra.RiskRules]:
    rng = random.Random(_SEED)
    days = _trading_days(n_days)
    bench = _make_quotes(rng, days, base_price=3600.0, drift=0.0002, vol=0.012, amount_base=3e10)
    positions: list[ra.PositionInput] = []
    for idx in range(n_positions):
        base = rng.uniform(10.0, 120.0)
        qs = _make_quotes(rng, days, base_price=base)
        cost = round(qs[0].close * rng.uniform(0.9, 1.15), 2)
        positions.append(
            ra.PositionInput(
                symbol=f"60{idx:04d}",
                shares=float((rng.randint(10, 60)) * 100),
                cost_price=cost,
                name=f"样本持仓{idx:02d}",
                sector=_SECTORS[idx % len(_SECTORS)],
                quotes=qs,
            )
        )
    return positions, bench, ra.RiskRules()


@pytest.mark.bench
def test_bench_risk_portfolio_20x250(benchmark) -> None:
    positions, bench, rules = _build_fixture(20, 250)
    res = benchmark(
        ra.compute_portfolio_risk,
        positions,
        cash=200_000.0,
        peak_nav=None,
        bench_quotes=bench,
        rules=rules,
    )
    assert len(res.positions) == 20
    assert res.var_95_pct is not None


@pytest.mark.bench
def test_bench_risk_what_if_20x250(benchmark) -> None:
    positions, bench, rules = _build_fixture(20, 250)
    port_res = ra.compute_portfolio_risk(
        positions, cash=200_000.0, peak_nav=None, bench_quotes=bench, rules=rules
    )
    rng = random.Random(_SEED + 1)
    candidate_quotes = _make_quotes(rng, _trading_days(250), base_price=35.0)
    out = benchmark(
        ra.compute_what_if,
        port_res,
        candidate_symbol="300750",
        candidate_name="候选标的",
        candidate_sector="电力设备",
        candidate_quotes=candidate_quotes,
        bench_quotes=bench,
        planned_amount_yuan=120_000.0,
        risk_budget_pct=1.0,
        atr_multiplier=2.0,
        rules=rules,
        regime_state="中性",
    )
    assert out.verdict in ("pass", "warn", "block")


@pytest.mark.bench
def test_bench_risk_stress_tests_20(benchmark) -> None:
    positions, bench, rules = _build_fixture(20, 250)
    port_res = ra.compute_portfolio_risk(
        positions, cash=200_000.0, peak_nav=None, bench_quotes=bench, rules=rules
    )
    scenarios = benchmark(ra.compute_stress_tests, port_res, rules=rules)
    assert len(scenarios) == 4
