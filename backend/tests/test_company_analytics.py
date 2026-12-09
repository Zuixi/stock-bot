"""Unit tests for investment-banking company analytics & API router registration."""

from __future__ import annotations

from datetime import date

import pytest

from app.api.v1 import router as api_v1_router
from app.schemas.company import PeerMetricOut
from app.services import company_analytics as ca


def _bundle(
    period: date,
    *,
    rev: float,
    np: float,
    deduct: float | None = None,
    ocf: float = 0.0,
    icf: float = 0.0,
    sale_cash: float | None = None,
    ta: float = 1000e8,
    eq: float = 400e8,
    cash: float = 200e8,
    st_b: float = 150e8,
    st_n: float = 50e8,
    lt_b: float = 100e8,
    bond: float = 20e8,
    rev_cnt: int = 0,
) -> ca.PeriodBundle:
    q = ca.quarter_of(period)
    rt = {1: "Q1", 2: "H1", 3: "Q3", 4: "FY"}[q]
    return ca.PeriodBundle(
        period=period,
        report_type=rt,
        ann_date=period,
        revision_count=rev_cnt,
        inc={
            "revenue": rev,
            "operate_cost": rev * 0.75,
            "operate_profit": np * 1.15,
            "total_profit": np * 1.15,
            "n_income": np,
            "n_income_attr_p": np,
            "deduct_n_income": deduct if deduct is not None else np,
            "rd_exp": rev * 0.03,
            "fin_exp": 10e8,
            "basic_eps": round(np / 10e8, 4),
        },
        bal={
            "total_assets": ta,
            "total_liab": ta - eq,
            "total_hldr_eqy_exc_min_int": eq,
            "total_hldr_eqy_inc_min_int": eq + 10e8,
            "money_cap": cash,
            "accounts_receiv": 40e8,
            "inventories": 120e8,
            "fix_assets": 450e8,
            "intan_assets": 30e8,
            "st_borrow": st_b,
            "st_note_payable": st_n,
            "lt_borrow": lt_b,
            "bond_payable": bond,
        },
        cf={
            "n_cashflow_act": ocf,
            "n_cashflow_inv_act": icf,
            "n_cashflow_fin_act": -20e8,
            "c_cash_equ_end_period": cash,
            "c_recp_from_release_sale_sg": sale_cash if sale_cash is not None else rev * 1.02,
        },
    )


def _sample_bundles() -> list[ca.PeriodBundle]:
    return [
        _bundle(date(2023, 3, 31), rev=100e8, np=10e8, ocf=12e8, icf=-4e8),
        _bundle(date(2023, 6, 30), rev=220e8, np=25e8, ocf=30e8, icf=-8e8),
        _bundle(date(2023, 9, 30), rev=360e8, np=45e8, ocf=52e8, icf=-12e8),
        _bundle(date(2023, 12, 31), rev=500e8, np=65e8, ocf=80e8, icf=-20e8),
        _bundle(date(2024, 3, 31), rev=120e8, np=15e8, ocf=18e8, icf=-5e8),
        _bundle(date(2024, 6, 30), rev=260e8, np=35e8, ocf=42e8, icf=-10e8),
        _bundle(date(2024, 9, 30), rev=420e8, np=60e8, ocf=72e8, icf=-15e8, rev_cnt=1),
    ]


def test_standalone_quarter_and_ttm_deaccumulation() -> None:
    bundles = _sample_bundles()
    cols_q, inc_q, _, cf_q = ca.build_statement_matrix(bundles, "q", 8)
    assert [c.label for c in cols_q] == ["23Q1", "23Q2", "23Q3", "23Q4", "24Q1", "24Q2", "24Q3"]
    assert cols_q[-1].revision_count == 1
    rev_row = next(r for r in inc_q if r.key == "revenue")
    # 23Q1=100, 23Q2=220-100=120, 23Q3=360-220=140, 23Q4=500-360=140, 24Q1=120, 24Q2=140, 24Q3=160
    assert rev_row.values == [100.0, 120.0, 140.0, 140.0, 120.0, 140.0, 160.0]

    # Approx FCF = OCF + ICF
    fcf_row = next(r for r in cf_q if r.key == "approx_fcf")
    assert fcf_row.values[0] == 8.0  # 12 + (-4)
    assert fcf_row.values[-1] == 25.0  # (72-42) + (-15 - (-10)) = 30 - 5

    # TTM for 24Q3: 420 + 500 - 360 = 560
    _, inc_ttm, _, _ = ca.build_statement_matrix(bundles, "ttm", 8)
    rev_ttm = next(r for r in inc_ttm if r.key == "revenue")
    assert rev_ttm.values[-1] == 560.0

    # FY only returns Q4 periods
    cols_fy, inc_fy, _, _ = ca.build_statement_matrix(bundles, "fy", 8)
    assert [c.label for c in cols_fy] == ["2023"]
    assert next(r for r in inc_fy if r.key == "revenue").values == [500.0]


