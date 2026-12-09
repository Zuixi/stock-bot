"""Async DB orchestration and data penetration for /api/v1/risk."""

from __future__ import annotations

import logging
import math
import uuid
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.redis import CacheClient
from app.models.company_dossier import (
    CompanyAuditOpinion,
    CompanyEarningsEvent,
    CompanyPledgeStat,
)
from app.models.content import ContentItem
from app.models.index_daily import IndexDaily
from app.models.market_data import (
    MarketBreadthDaily,
    MarketSentimentDaily,
    NorthboundDaily,
    ShareFloat,
)
from app.models.quote import DailyQuote
from app.models.risk import RiskAuditLog, RiskPortfolio, RiskPosition, RiskRuleConfig
from app.models.stock import Stock
from app.models.sw_industry import SwIndustryClass, SwIndustryMember
from app.models.watchlist import UserWatchlist
from app.schemas import risk as sr
from app.services import market_regime_service, regulatory_anomaly_service
from app.services import risk_analytics as ra

logger = logging.getLogger(__name__)
SH_TZ = ZoneInfo("Asia/Shanghai")


def _to_uuid(uid: uuid.UUID | str) -> uuid.UUID:
    return uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))


def today_sh() -> date:
    return datetime.now(SH_TZ).date()


def _norm_symbol(symbol: str) -> str:
    s = symbol.strip().upper()
    if "." in s:
        s = s.split(".", 1)[0]
    return s


def _regime_advice(state: str) -> str:
    mapping = {
        "亢奋": "市场处于亢奋期，注意止盈纪律与高Beta仓位控制，防止情绪退潮踩踏。",
        "冰点": "市场处于冰点期，严格控制总仓位上限，禁止盲目抄底未止跌标的。",
        "退潮": "市场处于退潮期，禁止新开高Beta仓位，优先兑现跌破MA20或止损线持仓。",
        "修复": "市场处于修复期，可按单笔1%风险预算逐步试错，保持行业分散。",
        "中性": "市场处于中性震荡期，严格执行三线止损与单票20%/行业30%上限。",
    }
    return mapping.get(state, "保持组合风险预算纪律，严格执行三线止损。")


# ── Portfolio & Positions CRUD ───────────────────────────────────────────────


async def get_portfolio_readonly(
    db: AsyncSession, user_id: uuid.UUID | str
) -> sr.RiskPortfolioOut:
    uid = _to_uuid(user_id)
    stmt = (
        select(RiskPortfolio)
        .options(selectinload(RiskPortfolio.positions))
        .where(RiskPortfolio.user_id == uid)
        .order_by(RiskPortfolio.is_default.desc(), RiskPortfolio.created_at.asc())
        .limit(1)
    )
    pf = (await db.execute(stmt)).scalar_one_or_none()
    if pf is None:
        return sr.RiskPortfolioOut(
            id=None,
            name="主组合",
            cash=0.0,
            peak_nav=None,
            positions=[],
        )
    return _portfolio_to_out(pf)


async def _get_or_create_portfolio(db: AsyncSession, user_id: uuid.UUID | str) -> RiskPortfolio:
    uid = _to_uuid(user_id)
    stmt = (
        select(RiskPortfolio)
        .options(selectinload(RiskPortfolio.positions))
        .where(RiskPortfolio.user_id == uid)
        .order_by(RiskPortfolio.is_default.desc(), RiskPortfolio.created_at.asc())
        .limit(1)
    )
    pf = (await db.execute(stmt)).scalar_one_or_none()
    if pf is not None:
        return pf
    pf = RiskPortfolio(user_id=uid, name="主组合", cash=0.0, peak_nav=None, is_default=True)
    db.add(pf)
    await db.flush()
    await db.refresh(pf, attribute_names=["positions"])
    return pf


def _pos_to_out(pos: RiskPosition) -> sr.RiskPositionRecordOut:
    return sr.RiskPositionRecordOut(
        id=str(pos.id),
        symbol=pos.symbol,
        shares=float(pos.shares),
        cost_price=float(pos.cost_price),
        fixed_stop_pct=float(pos.fixed_stop_pct) if pos.fixed_stop_pct is not None else None,
        atr_multiplier=float(pos.atr_multiplier) if pos.atr_multiplier is not None else None,
        custom_stop_price=(
            float(pos.custom_stop_price) if pos.custom_stop_price is not None else None
        ),
        notes=pos.notes,
        created_at=pos.created_at,
        updated_at=pos.updated_at,
    )


def _portfolio_to_out(pf: RiskPortfolio) -> sr.RiskPortfolioOut:
    return sr.RiskPortfolioOut(
        id=str(pf.id),
        name=pf.name,
        cash=float(pf.cash),
        peak_nav=float(pf.peak_nav) if pf.peak_nav is not None else None,
        positions=[_pos_to_out(p) for p in pf.positions],
    )


async def update_portfolio(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskPortfolioUpdateIn
) -> sr.RiskPortfolioOut:
    pf = await _get_or_create_portfolio(db, user_id)
    if payload.name is not None:
        pf.name = payload.name.strip()
    if payload.cash is not None:
        pf.cash = payload.cash
    if payload.peak_nav is not None:
        pf.peak_nav = payload.peak_nav
    await db.flush()
    await db.refresh(pf, attribute_names=["positions"])
    return _portfolio_to_out(pf)


async def upsert_position(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskPositionUpsertIn
) -> sr.RiskPositionRecordOut:
    pf = await _get_or_create_portfolio(db, user_id)
    sym = _norm_symbol(payload.symbol)
    stmt = select(RiskPosition).where(
        RiskPosition.portfolio_id == pf.id, RiskPosition.symbol == sym
    )
    pos = (await db.execute(stmt)).scalar_one_or_none()
    if pos is None:
        pos = RiskPosition(
            portfolio_id=pf.id,
            symbol=sym,
            shares=payload.shares,
            cost_price=payload.cost_price,
            fixed_stop_pct=payload.fixed_stop_pct,
            atr_multiplier=payload.atr_multiplier,
            custom_stop_price=payload.custom_stop_price,
            notes=payload.notes,
        )
        db.add(pos)
    else:
        pos.shares = payload.shares
        pos.cost_price = payload.cost_price
        pos.fixed_stop_pct = payload.fixed_stop_pct
        pos.atr_multiplier = payload.atr_multiplier
        pos.custom_stop_price = payload.custom_stop_price
        pos.notes = payload.notes
    await db.flush()
    await db.refresh(pos)
    return _pos_to_out(pos)


