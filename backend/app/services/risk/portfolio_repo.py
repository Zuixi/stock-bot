"""Portfolio, positions, rules CRUD repository and O(1) versioned cache invalidation."""

from __future__ import annotations

import math
import sys
import uuid
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.redis import CacheClient
from app.models.risk import RiskPortfolio, RiskPosition, RiskRuleConfig
from app.schemas import risk as sr
from app.services import risk_analytics as ra
from app.services.risk.market_loader import (
    _load_latest_prices_for_symbols,
    _load_stock_names,
    _load_watchlist_symbols,
    _norm_symbol,
    _to_uuid,
)

RISK_CACHE_TTL = 300
SYSTEMIC_CACHE_TTL = 180
_VER_TTL = 86400 * 7


class PortfolioProvider(Protocol):
    """Structural interface for reading portfolio and risk rule configuration."""

    async def get_portfolio_readonly(
        self, db: AsyncSession, user_id: uuid.UUID | str
    ) -> sr.RiskPortfolioOut: ...

    async def get_rules(
        self, db: AsyncSession, user_id: uuid.UUID | str
    ) -> tuple[ra.RiskRules, datetime | None, str | None]: ...


def _hook(name: str, default: Any) -> Any:
    """Allow tests patching `app.services.risk_service.<name>` to intercept subpackage calls."""
    facade = sys.modules.get("app.services.risk_service")
    if facade is not None:
        val = getattr(facade, name, default)
        if val is not default:
            return val
    return default


def _ver_key(user_id: uuid.UUID | str) -> str:
    return f"risk:v1:ver:{_to_uuid(user_id)}"


async def get_user_risk_cache_version(cache: CacheClient | None, user_id: uuid.UUID | str) -> int:
    if cache is None:
        return 0
    val = await cache.get(_ver_key(user_id))
    return int(val) if isinstance(val, int) else 0


async def invalidate_user_risk_cache(cache: CacheClient | None, user_id: uuid.UUID | str) -> int:
    """Bump per-user cache version token for O(1) invalidation across all windows/sources."""
    if cache is None:
        return 0
    cur = await get_user_risk_cache_version(cache, user_id)
    new_ver = cur + 1
    await cache.set(_ver_key(user_id), new_ver, ttl=_VER_TTL)
    return new_ver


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
    rules_fn = _hook("get_rules", get_rules)
    names_fn = _hook("_load_stock_names", _load_stock_names)
    rules, _, _ = await rules_fn(db, uid)
    names = await names_fn(db, [p.symbol for p in pf.positions])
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
    pf = await _hook("_get_or_create_portfolio", _get_or_create_portfolio)(db, uid)
    if payload.name is not None:
        pf.name = payload.name.strip()
    if payload.cash is not None:
        pf.cash = payload.cash
    if payload.peak_nav is not None:
        pf.peak_nav = payload.peak_nav
    await db.flush()
    await db.refresh(pf, attribute_names=["positions"])
    rules, _, _ = await _hook("get_rules", get_rules)(db, uid)
    syms = [p.symbol for p in pf.positions]
    names = await _hook("_load_stock_names", _load_stock_names)(db, syms)
    return _portfolio_to_out(pf, rules, names)


async def upsert_position(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskPositionUpsertIn
) -> sr.RiskPositionRecordOut:
    uid = _to_uuid(user_id)
    pf = await _hook("_get_or_create_portfolio", _get_or_create_portfolio)(db, uid)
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
    rules, _, _ = await _hook("get_rules", get_rules)(db, uid)
    names = await _hook("_load_stock_names", _load_stock_names)(db, [sym])
    return _pos_to_out(pos, rules, names)


async def patch_position(
    db: AsyncSession, user_id: uuid.UUID | str, symbol: str, payload: sr.RiskPositionPatchIn
) -> sr.RiskPositionRecordOut | None:
    uid = _to_uuid(user_id)
    pf = await _hook("_get_or_create_portfolio", _get_or_create_portfolio)(db, uid)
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
    rules, _, _ = await _hook("get_rules", get_rules)(db, uid)
    names = await _hook("_load_stock_names", _load_stock_names)(db, [sym])
    return _pos_to_out(pos, rules, names)


async def delete_position(db: AsyncSession, user_id: uuid.UUID | str, symbol: str) -> bool:
    pf = await _hook("_get_or_create_portfolio", _get_or_create_portfolio)(db, user_id)
    sym = _norm_symbol(symbol)
    res = await db.execute(
        delete(RiskPosition).where(RiskPosition.portfolio_id == pf.id, RiskPosition.symbol == sym)
    )
    return int(getattr(res, "rowcount", 0) or 0) > 0


async def import_positions(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskPositionImportIn
) -> sr.RiskPortfolioOut:
    uid = _to_uuid(user_id)
    pf = await _hook("_get_or_create_portfolio", _get_or_create_portfolio)(db, uid)
    if payload.cash is not None:
        pf.cash = payload.cash

    items_to_upsert = list(payload.positions)
    if payload.from_watchlist:
        wl_items = await _hook("_load_watchlist_symbols", _load_watchlist_symbols)(db, uid)
        if wl_items:
            latest_prices = await _hook(
                "_load_latest_prices_for_symbols", _load_latest_prices_for_symbols
            )(db, wl_items)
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
    rules, _, _ = await _hook("get_rules", get_rules)(db, uid)
    syms = [p.symbol for p in pf.positions]
    names = await _hook("_load_stock_names", _load_stock_names)(db, syms)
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


async def _get_rules_pair(
    db: AsyncSession, user_id: uuid.UUID | str
) -> tuple[ra.RiskRules, datetime | None]:
    rules, updated_at, _ = await _hook("get_rules", get_rules)(db, user_id)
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
    rules, updated_at, rid = await _hook("get_rules", get_rules)(db, user_id)
    return _rules_to_out(rules, updated_at, rid)


async def update_rules(
    db: AsyncSession, user_id: uuid.UUID | str, payload: sr.RiskRuleConfigUpdateIn
) -> sr.RiskRuleConfigOut:
    uid = _to_uuid(user_id)
    current, _, _ = await _hook("get_rules", get_rules)(db, uid)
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
