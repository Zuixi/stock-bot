"""Pure unit tests for Strategy Engine (templates, funnel, weighting, regime, backtest)."""

from __future__ import annotations

from datetime import date, timedelta

from app.schemas.strategy import FactorRules, RegimeOverlayRules, StrategyConfig, UniverseRules
from app.services import strategy_engine as eng
from app.services.strategy_engine import StockSnapshotRow


def _row(
    symbol: str,
    *,
    name: str = "测试股份",
    exchange: str = "Shanghai_Stocks",
    list_date: date = date(2018, 1, 1),
    is_st: bool = False,
    sw_l1: str | None = "食品饮料",
    close: float | None = 25.0,
    change_pct: float | None = 1.2,
    pe_ttm: float | None = 18.0,
    pb: float | None = 3.2,
    dv_ratio: float | None = 2.5,
    avg_amount_yi: float | None = 3.0,
    roe: float | None = 20.0,
    report_ann_date: date | None = date(2026, 8, 25),
    trend_r2: float | None = 0.65,
    ma_bullish: bool | None = True,
    annual_volatility: float | None = 0.25,
    total_return_60d: float | None = 0.12,
    has_upcoming_unlock: bool = False,
    is_regulatory_anomaly: bool = False,
    ocf_to_net_profit: float | None = 1.0,
    pledge_ratio_pct: float | None = None,
    has_non_std_audit: bool = False,
) -> StockSnapshotRow:
    suffix = (
        ".SH"
        if exchange == "Shanghai_Stocks"
        else (".BJ" if exchange == "Beijing_Stocks" else ".SZ")
    )
    return StockSnapshotRow(
        symbol=symbol,
        ts_code=f"{symbol}{suffix}",
        name=name,
        exchange=exchange,
        list_date=list_date,
        is_st=is_st,
        sw_l1=sw_l1,
        close=close,
        change_pct=change_pct,
        pe_ttm=pe_ttm,
        pb=pb,
        dv_ratio=dv_ratio,
        avg_amount_yi=avg_amount_yi,
        roe=roe,
        report_ann_date=report_ann_date,
        trend_r2=trend_r2,
        ma_bullish=ma_bullish,
        annual_volatility=annual_volatility,
        total_return_60d=total_return_60d,
        has_upcoming_unlock=has_upcoming_unlock,
        is_regulatory_anomaly=is_regulatory_anomaly,
        ocf_to_net_profit=ocf_to_net_profit,
        pledge_ratio_pct=pledge_ratio_pct,
        has_non_std_audit=has_non_std_audit,
    )


def test_curated_templates_contract() -> None:
    by_id = {t.id: t for t in eng.STRATEGY_TEMPLATES}
    assert set(by_id) == {"tpl:garp_quality", "tpl:cycle_reversal", "tpl:sentiment_reversion"}
    assert all(t.is_template for t in eng.STRATEGY_TEMPLATES)

    garp = by_id["tpl:garp_quality"]
    assert garp.config.factors.max_pe_ttm == 30.0
    assert garp.config.factors.min_roe == 14.0
    assert garp.config.factors.min_trend_r2 == 0.35
    assert garp.config.regime.cold_max_pos == 0.35
    assert garp.config.regime.warming_max_pos == 0.80
    assert garp.config.regime.stop_loss_pct == 10.0

    cyc = by_id["tpl:cycle_reversal"]
    assert cyc.config.factors.max_pe_ttm == 42.0
    assert cyc.config.factors.min_roe == 8.0
    assert cyc.config.factors.min_trend_r2 == 0.25
    assert cyc.config.regime.cold_max_pos == 0.45
    assert cyc.config.regime.warming_max_pos == 0.85
    assert cyc.config.regime.stop_loss_pct == 12.0

    sent = by_id["tpl:sentiment_reversion"]
    assert sent.config.factors.max_pe_ttm == 36.0
    assert sent.config.factors.min_roe == 10.0
    assert sent.config.factors.min_trend_r2 == 0.20
    assert sent.config.universe.min_avg_amount_yi == 1.2
    assert sent.config.regime.cold_max_pos == 0.70
    assert sent.config.regime.warming_max_pos == 0.60
    assert sent.config.regime.stop_loss_pct == 8.0


