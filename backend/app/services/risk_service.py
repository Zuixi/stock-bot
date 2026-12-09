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


# ── Portfolio & Positions CRUD ───────────────────────────────────────────────


async def _load_stock_names(db: AsyncSession, symbols: list[str]) -> dict[str, str]:
    if not symbols:
        return {}
    rows = (
        await db.execute(select(Stock.symbol, Stock.name).where(Stock.symbol.in_(symbols)))
    ).all()
    return {sym: name for sym, name in rows if name}


async def get_portfolio_readonly(db: AsyncSession, user_id: uuid.UUID | str) -> sr.RiskPortfolioOut:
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
    rules, _, _ = await get_rules(db, uid)
    names = await _load_stock_names(db, [p.symbol for p in pf.positions])
    return _portfolio_to_out(pf, rules, names)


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


def _pos_to_out(
    pos: RiskPosition, rules: ra.RiskRules, names: dict[str, str]
) -> sr.RiskPositionRecordOut:
    return sr.RiskPositionRecordOut(
        id=str(pos.id),
        symbol=pos.symbol,
        name=names.get(pos.symbol),
        shares=float(pos.shares),
        cost_price=float(pos.cost_price),
        fixed_stop_pct=(
            float(pos.fixed_stop_pct)
            if pos.fixed_stop_pct is not None
            else rules.default_fixed_stop_pct
        ),
        atr_multiplier=(
            float(pos.atr_multiplier)
            if pos.atr_multiplier is not None
            else rules.default_atr_multiplier
        ),
        custom_stop_price=(
            float(pos.custom_stop_price) if pos.custom_stop_price is not None else None
        ),
        notes=pos.notes,
        updated_at=pos.updated_at,
    )


def _portfolio_to_out(
    pf: RiskPortfolio, rules: ra.RiskRules, names: dict[str, str]
) -> sr.RiskPortfolioOut:
    return sr.RiskPortfolioOut(
        id=str(pf.id),
        name=pf.name,
        cash=float(pf.cash),
        peak_nav=float(pf.peak_nav) if pf.peak_nav is not None else None,
        positions=[_pos_to_out(p, rules, names) for p in pf.positions],
    )


async def update_portfolio(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskPortfolioUpdateIn
) -> sr.RiskPortfolioOut:
    uid = _to_uuid(user_id)
    pf = await _get_or_create_portfolio(db, uid)
    if payload.name is not None:
        pf.name = payload.name.strip()
    if payload.cash is not None:
        pf.cash = payload.cash
    if payload.peak_nav is not None:
        pf.peak_nav = payload.peak_nav
    await db.flush()
    await db.refresh(pf, attribute_names=["positions"])
    rules, _, _ = await get_rules(db, uid)
    names = await _load_stock_names(db, [p.symbol for p in pf.positions])
    return _portfolio_to_out(pf, rules, names)


async def upsert_position(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskPositionUpsertIn
) -> sr.RiskPositionRecordOut:
    uid = _to_uuid(user_id)
    pf = await _get_or_create_portfolio(db, uid)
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
    rules, _, _ = await get_rules(db, uid)
    names = await _load_stock_names(db, [sym])
    return _pos_to_out(pos, rules, names)


async def patch_position(
    db: AsyncSession, user_id: uuid.UUID | str, symbol: str, payload: sr.RiskPositionPatchIn
) -> sr.RiskPositionRecordOut | None:
    uid = _to_uuid(user_id)
    pf = await _get_or_create_portfolio(db, uid)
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
    rules, _, _ = await get_rules(db, uid)
    names = await _load_stock_names(db, [sym])
    return _pos_to_out(pos, rules, names)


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
    uid = _to_uuid(user_id)
    pf = await _get_or_create_portfolio(db, uid)
    if payload.cash is not None:
        pf.cash = payload.cash

    items_to_upsert = list(payload.positions)
    if payload.from_watchlist:
        wl_items = await _load_watchlist_symbols(db, uid)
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

    if payload.replace and items_to_upsert:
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
    rules, _, _ = await get_rules(db, uid)
    names = await _load_stock_names(db, [p.symbol for p in pf.positions])
    return _portfolio_to_out(pf, rules, names)


# ── Rules Config ─────────────────────────────────────────────────────────────


async def get_rules(
    db: AsyncSession, user_id: uuid.UUID | str
) -> tuple[ra.RiskRules, datetime | None, str | None]:
    uid = _to_uuid(user_id)
    stmt = select(RiskRuleConfig).where(RiskRuleConfig.user_id == uid)
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return ra.RiskRules(), None, None
    return ra.merge_rules(row.rules), row.updated_at, str(row.id)


