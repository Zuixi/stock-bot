"""Company-level investment research aggregation service (Phase 1 + Phase 2 dossier)."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import desc, func, select

from app.config import settings
from app.core.redis import CacheClient
from app.models.company_dossier import (
    CompanyAuditOpinion,
    CompanyDividend,
    CompanyDossierSyncState,
    CompanyEarningsEvent,
    CompanyExecutive,
    CompanyHolderNumber,
    CompanyHolderTrade,
    CompanyMainBusiness,
    CompanyPledgeStat,
    CompanyTopHolder,
)
from app.models.daily_basic import DailyBasicIndicator as Dbi
from app.models.financial import (
    BalanceSheetFacts,
    CashFlowStatementFacts,
    FinancialMetric,
    FinancialReportRevision,
    FinancialReportVersion,
    IncomeStatementFacts,
)
from app.models.industry_research import IndustryMetric
from app.models.market_data import BlockTrade, ShareFloat, StockRepurchase
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.models.sw_industry import SwIndustryClass as SwCls
from app.models.sw_industry import SwIndustryMember as SwMem
from app.repositories import daily_basic_repo, financial_repo
from app.repositories.market_data_repo import ts_code_candidates
from app.schemas.company import (
    AuditOpinionItemOut,
    CompanyAnalysisOut,
    CompanyCompareResponseOut,
    CompanyDossierOut,
    CompanyScreenerItemOut,
    CompanyScreenerResponseOut,
    CompanyStatementsMatrixOut,
    DividendItemOut,
    EarningsEventItemOut,
    ExecutiveItemOut,
    HolderNumberPointOut,
    HolderTradeItemOut,
    IndustryKpiItemOut,
    MainBusinessItemOut,
    MarginHistoryPointOut,
    PeerMetricOut,
    PledgeStatItemOut,
    StatementBasis,
    TopHolderItemOut,
    UpcomingFloatOut,
)
from app.schemas.stock import SwChainNode
from app.services import company_analytics as ca
from app.services import industry_registry as ireg
from app.services.universe_ingest import Sess, to_float

logger = logging.getLogger(__name__)

_INC_COLS = (
    "revenue",
    "operate_cost",
    "operate_profit",
    "total_profit",
    "n_income",
    "n_income_attr_p",
    "deduct_n_income",
    "sell_exp",
    "admin_exp",
    "fin_exp",
    "rd_exp",
    "basic_eps",
    "diluted_eps",
)
_BAL_COLS = (
    "total_assets",
    "total_liab",
    "total_hldr_eqy_exc_min_int",
    "total_hldr_eqy_inc_min_int",
    "money_cap",
    "accounts_receiv",
    "inventories",
    "fix_assets",
    "intan_assets",
    "st_borrow",
    "lt_borrow",
    "st_note_payable",
    "bond_payable",
)
_CF_COLS = (
    "n_cashflow_act",
    "n_cashflow_inv_act",
    "n_cashflow_fin_act",
    "c_cash_equ_end_period",
    "c_recp_from_release_sale_sg",
)
_PEER_METRIC_KEYS = (
    "roe",
    "gross_margin",
    "net_margin",
    "revenue_yoy",
    "profit_yoy",
    "ocf_to_net_profit",
)


def _sw_workbench_map() -> dict[str, str]:
    out: dict[str, str] = {}
    for cfg in ireg.get_industry_scopes():
        for code in cfg.sw_l3_codes:
            out[code] = cfg.key
    return out


async def _resolve_stock_by_symbol(db: Sess, symbol: str, exchange: str | None = None) -> Stock:
    sym = symbol.strip().upper().split(".")[0]
    q = select(Stock).where(Stock.symbol == sym)
    if exchange:
        q = q.where(Stock.exchange == exchange)
    stock = (await db.execute(q.limit(1))).scalar_one_or_none()
    if stock is None:
        raise LookupError(f"Stock not found: {symbol}")
    return stock


async def _load_period_bundles(
    db: Sess, stock_id: int, *, limit: int = 24
) -> tuple[list[ca.PeriodBundle], list[date]]:
    versions = list(reversed(await financial_repo.list_report_versions(db, stock_id, limit=limit)))
    if not versions:
        return [], []
    ver_ids = [v.id for v in versions]
    inc_rows = (
        (
            await db.execute(
                select(IncomeStatementFacts).where(
                    IncomeStatementFacts.report_version_id.in_(ver_ids)
                )
            )
        )
        .scalars()
        .all()
    )
    bal_rows = (
        (
            await db.execute(
                select(BalanceSheetFacts).where(BalanceSheetFacts.report_version_id.in_(ver_ids))
            )
        )
        .scalars()
        .all()
    )
    cf_rows = (
        (
            await db.execute(
                select(CashFlowStatementFacts).where(
                    CashFlowStatementFacts.report_version_id.in_(ver_ids)
                )
            )
        )
        .scalars()
        .all()
    )
    rev_rows = (
        await db.execute(
            select(FinancialReportRevision.end_date, func.count().label("cnt"))
            .where(FinancialReportRevision.stock_id == stock_id)
            .group_by(FinancialReportRevision.end_date)
        )
    ).all()
    rev_map: dict[date, int] = {r[0]: int(r[1]) for r in rev_rows}
    inc_map = {r.report_version_id: r for r in inc_rows}
    bal_map = {r.report_version_id: r for r in bal_rows}
    cf_map = {r.report_version_id: r for r in cf_rows}

    # Deduplicate by end_date (keep latest version per period)
    by_period: dict[date, ca.PeriodBundle] = {}
    for v in versions:
        by_period[v.end_date] = ca.PeriodBundle(
            period=v.end_date,
            report_type=v.report_type,
            ann_date=v.ann_date,
            revision_count=rev_map.get(v.end_date, 0),
            inc=ca.extract_row_dict(inc_map.get(v.id), _INC_COLS),
            bal=ca.extract_row_dict(bal_map.get(v.id), _BAL_COLS),
            cf=ca.extract_row_dict(cf_map.get(v.id), _CF_COLS),
        )
    ordered = [by_period[d] for d in sorted(by_period)]
    rev_dates = sorted((d for d, cnt in rev_map.items() if cnt > 0), reverse=True)
    return ordered, rev_dates


async def _load_peer_metrics(
    db: Sess, stocks: list[Stock], self_symbol: str | None = None
) -> list[PeerMetricOut]:
    if not stocks:
        return []
    stock_ids = [s.id for s in stocks]
    # Latest daily_basic per stock
    dbi_q = (
        select(Dbi)
        .where(Dbi.stock_id.in_(stock_ids))
        .distinct(Dbi.stock_id)
        .order_by(Dbi.stock_id, desc(Dbi.trade_date))
    )
    dbi_map = {r.stock_id: r for r in (await db.execute(dbi_q)).scalars().all()}

    # Latest daily quote per stock
    dq_q = (
        select(DailyQuote)
        .where(DailyQuote.stock_id.in_(stock_ids))
        .distinct(DailyQuote.stock_id)
        .order_by(DailyQuote.stock_id, desc(DailyQuote.trade_date))
    )
    dq_map = {r.stock_id: r for r in (await db.execute(dq_q)).scalars().all()}

    # Latest report version per stock
    ver_q = (
        select(FinancialReportVersion)
        .where(FinancialReportVersion.stock_id.in_(stock_ids))
        .distinct(FinancialReportVersion.stock_id)
        .order_by(FinancialReportVersion.stock_id, desc(FinancialReportVersion.end_date))
    )
    ver_rows = (await db.execute(ver_q)).scalars().all()
    ver_by_stock = {v.stock_id: v.id for v in ver_rows}
    ver_ids = list(ver_by_stock.values())

    fm_map: dict[tuple[int, str], float | None] = {}
    bal_map: dict[int, BalanceSheetFacts] = {}
    if ver_ids:
        fm_rows = (
            (
                await db.execute(
                    select(FinancialMetric).where(
                        FinancialMetric.report_version_id.in_(ver_ids),
                        FinancialMetric.metric_key.in_(_PEER_METRIC_KEYS),
                    )
                )
            )
            .scalars()
            .all()
        )
        for fm in fm_rows:
            fm_map[(fm.stock_id, fm.metric_key)] = to_float(fm.value)
        bal_rows = (
            (
                await db.execute(
                    select(BalanceSheetFacts).where(
                        BalanceSheetFacts.report_version_id.in_(ver_ids)
                    )
                )
            )
            .scalars()
            .all()
        )
        ver_to_stock = {vid: sid for sid, vid in ver_by_stock.items()}
        for b in bal_rows:
            if (sid := ver_to_stock.get(b.report_version_id)) is not None:
                bal_map[sid] = b

    out: list[PeerMetricOut] = []
    for s in stocks:
        dbi = dbi_map.get(s.id)
        dq = dq_map.get(s.id)
        bal = bal_map.get(s.id)
        mcap_yi = (
            round(float(dbi.total_mv) / 1e4, 2) if (dbi and dbi.total_mv is not None) else None
        )
        ev_yi: float | None = None
        if mcap_yi is not None and bal is not None:
            bdict = ca.extract_row_dict(bal, _BAL_COLS)
            ev_obj = ca.compute_enterprise_value(
                total_mv_wan=float(dbi.total_mv) if dbi and dbi.total_mv is not None else None,
                total_share_wan=None,
                float_share_wan=None,
                free_share_wan=None,
                dv_ratio=None,
                buyback_12m_yuan=None,
                latest_bal=bdict,
                ttm_flows={},
            )
            ev_yi = ev_obj.ev_yi
        out.append(
            PeerMetricOut(
                symbol=s.symbol,
                exchange=s.exchange,
                name=s.name,
                is_self=(self_symbol is not None and s.symbol == self_symbol),
                latest_price=to_float(dq.close) if dq else (to_float(dbi.close) if dbi else None),
                change_percent=to_float(dq.pct_chg) if dq else None,
                market_cap_yi=mcap_yi,
                ev_yi=ev_yi,
                pe_ttm=round(float(dbi.pe_ttm), 2) if (dbi and dbi.pe_ttm is not None) else None,
                pb=round(float(dbi.pb), 2) if (dbi and dbi.pb is not None) else None,
                ps_ttm=round(float(dbi.ps_ttm), 2) if (dbi and dbi.ps_ttm is not None) else None,
                roe=fm_map.get((s.id, "roe")),
                gross_margin=fm_map.get((s.id, "gross_margin")),
                net_margin=fm_map.get((s.id, "net_margin")),
                revenue_yoy=fm_map.get((s.id, "revenue_yoy")),
                profit_yoy=fm_map.get((s.id, "profit_yoy")),
                ocf_to_net_profit=fm_map.get((s.id, "ocf_to_net_profit")),
            )
        )
    out.sort(key=lambda p: (not p.is_self, -(p.market_cap_yi or 0.0)))
    return out


async def _load_sw_peers(
    db: Sess, sw_l3_code: str | None, self_stock: Stock, *, limit: int = 12
) -> list[Stock]:
    if not sw_l3_code:
        return [self_stock]
    sym_rows = (
        (await db.execute(select(SwMem.symbol).where(SwMem.industry_code == sw_l3_code)))
        .scalars()
        .all()
    )
    symbols = list({*sym_rows, self_stock.symbol})
    stocks = (await db.execute(select(Stock).where(Stock.symbol.in_(symbols)))).scalars().all()
    if len(stocks) <= limit:
        return list(stocks)
    # Pick top by latest total_mv + always keep self_stock
    sids = [s.id for s in stocks]
    mv_q = (
        select(Dbi.stock_id, Dbi.total_mv)
        .where(Dbi.stock_id.in_(sids))
        .distinct(Dbi.stock_id)
        .order_by(Dbi.stock_id, desc(Dbi.trade_date))
    )
    mv_map = {r[0]: float(r[1] or 0) for r in (await db.execute(mv_q)).all()}
    ranked = sorted(
        stocks,
        key=lambda s: (s.id != self_stock.id, -mv_map.get(s.id, 0.0)),
    )
    return ranked[:limit]


async def _load_gm_history(
    db: Sess, self_stock_id: int, peer_stock_ids: list[int]
) -> list[MarginHistoryPointOut]:
    all_ids = list({self_stock_id, *peer_stock_ids})
    if not all_ids:
        return []
    q = (
        select(FinancialMetric.stock_id, FinancialReportVersion.end_date, FinancialMetric.value)
        .join(
            FinancialReportVersion, FinancialMetric.report_version_id == FinancialReportVersion.id
        )
        .where(
            FinancialMetric.stock_id.in_(all_ids),
            FinancialMetric.metric_key == "gross_margin",
            FinancialMetric.value.is_not(None),
        )
        .order_by(FinancialReportVersion.end_date.asc())
    )
    rows = (await db.execute(q)).all()
    self_by_yr: dict[int, float] = {}
    peers_by_yr: dict[int, list[float]] = {}
    for sid, end_d, val in rows:
        if end_d.month != 12:
            continue
        fv = float(val)
        if sid == self_stock_id:
            self_by_yr[end_d.year] = fv
        else:
            peers_by_yr.setdefault(end_d.year, []).append(fv)

    years = sorted(set(self_by_yr) | set(peers_by_yr))[-5:]
    out: list[MarginHistoryPointOut] = []
    for yr in years:
        sv = self_by_yr.get(yr)
        pmed = ca.median_or_none(peers_by_yr.get(yr, []))
        out.append(
            MarginHistoryPointOut(
                period=str(yr),
                self_gross_margin=round(sv, 2) if sv is not None else None,
                peer_median_gross_margin=round(pmed, 2) if pmed is not None else None,
            )
        )
    return out


async def _load_industry_kpis(
    db: Sess, stock_id: int, sw_l3_code: str | None
) -> tuple[str | None, str | None, list[IndustryKpiItemOut]]:
    industry_scopes = {cfg.key: cfg for cfg in ireg.get_industry_scopes()}
    wb_key = _sw_workbench_map().get(sw_l3_code or "")
    if wb_key not in industry_scopes:
        wb_key = None
    if not industry_scopes:
        return None, None, []
    q = (
        select(IndustryMetric)
        .where(
            IndustryMetric.stock_id == stock_id,
            IndustryMetric.industry_key.in_(tuple(industry_scopes)),
        )
        .distinct(IndustryMetric.industry_key, IndustryMetric.metric_key)
        .order_by(
            IndustryMetric.industry_key,
            IndustryMetric.metric_key,
            desc(IndustryMetric.period),
        )
    )
    rows = (await db.execute(q)).scalars().all()
    if wb_key is None and rows:
        wb_key = rows[0].industry_key
    wb_name = industry_scopes[wb_key].name if wb_key and wb_key in industry_scopes else None
    if not rows:
        return wb_key, wb_name, []
    items: list[IndustryKpiItemOut] = []
    for r in rows:
        cfg = industry_scopes.get(r.industry_key)
        mdef = cfg.metric(r.metric_key) if cfg else None
        items.append(
            IndustryKpiItemOut(
                industry_key=r.industry_key,
                metric_key=r.metric_key,
                label=mdef.name if mdef else r.metric_key,
                value=to_float(r.value),
                unit=r.unit or (mdef.unit if mdef else None),
                period=r.period,
                source=r.source,
                source_tier=r.source_tier,
            )
        )
    return wb_key, wb_name, items


def _build_main_bz_items(rows: list[CompanyMainBusiness]) -> list[MainBusinessItemOut]:
    total_sales = sum(r.bz_sales for r in rows if r.bz_sales is not None and r.bz_sales > 0)
    out: list[MainBusinessItemOut] = []
    for r in sorted(rows, key=lambda x: x.bz_sales or 0.0, reverse=True):
        sales = r.bz_sales
        profit = r.bz_profit
        cost = r.bz_cost
        gm: float | None = None
        if sales and sales > 0:
            if profit is not None:
                gm = round((profit / sales) * 100.0, 2)
            elif cost is not None:
                gm = round(((sales - cost) / sales) * 100.0, 2)
        share = round((sales / total_sales) * 100.0, 2) if (sales and total_sales > 0) else None
        out.append(
            MainBusinessItemOut(
                bz_item=r.bz_item,
                bz_sales_yi=round(sales / 1e8, 2) if sales is not None else None,
                bz_profit_yi=round(profit / 1e8, 2) if profit is not None else None,
                bz_cost_yi=round(cost / 1e8, 2) if cost is not None else None,
                revenue_share_pct=share,
                gross_margin_pct=gm,
            )
        )
    return out


async def _load_company_dossier(db: Sess, stock_id: int) -> CompanyDossierOut:
    state = await db.get(CompanyDossierSyncState, stock_id)

    bz_rows = (
        (
            await db.execute(
                select(CompanyMainBusiness)
                .where(CompanyMainBusiness.stock_id == stock_id)
                .order_by(desc(CompanyMainBusiness.end_date))
            )
        )
        .scalars()
        .all()
    )
    latest_bz_date = bz_rows[0].end_date if bz_rows else None
    bz_latest = [r for r in bz_rows if r.end_date == latest_bz_date]
    bz_products = _build_main_bz_items([r for r in bz_latest if r.bz_type == "P"])
    bz_regions = _build_main_bz_items([r for r in bz_latest if r.bz_type == "D"])

    exec_rows = (
        (
            await db.execute(
                select(CompanyExecutive)
                .where(CompanyExecutive.stock_id == stock_id)
                .order_by(
                    CompanyExecutive.end_date.is_not(None),
                    desc(CompanyExecutive.reward_wan).nulls_last(),
                    desc(CompanyExecutive.hold_vol).nulls_last(),
                    CompanyExecutive.name,
                )
                .limit(24)
            )
        )
        .scalars()
        .all()
    )
    executives = [
        ExecutiveItemOut(
            name=e.name,
            title=e.title,
            lev=e.lev,
            gender=e.gender,
            edu=e.edu,
            begin_date=e.begin_date,
            end_date=e.end_date,
            reward_wan=round(e.reward_wan, 2) if e.reward_wan is not None else None,
            hold_vol_wan=round(e.hold_vol / 1e4, 2) if e.hold_vol is not None else None,
        )
        for e in exec_rows
    ]

    div_rows = (
        (
            await db.execute(
                select(CompanyDividend)
                .where(CompanyDividend.stock_id == stock_id)
                .order_by(
                    desc(CompanyDividend.end_date), desc(CompanyDividend.ann_date).nulls_last()
                )
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    dividends = [
        DividendItemOut(
            end_date=d.end_date,
            ann_date=d.ann_date,
            div_proc=d.div_proc,
            cash_div_tax=round(d.cash_div_tax, 4) if d.cash_div_tax is not None else None,
            cash_div=round(d.cash_div, 4) if d.cash_div is not None else None,
            stk_div=round(d.stk_div, 4) if d.stk_div is not None else None,
            ex_date=d.ex_date,
            pay_date=d.pay_date,
        )
        for d in div_rows
    ]

    trade_rows = (
        (
            await db.execute(
                select(CompanyHolderTrade)
                .where(CompanyHolderTrade.stock_id == stock_id)
                .order_by(desc(CompanyHolderTrade.ann_date))
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    holder_trades = [
        HolderTradeItemOut(
            ann_date=t.ann_date,
            holder_name=t.holder_name,
            holder_type=t.holder_type,
            in_de=t.in_de,
            change_vol_wan=round(t.change_vol / 1e4, 2) if t.change_vol is not None else None,
            change_ratio=round(t.change_ratio, 4) if t.change_ratio is not None else None,
            after_ratio=round(t.after_ratio, 2) if t.after_ratio is not None else None,
            avg_price=round(t.avg_price, 2) if t.avg_price is not None else None,
        )
        for t in trade_rows
    ]

    th_rows = (
        (
            await db.execute(
                select(CompanyTopHolder)
                .where(CompanyTopHolder.stock_id == stock_id)
                .order_by(
                    desc(CompanyTopHolder.end_date), desc(CompanyTopHolder.hold_ratio).nulls_last()
                )
            )
        )
        .scalars()
        .all()
    )
    latest_th_date = th_rows[0].end_date if th_rows else None
    top10 = [
        TopHolderItemOut(
            holder_name=h.holder_name,
            holder_type=h.holder_type,
            hold_amount_wan=round(h.hold_amount / 1e4, 2) if h.hold_amount is not None else None,
            hold_ratio=round(h.hold_ratio, 2) if h.hold_ratio is not None else None,
            hold_float_ratio=(
                round(h.hold_float_ratio, 2) if h.hold_float_ratio is not None else None
            ),
            hold_change_wan=round(h.hold_change / 1e4, 2) if h.hold_change is not None else None,
        )
        for h in th_rows
        if h.holder_kind == "top10" and h.end_date == latest_th_date
    ][:10]
    float10 = [
        TopHolderItemOut(
            holder_name=h.holder_name,
            holder_type=h.holder_type,
            hold_amount_wan=round(h.hold_amount / 1e4, 2) if h.hold_amount is not None else None,
            hold_ratio=round(h.hold_ratio, 2) if h.hold_ratio is not None else None,
            hold_float_ratio=(
                round(h.hold_float_ratio, 2) if h.hold_float_ratio is not None else None
            ),
            hold_change_wan=round(h.hold_change / 1e4, 2) if h.hold_change is not None else None,
        )
        for h in th_rows
        if h.holder_kind == "float10" and h.end_date == latest_th_date
    ][:10]

    hnum_rows = (
        (
            await db.execute(
                select(CompanyHolderNumber)
                .where(CompanyHolderNumber.stock_id == stock_id)
                .order_by(CompanyHolderNumber.end_date.asc())
            )
        )
        .scalars()
        .all()
    )
    holder_numbers = [
        HolderNumberPointOut(end_date=n.end_date, holder_num=n.holder_num) for n in hnum_rows[-16:]
    ]

    pledge_rows = (
        (
            await db.execute(
                select(CompanyPledgeStat)
                .where(CompanyPledgeStat.stock_id == stock_id)
                .order_by(CompanyPledgeStat.end_date.asc())
            )
        )
        .scalars()
        .all()
    )
    pledge_history = [
        PledgeStatItemOut(
            end_date=p.end_date,
            pledge_count=p.pledge_count,
            unrest_pledge_wan=round(p.unrest_pledge, 2) if p.unrest_pledge is not None else None,
            rest_pledge_wan=round(p.rest_pledge, 2) if p.rest_pledge is not None else None,
            total_share_wan=round(p.total_share, 2) if p.total_share is not None else None,
            pledge_ratio=round(p.pledge_ratio, 2) if p.pledge_ratio is not None else None,
        )
        for p in pledge_rows[-24:]
    ]
    pledge_latest = pledge_history[-1] if pledge_history else None

    audit_rows = (
        (
            await db.execute(
                select(CompanyAuditOpinion)
                .where(CompanyAuditOpinion.stock_id == stock_id)
                .order_by(desc(CompanyAuditOpinion.end_date))
                .limit(5)
            )
        )
        .scalars()
        .all()
    )
    audits = [
        AuditOpinionItemOut(
            end_date=a.end_date,
            ann_date=a.ann_date,
            audit_result=a.audit_result,
            audit_fees_wan=round(a.audit_fees / 1e4, 2) if a.audit_fees is not None else None,
            audit_agency=a.audit_agency,
            audit_sign=a.audit_sign,
        )
        for a in audit_rows
    ]

    ev_rows = (
        (
            await db.execute(
                select(CompanyEarningsEvent)
                .where(CompanyEarningsEvent.stock_id == stock_id)
                .order_by(desc(CompanyEarningsEvent.ann_date))
                .limit(12)
            )
        )
        .scalars()
        .all()
    )
    earnings_events = [
        EarningsEventItemOut(
            event_kind=e.event_kind,
            end_date=e.end_date,
            ann_date=e.ann_date,
            event_type=e.event_type,
            p_change_min=round(e.p_change_min, 2) if e.p_change_min is not None else None,
            p_change_max=round(e.p_change_max, 2) if e.p_change_max is not None else None,
            net_profit_min_yi=(
                round(e.net_profit_min_yi, 2) if e.net_profit_min_yi is not None else None
            ),
            net_profit_max_yi=(
                round(e.net_profit_max_yi, 2) if e.net_profit_max_yi is not None else None
            ),
            revenue_yi=round(e.revenue_yi, 2) if e.revenue_yi is not None else None,
            eps=round(e.eps, 3) if e.eps is not None else None,
            summary=e.summary,
        )
        for e in ev_rows
    ]

    return CompanyDossierOut(
        synced_at=state.synced_at if state else None,
        status=state.status if state else None,
        goodwill_yi=round(state.goodwill_yi, 2)
        if (state and state.goodwill_yi is not None)
        else None,
        goodwill_period=state.goodwill_period if state else None,
        main_business_period=latest_bz_date,
        main_business_products=bz_products,
        main_business_regions=bz_regions,
        executives=executives,
        dividends=dividends,
        holder_trades=holder_trades,
        top10_period=latest_th_date,
        top10_holders=top10,
        top10_floatholders=float10,
        holder_numbers=holder_numbers,
        pledge_latest=pledge_latest,
        pledge_history=pledge_history,
        audits=audits,
        earnings_events=earnings_events,
    )


async def sync_company_dossier_now(
    db: Sess, cache: CacheClient | None, symbol: str
) -> dict[str, Any]:
    from app.services.company_dossier_ingest import CompanyDossierIngestService  # noqa: PLC0415

    sym = symbol.strip().upper().split(".")[0]
    stock = await _resolve_stock_by_symbol(db, sym)
    res = await CompanyDossierIngestService().sync_stock_dossier(db, stock, force=True)
    if cache:
        await cache.delete(f"company:analysis:v4:{stock.symbol}")
    return res


async def get_company_analysis(
    db: Sess, cache: CacheClient | None, symbol: str
) -> CompanyAnalysisOut:
    sym = symbol.strip().upper().split(".")[0]
    ckey = f"company:analysis:v4:{sym}"
    if cache and (hit := await cache.get(ckey)) is not None:
        return CompanyAnalysisOut(**hit)

    from app.services import market_service as ms  # noqa: PLC0415

    stock = await _resolve_stock_by_symbol(db, sym)

    dossier = await _load_company_dossier(db, stock.id)

    # Non-blocking Stale-While-Revalidate: return PG data immediately (<50ms) and trigger
    # coalesced background sync in an independent DB session when dossier is missing or stale.
    if settings.tushare_token:
        from app.services.company_dossier_ingest import (  # noqa: PLC0415
            DEFAULT_DOSSIER_TTL_DAYS,
            is_background_sync_inflight,
            schedule_background_dossier_sync,
        )

        stale_cutoff = datetime.now(UTC) - timedelta(days=DEFAULT_DOSSIER_TTL_DAYS)
        is_stale = (
            dossier.synced_at is None
            or dossier.status == "error"
            or dossier.synced_at < stale_cutoff
        )
        if is_stale:
            schedule_background_dossier_sync(stock.id, stock.symbol, cache)
            dossier.status = "syncing"
        elif is_background_sync_inflight(stock.id):
            dossier.status = "syncing"
    sw_raw = await ms.get_sw_chain_by_symbol(db, stock.symbol)
    sw_chain = [SwChainNode(**n) for n in sw_raw]
    sw_l1 = next((n for n in sw_chain if n.level == 1), None)
    sw_l3 = next((n for n in sw_chain if n.level == 3), None)

    bundles, rev_dates = await _load_period_bundles(db, stock.id, limit=24)
    ttm_flows = ca.compute_latest_ttm_flows(bundles)
    latest_bal = bundles[-1].bal if bundles else {}
    latest_dbi = await daily_basic_repo.get_latest_daily_basic(db, stock.id)

    today = date.today()
    ts_cands = ts_code_candidates(stock.symbol)

    # Upcoming 90-day floats
    float_rows = (
        (
            await db.execute(
                select(ShareFloat)
                .where(
                    ShareFloat.ts_code.in_(ts_cands),
                    ShareFloat.float_date >= today,
                    ShareFloat.float_date <= today + timedelta(days=180),
                )
                .order_by(ShareFloat.float_date.asc())
                .limit(12)
            )
        )
        .scalars()
        .all()
    )
    upcoming_floats = [
        UpcomingFloatOut(
            float_date=f.float_date,
            float_share=f.float_share,
            float_ratio=f.float_ratio,
            holder_name=f.holder_name,
            share_type=f.share_type,
        )
        for f in float_rows
    ]
    floats_90d_ratio = sum(
        float(f.float_ratio or 0.0)
        for f in float_rows
        if f.float_date <= today + timedelta(days=90)
    )

    # Last 90-day block trades + discount vs latest close
    bt_rows = (
        (
            await db.execute(
                select(BlockTrade)
                .where(
                    BlockTrade.ts_code.in_(ts_cands),
                    BlockTrade.trade_date >= today - timedelta(days=90),
                )
                .order_by(desc(BlockTrade.trade_date))
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    bt_amt_wan = sum(float(b.amount or 0.0) for b in bt_rows)
    bt_amt_yi = round(bt_amt_wan / 1e4, 2) if bt_rows else None
    bt_disc: float | None = None
    ref_close = to_float(latest_dbi.close) if latest_dbi else None
    if bt_rows and ref_close and ref_close > 0:
        # Match block trade dates with daily quote close if available, fallback to ref_close
        bt_dates = {b.trade_date for b in bt_rows}
        q_rows = (
            await db.execute(
                select(DailyQuote.trade_date, DailyQuote.close).where(
                    DailyQuote.stock_id == stock.id, DailyQuote.trade_date.in_(bt_dates)
                )
            )
        ).all()
        close_by_d = {r[0]: float(r[1]) for r in q_rows if r[1] is not None and float(r[1]) > 0}
        weighted_num, weighted_den = 0.0, 0.0
        for b in bt_rows:
            c = close_by_d.get(b.trade_date) or ref_close
            if b.price is not None and c > 0:
                w = float(b.amount or 1.0)
                weighted_num += ((float(b.price) - c) / c) * 100.0 * w
                weighted_den += w
        if weighted_den > 0:
            bt_disc = round(weighted_num / weighted_den, 2)

    # Stock repurchases (last 12m & 5y)
    rp_rows = (
        (
            await db.execute(
                select(StockRepurchase)
                .where(
                    StockRepurchase.ts_code.in_(ts_cands),
                    StockRepurchase.ann_date >= today - timedelta(days=1825),
                )
                .order_by(desc(StockRepurchase.ann_date))
                .limit(30)
            )
        )
        .scalars()
        .all()
    )
    # Repurchase records often report cumulative amount per progress stage; take max per year
    rp_12m_vals = [
        float(r.amount)
        for r in rp_rows
        if r.amount is not None and r.ann_date >= today - timedelta(days=365)
    ]
    buyback_12m_yuan = max(rp_12m_vals) if rp_12m_vals else None
    rp_by_year: dict[int, float] = {}
    for r in rp_rows:
        if r.amount is not None:
            rp_by_year[r.ann_date.year] = max(rp_by_year.get(r.ann_date.year, 0.0), float(r.amount))
    repurchase_5y_yi = round(sum(rp_by_year.values()) / 1e8, 2) if rp_by_year else None

    ev = ca.compute_enterprise_value(
        total_mv_wan=to_float(latest_dbi.total_mv) if latest_dbi else None,
        total_share_wan=to_float(latest_dbi.total_share) if latest_dbi else None,
        float_share_wan=to_float(latest_dbi.float_share) if latest_dbi else None,
        free_share_wan=to_float(latest_dbi.free_share) if latest_dbi else None,
        dv_ratio=to_float(latest_dbi.dv_ttm or latest_dbi.dv_ratio) if latest_dbi else None,
        buyback_12m_yuan=buyback_12m_yuan,
        latest_bal=latest_bal,
        ttm_flows=ttm_flows,
    )
    dupont = ca.compute_dupont(bundles)
    eq = ca.compute_earnings_quality(bundles, ttm_flows)
    biz = ca.compute_business_profile(bundles, ttm_flows)
    red_flags = ca.evaluate_red_flags(
        ev=ev,
        eq=eq,
        latest_bal=latest_bal,
        revision_periods=rev_dates,
        upcoming_floats_90d_ratio=floats_90d_ratio,
        block_trade_90d_discount_pct=bt_disc,
        block_trade_90d_amount_yi=bt_amt_yi,
        is_financial=ca.is_financial_sector(sw_l1.name if sw_l1 else None),
        pledge_ratio_pct=(dossier.pledge_latest.pledge_ratio if dossier.pledge_latest else None),
        audits=dossier.audits,
        goodwill_yi=dossier.goodwill_yi,
    )

    peer_stocks = await _load_sw_peers(db, sw_l3.code if sw_l3 else None, stock, limit=12)
    peer_metrics = await _load_peer_metrics(db, peer_stocks, self_symbol=stock.symbol)
    peers = ca.build_peer_benchmarks(
        industry_code=sw_l3.code if sw_l3 else None,
        industry_name=sw_l3.name if sw_l3 else None,
        peers=peer_metrics,
    )
    gm_hist = await _load_gm_history(db, stock.id, [p.id for p in peer_stocks if p.id != stock.id])
    wb_key, wb_name, ind_kpis = await _load_industry_kpis(
        db, stock.id, sw_l3.code if sw_l3 else None
    )

    eps_ttm = ttm_flows.get("basic_eps")
    if (
        eps_ttm is None
        and ev.market_cap_yi
        and latest_dbi
        and latest_dbi.pe_ttm
        and latest_dbi.close
    ):
        pe_v = float(latest_dbi.pe_ttm)
        if pe_v > 0:
            eps_ttm = round(float(latest_dbi.close) / pe_v, 3)

    result = CompanyAnalysisOut(
        exchange=stock.exchange,
        symbol=stock.symbol,
        name=stock.name,
        as_of=datetime.now().astimezone(),
        latest_period=bundles[-1].period if bundles else None,
        eps_ttm=round(eps_ttm, 3) if eps_ttm is not None else None,
        sw_chain=sw_chain,
        enterprise_value=ev,
        red_flags=red_flags,
        red_flag_high_count=sum(1 for r in red_flags if r.level == "high"),
        red_flag_medium_count=sum(1 for r in red_flags if r.level == "medium"),
        dupont=dupont,
        earnings_quality=eq,
        business_profile=biz,
        peers=peers,
        industry_workbench_key=wb_key,
        industry_workbench_name=wb_name,
        industry_kpis=ind_kpis,
        gm_history=gm_hist,
        upcoming_floats=upcoming_floats,
        upcoming_floats_90d_ratio=round(floats_90d_ratio, 2),
        block_trade_90d_count=len(bt_rows),
        block_trade_90d_amount_yi=bt_amt_yi,
        block_trade_90d_discount_pct=bt_disc,
        repurchase_5y_yi=repurchase_5y_yi,
        revision_periods=rev_dates,
        dossier=dossier,
    )
    if cache and dossier.status != "syncing":
        await cache.set(ckey, result.model_dump(mode="json"), ttl=300)
    return result


async def get_company_statements_matrix(
    db: Sess,
    symbol: str,
    *,
    basis: StatementBasis = "q",
    period_count: int = 8,
) -> CompanyStatementsMatrixOut:
    stock = await _resolve_stock_by_symbol(db, symbol)
    fetch_limit = max(period_count + 8, 24) if basis in ("q", "ttm") else max(period_count * 4, 24)
    bundles, _ = await _load_period_bundles(db, stock.id, limit=min(fetch_limit, 48))
    cols, inc, bal, cf = ca.build_statement_matrix(bundles, basis, period_count)
    return CompanyStatementsMatrixOut(
        exchange=stock.exchange,
        symbol=stock.symbol,
        name=stock.name,
        basis=basis,
        periods=cols,
        income=inc,
        balance=bal,
        cashflow=cf,
    )


async def compare_companies(db: Sess, symbols: list[str]) -> CompanyCompareResponseOut:
    cleaned = [s.strip().upper().split(".")[0] for s in symbols if s.strip()][:8]
    if not cleaned:
        return CompanyCompareResponseOut(items=[], as_of=date.today())
    stocks = (await db.execute(select(Stock).where(Stock.symbol.in_(cleaned)))).scalars().all()
    order = {s: i for i, s in enumerate(cleaned)}
    stocks_sorted = sorted(stocks, key=lambda st: order.get(st.symbol, 999))
    items = await _load_peer_metrics(db, stocks_sorted)
    items.sort(key=lambda item: order.get(item.symbol, 999))
    return CompanyCompareResponseOut(items=items, as_of=date.today())


async def list_company_screener(
    db: Sess,
    cache: CacheClient | None,
    *,
    keyword: str | None = None,
    sw_l1: str | None = None,
    exclude_red_flags: bool = False,
    quality_only: bool = False,
    no_upcoming_unlock: bool = False,
    sort_by: str = "market_cap_yi",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 30,
) -> CompanyScreenerResponseOut:
    """Institutional coverage universe & screener with red-flag & quality filters."""
    ckey = "company:screener:universe:v3"
    universe_rows: list[dict[str, Any]] | None = None
    sw_l1_opts: list[str] = []
    as_of_date: date | None = None

    if cache and (cached := await cache.get(ckey)) is not None:
        universe_rows = cached.get("items", [])
        sw_l1_opts = cached.get("sw_l1_options", [])
        raw_asof = cached.get("as_of")
        as_of_date = date.fromisoformat(raw_asof) if isinstance(raw_asof, str) else None

    if universe_rows is None:
        universe_rows, sw_l1_opts, as_of_date = await _build_screener_universe(db)
        if cache:
            await cache.set(
                ckey,
                {
                    "items": universe_rows,
                    "sw_l1_options": sw_l1_opts,
                    "as_of": as_of_date.isoformat() if as_of_date else None,
                },
                ttl=300,
            )

    items = [CompanyScreenerItemOut(**r) for r in universe_rows]
    if keyword and (kw := keyword.strip().lower()):
        items = [
            it
            for it in items
            if kw in it.symbol.lower()
            or kw in it.name.lower()
            or (it.sw_l3 and kw in it.sw_l3.lower())
            or (it.sw_l1 and kw in it.sw_l1.lower())
        ]
    if sw_l1 and sw_l1 != "ALL":
        items = [it for it in items if it.sw_l1 == sw_l1]
    if exclude_red_flags:
        items = [it for it in items if it.red_flag_high_count == 0]
    if quality_only:
        items = [
            it
            for it in items
            if (it.ocf_to_net_profit is not None and it.ocf_to_net_profit >= 0.8)
            and (it.roe is not None and it.roe > 0)
        ]
    if no_upcoming_unlock:
        items = [it for it in items if (it.upcoming_float_90d_ratio or 0.0) < 3.0]

    reverse = sort_order != "asc"

    def _sort_key(it: CompanyScreenerItemOut) -> tuple[bool, float]:
        val = getattr(it, sort_by, None)
        if val is None:
            return (True, 0.0)
        return (False, -float(val) if reverse else float(val))

    items.sort(key=_sort_key)
    total = len(items)
    start = (page - 1) * page_size
    return CompanyScreenerResponseOut(
        items=items[start : start + page_size],
        total=total,
        page=page,
        page_size=page_size,
        sw_l1_options=sw_l1_opts,
        as_of=as_of_date,
    )


async def _build_screener_universe(
    db: Sess,
) -> tuple[list[dict[str, Any]], list[str], date | None]:
    stocks = (await db.execute(select(Stock).order_by(Stock.symbol))).scalars().all()
    if not stocks:
        return [], [], None

    # Build SW L3 -> (L1, L2, L3) hierarchy map
    sw_classes = (await db.execute(select(SwCls))).scalars().all()
    cls_by_code = {c.industry_code: c for c in sw_classes}
    sw_members = (await db.execute(select(SwMem.symbol, SwMem.industry_code))).all()
    sw_by_sym: dict[str, tuple[str | None, str | None, str | None, str | None]] = {}
    for sym, code in sw_members:
        c3 = cls_by_code.get(code)
        if not c3:
            continue
        c2 = cls_by_code.get(c3.parent_code or "")
        c1 = cls_by_code.get(c2.parent_code or "") if c2 else None
        sw_by_sym[sym] = (
            c1.industry_name if c1 else None,
            c2.industry_name if c2 else None,
            c3.industry_name,
            c3.industry_code,
        )
    sw_l1_opts = sorted({c.industry_name for c in sw_classes if c.level == 1})
    wb_map = _sw_workbench_map()

    # Latest daily_basic on latest trade_date (fast indexed path)
    max_dbi_date = (await db.execute(select(func.max(Dbi.trade_date)))).scalar_one_or_none()
    dbi_map: dict[int, Dbi] = {}
    if max_dbi_date:
        dbi_rows = (
            (await db.execute(select(Dbi).where(Dbi.trade_date == max_dbi_date))).scalars().all()
        )
        dbi_map = {r.stock_id: r for r in dbi_rows}

    max_dq_date = (await db.execute(select(func.max(DailyQuote.trade_date)))).scalar_one_or_none()
    dq_map: dict[int, DailyQuote] = {}
    if max_dq_date:
        dq_rows = (
            (await db.execute(select(DailyQuote).where(DailyQuote.trade_date == max_dq_date)))
            .scalars()
            .all()
        )
        dq_map = {r.stock_id: r for r in dq_rows}

    # Latest financial_report_version per stock + metrics
    ver_rows = (
        await db.execute(
            select(FinancialReportVersion.stock_id, FinancialReportVersion.id)
            .distinct(FinancialReportVersion.stock_id)
            .order_by(FinancialReportVersion.stock_id, desc(FinancialReportVersion.end_date))
        )
    ).all()
    ver_ids = [r[1] for r in ver_rows]
    fm_map: dict[tuple[int, str], float | None] = {}
    if ver_ids:
        fm_rows = (
            await db.execute(
                select(
                    FinancialMetric.stock_id, FinancialMetric.metric_key, FinancialMetric.value
                ).where(
                    FinancialMetric.report_version_id.in_(ver_ids),
                    FinancialMetric.metric_key.in_(
                        ("roe", "revenue_yoy", "profit_yoy", "ocf_to_net_profit", "debt_to_asset")
                    ),
                )
            )
        ).all()
        for sid, mk, val in fm_rows:
            fm_map[(sid, mk)] = to_float(val)

    # Upcoming 90-day floats grouped by symbol prefix
    today = date.today()
    fl_rows = (
        await db.execute(
            select(ShareFloat.ts_code, func.sum(ShareFloat.float_ratio))
            .where(
                ShareFloat.float_date >= today,
                ShareFloat.float_date <= today + timedelta(days=90),
            )
            .group_by(ShareFloat.ts_code)
        )
    ).all()
    float_by_sym: dict[str, float] = {}
    for tsc, ratio in fl_rows:
        sym = str(tsc).split(".")[0]
        float_by_sym[sym] = float_by_sym.get(sym, 0.0) + float(ratio or 0.0)

    # Phase 2 red-flag alignment: latest equity pledge ratio & non-standard audit opinion
    pledge_rows = (
        await db.execute(
            select(CompanyPledgeStat.stock_id, CompanyPledgeStat.pledge_ratio)
            .distinct(CompanyPledgeStat.stock_id)
            .order_by(CompanyPledgeStat.stock_id, desc(CompanyPledgeStat.end_date))
        )
    ).all()
    pledge_by_sid: dict[int, float | None] = {int(sid): to_float(pr) for sid, pr in pledge_rows}

    audit_rows = (
        await db.execute(
            select(CompanyAuditOpinion.stock_id, CompanyAuditOpinion.audit_result)
            .distinct(CompanyAuditOpinion.stock_id)
            .order_by(CompanyAuditOpinion.stock_id, desc(CompanyAuditOpinion.end_date))
        )
    ).all()
    non_std_audit_sids: set[int] = {
        int(sid) for sid, res in audit_rows if res and "标准无保留" not in str(res)
    }

    out: list[dict[str, Any]] = []
    for s in stocks:
        dbi = dbi_map.get(s.id)
        dq = dq_map.get(s.id)
        l1, l2, l3, l3_code = sw_by_sym.get(s.symbol, (None, None, None, None))
        ocf_np = fm_map.get((s.id, "ocf_to_net_profit"))
        debt_a = fm_map.get((s.id, "debt_to_asset"))
        uf = float_by_sym.get(s.symbol, 0.0)

        high_cnt, med_cnt = ca.count_screener_red_flags(
            is_financial=ca.is_financial_sector(l1),
            ocf_to_net_profit=ocf_np,
            debt_to_asset=debt_a,
            upcoming_float_90d_ratio=uf,
            pledge_ratio_pct=pledge_by_sid.get(s.id),
            has_non_std_audit=s.id in non_std_audit_sids,
        )

        dv_raw = dbi.dv_ttm if (dbi and dbi.dv_ttm is not None) else (dbi.dv_ratio if dbi else None)
        out.append(
            CompanyScreenerItemOut(
                exchange=s.exchange,
                symbol=s.symbol,
                name=s.name,
                sw_l1=l1,
                sw_l2=l2,
                sw_l3=l3,
                latest_price=to_float(dq.close) if dq else (to_float(dbi.close) if dbi else None),
                change_percent=to_float(dq.pct_chg) if dq else None,
                market_cap_yi=(
                    round(float(dbi.total_mv) / 1e4, 2)
                    if (dbi and dbi.total_mv is not None)
                    else None
                ),
                pe_ttm=round(float(dbi.pe_ttm), 2) if (dbi and dbi.pe_ttm is not None) else None,
                pb=round(float(dbi.pb), 2) if (dbi and dbi.pb is not None) else None,
                dv_ratio=round(float(dv_raw), 2) if dv_raw is not None else None,
                roe=fm_map.get((s.id, "roe")),
                revenue_yoy=fm_map.get((s.id, "revenue_yoy")),
                profit_yoy=fm_map.get((s.id, "profit_yoy")),
                ocf_to_net_profit=ocf_np,
                debt_to_asset=debt_a,
                red_flag_high_count=high_cnt,
                red_flag_medium_count=med_cnt,
                upcoming_float_90d_ratio=round(uf, 2) if uf > 0 else 0.0,
                industry_workbench_key=wb_map.get(l3_code or ""),
            ).model_dump(mode="json")
        )
    return out, sw_l1_opts, max_dq_date or max_dbi_date