def test_empty_snapshot_returns_honest_unavailable() -> None:
    out = eng.evaluate_snapshot(
        [],
        StrategyConfig(),
        as_of=None,
        regime_state="中性",
        regime_available=False,
        regime_duration_days=None,
        sentiment_pct=None,
        regime_as_of=None,
        returns_60d_by_symbol={},
        benchmark_industry_weights={},
    )
    assert out.data_available is False
    assert out.missing_reason
    assert out.signals == []
    assert out.cash_buffer_pct == 100.0
    assert [s.count for s in out.funnel] == [0, 0, 0, 0, 0]


def test_five_stage_funnel_math_and_exclusions() -> None:
    as_of = date(2026, 10, 16)
    cfg = StrategyConfig(
        universe=UniverseRules(
            exclude_st=True,
            exclude_new_days=180,
            exclude_unlock_days=30,
            exclude_regulatory=True,
            exclude_bse=True,
            min_avg_amount_yi=1.0,
        ),
        factors=FactorRules(
            max_pe_ttm=25.0, min_roe=15.0, min_trend_r2=0.4, require_ma_bullish=True
        ),
        regime=RegimeOverlayRules(max_holdings=3, neutral_max_pos=0.70),
    )
    rows = [
        _row("600001", is_st=True),  # excluded: ST
        _row("600002", list_date=as_of - timedelta(days=90)),  # excluded: new stock
        _row("600003", has_upcoming_unlock=True),  # excluded: unlock
        _row("600004", is_regulatory_anomaly=True),  # excluded: regulatory
        _row("430001", exchange="Beijing_Stocks"),  # excluded: BSE
        _row("600005", avg_amount_yi=0.5),  # excluded: liquidity
        _row("600006", pe_ttm=35.0),  # excluded: PE factor
        _row("600007", roe=10.0),  # excluded: ROE factor
        _row("600008", ma_bullish=False),  # excluded: MA bullish factor
        _row("600010", sw_l1="银行", roe=24.0, pe_ttm=8.0, trend_r2=0.80, avg_amount_yi=8.0),
        _row("600011", sw_l1="医药生物", roe=22.0, pe_ttm=14.0, trend_r2=0.70, avg_amount_yi=5.0),
        _row("600012", sw_l1="电子", roe=18.0, pe_ttm=20.0, trend_r2=0.60, avg_amount_yi=3.0),
        _row("600013", sw_l1="食品饮料", roe=16.0, pe_ttm=22.0, trend_r2=0.45, avg_amount_yi=2.0),
    ]
    out = eng.evaluate_snapshot(
        rows,
        cfg,
        as_of=as_of,
        regime_state="中性",
        regime_available=True,
        regime_duration_days=5,
        sentiment_pct=55.0,
        regime_as_of="2026-10-16",
        returns_60d_by_symbol={},
        benchmark_industry_weights={"银行": 15.0, "电子": 10.0},
    )
    assert out.data_available is True
    counts = {s.key: s.count for s in out.funnel}
    assert counts == {
        "universe_all": 13,
        "after_exclusions": 8,
        "after_liquidity": 7,
        "after_factors": 4,
        "selected": 3,
    }
    assert out.funnel[0].ratio_pct == 100.0
    assert out.regime.allocated_pos_pct <= out.regime.recommended_max_pos_pct == 70.0
    assert round(out.regime.allocated_pos_pct + out.cash_buffer_pct, 2) == 100.0
    assert any("2026-08-25" in b for b in out.signals[0].basis)
    assert "10%" in out.signals[0].invalidation