# Back-compat helper used internally
async def _get_rules_pair(
    db: AsyncSession, user_id: uuid.UUID | str
) -> tuple[ra.RiskRules, datetime | None]:
    rules, updated_at, _ = await get_rules(db, user_id)
    return rules, updated_at


def _rules_to_out(
    rules: ra.RiskRules, updated_at: datetime | None, rule_id: str | None = None
) -> sr.RiskRuleConfigOut:
    return sr.RiskRuleConfigOut(
        id=rule_id,
        max_single_position_pct=rules.max_single_position_pct,
        max_sector_pct=rules.max_sector_pct,
        dd_warn_pct=rules.dd_warn_pct,
        dd_defense_pct=rules.dd_defense_pct,
        dd_halt_pct=rules.dd_halt_pct,
        default_fixed_stop_pct=rules.default_fixed_stop_pct,
        default_atr_multiplier=rules.default_atr_multiplier,
        corr_warn_threshold=rules.corr_warn_threshold,
        min_dtl_days_warn=rules.min_dtl_days_warn,
        vol_budget_pct=rules.vol_budget_pct,
        enforce_hard_block=rules.enforce_hard_block,
        enable_unlock_alert=rules.enable_unlock_alert,
        enable_regulatory_alert=rules.enable_regulatory_alert,
        updated_at=updated_at,
    )


async def get_rules_out(db: AsyncSession, user_id: uuid.UUID | str) -> sr.RiskRuleConfigOut:
    rules, updated_at, rid = await get_rules(db, user_id)
    return _rules_to_out(rules, updated_at, rid)


async def update_rules(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskRuleConfigUpdateIn
) -> sr.RiskRuleConfigOut:
    uid = _to_uuid(user_id)
    current, _, _ = await get_rules(db, uid)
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
    return _rules_to_out(new_rules, row.updated_at, str(row.id))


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


async def _load_latest_prices_for_symbols(db: AsyncSession, symbols: list[str]) -> dict[str, float]:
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
                (DailyQuote.stock_id == subq.c.stock_id) & (DailyQuote.trade_date == subq.c.max_dt),
            )
        )
    ).all()
    return {id_to_sym[sid]: float(close) for sid, close in rows if sid in id_to_sym}


