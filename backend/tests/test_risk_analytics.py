"""Unit tests for the pure Python risk analytics engine (zero DB/IO)."""

from __future__ import annotations

from datetime import date, timedelta

from app.services import risk_analytics as ra


def _make_quotes(
    start: date,
    closes: list[float],
    spread: float = 0.2,
    amount: float = 100_000_000.0,
) -> tuple[ra.QuoteBar, ...]:
    bars: list[ra.QuoteBar] = []
    for i, c in enumerate(closes):
        bars.append(
            ra.QuoteBar(
                trade_date=start + timedelta(days=i),
                close=c,
                high=c + spread,
                low=max(0.01, c - spread),
                amount=amount,
                adj_factor=1.0,
            )
        )
    return tuple(bars)


def test_three_line_stop_strictest_wins() -> None:
    start = date(2026, 1, 1)
    closes = [10.0 + 0.05 * i for i in range(25)]
    quotes = _make_quotes(start, closes, spread=0.15)
    latest = closes[-1]

    res = ra.compute_three_line_stop(
        cost_price=10.0,
        latest_price=latest,
        quotes=quotes,
        fixed_stop_pct=8.0,
        atr_mult=2.0,
        use_ma20_tech_stop=True,
        custom_stop_price=None,
    )
    assert res.fixed_stop_price == 9.2
    assert res.atr_20 is not None
    assert res.atr_stop_price is not None
    assert res.ma20 is not None
    assert res.tech_stop_price is not None
    assert res.effective_stop_price == max(
        res.fixed_stop_price, res.atr_stop_price, res.tech_stop_price
    )
    assert res.stop_source in ("fixed", "atr", "ma20")
    assert res.stop_buffer_pct is not None and res.stop_buffer_pct > 0


def test_three_line_stop_insufficient_history_no_fabricated_zeros() -> None:
    start = date(2026, 1, 1)
    quotes = _make_quotes(start, [10.0, 10.1, 10.2])
    res = ra.compute_three_line_stop(
        cost_price=10.0,
        latest_price=10.2,
        quotes=quotes,
        fixed_stop_pct=8.0,
        atr_mult=2.0,
        use_ma20_tech_stop=True,
    )
    assert res.atr_20 is None
    assert res.atr_stop_price is None
    assert res.ma20 is None
    assert res.tech_stop_price is None
    assert res.effective_stop_price == 9.2
    assert res.stop_source == "fixed"


def test_portfolio_risk_insufficient_history() -> None:
    start = date(2026, 1, 1)
    quotes = _make_quotes(start, [10.0 + 0.1 * i for i in range(10)])
    pos = ra.PositionInput(
        symbol="600519",
        shares=1000,
        cost_price=10.0,
        name="测试A",
        sector="食品饮料",
        quotes=quotes,
    )
    res = ra.compute_portfolio_risk(
        positions=[pos],
        cash=10_000.0,
        peak_nav=None,
        bench_quotes=(),
        rules=ra.RiskRules(),
    )
    assert res.insufficient_history is True
    assert res.missing_reason is not None
    assert res.var_95_pct is None
    assert res.cvar_95_pct is None
    assert res.var_99_pct is None
    assert res.annualized_vol_pct is None