def test_all_four_weighting_modes_and_caps() -> None:
    as_of = date(2026, 10, 16)
    rows = [
        _row(
            "600101",
            sw_l1="银行",
            roe=28.0,
            pe_ttm=7.0,
            trend_r2=0.85,
            avg_amount_yi=10.0,
            annual_volatility=0.15,
        ),
        _row(
            "600102",
            sw_l1="银行",
            roe=15.0,
            pe_ttm=26.0,
            trend_r2=0.40,
            avg_amount_yi=1.2,
            annual_volatility=0.45,
        ),
        _row(
            "600103",
            sw_l1="电子",
            roe=22.0,
            pe_ttm=18.0,
            trend_r2=0.70,
            avg_amount_yi=4.0,
            annual_volatility=0.30,
        ),
        _row(
            "600104",
            sw_l1="公用事业",
            roe=18.0,
            pe_ttm=14.0,
            trend_r2=0.60,
            avg_amount_yi=3.0,
            annual_volatility=0.12,
        ),
    ]
    for mode in ("confidence", "inverse_vol", "equal", "industry_cap"):
        cfg = StrategyConfig(
            regime=RegimeOverlayRules(
                neutral_max_pos=0.60,
                max_single_weight=0.25,
                max_industry_weight=0.35,
                max_holdings=4,
                weighting_mode=mode,  # type: ignore[arg-type]
            )
        )
        out = eng.evaluate_snapshot(
            rows,
            cfg,
            as_of=as_of,
            regime_state="中性",
            regime_available=True,
            regime_duration_days=4,
            sentiment_pct=50.0,
            regime_as_of="2026-10-16",
            returns_60d_by_symbol={},
            benchmark_industry_weights={},
        )
        assert len(out.signals) == 4
        assert out.regime.allocated_pos_pct <= 60.0 + 0.01
        assert all(s.target_weight_pct <= 25.0 for s in out.signals)
        assert all(ind.weight_pct <= 35.0 + 0.02 for ind in out.industry_exposure)

        by_sym = {s.symbol: s for s in out.signals}
        if mode == "equal":
            weights = {s.target_weight_pct for s in out.signals}
            assert len(weights) == 1
        elif mode == "inverse_vol":
            # Lowest vol (600104: 0.12) gets strictly larger weight than highest vol (600102: 0.45)
            assert by_sym["600104"].target_weight_pct > by_sym["600102"].target_weight_pct
        elif mode == "confidence":
            # Highest score (600101) >= lowest score (600102)
            assert by_sym["600101"].target_weight_pct >= by_sym["600102"].target_weight_pct


def test_regime_position_cap_and_correlation_warning() -> None:
    as_of = date(2026, 10, 16)
    rows = [
        _row("600201", sw_l1="银行", roe=25.0, pe_ttm=8.0, trend_r2=0.8),
        _row("600202", sw_l1="煤炭", roe=23.0, pe_ttm=9.0, trend_r2=0.75),
        _row("600203", sw_l1="家电", roe=21.0, pe_ttm=12.0, trend_r2=0.7),
    ]
    r_a = [0.01 * ((i % 5) - 2) for i in range(40)]
    r_b = [v * 1.1 + 0.0001 for v in r_a]  # corr ~ 1.0 >= 0.70
    r_c = [-v for v in r_a]  # corr ~ -1.0 < 0.70

    cfg = StrategyConfig(
        regime=RegimeOverlayRules(cold_max_pos=0.25, max_single_weight=0.15, max_holdings=5)
    )
    out = eng.evaluate_snapshot(
        rows,
        cfg,
        as_of=as_of,
        regime_state="冰点",
        regime_available=True,
        regime_duration_days=3,
        sentiment_pct=15.0,
        regime_as_of="2026-10-16",
        returns_60d_by_symbol={"600201": r_a, "600202": r_b, "600203": r_c},
        benchmark_industry_weights={"银行": 12.0},
    )
    assert out.regime.recommended_max_pos_pct == 25.0
    assert out.regime.allocated_pos_pct <= 25.0
    assert out.portfolio_vol_est_pct is not None and out.portfolio_vol_est_pct > 0
    assert out.concentration_hhi is not None and 0 < out.concentration_hhi <= 1.0

    pairs = {(p.symbol_a, p.symbol_b): p for p in out.correlation_pairs}
    ab = pairs.get(("600201", "600202")) or pairs.get(("600202", "600201"))
    ac = pairs.get(("600201", "600203")) or pairs.get(("600203", "600201"))
    assert ab is not None and ab.corr >= 0.99 and ab.warning is True
    assert ac is not None and ac.corr <= -0.99 and ac.warning is False