async def _load_stock_meta_and_quotes(
    db: AsyncSession,
    symbols: list[str],
    window_days: int,
) -> tuple[
    dict[str, tuple[int, str, str | None, str | None]],
    dict[str, tuple[ra.QuoteBar, ...]],
    tuple[ra.QuoteBar, ...],
]:
    if not symbols:
        bench = await _load_bench_quotes(db, window_days)
        return {}, {}, bench

    stocks = (await db.execute(select(Stock).where(Stock.symbol.in_(symbols)))).scalars().all()
    stock_by_sym: dict[str, Stock] = {s.symbol: s for s in stocks}
    stock_ids = [s.id for s in stocks]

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

    meta: dict[str, tuple[int, str, str | None, str | None]] = {}
    for sym in symbols:
        st = stock_by_sym.get(sym)
        if st is not None:
            sec = sector_by_sym.get(sym) or st.industry
            meta[sym] = (st.id, st.name, sec, st.exchange)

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
    meta: dict[str, tuple[int, str, str | None, str | None]],
    as_of: date | None,
    rules: ra.RiskRules,
) -> tuple[dict[str, list[ra.RedFlagItem]], list[str]]:
    flags: dict[str, list[ra.RedFlagItem]] = {sym: [] for sym in meta}
    notes: list[str] = []
    if not meta:
        return flags, notes

    id_to_sym = {sid: sym for sym, (sid, _name, _sec, _ex) in meta.items()}
    stock_ids = list(id_to_sym)

    # 1. Pledge stat
    try:
        async with db.begin_nested():
            pledge_rows = (
                (
                    await db.execute(
                        select(CompanyPledgeStat)
                        .where(CompanyPledgeStat.stock_id.in_(stock_ids))
                        .order_by(
                            CompanyPledgeStat.stock_id.asc(), CompanyPledgeStat.end_date.desc()
                        )
                    )
                )
                .scalars()
                .all()
            )
            seen_p: set[int] = set()
            for p_row in pledge_rows:
                if p_row.stock_id in seen_p:
                    continue
                seen_p.add(p_row.stock_id)
                if p_row.pledge_ratio is not None and p_row.pledge_ratio >= 30.0:
                    sym = id_to_sym[p_row.stock_id]
                    lvl = "crit" if p_row.pledge_ratio >= 50.0 else "warn"
                    flags[sym].append(
                        ra.RedFlagItem(
                            level=lvl,
                            code="pledge",
                            label=f"高质押 {p_row.pledge_ratio:.1f}%",
                        )
                    )
    except Exception as exc:
        logger.debug("pledge red-flag query skipped: %s", exc)
        notes.append("股权质押数据暂不可用")

    # 2. Audit opinion
    try:
        async with db.begin_nested():
            audit_rows = (
                (
                    await db.execute(
                        select(CompanyAuditOpinion)
                        .where(CompanyAuditOpinion.stock_id.in_(stock_ids))
                        .order_by(
                            CompanyAuditOpinion.stock_id.asc(), CompanyAuditOpinion.end_date.desc()
                        )
                    )
                )
                .scalars()
                .all()
            )
            seen_a: set[int] = set()
            for a_row in audit_rows:
                if a_row.stock_id in seen_a:
                    continue
                seen_a.add(a_row.stock_id)
                if a_row.audit_result and "标准无保留" not in a_row.audit_result:
                    sym = id_to_sym[a_row.stock_id]
                    flags[sym].append(
                        ra.RedFlagItem(
                            level="crit",
                            code="audit",
                            label=f"非标审计({a_row.audit_result})",
                        )
                    )
    except Exception as exc:
        logger.debug("audit red-flag query skipped: %s", exc)
        notes.append("审计意见数据暂不可用")

    # 3. Upcoming 30d share unlock
    if rules.enable_unlock_alert:
        try:
            async with db.begin_nested():
                ref_dt = as_of or today_sh()
                hi_dt = ref_dt + timedelta(days=30)
                ts_codes = (
                    [f"{sym}.SH" for sym in meta]
                    + [f"{sym}.SZ" for sym in meta]
                    + [f"{sym}.BJ" for sym in meta]
                )
                unlock_rows = (
                    (
                        await db.execute(
                            select(ShareFloat).where(
                                ShareFloat.ts_code.in_(ts_codes),
                                ShareFloat.float_date >= ref_dt,
                                ShareFloat.float_date <= hi_dt,
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for u_row in unlock_rows:
                    if u_row.float_ratio is not None and u_row.float_ratio >= 5.0:
                        sym = _norm_symbol(u_row.ts_code)
                        if sym in flags:
                            flags[sym].append(
                                ra.RedFlagItem(
                                    level="warn",
                                    code="unlock",
                                    label=f"{u_row.float_date} 解禁 {u_row.float_ratio:.1f}%",
                                )
                            )
        except Exception as exc:
            logger.debug("share_floats red-flag query skipped: %s", exc)
            notes.append("限售解禁数据暂不可用")

    # 4. Earnings guidance negative
    try:
        async with db.begin_nested():
            ref_dt = as_of or today_sh()
            lo_dt = ref_dt - timedelta(days=60)
            earn_rows = (
                (
                    await db.execute(
                        select(CompanyEarningsEvent)
                        .where(
                            CompanyEarningsEvent.stock_id.in_(stock_ids),
                            CompanyEarningsEvent.ann_date >= lo_dt,
                        )
                        .order_by(CompanyEarningsEvent.ann_date.desc())
                    )
                )
                .scalars()
                .all()
            )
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
                            level="warn",
                            code="earnings",
                            label=f"业绩{e_row.event_type}",
                        )
                    )
    except Exception as exc:
        logger.debug("earnings red-flag query skipped: %s", exc)
        notes.append("业绩预告数据暂不可用")

    # 5. Regulatory anomaly radar
    if rules.enable_regulatory_alert and cache is not None:
        try:
            async with db.begin_nested():
                radar = await regulatory_anomaly_service.get_radar(cache, as_of, 10)
                for item in radar.get("items", []):
                    sym = _norm_symbol(str(item.get("symbol") or ""))
                    status = str(item.get("status") or "")
                    if sym in flags and status in ("triggered", "near"):
                        lvl = "crit" if status == "triggered" else "warn"
                        flags[sym].append(
                            ra.RedFlagItem(
                                level=lvl,
                                code="regulatory",
                                label=f"监管异动({status})",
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
    uid = _to_uuid(user_id)
    pf = await get_portfolio_readonly(db, uid)
    rules, _, _ = await get_rules(db, uid)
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
        flags_by_sym, rf_notes = await _load_red_flags(db, cache, meta, as_of_cand, rules)
        notes.extend(rf_notes)
        for p in pf.positions:
            m = meta.get(p.symbol)
            pos_inputs.append(
                ra.PositionInput(
                    symbol=p.symbol,
                    shares=p.shares,
                    cost_price=p.cost_price,
                    name=m[1] if m else p.name,
                    exchange=m[3] if m else None,
                    sector=m[2] if m else None,
                    fixed_stop_pct=p.fixed_stop_pct,
                    atr_multiplier=p.atr_multiplier,
                    custom_stop_price=p.custom_stop_price,
                    quotes=quotes_by_sym.get(p.symbol, ()),
                    red_flags=tuple(flags_by_sym.get(p.symbol, ())),
                )
            )
    else:
        wl_symbols = await _load_watchlist_symbols(db, uid)
        if wl_symbols:
            effective_source = "watchlist"
            meta, quotes_by_sym, bench = await _load_stock_meta_and_quotes(
                db, wl_symbols, window_days
            )
            as_of_cand = bench[-1].trade_date if bench else None
            flags_by_sym, rf_notes = await _load_red_flags(db, cache, meta, as_of_cand, rules)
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
                        exchange=m[3] if m else None,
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
            streak_days=view.duration_days,
            sentiment_pctile=None,
            available=view.state is not None,
        )
    except Exception:
        return sr.RiskMarketRegimeOut(
            state=None,
            since=None,
            streak_days=None,
            sentiment_pctile=None,
            available=False,
        )


# ── Dashboard, What-If, Stress, Systemic ─────────────────────────────────────


async def get_dashboard(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    source: Literal["portfolio", "watchlist"] = "portfolio",
    window_days: int = 250,
) -> sr.RiskDashboardOut:
    uid = _to_uuid(user_id)
    eff_src, pf, rules, res, notes = await _resolve_positions_and_analytics(
        db, cache, uid, source, window_days
    )
    regime = _read_market_regime_out(res.as_of)
    audit_summary = await list_audit_logs(db, uid, limit=100)

    # Map today's resolved actions by (rule_key, symbol)
    today = today_sh()
    resolved_rows = (
        (
            await db.execute(
                select(RiskAuditLog)
                .where(RiskAuditLog.user_id == uid, RiskAuditLog.trigger_date == today)
                .order_by(RiskAuditLog.created_at.desc(), RiskAuditLog.id.desc())
            )
        )
        .scalars()
        .all()
    )
    resolved_map: dict[tuple[str, str], str] = {}
    for r in resolved_rows:
        key = (r.rule_key, r.symbol or "")
        if key not in resolved_map:
            resolved_map[key] = _db_action_to_api(r.action)

    return sr.RiskDashboardOut(
        as_of=res.as_of,
        requested_source=source,
        effective_source=eff_src,
        window_days=window_days,
        sample_days=res.sample_days,
        portfolio_meta=sr.RiskPortfolioMetaOut(
            id=pf.id if eff_src == "portfolio" else None,
            name=pf.name if eff_src == "portfolio" else "自选等权模拟组合",
            total_nav=res.total_nav,
            market_value=res.market_value,
            cash=res.cash,
            position_pct=res.position_pct,
            peak_nav=res.peak_nav,
            current_drawdown_pct=res.current_drawdown_pct,
            recovery_needed_pct=res.recovery_needed_pct,
            position_count=len(res.positions),
        ),
        glidepath=sr.RiskGlidepathOut(
            current_tier=res.active_tier.level,  # type: ignore[arg-type]
            current_tier_label=res.active_tier.label,
            max_position_pct=res.active_tier.max_pos_pct,
            single_cap_pct=res.effective_single_cap_pct,
            overweight_pct=res.overweight_pct,
            tiers=[
                sr.DrawdownTierSchema(
                    level=t.level,  # type: ignore[arg-type]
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
        ),
        kpis=sr.RiskKpisOut(
            risk_budget_used_pct=res.risk_budget_used_pct,
            annualized_vol_pct=res.annualized_vol_pct,
            vol_budget_pct=rules.vol_budget_pct,
            var_95_yuan=res.var_95_yuan,
            var_95_pct=res.var_95_pct,
            cvar_95_yuan=res.cvar_95_yuan,
            cvar_95_pct=res.cvar_95_pct,
            var_99_yuan=res.var_99_yuan,
            var_99_pct=res.var_99_pct,
            portfolio_beta=res.portfolio_beta,
            effective_n=res.effective_n,
            weighted_dtl_days=res.weighted_dtl_days,
            override_count_90d=audit_summary.override_count_90d,
            override_cost_90d_yuan=audit_summary.override_cost_90d_yuan,
            insufficient_history=res.insufficient_history,
            missing_reason=res.missing_reason,
        ),
        market_regime=regime,
        breaches=[
            sr.RiskBreachOut(
                id=b.id,
                rule_key=b.rule_key,
                rule_label=b.rule_label,
                severity=b.severity,  # type: ignore[arg-type]
                symbol=b.symbol,
                name=b.name,
                detail=b.detail,
                suggestion=b.suggestion,
                trigger_price=b.trigger_price,
                resolved_action=resolved_map.get((b.rule_key, b.symbol or "")),
            )
            for b in res.breaches
        ],
        underwater_series=[
            sr.UnderwaterPointOut(
                trade_date=u.trade_date,
                nav_index=u.nav_index,
                drawdown_pct=u.drawdown_pct,
            )
            for u in res.underwater_series
        ],
        positions=[
            sr.RiskPositionAnalyticsOut(
                symbol=p.symbol,
                name=p.name,
                exchange=p.exchange,
                sw_l1=p.sw_l1,
                shares=p.shares,
                cost_price=p.cost_price,
                latest_price=p.latest_price,
                market_value=p.market_value,
                pnl_yuan=p.pnl_yuan,
                pnl_pct=p.pnl_pct,
                weight_pct=p.weight_pct,
                cap_pct=p.cap_pct,
                atr_20=p.atr_20,
                atr_pct=p.atr_pct,
                ma20=p.ma20,
                fixed_stop_pct=p.fixed_stop_pct,
                atr_multiplier=p.atr_multiplier,
                fixed_stop_price=p.fixed_stop_price,
                atr_stop_price=p.atr_stop_price,
                tech_stop_price=p.tech_stop_price,
                custom_stop_price=p.custom_stop_price,
                effective_stop_price=p.effective_stop_price,
                stop_source=p.stop_source,  # type: ignore[arg-type]
                stop_buffer_pct=p.stop_buffer_pct,
                max_stop_loss_yuan=p.max_stop_loss_yuan,
                mcr_pct=p.mcr_pct,
                beta=p.beta,
                dtl_days=p.dtl_days,
                sample_days=p.sample_days,
                red_flags=[
                    sr.RedFlagOut(
                        level=rf.level,  # type: ignore[arg-type]
                        code=rf.code,
                        label=rf.label,
                    )
                    for rf in p.red_flags
                ],
            )
            for p in res.positions
        ],
        sector_exposures=[
            sr.SectorExposureOut(
                sector=s.sector,
                weight_pct=s.weight_pct,
                cap_pct=s.cap_pct,
                breached=s.breached,
                symbols=list(s.symbols),
            )
            for s in res.sector_exposures
        ],
        correlation=sr.CorrelationMatrixOut(
            symbols=list(res.corr_symbols),
            names=list(res.corr_names),
            matrix=[list(row) for row in res.corr_matrix],
            high_corr_pairs=[
                sr.HighCorrPairOut(a=a, a_name=an, b=b, b_name=bn, corr=c)
                for a, an, b, bn, c in res.high_corr_pairs
            ],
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
        regime_state=regime.state or "中性",
    )
    return sr.WhatIfOut(
        symbol=wf.symbol,
        name=wf.name,
        latest_price=wf.latest_price,
        planned_amount_yuan=wf.planned_amount_yuan,
        planned_shares=wf.planned_shares,
        atr_20=wf.atr_20,
        atr_stop_price=wf.atr_stop_price,
        atr_suggested_amount_yuan=wf.atr_suggested_amount_yuan,
        atr_suggested_shares=wf.atr_suggested_shares,
        risk_per_share=wf.risk_per_share,
        planned_risk_yuan=wf.planned_risk_yuan,
        risk_budget_yuan=wf.risk_budget_yuan,
        pre_weight_pct=wf.pre_weight_pct,
        post_weight_pct=wf.post_weight_pct,
        single_cap_pct=wf.single_cap_pct,
        sector=wf.sector,
        pre_sector_pct=wf.pre_sector_pct,
        post_sector_pct=wf.post_sector_pct,
        sector_cap_pct=wf.sector_cap_pct,
        pre_var_95_yuan=wf.pre_var_95_yuan,
        post_var_95_yuan=wf.post_var_95_yuan,
        var_delta_yuan=wf.var_delta_yuan,
        max_corr_symbol=wf.max_corr_symbol,
        max_corr_name=wf.max_corr_name,
        max_corr_value=wf.max_corr_value,
        verdict=wf.verdict,  # type: ignore[arg-type]
        checks=[
            sr.WhatIfCheckOut(
                key=c.key,
                label=c.label,
                status=c.status,  # type: ignore[arg-type]
                detail=c.detail,
            )
            for c in wf.checks
        ],
        missing_reason=wf.missing_reason,
    )


def _stress_to_out(s: ra.StressScenarioResult) -> sr.StressScenarioOut:
    return sr.StressScenarioOut(
        key=s.key,
        name=s.name,
        description=s.description,
        index_shock_pct=s.index_shock_pct,
        estimated_pnl_yuan=s.estimated_pnl_yuan,
        estimated_pnl_pct=s.estimated_pnl_pct,
        post_nav=s.post_nav,
        post_drawdown_pct=s.post_drawdown_pct,
        post_tier=s.post_tier,  # type: ignore[arg-type]
        post_tier_label=s.post_tier_label,
        top_impacts=[
            sr.StressPositionImpactOut(
                symbol=p.symbol,
                name=p.name,
                beta=p.beta,
                shock_pct=p.shock_pct,
                pnl_yuan=p.pnl_yuan,
            )
            for p in s.top_impacts
        ],
    )


async def run_stress_tests(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    source: Literal["portfolio", "watchlist"] = "portfolio",
) -> sr.StressTestOut:
    eff_src, _pf, rules, res, notes = await _resolve_positions_and_analytics(
        db, cache, user_id, source, 250
    )
    scenarios = ra.compute_stress_tests(res, rules=rules)
    return sr.StressTestOut(
        as_of=res.as_of,
        source=eff_src,
        total_nav=res.total_nav,
        scenarios=[_stress_to_out(s) for s in scenarios],
        unavailable_notes=notes,
    )


async def run_custom_stress(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    payload: sr.CustomStressIn,
) -> sr.StressScenarioOut:
    _eff_src, _pf, rules, res, _notes = await _resolve_positions_and_analytics(
        db, cache, user_id, payload.source, 250
    )
    sc = ra.compute_single_stress_scenario(
        res,
        key="custom",
        name=f"自定义指数冲击 ({payload.index_shock_pct:.1f}%)",
        description=f"按持仓个股Beta传导沪深300单日冲击 {payload.index_shock_pct:.1f}%",
        index_shock_pct=payload.index_shock_pct,
        rules=rules,
    )
    return _stress_to_out(sc)


async def get_systemic_risk(db: AsyncSession) -> sr.SystemicRiskOut:
    sent_row = None
    try:
        async with db.begin_nested():
            sent_row = (
                await db.execute(
                    select(MarketSentimentDaily)
                    .order_by(MarketSentimentDaily.trade_date.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
    except Exception as exc:
        logger.debug("market_sentiment_daily skipped: %s", exc)

    breadth_row = None
    try:
        async with db.begin_nested():
            breadth_row = (
                await db.execute(
                    select(MarketBreadthDaily)
                    .order_by(MarketBreadthDaily.trade_date.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
    except Exception as exc:
        logger.debug("market_breadth_daily skipped: %s", exc)

    hs_row = None
    try:
        async with db.begin_nested():
            hs_row = (
                await db.execute(
                    select(IndexDaily)
                    .where(IndexDaily.ts_code == "000300.SH")
                    .order_by(IndexDaily.trade_date.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
    except Exception as exc:
        logger.debug("index_dailies skipped: %s", exc)

    as_of = (
        (sent_row.trade_date if sent_row else None)
        or (breadth_row.trade_date if breadth_row else None)
        or (hs_row.trade_date if hs_row else None)
    )
    reg_out = _read_market_regime_out(as_of)

    regime_labels = {
        "亢奋": "亢奋期 · 注意止盈",
        "冰点": "冰点期 · 严控仓位",
        "退潮": "退潮期 · 防守减仓",
        "修复": "修复期 · 逐步试错",
        "中性": "中性震荡 · 纪律执行",
    }
    sys_regime = sr.SystemicMarketRegimeOut(
        state=reg_out.state,
        label=regime_labels.get(reg_out.state or "", reg_out.state),
        since=reg_out.since,
        streak_days=reg_out.streak_days,
        available=reg_out.available,
    )

    sent_avail = sent_row is not None
    sentiment = sr.SystemicSentimentOut(
        percentile=None,
        state=reg_out.state,
        available=sent_avail,
    )

    total_amt_yi = (
        round(float(breadth_row.amount) / 1e8, 2)
        if (breadth_row and breadth_row.amount is not None)
        else None
    )
    liq_avail = breadth_row is not None or sent_row is not None
    liquidity = sr.SystemicLiquidityOut(
        turnover_yi=total_amt_yi,
        turnover_pctile=None,
        limit_down_count=sent_row.dt_count if sent_row else None,
        limit_up_count=(
            sent_row.zt_count if sent_row else (breadth_row.limit_up_count if breadth_row else None)
        ),
        broken_rate=(
            round(sent_row.broken_rate, 2)
            if (sent_row and sent_row.broken_rate is not None)
            else None
        ),
        available=liq_avail,
    )

    events: list[sr.BlackSwanEventOut] = []
    try:
        async with db.begin_nested():
            c_rows = (
                (
                    await db.execute(
                        select(ContentItem).order_by(ContentItem.published_at.desc()).limit(6)
                    )
                )
                .scalars()
                .all()
            )
            for ci in c_rows:
                title = str(getattr(ci, "title", "") or "")
                sev: Literal["crit", "warn", "info"] = (
                    "crit"
                    if any(k in title for k in ("退市", "暴跌", "立案", "违约", "停牌", "风险警示"))
                    else "warn"
                )
                pub_at = getattr(ci, "published_at", None)
                events.append(
                    sr.BlackSwanEventOut(
                        id=str(ci.id),
                        date=pub_at.date().isoformat() if pub_at else today_sh().isoformat(),
                        severity=sev,
                        title=title,
                        symbol=None,
                        name=None,
                        detail=str(getattr(ci, "summary", None) or title),
                        category=str(getattr(ci, "source_type", None) or "资讯"),
                    )
                )
    except Exception as exc:
        logger.debug("content_items skipped: %s", exc)
        events = []

    rec_key: Literal["normal", "retreat", "crisis"] = "normal"
    if reg_out.state == "冰点" or (sent_row and sent_row.dt_count >= 50):
        rec_key = "crisis"
    elif reg_out.state == "退潮":
        rec_key = "retreat"

    playbooks = [
        sr.PlaybookOut(
            key="normal",
            title="常态纪律执行手册",
            subtitle="中性 / 修复 / 亢奋期",
            trigger_desc="市场处于中性/修复/亢奋期，组合回撤 > -5%",
            max_position_pct=90.0,
            checklist=[
                sr.PlaybookChecklistItemOut(
                    id="norm_1",
                    label="单票与行业上限校验",
                    action="确认单票 <= 20%，单一申万行业 <= 30%",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="norm_2",
                    label="三线止损跟踪",
                    action="严格执行固定/ATR/MA20 最严止损线",
                    priority="medium",
                ),
            ],
        ),
        sr.PlaybookOut(
            key="retreat",
            title="退潮期降杠杆手册",
            subtitle="情绪退潮 / 警戒回撤",
            trigger_desc="市场状态进入「退潮」或组合回撤 -5% ~ -8%",
            max_position_pct=60.0,
            checklist=[
                sr.PlaybookChecklistItemOut(
                    id="ret_1",
                    label="禁止新开高 Beta 仓位",
                    action="停止买入 Beta > 1.3 的高弹性标的",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="ret_2",
                    label="兑现跌破 MA20 持仓",
                    action="对跌破 20 日均线的盈利仓位执行移动止盈",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="ret_3",
                    label="降低相关性拥挤度",
                    action="优先削减相关性 >= 0.70 的同质化持仓",
                    priority="medium",
                ),
            ],
        ),
        sr.PlaybookOut(
            key="crisis",
            title="极端风险熔断手册",
            subtitle="冰点 / 千股跌停 / 熔断回撤",
            trigger_desc="市场处于「冰点」、跌停家数 >= 50 或回撤 <= -12%",
            max_position_pct=35.0,
            checklist=[
                sr.PlaybookChecklistItemOut(
                    id="cri_1",
                    label="冻结新增开仓",
                    action="仅允许减仓与风险对冲，禁止开立新多头仓位",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="cri_2",
                    label="收紧 ATR 止损乘数",
                    action="将 ATR 止损乘数下调至 1.2×~1.5×",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="cri_3",
                    label="强制审计复盘",
                    action="所有违约或覆写必须录入风控审计日志后方可解锁",
                    priority="medium",
                ),
            ],
        ),
    ]

    return sr.SystemicRiskOut(
        as_of=as_of,
        market_regime=sys_regime,
        sentiment=sentiment,
        liquidity=liquidity,
        black_swan_events=events,
        recommended_playbook_key=rec_key,
        playbooks=playbooks,
    )


# ── Audit Logs ───────────────────────────────────────────────────────────────


def _api_action_to_db(action: str) -> str:
    if action in ("execute", "executed"):
        return "executed"
    if action in ("override", "overridden"):
        return "overridden"
    return "acknowledged"


def _db_action_to_api(action: str) -> Literal["execute", "override"]:
    return "override" if action == "overridden" else "execute"


async def _load_forward_closes_and_latest(
    db: AsyncSession,
    symbols: list[str],
    min_trigger_date: date,
) -> tuple[dict[str, list[tuple[date, float]]], dict[str, float]]:
    if not symbols:
        return {}, {}
    stocks = (await db.execute(select(Stock).where(Stock.symbol.in_(symbols)))).scalars().all()
    if not stocks:
        return {}, {}
    id_to_sym = {s.id: s.symbol for s in stocks}
    rows = (
        await db.execute(
            select(DailyQuote.stock_id, DailyQuote.trade_date, DailyQuote.close)
            .where(
                DailyQuote.stock_id.in_(list(id_to_sym)),
                DailyQuote.trade_date >= min_trigger_date,
            )
            .order_by(DailyQuote.stock_id.asc(), DailyQuote.trade_date.asc())
        )
    ).all()
    series: dict[str, list[tuple[date, float]]] = {s: [] for s in symbols}
    latest: dict[str, float] = {}
    for sid, td, close in rows:
        sym = id_to_sym.get(sid)
        if sym is not None:
            c = float(close)
            series[sym].append((td, c))
            latest[sym] = c
    return series, latest


def _audit_to_out(
    row: RiskAuditLog,
    names: dict[str, str],
    quote_series: dict[str, list[tuple[date, float]]],
    latest_px: dict[str, float],
    shares_by_sym: dict[str, float],
) -> sr.RiskAuditLogOut:
    sym = row.symbol
    trig_px = float(row.trigger_price) if row.trigger_price is not None else None
    price_5d: float | None = None
    price_10d: float | None = None
    impact_5d_yuan: float | None = None
    impact_10d_yuan: float | None = None
    override_cost_yuan: float | None = None

    if sym and row.action == "overridden":
        after_bars = [c for td, c in quote_series.get(sym, []) if td > row.trigger_date]
        if len(after_bars) >= 5:
            price_5d = round(after_bars[4], 4)
        if len(after_bars) >= 10:
            price_10d = round(after_bars[9], 4)

        if trig_px is not None:
            held_sh = shares_by_sym.get(sym, 0.0)
            shares_basis = held_sh if held_sh > 0 else 100.0
            if price_5d is not None:
                impact_5d_yuan = round((price_5d - trig_px) * shares_basis, 2)
            if price_10d is not None:
                impact_10d_yuan = round((price_10d - trig_px) * shares_basis, 2)
            if impact_10d_yuan is not None:
                override_cost_yuan = impact_10d_yuan
            elif impact_5d_yuan is not None:
                override_cost_yuan = impact_5d_yuan
            elif sym in latest_px:
                override_cost_yuan = round((latest_px[sym] - trig_px) * shares_basis, 2)

    return sr.RiskAuditLogOut(
        id=str(row.id),
        created_at=row.created_at,
        rule_key=row.rule_key,
        rule_label=row.rule_label,
        symbol=sym,
        name=names.get(sym) if sym else None,
        action=_db_action_to_api(row.action),
        reason=row.reason,
        trigger_price=trig_px,
        price_5d=price_5d,
        price_10d=price_10d,
        impact_5d_yuan=impact_5d_yuan,
        impact_10d_yuan=impact_10d_yuan,
        override_cost_yuan=override_cost_yuan,
    )


async def list_audit_logs(
    db: AsyncSession, user_id: uuid.UUID | str, limit: int = 50
) -> sr.RiskAuditSummaryOut:
    uid = _to_uuid(user_id)
    rows = (
        (
            await db.execute(
                select(RiskAuditLog)
                .where(RiskAuditLog.user_id == uid)
                .order_by(RiskAuditLog.created_at.desc(), RiskAuditLog.id.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )

    cutoff = today_sh() - timedelta(days=90)
    rows_90d = (
        (
            await db.execute(
                select(RiskAuditLog).where(
                    RiskAuditLog.user_id == uid,
                    RiskAuditLog.trigger_date >= cutoff,
                )
            )
        )
        .scalars()
        .all()
    )

    all_syms = list({r.symbol for r in (*rows, *rows_90d) if r.symbol})
    names = await _load_stock_names(db, all_syms)

    overridden_rows = [r for r in (*rows, *rows_90d) if r.action == "overridden" and r.symbol]
    quote_series: dict[str, list[tuple[date, float]]] = {}
    latest_px: dict[str, float] = {}
    shares_by_sym: dict[str, float] = {}
    if overridden_rows:
        min_dt = min(r.trigger_date for r in overridden_rows)
        ovr_syms = list({r.symbol for r in overridden_rows if r.symbol})
        quote_series, latest_px = await _load_forward_closes_and_latest(db, ovr_syms, min_dt)
        pf = await get_portfolio_readonly(db, uid)
        shares_by_sym = {p.symbol: p.shares for p in pf.positions}

    out_items = [_audit_to_out(r, names, quote_series, latest_px, shares_by_sym) for r in rows]
    out_90d = [_audit_to_out(r, names, quote_series, latest_px, shares_by_sym) for r in rows_90d]

    overrides_90d = [r for r in out_90d if r.action == "override"]
    executed_90d = [r for r in out_90d if r.action == "execute"]
    total_cost = round(
        sum(r.override_cost_yuan for r in overrides_90d if r.override_cost_yuan is not None),
        2,
    )

    return sr.RiskAuditSummaryOut(
        window_days=90,
        override_count_90d=len(overrides_90d),
        executed_count_90d=len(executed_90d),
        override_cost_90d_yuan=total_cost,
        logs=out_items,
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
        breach_detail=payload.breach_detail or payload.rule_label,
        action=_api_action_to_db(payload.action),
        reason=payload.reason.strip() if payload.reason else None,
        trigger_price=payload.trigger_price,
        trigger_date=today_sh(),
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    names = await _load_stock_names(db, [sym]) if sym else {}
    return _audit_to_out(row, names, {}, {}, {})