def test_enterprise_value_and_dupont() -> None:
    bundles = _sample_bundles()
    ttm = ca.compute_latest_ttm_flows(bundles)
    ev = ca.compute_enterprise_value(
        total_mv_wan=10_000_000.0,  # 1000 亿
        total_share_wan=100_000.0,  # 10 亿股
        float_share_wan=80_000.0,
        free_share_wan=50_000.0,
        dv_ratio=2.5,
        buyback_12m_yuan=10e8,  # 10 亿 → 1.0% yield
        latest_bal=bundles[-1].bal,
        ttm_flows=ttm,
    )
    # short_debt = 150 + 50 = 200, long_debt = 100 + 20 = 120, total_debt = 320
    # cash = 200, minority = 10 → EV = 1000 + 320 + 10 - 200 = 1130
    assert ev.market_cap_yi == 1000.0
    assert ev.short_debt_yi == 200.0
    assert ev.long_debt_yi == 120.0
    assert ev.interest_debt_yi == 320.0
    assert ev.net_debt_yi == 120.0
    assert ev.ev_yi == 1130.0
    assert ev.cash_to_short_debt == 1.0
    assert ev.free_float_pct == 50.0
    assert ev.buyback_yield_pct == 1.0
    assert ev.total_shareholder_yield_pct == 3.5

    dupont = ca.compute_dupont(bundles)
    assert [d.period for d in dupont] == ["2023", "TTM"]
    assert dupont[0].roe == pytest.approx(16.25, rel=1e-2)
    assert dupont[0].equity_multiplier == 2.5


def test_red_flags_triggers_and_passes() -> None:
    # Tight short-debt coverage, double-high cash/debt, weak OCF, unlock & discount
    risky = _bundle(
        date(2024, 12, 31),
        rev=400e8,
        np=50e8,
        deduct=20e8,  # 40% < 50% high
        ocf=15e8,  # 0.30x < 0.5 high
        icf=-10e8,
        sale_cash=300e8,  # 0.75x < 0.8 high
        ta=1000e8,
        cash=200e8,  # 20% >= 18%
        st_b=250e8,
        st_n=50e8,  # short_debt = 300 → cash/short = 0.67 < 0.8 high
        lt_b=100e8,
        bond=0.0,  # total_debt = 400 (40% >= 30%) → double high!
    )
    ttm = ca.compute_latest_ttm_flows([risky])
    ev = ca.compute_enterprise_value(
        total_mv_wan=5_000_000.0,
        total_share_wan=None,
        float_share_wan=None,
        free_share_wan=None,
        dv_ratio=None,
        buyback_12m_yuan=None,
        latest_bal=risky.bal,
        ttm_flows=ttm,
    )
    eq = ca.compute_earnings_quality([risky], ttm)
    flags = ca.evaluate_red_flags(
        ev=ev,
        eq=eq,
        latest_bal=risky.bal,
        revision_periods=[date(2024, 9, 30)],
        upcoming_floats_90d_ratio=6.2,
        block_trade_90d_discount_pct=-8.5,
        block_trade_90d_amount_yi=3.2,
    )
    by_key = {f.key: f for f in flags}
    assert by_key["cash_short_debt"].level == "high"
    assert by_key["cash_debt_double_high"].level == "high"
    assert by_key["ocf_to_net_profit"].level == "high"
    assert by_key["cash_to_revenue"].level == "high"
    assert by_key["deduct_ratio"].level == "high"
    assert by_key["report_revisions"].level == "medium"
    assert by_key["upcoming_floats_90d"].level == "high"
    assert by_key["block_trade_discount"].level == "high"
    # High flags sorted first
    assert flags[0].level == "high"


