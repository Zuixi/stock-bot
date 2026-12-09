"""Risk audit log listing (with 5D/10D override cost) and creation."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.quote import DailyQuote
from app.models.risk import RiskAuditLog
from app.models.stock import Stock
from app.schemas import risk as sr
from app.services.risk.market_loader import _load_stock_names, _norm_symbol, _to_uuid, today_sh
from app.services.risk.portfolio_repo import get_portfolio_readonly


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