async def patch_position(
    db: AsyncSession, user_id: uuid.UUID | str, symbol: str, payload: sr.RiskPositionPatchIn
) -> sr.RiskPositionRecordOut | None:
    pf = await _get_or_create_portfolio(db, user_id)
    sym = _norm_symbol(symbol)
    stmt = select(RiskPosition).where(
        RiskPosition.portfolio_id == pf.id, RiskPosition.symbol == sym
    )
    pos = (await db.execute(stmt)).scalar_one_or_none()
    if pos is None:
        return None
    for field_name in (
        "shares",
        "cost_price",
        "fixed_stop_pct",
        "atr_multiplier",
        "custom_stop_price",
        "notes",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            setattr(pos, field_name, val)
    await db.flush()
    await db.refresh(pos)
    return _pos_to_out(pos)


async def delete_position(db: AsyncSession, user_id: uuid.UUID | str, symbol: str) -> bool:
    pf = await _get_or_create_portfolio(db, user_id)
    sym = _norm_symbol(symbol)
    res = await db.execute(
        delete(RiskPosition).where(RiskPosition.portfolio_id == pf.id, RiskPosition.symbol == sym)
    )
    return int(getattr(res, "rowcount", 0) or 0) > 0


async def import_positions(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskPositionImportIn
) -> sr.RiskPortfolioOut:
    pf = await _get_or_create_portfolio(db, user_id)
    if payload.cash is not None:
        pf.cash = payload.cash

    items_to_upsert = list(payload.positions)
    if payload.from_watchlist:
        wl_items = await _load_watchlist_symbols(db, user_id)
        if wl_items:
            latest_prices = await _load_latest_prices_for_symbols(db, wl_items)
            budget = 1_000_000.0
            per_stock = budget / len(wl_items)
            for sym in wl_items:
                px = latest_prices.get(sym) or 10.0
                lots = math.floor(per_stock / px / 100.0) * 100.0
                shares = lots if lots >= 100.0 else round(per_stock / px, 2)
                items_to_upsert.append(
                    sr.RiskPositionUpsertIn(symbol=sym, shares=max(1.0, shares), cost_price=px)
                )

    if payload.replace:
        await db.execute(delete(RiskPosition).where(RiskPosition.portfolio_id == pf.id))
        await db.flush()

    for item in items_to_upsert:
        sym = _norm_symbol(item.symbol)
        stmt = select(RiskPosition).where(
            RiskPosition.portfolio_id == pf.id, RiskPosition.symbol == sym
        )
        pos = (await db.execute(stmt)).scalar_one_or_none()
        if pos is None:
            db.add(
                RiskPosition(
                    portfolio_id=pf.id,
                    symbol=sym,
                    shares=item.shares,
                    cost_price=item.cost_price,
                    fixed_stop_pct=item.fixed_stop_pct,
                    atr_multiplier=item.atr_multiplier,
                    custom_stop_price=item.custom_stop_price,
                    notes=item.notes,
                )
            )
        else:
            pos.shares = item.shares
            pos.cost_price = item.cost_price
            pos.fixed_stop_pct = item.fixed_stop_pct
            pos.atr_multiplier = item.atr_multiplier
            pos.custom_stop_price = item.custom_stop_price
            pos.notes = item.notes

    await db.flush()
    await db.refresh(pf, attribute_names=["positions"])
    return _portfolio_to_out(pf)


# ── Rules Config ─────────────────────────────────────────────────────────────


async def get_rules(
    db: AsyncSession, user_id: uuid.UUID | str
) -> tuple[ra.RiskRules, datetime | None]:
    uid = _to_uuid(user_id)
    stmt = select(RiskRuleConfig).where(RiskRuleConfig.user_id == uid)
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return ra.RiskRules(), None
    return ra.merge_rules(row.rules), row.updated_at


async def update_rules(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskRuleConfigUpdateIn
) -> sr.RiskRuleConfigOut:
    uid = _to_uuid(user_id)
    current, _ = await get_rules(db, uid)
    merged = ra.rules_to_dict(current)
    patch = payload.model_dump(exclude_none=True)
    merged.update(patch)
    new_rules = ra.merge_rules(merged)
    new_dict = ra.rules_to_dict(new_rules)

    stmt = select(RiskRuleConfig).where(RiskRuleConfig.user_id == uid)
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        row = RiskRuleConfig(user_id=uid, rules=new_dict)
        db.add(row)
    else:
        row.rules = new_dict
    await db.flush()
    await db.refresh(row)
    return _rules_to_out(new_rules, row.updated_at)


def _rules_to_out(rules: ra.RiskRules, updated_at: datetime | None) -> sr.RiskRuleConfigOut:
    return sr.RiskRuleConfigOut(
        single_position_cap_pct=rules.single_position_cap_pct,
        single_sector_cap_pct=rules.single_sector_cap_pct,
        default_fixed_stop_pct=rules.default_fixed_stop_pct,
        default_atr_multiplier=rules.default_atr_multiplier,
        use_ma20_tech_stop=rules.use_ma20_tech_stop,
        daily_var95_cap_pct=rules.daily_var95_cap_pct,
        vol_budget_pct=rules.vol_budget_pct,
        high_beta_threshold=rules.high_beta_threshold,
        enable_redflag_penetration=rules.enable_redflag_penetration,
        drawdown_tiers=[
            sr.DrawdownTierSchema(
                key=t.key,
                label=t.label,
                min_dd=t.min_dd,
                max_dd=t.max_dd,
                max_pos_pct=t.max_pos_pct,
                single_cap_pct=t.single_cap_pct,
                atr_mult_override=t.atr_mult_override,
                desc=t.desc,
            )
            for t in rules.drawdown_tiers
        ],
        updated_at=updated_at,
    )


# ── Market Data & Red-Flag Penetration ───────────────────────────────────────


async def _load_watchlist_symbols(db: AsyncSession, user_id: uuid.UUID | str) -> list[str]:
    uid = _to_uuid(user_id)
    stmt = (
        select(UserWatchlist)
        .options(selectinload(UserWatchlist.items))
        .where(UserWatchlist.user_id == uid)
        .order_by(UserWatchlist.is_default.desc(), UserWatchlist.created_at.asc())
        .limit(1)
    )
    wl = (await db.execute(stmt)).scalar_one_or_none()
    if wl is None:
        return []
    return [_norm_symbol(item.symbol) for item in wl.items]


async def _load_latest_prices_for_symbols(
    db: AsyncSession, symbols: list[str]
) -> dict[str, float]:
    if not symbols:
        return {}
    stocks = (await db.execute(select(Stock).where(Stock.symbol.in_(symbols)))).scalars().all()
    if not stocks:
        return {}
    id_to_sym = {s.id: s.symbol for s in stocks}
    subq = (
        select(
            DailyQuote.stock_id,
            func.max(DailyQuote.trade_date).label("max_dt"),
        )
        .where(DailyQuote.stock_id.in_(list(id_to_sym)))
        .group_by(DailyQuote.stock_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(DailyQuote.stock_id, DailyQuote.close).join(
                subq,
                (DailyQuote.stock_id == subq.c.stock_id)
                & (DailyQuote.trade_date == subq.c.max_dt),
            )
        )
    ).all()
    return {id_to_sym[sid]: float(close) for sid, close in rows if sid in id_to_sym}


async def _load_stock_meta_and_quotes(
    db: AsyncSession,
    symbols: list[str],
    window_days: int,
) -> tuple[
    dict[str, tuple[int, str, str | None]],
    dict[str, tuple[ra.QuoteBar, ...]],
    tuple[ra.QuoteBar, ...],
]:
    if not symbols:
        bench = await _load_bench_quotes(db, window_days)
        return {}, {}, bench

    stocks = (await db.execute(select(Stock).where(Stock.symbol.in_(symbols)))).scalars().all()
    stock_by_sym: dict[str, Stock] = {s.symbol: s for s in stocks}
    stock_ids = [s.id for s in stocks]

    # Sector from SwIndustryMember -> SwIndustryClass (prefer level 1)
    sw_rows = (
        await db.execute(
            select(
                SwIndustryMember.symbol,
                SwIndustryClass.industry_name,
                SwIndustryClass.level,
            )
            .join(
                SwIndustryClass,
                SwIndustryMember.industry_code == SwIndustryClass.industry_code,
            )
            .where(SwIndustryMember.symbol.in_(symbols))
            .order_by(SwIndustryClass.level.asc())
        )
    ).all()
    sector_by_sym: dict[str, str] = {}
    for sym, ind_name, _lvl in sw_rows:
        if sym not in sector_by_sym and ind_name:
            sector_by_sym[sym] = ind_name

    meta: dict[str, tuple[int, str, str | None]] = {}
    for sym in symbols:
        st = stock_by_sym.get(sym)
        if st is not None:
            sec = sector_by_sym.get(sym) or st.industry
            meta[sym] = (st.id, st.name, sec)

    quotes_by_sym: dict[str, tuple[ra.QuoteBar, ...]] = {s: () for s in symbols}
    if stock_ids:
        max_dt_row = (
            await db.execute(
                select(func.max(DailyQuote.trade_date)).where(DailyQuote.stock_id.in_(stock_ids))
            )
        ).scalar_one_or_none()
        if max_dt_row is not None:
            min_dt = max_dt_row - timedelta(days=int(window_days * 1.7) + 15)
            q_rows = (
                await db.execute(
                    select(
                        DailyQuote.stock_id,
                        DailyQuote.trade_date,
                        DailyQuote.close,
                        DailyQuote.high,
                        DailyQuote.low,
                        DailyQuote.amount,
                        DailyQuote.adj_factor,
                    )
                    .where(
                        DailyQuote.stock_id.in_(stock_ids),
                        DailyQuote.trade_date >= min_dt,
                    )
                    .order_by(DailyQuote.stock_id.asc(), DailyQuote.trade_date.asc())
                )
            ).all()
            id_to_sym = {st.id: st.symbol for st in stocks}
            grouped: dict[str, list[ra.QuoteBar]] = {s: [] for s in symbols}
            for sid, td, close, high, low, amt, adj in q_rows:
                sym = id_to_sym.get(sid)
                if sym is not None:
                    grouped[sym].append(
                        ra.QuoteBar(
                            trade_date=td,
                            close=float(close),
                            high=float(high) if high is not None else None,
                            low=float(low) if low is not None else None,
                            amount=float(amt) if amt is not None else None,
                            adj_factor=float(adj) if adj is not None else None,
                        )
                    )
            for sym, bars in grouped.items():
                quotes_by_sym[sym] = tuple(bars[-window_days:])

    bench = await _load_bench_quotes(db, window_days)
    return meta, quotes_by_sym, bench


async def _load_bench_quotes(db: AsyncSession, window_days: int) -> tuple[ra.QuoteBar, ...]:
    max_dt = (
        await db.execute(
            select(func.max(IndexDaily.trade_date)).where(IndexDaily.ts_code == "000300.SH")
        )
    ).scalar_one_or_none()
    if max_dt is None:
        return ()
    min_dt = max_dt - timedelta(days=int(window_days * 1.7) + 15)
    rows = (
        await db.execute(
            select(
                IndexDaily.trade_date,
                IndexDaily.close,
                IndexDaily.high,
                IndexDaily.low,
                IndexDaily.amount,
            )
            .where(IndexDaily.ts_code == "000300.SH", IndexDaily.trade_date >= min_dt)
            .order_by(IndexDaily.trade_date.asc())
        )
    ).all()
    bars = [
        ra.QuoteBar(
            trade_date=td,
            close=float(c),
            high=float(h) if h is not None else None,
            low=float(lo) if lo is not None else None,
            amount=float(amt) if amt is not None else None,
        )
        for td, c, h, lo, amt in rows
    ]
    return tuple(bars[-window_days:])


async def _load_red_flags(
    db: AsyncSession,
    cache: CacheClient | None,
    meta: dict[str, tuple[int, str, str | None]],
    as_of: date | None,
) -> tuple[dict[str, list[ra.RedFlagItem]], list[str]]:
    flags: dict[str, list[ra.RedFlagItem]] = {sym: [] for sym in meta}
    notes: list[str] = []
    if not meta:
        return flags, notes

    id_to_sym = {sid: sym for sym, (sid, _name, _sec) in meta.items()}
    stock_ids = list(id_to_sym)

    # 1. Pledge stat
    try:
        pledge_rows = (
            await db.execute(
                select(CompanyPledgeStat)
                .where(CompanyPledgeStat.stock_id.in_(stock_ids))
                .order_by(CompanyPledgeStat.stock_id.asc(), CompanyPledgeStat.end_date.desc())
            )
        ).scalars().all()
        seen_p: set[int] = set()
        for p_row in pledge_rows:
            if p_row.stock_id in seen_p:
                continue
            seen_p.add(p_row.stock_id)
            if p_row.pledge_ratio is not None and p_row.pledge_ratio >= 30.0:
                sym = id_to_sym[p_row.stock_id]
                sev = "crit" if p_row.pledge_ratio >= 50.0 else "warn"
                flags[sym].append(
                    ra.RedFlagItem(
                        kind="pledge",
                        severity=sev,
                        label="高质押",
                        detail=f"质押比例 {p_row.pledge_ratio:.1f}% (截至 {p_row.end_date})",
                    )
                )
    except Exception as exc:
        logger.debug("pledge red-flag query skipped: %s", exc)
        notes.append("股权质押数据暂不可用")

    # 2. Audit opinion
    try:
        audit_rows = (
            await db.execute(
                select(CompanyAuditOpinion)
                .where(CompanyAuditOpinion.stock_id.in_(stock_ids))
                .order_by(CompanyAuditOpinion.stock_id.asc(), CompanyAuditOpinion.end_date.desc())
            )
        ).scalars().all()
        seen_a: set[int] = set()
        for a_row in audit_rows:
            if a_row.stock_id in seen_a:
                continue
            seen_a.add(a_row.stock_id)
            if a_row.audit_result and "标准无保留" not in a_row.audit_result:
                sym = id_to_sym[a_row.stock_id]
                flags[sym].append(
                    ra.RedFlagItem(
                        kind="audit",
                        severity="crit",
                        label="非标审计",
                        detail=f"{a_row.end_date} 审计意见：{a_row.audit_result}",
                    )
                )
    except Exception as exc:
        logger.debug("audit red-flag query skipped: %s", exc)
        notes.append("审计意见数据暂不可用")

    # 3. Upcoming 30d share unlock
    try:
        ref_dt = as_of or today_sh()
        hi_dt = ref_dt + timedelta(days=30)
        ts_codes = [f"{sym}.SH" for sym in meta] + [f"{sym}.SZ" for sym in meta] + [
            f"{sym}.BJ" for sym in meta
        ]
        unlock_rows = (
            await db.execute(
                select(ShareFloat).where(
                    ShareFloat.ts_code.in_(ts_codes),
                    ShareFloat.float_date >= ref_dt,
                    ShareFloat.float_date <= hi_dt,
                )
            )
        ).scalars().all()
        for u_row in unlock_rows:
            if u_row.float_ratio is not None and u_row.float_ratio >= 5.0:
                sym = _norm_symbol(u_row.ts_code)
                if sym in flags:
                    flags[sym].append(
                        ra.RedFlagItem(
                            kind="unlock",
                            severity="warn",
                            label="大额解禁",
                            detail=f"{u_row.float_date} 解禁占总股本 {u_row.float_ratio:.1f}%",
                        )
                    )
    except Exception as exc:
        logger.debug("share_floats red-flag query skipped: %s", exc)
        notes.append("限售解禁数据暂不可用")

    # 4. Earnings guidance negative
    try:
        ref_dt = as_of or today_sh()
        lo_dt = ref_dt - timedelta(days=60)
        earn_rows = (
            await db.execute(
                select(CompanyEarningsEvent)
                .where(
                    CompanyEarningsEvent.stock_id.in_(stock_ids),
                    CompanyEarningsEvent.ann_date >= lo_dt,
                )
                .order_by(CompanyEarningsEvent.ann_date.desc())
            )
        ).scalars().all()
        seen_e: set[int] = set()
        neg_types = {"预减", "首亏", "续亏", "略减", "不确定"}
        for e_row in earn_rows:
            if e_row.stock_id in seen_e:
                continue
            seen_e.add(e_row.stock_id)
            if e_row.event_type in neg_types:
                sym = id_to_sym[e_row.stock_id]
                flags[sym].append(
                    ra.RedFlagItem(
                        kind="earnings",
                        severity="warn",
                        label=f"业绩{e_row.event_type}",
                        detail=f"{e_row.ann_date} 公告业绩{e_row.event_type}",
                    )
                )
    except Exception as exc:
        logger.debug("earnings red-flag query skipped: %s", exc)
        notes.append("业绩预告数据暂不可用")

    # 5. Regulatory anomaly radar
    if cache is not None:
        try:
            radar = await regulatory_anomaly_service.get_radar(cache, as_of, 10)
            for item in radar.get("items", []):
                sym = _norm_symbol(str(item.get("symbol") or ""))
                status = str(item.get("status") or "")
                if sym in flags and status in ("triggered", "near"):
                    sev = "crit" if status == "triggered" else "warn"
                    flags[sym].append(
                        ra.RedFlagItem(
                            kind="regulatory",
                            severity=sev,
                            label="监管异动",
                            detail=(
                                f"监管异动状态={status}, 3日偏离={item.get('dev3_pct')}%, "
                                f"10日偏离={item.get('dev10_pct')}%"
                            ),
                        )
                    )
        except Exception as exc:
            logger.debug("regulatory radar penetration skipped: %s", exc)
            notes.append("监管异动雷达暂不可用")

    return flags, notes


# ── Resolved Portfolio Source ────────────────────────────────────────────────


async def _resolve_positions_and_analytics(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    requested_source: Literal["portfolio", "watchlist"],
    window_days: int,
) -> tuple[
    Literal["portfolio", "watchlist", "empty"],
    sr.RiskPortfolioOut,
    ra.RiskRules,
    ra.PortfolioRiskResult,
    list[str],
]:
    pf = await get_portfolio_readonly(db, user_id)
    rules, _ = await get_rules(db, user_id)
    notes: list[str] = []

    effective_source: Literal["portfolio", "watchlist", "empty"]
    pos_inputs: list[ra.PositionInput] = []
    cash = pf.cash
    peak_nav = pf.peak_nav

    use_watchlist = requested_source == "watchlist" or (
        requested_source == "portfolio" and len(pf.positions) == 0
    )

    if not use_watchlist and pf.positions:
        effective_source = "portfolio"
        symbols = [p.symbol for p in pf.positions]
        meta, quotes_by_sym, bench = await _load_stock_meta_and_quotes(db, symbols, window_days)
        as_of_cand = bench[-1].trade_date if bench else None
        flags_by_sym, rf_notes = await _load_red_flags(db, cache, meta, as_of_cand)
        notes.extend(rf_notes)
        for p in pf.positions:
            m = meta.get(p.symbol)
            pos_inputs.append(
                ra.PositionInput(
                    symbol=p.symbol,
                    shares=p.shares,
                    cost_price=p.cost_price,
                    name=m[1] if m else None,
                    sector=m[2] if m else None,
                    fixed_stop_pct=p.fixed_stop_pct,
                    atr_multiplier=p.atr_multiplier,
                    custom_stop_price=p.custom_stop_price,
                    quotes=quotes_by_sym.get(p.symbol, ()),
                    red_flags=tuple(flags_by_sym.get(p.symbol, ())),
                )
            )
    else:
        wl_symbols = await _load_watchlist_symbols(db, user_id)
        if wl_symbols:
            effective_source = "watchlist"
            meta, quotes_by_sym, bench = await _load_stock_meta_and_quotes(
                db, wl_symbols, window_days
            )
            as_of_cand = bench[-1].trade_date if bench else None
            flags_by_sym, rf_notes = await _load_red_flags(db, cache, meta, as_of_cand)
            notes.extend(rf_notes)
            budget = 1_000_000.0
            per_stock = budget / len(wl_symbols)
            cash = 0.0
            peak_nav = budget
            for sym in wl_symbols:
                m = meta.get(sym)
                qs = quotes_by_sym.get(sym, ())
                px = qs[-1].close if qs else 10.0
                shares = round(per_stock / px, 4) if px > 0 else 100.0
                pos_inputs.append(
                    ra.PositionInput(
                        symbol=sym,
                        shares=shares,
                        cost_price=px,
                        name=m[1] if m else None,
                        sector=m[2] if m else None,
                        quotes=qs,
                        red_flags=tuple(flags_by_sym.get(sym, ())),
                    )
                )
        else:
            effective_source = "empty"
            bench = await _load_bench_quotes(db, window_days)

    result = ra.compute_portfolio_risk(
        positions=pos_inputs,
        cash=cash,
        peak_nav=peak_nav,
        bench_quotes=bench,
        rules=rules,
        corr_window=min(60, window_days),
    )
    if not bench:
        notes.append("基准指数(000300.SH)行情缺失，Beta 指标暂不可用")
    if result.insufficient_history and result.missing_reason:
        notes.append(result.missing_reason)
    return effective_source, pf, rules, result, notes


def _read_market_regime_out(as_of: date | None) -> sr.RiskMarketRegimeOut:
    try:
        view = market_regime_service.read_regime(latest_trade_date=as_of)
        state = view.state or "中性"
        return sr.RiskMarketRegimeOut(
            state=state,
            since=view.since,
            duration_days=view.duration_days,
            as_of=view.as_of,
            advice=_regime_advice(state),
        )
    except Exception:
        return sr.RiskMarketRegimeOut(
            state="中性",
            since=None,
            duration_days=None,
            as_of=as_of,
            advice=_regime_advice("中性"),
        )


# ── Dashboard, What-If, Stress, Systemic ─────────────────────────────────────


async def get_dashboard(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    source: Literal["portfolio", "watchlist"] = "portfolio",
    window_days: int = 250,
) -> sr.RiskDashboardOut:
    eff_src, pf, rules, res, notes = await _resolve_positions_and_analytics(
        db, cache, user_id, source, window_days
    )
    regime = _read_market_regime_out(res.as_of)
    return sr.RiskDashboardOut(
        as_of=res.as_of,
        requested_source=source,
        effective_source=eff_src,
        window_days=window_days,
        sample_days=res.sample_days,
        portfolio_meta=sr.RiskPortfolioMetaOut(
            id=pf.id if eff_src == "portfolio" else None,
            name=pf.name if eff_src == "portfolio" else "自选等权模拟组合",
            cash=res.cash,
            equity_value=res.equity_value,
            total_nav=res.total_nav,
            peak_nav=res.peak_nav,
            total_position_pct=res.total_position_pct,
            unrealized_pnl_yuan=res.unrealized_pnl_yuan,
            unrealized_pnl_pct=res.unrealized_pnl_pct,
            position_count=len(res.positions),
        ),
        glidepath=sr.RiskGlidepathOut(
            current_drawdown_pct=res.current_drawdown_pct,
            active_tier=sr.DrawdownTierSchema(
                key=res.active_tier.key,
                label=res.active_tier.label,
                min_dd=res.active_tier.min_dd,
                max_dd=res.active_tier.max_dd,
                max_pos_pct=res.active_tier.max_pos_pct,
                single_cap_pct=res.active_tier.single_cap_pct,
                atr_mult_override=res.active_tier.atr_mult_override,
                desc=res.active_tier.desc,
            ),
            tiers=[
                sr.DrawdownTierSchema(
                    key=t.key,
                    label=t.label,
                    min_dd=t.min_dd,
                    max_dd=t.max_dd,
                    max_pos_pct=t.max_pos_pct,
                    single_cap_pct=t.single_cap_pct,
                    atr_mult_override=t.atr_mult_override,
                    desc=t.desc,
                )
                for t in rules.drawdown_tiers
            ],
            max_position_pct=res.active_tier.max_pos_pct,
            effective_single_cap_pct=res.effective_single_cap_pct,
            overweight_pct=res.overweight_pct,
            is_overweight=res.is_overweight,
        ),
        kpis=sr.RiskKpisOut(
            var_95_pct=res.var_95_pct,
            var_95_yuan=res.var_95_yuan,
            cvar_95_pct=res.cvar_95_pct,
            cvar_95_yuan=res.cvar_95_yuan,
            var_99_pct=res.var_99_pct,
            annualized_vol_pct=res.annualized_vol_pct,
            vol_budget_pct=rules.vol_budget_pct,
            risk_budget_used_pct=res.risk_budget_used_pct,
            portfolio_beta=res.portfolio_beta,
            effective_n=res.effective_n,
            insufficient_history=res.insufficient_history,
            missing_reason=res.missing_reason,
        ),
        market_regime=regime,
        breaches=[
            sr.RiskBreachOut(
                rule_key=b.rule_key,
                rule_label=b.rule_label,
                severity=b.severity,  # type: ignore[arg-type]
                symbol=b.symbol,
                name=b.name,
                detail=b.detail,
                trigger_price=b.trigger_price,
                suggested_action=b.suggested_action,
            )
            for b in res.breaches
        ],
        underwater_series=[
            sr.UnderwaterPointOut(
                trade_date=u.trade_date,
                nav=u.nav,
                peak_nav=u.peak_nav,
                drawdown_pct=u.drawdown_pct,
            )
            for u in res.underwater_series
        ],
        positions=[
            sr.RiskPositionAnalyticsOut(
                symbol=p.symbol,
                name=p.name,
                sector=p.sector,
                shares=p.shares,
                cost_price=p.cost_price,
                latest_price=p.latest_price,
                market_value=p.market_value,
                weight_nav_pct=p.weight_nav_pct,
                weight_equity_pct=p.weight_equity_pct,
                pnl_yuan=p.pnl_yuan,
                pnl_pct=p.pnl_pct,
                atr_20=p.atr_20,
                atr_pct=p.atr_pct,
                ma20=p.ma20,
                fixed_stop=p.fixed_stop,
                atr_stop=p.atr_stop,
                tech_stop=p.tech_stop,
                custom_stop_price=p.custom_stop_price,
                effective_stop=p.effective_stop,
                stop_source=p.stop_source,  # type: ignore[arg-type]
                stop_buffer_pct=p.stop_buffer_pct,
                beta=p.beta,
                mcr_pct=p.mcr_pct,
                days_to_liquidate=p.days_to_liquidate,
                red_flags=[
                    sr.RedFlagOut(
                        kind=rf.kind,
                        severity=rf.severity,  # type: ignore[arg-type]
                        label=rf.label,
                        detail=rf.detail,
                    )
                    for rf in p.red_flags
                ],
            )
            for p in res.positions
        ],
        sector_exposures=[
            sr.SectorExposureOut(
                sector=s.sector,
                market_value=s.market_value,
                weight_nav_pct=s.weight_nav_pct,
                cap_pct=s.cap_pct,
                is_over_cap=s.is_over_cap,
                symbols=list(s.symbols),
            )
            for s in res.sector_exposures
        ],
        correlation=sr.CorrelationMatrixOut(
            symbols=list(res.corr_symbols),
            matrix=[list(row) for row in res.corr_matrix],
            high_corr_pairs=[
                sr.HighCorrPairOut(symbol_a=a, symbol_b=b, correlation=c)
                for a, b, c in res.high_corr_pairs
            ],
            effective_n=res.effective_n,
            window_days=60,
        ),
        unavailable_notes=notes,
    )


async def evaluate_what_if(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    payload: sr.WhatIfRequestIn,
) -> sr.WhatIfOut:
    _eff_src, _pf, rules, res, _notes = await _resolve_positions_and_analytics(
        db, cache, user_id, payload.source, 250
    )
    cand_sym = _norm_symbol(payload.symbol)
    meta, quotes_by_sym, bench = await _load_stock_meta_and_quotes(db, [cand_sym], 250)
    m = meta.get(cand_sym)
    regime = _read_market_regime_out(res.as_of)

    wf = ra.compute_what_if(
        port_result=res,
        candidate_symbol=cand_sym,
        candidate_name=m[1] if m else None,
        candidate_sector=m[2] if m else None,
        candidate_quotes=quotes_by_sym.get(cand_sym, ()),
        bench_quotes=bench,
        planned_amount_yuan=payload.planned_amount_yuan,
        risk_budget_pct=payload.risk_budget_pct,
        atr_multiplier=payload.atr_multiplier,
        rules=rules,
        regime_state=regime.state,
    )
    return sr.WhatIfOut(
        symbol=wf.symbol,
        name=wf.name,
        sector=wf.sector,
        latest_price=wf.latest_price,
        atr_20=wf.atr_20,
        atr_pct=wf.atr_pct,
        stop_distance_pct=wf.stop_distance_pct,
        suggested_amount_yuan=wf.suggested_amount_yuan,
        suggested_shares=wf.suggested_shares,
        planned_amount_yuan=wf.planned_amount_yuan,
        planned_shares=wf.planned_shares,
        planned_weight_pct=wf.planned_weight_pct,
        pre_var_95_pct=wf.pre_var_95_pct,
        post_var_95_pct=wf.post_var_95_pct,
        incremental_var_95_pct=wf.incremental_var_95_pct,
        pre_beta=wf.pre_beta,
        post_beta=wf.post_beta,
        post_sector_weight_pct=wf.post_sector_weight_pct,
        max_corr_with_holdings=wf.max_corr_with_holdings,
        max_corr_symbol=wf.max_corr_symbol,
        passed=wf.passed,
        violations=[
            sr.WhatIfViolationOut(
                rule_key=k,
                severity=sev,  # type: ignore[arg-type]
                detail=det,
            )
            for k, sev, det in wf.violations
        ],
    )


def _stress_to_out(s: ra.StressScenarioResult) -> sr.StressScenarioOut:
    return sr.StressScenarioOut(
        key=s.key,
        name=s.name,
        description=s.description,
        index_shock_pct=s.index_shock_pct,
        estimated_loss_yuan=s.estimated_loss_yuan,
        estimated_loss_pct=s.estimated_loss_pct,
        post_shock_nav=s.post_shock_nav,
        post_shock_drawdown_pct=s.post_shock_drawdown_pct,
        stops_triggered_count=s.stops_triggered_count,
        worst_positions=[
            sr.StressPositionImpactOut(
                symbol=p.symbol,
                name=p.name,
                sector=p.sector,
                shock_pct=p.shock_pct,
                loss_yuan=p.loss_yuan,
                stop_triggered=p.stop_triggered,
            )
            for p in s.worst_positions
        ],
        cro_advice=s.cro_advice,
    )


async def run_stress_tests(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    source: Literal["portfolio", "watchlist"] = "portfolio",
) -> sr.StressTestOut:
    eff_src, _pf, _rules, res, _notes = await _resolve_positions_and_analytics(
        db, cache, user_id, source, 250
    )
    scenarios = ra.compute_stress_tests(res)
    return sr.StressTestOut(
        as_of=res.as_of,
        effective_source=eff_src,
        scenarios=[_stress_to_out(s) for s in scenarios],
    )


async def run_custom_stress(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    payload: sr.CustomStressIn,
) -> sr.StressScenarioOut:
    _eff_src, _pf, _rules, res, _notes = await _resolve_positions_and_analytics(
        db, cache, user_id, payload.source, 250
    )
    sc = ra.compute_single_stress_scenario(
        res,
        key="custom",
        name=f"自定义指数冲击 ({payload.index_shock_pct:.1f}%)",
        description=f"按持仓个股Beta传导沪深300单日冲击 {payload.index_shock_pct:.1f}%",
        index_shock_pct=payload.index_shock_pct,
    )
    return _stress_to_out(sc)


async def get_systemic_risk(db: AsyncSession) -> sr.SystemicRiskOut:
    sent_row = (
        await db.execute(
            select(MarketSentimentDaily)
            .order_by(MarketSentimentDaily.trade_date.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    breadth_row = (
        await db.execute(
            select(MarketBreadthDaily)
            .order_by(MarketBreadthDaily.trade_date.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    nb_row = (
        await db.execute(
            select(NorthboundDaily).order_by(NorthboundDaily.trade_date.desc()).limit(1)
        )
    ).scalar_one_or_none()
    hs_rows = (
        await db.execute(
            select(IndexDaily)
            .where(IndexDaily.ts_code == "000300.SH")
            .order_by(IndexDaily.trade_date.desc())
            .limit(2)
        )
    ).scalars().all()

    as_of = (
        (sent_row.trade_date if sent_row else None)
        or (breadth_row.trade_date if breadth_row else None)
        or (hs_rows[0].trade_date if hs_rows else None)
    )
    regime = _read_market_regime_out(as_of)

    up_down_ratio: float | None = None
    if breadth_row and breadth_row.down_count > 0:
        up_down_ratio = round(breadth_row.up_count / breadth_row.down_count, 2)

    sentiment = sr.SystemicSentimentOut(
        trade_date=sent_row.trade_date if sent_row else None,
        zt_count=sent_row.zt_count if sent_row else None,
        dt_count=sent_row.dt_count if sent_row else None,
        broken_rate=(
            round(sent_row.broken_rate, 2)
            if (sent_row and sent_row.broken_rate is not None)
            else None
        ),
        max_streak=sent_row.max_streak if sent_row else None,
        up_down_ratio=up_down_ratio,
        median_pct=(
            round(breadth_row.median_pct, 2)
            if (breadth_row and breadth_row.median_pct is not None)
            else None
        ),
    )

    hs_close = float(hs_rows[0].close) if hs_rows else None
    hs_pct: float | None = None
    if len(hs_rows) >= 2 and hs_rows[1].close > 0:
        prev_c = float(hs_rows[1].close)
        hs_pct = round((float(hs_rows[0].close) - prev_c) / prev_c * 100.0, 2)

    total_amt_yi = (
        round(float(breadth_row.amount) / 1e8, 2)
        if (breadth_row and breadth_row.amount is not None)
        else None
    )
    nb_net_yi = (
        round(float(nb_row.amount) / 100.0, 2)
        if (nb_row and nb_row.amount is not None)
        else None
    )
    liq_dt = (
        breadth_row.trade_date
        if breadth_row
        else (hs_rows[0].trade_date if hs_rows else None)
    )
    liquidity = sr.SystemicLiquidityOut(
        trade_date=liq_dt,
        total_amount_yi=total_amt_yi,
        northbound_net_yi=nb_net_yi,
        hs300_close=hs_close,
        hs300_pct_chg=hs_pct,
    )

    # Black swan / risk news from content_items if available
    events: list[sr.BlackSwanEventOut] = []
    try:
        c_rows = (
            await db.execute(
                select(ContentItem)
                .order_by(ContentItem.published_at.desc())
                .limit(6)
            )
        ).scalars().all()
        for ci in c_rows:
            title = str(getattr(ci, "title", "") or "")
            sev: Literal["crit", "warn", "info"] = (
                "crit"
                if any(k in title for k in ("退市", "暴跌", "立案", "违约", "停牌", "风险警示"))
                else "warn"
            )
            events.append(
                sr.BlackSwanEventOut(
                    event_id=str(ci.id),
                    title=title,
                    category=str(getattr(ci, "source_type", None) or "资讯"),
                    severity=sev,
                    published_at=getattr(ci, "published_at", None),
                    summary=getattr(ci, "summary", None),
                )
            )
    except Exception:
        events = []

    rec_key = "normal_defense"
    if regime.state == "冰点" or (sent_row and sent_row.dt_count >= 50):
        rec_key = "black_swan_halt"
    elif regime.state == "退潮":
        rec_key = "retreat_trim"
    elif regime.state == "修复":
        rec_key = "repair_probe"

    playbooks = [
        sr.PlaybookOut(
            key="normal_defense",
            title="常态纪律执行手册",
            trigger_condition="市场处于中性/亢奋期，组合回撤 > -5%",
            target_position_pct="60% ~ 90%",
            actions=[
                "单票上限 20%，单一申万行业上限 30%",
                "严格执行三线止损（固定/ATR/MA20 取最严）",
                "新开仓前必须通过事前风控试算",
            ],
            is_recommended=(rec_key == "normal_defense"),
        ),
        sr.PlaybookOut(
            key="retreat_trim",
            title="退潮期降杠杆手册",
            trigger_condition="市场状态进入「退潮」或组合回撤 -5% ~ -8%",
            target_position_pct="35% ~ 60%",
            actions=[
                "禁止新开 Beta > 1.3 的高弹性仓位",
                "对跌破 MA20 趋势线的盈利仓位执行移动止盈",
                "优先削减高相关性拥挤持仓（相关性 >= 0.70）",
            ],
            is_recommended=(rec_key == "retreat_trim"),
        ),
        sr.PlaybookOut(
            key="repair_probe",
            title="修复期试错手册",
            trigger_condition="市场状态由冰点切换至「修复」",
            target_position_pct="40% ~ 60%",
            actions=[
                "单笔试错风险预算控制在净值 0.5%~1.0%",
                "优先选择 20 日均线走平且流动充裕（DTL <= 2天）标的",
                "保持至少 4 只以上低相关性独立押注",
            ],
            is_recommended=(rec_key == "repair_probe"),
        ),
        sr.PlaybookOut(
            key="black_swan_halt",
            title="极端风险熔断手册",
            trigger_condition="市场处于「冰点」/跌停家数 >= 50 或回撤 <= -12%",
            target_position_pct="0% ~ 35%",
            actions=[
                "冻结一切新增开仓，仅允许减仓与对冲",
                "ATR 止损乘数收紧至 1.2×~1.5×",
                "强制完成复盘审计后方可解除熔断",
            ],
            is_recommended=(rec_key == "black_swan_halt"),
        ),
    ]

    return sr.SystemicRiskOut(
        as_of=as_of,
        regime=regime,
        sentiment=sentiment,
        liquidity=liquidity,
        black_swan_events=events,
        recommended_playbook_key=rec_key,
        playbooks=playbooks,
    )


# ── Audit Logs ───────────────────────────────────────────────────────────────


def _audit_to_out(row: RiskAuditLog) -> sr.RiskAuditLogOut:
    return sr.RiskAuditLogOut(
        id=row.id,
        user_id=str(row.user_id),
        portfolio_id=str(row.portfolio_id) if row.portfolio_id else None,
        symbol=row.symbol,
        rule_key=row.rule_key,
        rule_label=row.rule_label,
        severity=row.severity,  # type: ignore[arg-type]
        breach_detail=row.breach_detail,
        action=row.action,  # type: ignore[arg-type]
        reason=row.reason,
        trigger_price=float(row.trigger_price) if row.trigger_price is not None else None,
        trigger_date=row.trigger_date,
        created_at=row.created_at,
    )


async def list_audit_logs(
    db: AsyncSession, user_id: uuid.UUID | str, limit: int = 50
) -> sr.RiskAuditSummaryOut:
    uid = _to_uuid(user_id)
    rows = (
        await db.execute(
            select(RiskAuditLog)
            .where(RiskAuditLog.user_id == uid)
            .order_by(RiskAuditLog.created_at.desc(), RiskAuditLog.id.desc())
            .limit(limit)
        )
    ).scalars().all()

    cutoff = today_sh() - timedelta(days=90)
    rows_90d = (
        await db.execute(
            select(RiskAuditLog).where(
                RiskAuditLog.user_id == uid,
                RiskAuditLog.trigger_date >= cutoff,
            )
        )
    ).scalars().all()

    overrides_90d = [r for r in rows_90d if r.action == "overridden"]
    executed_90d = [r for r in rows_90d if r.action == "executed"]

    # Estimate override cost for overridden logs with symbol + trigger_price
    override_syms = list({r.symbol for r in overrides_90d if r.symbol and r.trigger_price})
    total_cost = 0.0
    if override_syms:
        latest_px = await _load_latest_prices_for_symbols(db, override_syms)
        pf = await get_portfolio_readonly(db, uid)
        shares_by_sym = {p.symbol: p.shares for p in pf.positions}
        for r in overrides_90d:
            if r.symbol and r.trigger_price is not None:
                cur_px = latest_px.get(r.symbol)
                sh = shares_by_sym.get(r.symbol, 0.0)
                if cur_px is not None and sh > 0 and cur_px < float(r.trigger_price):
                    total_cost += (float(r.trigger_price) - cur_px) * sh

    return sr.RiskAuditSummaryOut(
        items=[_audit_to_out(r) for r in rows],
        total_overrides_90d=len(overrides_90d),
        total_executed_90d=len(executed_90d),
        total_override_cost_yuan=round(total_cost, 2),
    )


async def create_audit_log(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskAuditCreateIn
) -> sr.RiskAuditLogOut:
    uid = _to_uuid(user_id)
    pf = await get_portfolio_readonly(db, uid)
    pf_uuid = uuid.UUID(pf.id) if pf.id else None
    sym = _norm_symbol(payload.symbol) if payload.symbol else None
    row = RiskAuditLog(
        user_id=uid,
        portfolio_id=pf_uuid,
        symbol=sym,
        rule_key=payload.rule_key,
        rule_label=payload.rule_label,
        severity=payload.severity,
        breach_detail=payload.breach_detail,
        action=payload.action,
        reason=payload.reason.strip() if payload.reason else None,
        trigger_price=payload.trigger_price,
        trigger_date=today_sh(),
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return _audit_to_out(row)