def test_peer_benchmarks_excludes_self_from_median() -> None:
    peers = [
        PeerMetricOut(
            symbol="002714",
            exchange="Shenzen_Stocks",
            name="牧原股份",
            is_self=True,
            pe_ttm=14.0,
            pb=3.0,
            roe=22.0,
        ),
        PeerMetricOut(
            symbol="300498",
            exchange="Shenzen_Stocks",
            name="温氏股份",
            pe_ttm=16.0,
            pb=2.5,
            roe=18.0,
        ),
        PeerMetricOut(
            symbol="000876", exchange="Shenzen_Stocks", name="新希望", pe_ttm=24.0, pb=2.0, roe=8.0
        ),
    ]
    bm = ca.build_peer_benchmarks(industry_code="801017", industry_name="生猪养殖", peers=peers)
    assert bm.peer_count == 2
    assert bm.median_pe_ttm == 20.0
    assert bm.pe_premium_pct == -30.0  # (14/20 - 1) * 100
    assert bm.median_pb == 2.25


def test_companies_routes_mounted_on_api_v1() -> None:
    paths = {getattr(r, "path", "") for r in api_v1_router.routes}
    assert "/api/v1/companies/screener" in paths
    assert "/api/v1/companies/compare" in paths
    assert "/api/v1/companies/{symbol}/analysis" in paths
    assert "/api/v1/companies/{symbol}/statements" in paths
    assert "/api/v1/companies/{symbol}/sync-dossier" in paths


def test_phase2_red_flags_pledge_audit_goodwill() -> None:
    from app.schemas.company import AuditOpinionItemOut

    corp = _bundle(
        date(2025, 12, 31),
        rev=100e8,
        np=15e8,
        deduct=14e8,
        ocf=18e8,
        sale_cash=105e8,
        ta=200e8,
        eq=100e8,
        cash=30e8,
        st_b=10e8,
        st_n=0.0,
        lt_b=10e8,
        bond=0.0,
    )
    ttm = ca.compute_latest_ttm_flows([corp])
    ev = ca.compute_enterprise_value(
        total_mv_wan=3_000_000.0,
        total_share_wan=None,
        float_share_wan=None,
        free_share_wan=None,
        dv_ratio=2.0,
        buyback_12m_yuan=None,
        latest_bal=corp.bal,
        ttm_flows=ttm,
    )
    eq = ca.compute_earnings_quality([corp], ttm)
    flags = ca.evaluate_red_flags(
        ev=ev,
        eq=eq,
        latest_bal=corp.bal,
        revision_periods=[],
        upcoming_floats_90d_ratio=0.0,
        block_trade_90d_discount_pct=None,
        block_trade_90d_amount_yi=None,
        is_financial=False,
        pledge_ratio_pct=35.5,
        audits=[
            AuditOpinionItemOut(
                end_date=date(2025, 12, 31),
                audit_result="保留意见",
                audit_agency="B事务所",
            ),
            AuditOpinionItemOut(
                end_date=date(2024, 12, 31),
                audit_result="标准无保留意见",
                audit_agency="A事务所",
            ),
        ],
        goodwill_yi=36.0,
    )
    by_key = {f.key: f for f in flags}
    assert by_key["equity_pledge"].level == "high"
    assert by_key["audit_opinion"].level == "high"
    assert by_key["goodwill_ratio"].level == "high"

    # Low pledge, clean audits with agency switch -> medium, modest goodwill -> pass
    flags2 = ca.evaluate_red_flags(
        ev=ev,
        eq=eq,
        latest_bal=corp.bal,
        revision_periods=[],
        upcoming_floats_90d_ratio=0.0,
        block_trade_90d_discount_pct=None,
        block_trade_90d_amount_yi=None,
        is_financial=False,
        pledge_ratio_pct=2.0,
        audits=[
            AuditOpinionItemOut(
                end_date=date(2025, 12, 31),
                audit_result="标准无保留意见",
                audit_agency="B事务所",
            ),
            AuditOpinionItemOut(
                end_date=date(2024, 12, 31),
                audit_result="标准无保留意见",
                audit_agency="A事务所",
            ),
        ],
        goodwill_yi=5.0,
    )
    by_key2 = {f.key: f for f in flags2}
    assert by_key2["equity_pledge"].level == "pass"
    assert by_key2["audit_opinion"].level == "medium"
    assert by_key2["goodwill_ratio"].level == "pass"

    # Screener Phase 2 red-flag alignment (pledge & non-standard audit)
    assert ca.count_screener_red_flags(
        is_financial=True,
        ocf_to_net_profit=0.1,
        debt_to_asset=92.0,
        upcoming_float_90d_ratio=0.0,
        pledge_ratio_pct=32.0,
        has_non_std_audit=True,
    ) == (2, 0)
    assert ca.count_screener_red_flags(
        is_financial=True,
        ocf_to_net_profit=0.1,
        debt_to_asset=92.0,
        upcoming_float_90d_ratio=0.0,
        pledge_ratio_pct=18.0,
        has_non_std_audit=False,
    ) == (0, 1)