def test_backtest_is_oos_friction_plateau_and_audit() -> None:
    start = date(2025, 1, 2)
    dates = [start + timedelta(days=i) for i in range(90)]
    bench = {d: 3000.0 * (1.0005**i) for i, d in enumerate(dates)}

    # Stock A steady +0.2%/day, Stock B hits +10% limit-up on day 20 (entry skipped!)
    px_a = {d: 10.0 * (1.002**i) for i, d in enumerate(dates)}
    px_b = {}
    p_b = 10.0
    for i, d in enumerate(dates):
        if i == 20:
            p_b *= 1.10  # >= +9.5% on rebalance day 20 -> entry skipped!
        else:
            p_b *= 1.001
        px_b[d] = p_b
    px_c = {d: 10.0 * (1.0015**i) for i, d in enumerate(dates)}

    cands = {}
    for i in range(0, len(dates), 20):
        d = dates[i]
        cands[d] = [
            _row("600001", sw_l1="银行", roe=22.0, pe_ttm=12.0, trend_r2=0.8),
            _row("600002", sw_l1="电子", roe=26.0, pe_ttm=10.0, trend_r2=0.85),
            _row("600003", sw_l1="医药生物", roe=18.0, pe_ttm=16.0, trend_r2=0.65),
        ]

    regimes = {d: ("修复" if i >= 45 else "中性") for i, d in enumerate(dates)}
    cfg = StrategyConfig(
        factors=FactorRules(max_pe_ttm=25.0, min_roe=14.0, min_trend_r2=0.3),
        regime=RegimeOverlayRules(max_single_weight=0.35, max_industry_weight=0.35, max_holdings=5),
    )

    bt = eng.run_portfolio_backtest(
        dates,
        {"600001": px_a, "600002": px_b, "600003": px_c},
        bench,
        regimes,
        cands,
        cfg,
        benchmark="000300.SH",
        oos_ratio=0.33,
        rebalance_days=20,
        pit_verified=True,
    )
    assert bt.insufficient_sample is False
    assert bt.sample_count == 90
    assert bt.oos_from == dates[60].isoformat()
    assert len(bt.equity_curve) == 90
    assert sum(1 for p in bt.equity_curve if p.is_oos) == 30
    assert sum(1 for p in bt.equity_curve if not p.is_oos) == 60
    assert bt.cagr_pct.oos is not None and bt.cagr_pct.is_val is not None
    assert bt.turnover_annual is not None and bt.turnover_annual > 0
    assert "0.03%" in bt.cost_note and "0.05%" in bt.cost_note

    # Monthly return rows always have 12 month slots
    assert len(bt.monthly_returns) >= 1
    assert all(len(row.months) == 12 for row in bt.monthly_returns)

    # 3x3 Plateau
    assert len(bt.plateau) == 9
    current_cells = [c for c in bt.plateau if c.is_current]
    assert len(current_cells) == 1
    assert current_cells[0].sharpe_oos == bt.sharpe.oos

    # 5-item Audit
    audit_map = {a.key: a for a in bt.audit}
    assert set(audit_map) == {
        "pit_alignment",
        "is_oos_split",
        "survivorship_scd2",
        "a_share_friction",
        "sample_size",
    }
    assert all(a.passed for a in bt.audit)


def test_backtest_short_history_honesty() -> None:
    dates = [date(2026, 9, 1) + timedelta(days=i) for i in range(10)]
    bench = {d: 3000.0 for d in dates}
    bt = eng.run_portfolio_backtest(
        dates,
        {},
        bench,
        {},
        {},
        StrategyConfig(),
        benchmark="000300.SH",
        oos_ratio=0.33,
        rebalance_days=20,
        pit_verified=False,
    )
    assert bt.insufficient_sample is True
    assert bt.missing_reason
    assert bt.cagr_pct.oos is None
    assert bt.sharpe.oos is None
    assert bt.equity_curve == []
    audit_map = {a.key: a for a in bt.audit}
    assert audit_map["sample_size"].passed is False
    assert audit_map["pit_alignment"].passed is False