def test_portfolio_risk_full_metrics_and_breaches() -> None:
    start = date(2026, 1, 1)
    closes_a = [10.0 * (1.0 + 0.015 * ((i % 5) - 2)) for i in range(65)]
    closes_b = [20.0 * (1.0 - 0.012 * ((i % 4) - 1.5)) for i in range(65)]
    bench_closes = [3500.0 * (1.0 + 0.01 * ((i % 5) - 2)) for i in range(65)]

    pos_a = ra.PositionInput(
        symbol="600001",
        shares=5000,
        cost_price=12.0,
        name="银行A",
        sector="银行",
        quotes=_make_quotes(start, closes_a, spread=0.1, amount=50_000_000.0),
        red_flags=(
            ra.RedFlagItem(
                level="warn",
                code="pledge",
                label="高质押 35.0%",
            ),
        ),
    )
    pos_b = ra.PositionInput(
        symbol="600002",
        shares=2000,
        cost_price=19.0,
        name="银行B",
        sector="银行",
        quotes=_make_quotes(start, closes_b, spread=0.2, amount=80_000_000.0),
    )
    bench = _make_quotes(start, bench_closes, spread=10.0)
    res = ra.compute_portfolio_risk(
        positions=[pos_a, pos_b],
        cash=5_000.0,
        peak_nav=120_000.0,
        bench_quotes=bench,
        rules=ra.RiskRules(),
    )

    assert res.insufficient_history is False
    assert res.var_95_pct is not None and res.var_95_pct >= 0.0
    assert res.cvar_95_pct is not None and res.cvar_95_pct >= res.var_95_pct
    assert res.var_99_pct is not None and res.var_99_pct >= res.var_95_pct
    assert res.annualized_vol_pct is not None and res.annualized_vol_pct > 0.0
    assert res.portfolio_beta is not None
    assert res.effective_n is not None and 1.0 <= res.effective_n <= 2.01
    assert res.weighted_dtl_days is not None and res.weighted_dtl_days > 0
    assert len(res.underwater_series) == 60
    assert res.underwater_series[0].nav_index == 1.0
    assert res.recovery_needed_pct > 0.0

    mcr_sum = sum(p.mcr_pct or 0.0 for p in res.positions)
    assert abs(mcr_sum - 100.0) < 0.5
    assert all(p.dtl_days is not None and p.dtl_days > 0 for p in res.positions)

    rule_keys = {b.rule_key for b in res.breaches}
    assert "position_cap_breach" in rule_keys
    assert "sector_cap_breach" in rule_keys
    assert "fundamental_red_flag" in rule_keys
    assert "stop_loss_breach" in rule_keys


def test_drawdown_glidepath_tiers() -> None:
    assert ra.select_drawdown_tier(0.0).level == "normal"
    assert ra.select_drawdown_tier(-3.5).level == "normal"
    assert ra.select_drawdown_tier(-5.5).level == "warn"
    assert ra.select_drawdown_tier(-9.0).level == "defense"
    assert ra.select_drawdown_tier(-15.0).level == "halt"

    custom_tiers = ra.build_drawdown_tiers(
        dd_warn_pct=4.0, dd_defense_pct=7.0, dd_halt_pct=10.0, max_single_position_pct=15.0
    )
    assert ra.select_drawdown_tier(-4.5, custom_tiers).level == "warn"
    assert ra.select_drawdown_tier(-10.5, custom_tiers).level == "halt"
    assert custom_tiers[0].single_cap_pct == 15.0


def test_what_if_sizing_and_stress_tests() -> None:
    start = date(2026, 1, 1)
    closes_a = [10.0 * (1.0 + 0.01 * ((i % 5) - 2)) for i in range(40)]
    closes_c = [15.0 * (1.0 + 0.015 * ((i % 4) - 1.5)) for i in range(40)]
    bench_closes = [3500.0 * (1.0 + 0.008 * ((i % 5) - 2)) for i in range(40)]

    pos_a = ra.PositionInput(
        symbol="000001",
        shares=2000,
        cost_price=10.0,
        name="平安银行",
        sector="银行",
        quotes=_make_quotes(start, closes_a),
    )
    bench = _make_quotes(start, bench_closes, spread=10.0)
    rules = ra.RiskRules()
    port = ra.compute_portfolio_risk(
        [pos_a], cash=80_000.0, peak_nav=100_000.0, bench_quotes=bench, rules=rules
    )

    wf = ra.compute_what_if(
        port_result=port,
        candidate_symbol="300750",
        candidate_name="宁德时代",
        candidate_sector="电力设备",
        candidate_quotes=_make_quotes(start, closes_c),
        bench_quotes=bench,
        planned_amount_yuan=50_000.0,
        risk_budget_pct=1.0,
        atr_multiplier=2.0,
        rules=rules,
        regime_state="中性",
    )
    assert wf.atr_suggested_shares is not None and wf.atr_suggested_shares % 100 == 0
    assert wf.planned_shares is not None and wf.planned_shares % 100 == 0
    assert wf.verdict == "block"
    assert any(c.key == "single_position_cap" and c.status == "block" for c in wf.checks)

    scenarios = ra.compute_stress_tests(port, rules=rules)
    assert len(scenarios) == 4
    assert {s.key for s in scenarios} == {"micro2024", "trade2018", "crash2015", "hs300_drop5"}
    assert all(s.estimated_pnl_yuan <= 0 for s in scenarios)
    assert all(s.post_tier in ("normal", "warn", "defense", "halt") for s in scenarios)