@pytest.mark.asyncio
async def test_rate_limited_provider_overlaps_network_io() -> None:
    import asyncio
    import time

    from app.core.providers.rate_limited import RateLimitedSyncProvider

    class _FastProvider(RateLimitedSyncProvider):
        request_interval = 0.02

    p = _FastProvider()

    def _slow_io(x: int) -> int:
        time.sleep(0.12)
        return x * 2

    t0 = time.monotonic()
    res = await asyncio.gather(*(p.invoke_async("demo", _slow_io, i) for i in range(3)))
    elapsed = time.monotonic() - t0
    assert res == [0, 2, 4]
    # Serialized lock-across-IO would take >= 0.36s; lock-free IO finishes in ~0.16s
    assert elapsed < 0.28, f"Expected overlapped I/O (<0.28s), took {elapsed:.3f}s"


def test_financial_sector_exempts_industrial_debt_red_flags() -> None:
    assert ca.is_financial_sector("银行") is True
    assert ca.is_financial_sector("非银金融") is True
    assert ca.is_financial_sector("农林牧渔") is False

    # Screener exemption: bank with 92% debt_to_asset and 0.2 ocf/np has 0 industrial flags
    assert ca.count_screener_red_flags(
        is_financial=True,
        ocf_to_net_profit=0.2,
        debt_to_asset=92.0,
        upcoming_float_90d_ratio=0.0,
    ) == (0, 0)
    # Non-financial with same numbers triggers 2 high red flags
    assert ca.count_screener_red_flags(
        is_financial=False,
        ocf_to_net_profit=0.2,
        debt_to_asset=92.0,
        upcoming_float_90d_ratio=0.0,
    ) == (2, 0)
    # Universal unlock red flag STILL triggers for financial sector
    assert ca.count_screener_red_flags(
        is_financial=True,
        ocf_to_net_profit=0.2,
        debt_to_asset=92.0,
        upcoming_float_90d_ratio=6.0,
    ) == (1, 0)

    # Full red-flag panel for a bank exempts cash/short-debt & double-high & OCF/NP
    bank = _bundle(
        date(2024, 12, 31),
        rev=800e8,
        np=300e8,
        deduct=295e8,
        ocf=50e8,
        sale_cash=400e8,
        ta=40000e8,
        eq=3500e8,
        cash=8000e8,
        st_b=15000e8,
        st_n=0.0,
        lt_b=5000e8,
        bond=0.0,
    )
    ttm = ca.compute_latest_ttm_flows([bank])
    ev = ca.compute_enterprise_value(
        total_mv_wan=200_000_000.0,
        total_share_wan=None,
        float_share_wan=None,
        free_share_wan=None,
        dv_ratio=4.5,
        buyback_12m_yuan=None,
        latest_bal=bank.bal,
        ttm_flows=ttm,
    )
    eq = ca.compute_earnings_quality([bank], ttm)
    flags = ca.evaluate_red_flags(
        ev=ev,
        eq=eq,
        latest_bal=bank.bal,
        revision_periods=[],
        upcoming_floats_90d_ratio=0.0,
        block_trade_90d_discount_pct=None,
        block_trade_90d_amount_yi=None,
        is_financial=True,
    )
    keys = {f.key for f in flags}
    assert "financial_sector_caliber" in keys
    assert "cash_short_debt" not in keys
    assert "cash_debt_double_high" not in keys
    assert "ocf_to_net_profit" not in keys
    assert all(f.level == "pass" for f in flags)


@pytest.mark.asyncio
async def test_industry_workbench_rejects_non_industry_scope_market() -> None:
    from app.services import industry_knowledge_service as ks
    from app.services import industry_metric_service as ims
    from app.services import securities_service as ss

    # Unified metrics read surface still resolves market scope
    assert ims._require_scope("market").key == "market"
    assert ims._require_industry("pig").key == "pig"

    # Industry workbench helpers MUST reject non-industry scope 'market' (-> 404 in API)
    with pytest.raises(ims.UnknownIndustryError):
        ims._require_industry("market")
    with pytest.raises(ims.UnknownIndustryError):
        ss._require_industry("market")
    with pytest.raises(ims.UnknownIndustryError):
        await ks.get_industry_knowledge(None, "market")  # type: ignore[arg-type]