def test_company_red_flags_ocf_gate_and_stateful_watchlist_diff() -> None:
    as_of = date(2026, 10, 20)
    cfg = StrategyConfig(
        universe=UniverseRules(exclude_company_red_flags=True, min_avg_amount_yi=0.5),
        factors=FactorRules(max_pe_ttm=30.0, min_roe=14.0, min_ocf_to_net_profit=0.8),
        regime=RegimeOverlayRules(max_holdings=3, max_single_weight=0.35, max_industry_weight=0.6),
    )
    rows = [
        _row(
            "600001", name="优质一", sw_l1="食品饮料", roe=24.0, pe_ttm=14.0, ocf_to_net_profit=1.25
        ),
        _row(
            "600002", name="优质二", sw_l1="家用电器", roe=21.0, pe_ttm=15.0, ocf_to_net_profit=1.10
        ),
        _row("600003", name="优质三", sw_l1="电子", roe=19.0, pe_ttm=16.0, ocf_to_net_profit=0.95),
        _row(
            "600004",
            name="排名靠后",
            sw_l1="医药生物",
            roe=14.5,
            pe_ttm=28.0,
            ocf_to_net_profit=0.85,
        ),
        _row(
            "600005",
            name="高质押雷",
            sw_l1="化工",
            roe=22.0,
            pe_ttm=12.0,
            ocf_to_net_profit=1.2,
            pledge_ratio_pct=36.5,
        ),
        _row(
            "600006",
            name="非标审计雷",
            sw_l1="有色金属",
            roe=22.0,
            pe_ttm=12.0,
            ocf_to_net_profit=1.2,
            has_non_std_audit=True,
        ),
        _row(
            "600007",
            name="现金流差",
            sw_l1="计算机",
            roe=18.0,
            pe_ttm=15.0,
            ocf_to_net_profit=0.35,
        ),
    ]
    out = eng.evaluate_snapshot(
        rows,
        cfg,
        as_of=as_of,
        regime_state="修复",
        regime_available=True,
        regime_duration_days=5,
        sentiment_pct=45.0,
        regime_as_of="2026-10-20",
        returns_60d_by_symbol={},
        benchmark_industry_weights={},
        held_symbols=["600001", "600004", "600005", "600007"],
    )
    by_sym = {s.symbol: s for s in out.signals}
    assert out.watchlist_compared_count == 4
    assert out.exit_warning_count == 3
    # Active target holdings: 600001 (held -> add/hold), 600002 & 600003 (not held -> buy)
    assert by_sym["600001"].action in ("add", "hold")
    assert by_sym["600002"].action == "buy"
    assert by_sym["600003"].action == "buy"
    # Watchlist diff warnings: 600004 fell out of top-3 -> trim; 600005 & 600007 breached -> exit
    assert by_sym["600004"].action == "trim"
    assert by_sym["600004"].target_weight_pct == 0.0
    assert by_sym["600005"].action == "exit"
    assert "质押" in by_sym["600005"].reason
    assert by_sym["600007"].action == "exit"
    assert "净现比" in by_sym["600007"].reason
    # Non-held red-flag 600006 excluded completely
    assert "600006" not in by_sym
    # Industry exposure only counts active target holdings (3 stocks), not 0%-weight exits
    assert sum(e.count for e in out.industry_exposure) == 3


def test_full_market_5000_stocks_evaluate_performance() -> None:
    import time

    as_of = date(2026, 10, 20)
    industries = ("食品饮料", "家用电器", "电子", "医药生物", "有色金属", "基础化工", "电力设备")
    rows = [
        _row(
            f"{600000 + i}",
            name=f"标的{i}",
            sw_l1=industries[i % len(industries)],
            pe_ttm=8.0 + (i % 55),
            roe=5.0 + (i % 25),
            ocf_to_net_profit=0.4 + (i % 12) * 0.1,
            avg_amount_yi=0.3 + (i % 20) * 0.2,
            trend_r2=0.1 + (i % 9) * 0.08,
        )
        for i in range(5000)
    ]
    cfg = eng.STRATEGY_TEMPLATES[0].config
    t0 = time.perf_counter()
    out = eng.evaluate_snapshot(
        rows,
        cfg,
        as_of=as_of,
        regime_state="修复",
        regime_available=True,
        regime_duration_days=4,
        sentiment_pct=42.0,
        regime_as_of="2026-10-20",
        returns_60d_by_symbol={},
        benchmark_industry_weights={},
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert out.data_available is True
    assert len(out.signals) == cfg.regime.max_holdings
    assert elapsed_ms < 250.0, f"5000-stock pure evaluate took {elapsed_ms:.1f}ms (too slow)"
