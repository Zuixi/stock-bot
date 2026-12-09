"""Strategy Engine service: DB CRUD, PIT cross-section/backtest loading & Redis cache."""

from __future__ import annotations

import asyncio
import bisect
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import orjson
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import CacheClient
from app.models.company_dossier import CompanyAuditOpinion, CompanyPledgeStat
from app.models.daily_basic import DailyBasicIndicator
from app.models.feature import StockFeature
from app.models.financial import FinancialMetric, FinancialReportVersion
from app.models.index_daily import IndexDaily
from app.models.industry_research import IndustryMetric
from app.models.market_data import ShareFloat
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.models.strategy import UserStrategy
from app.models.sw_industry import SwIndustryClass, SwIndustryMember, SwIndustryMemberPeriod
from app.models.watchlist import UserWatchlist, UserWatchlistItem
from app.schemas.strategy import (
    StrategyBacktestIn,
    StrategyBacktestOut,
    StrategyConfig,
    StrategyCreateIn,
    StrategyEvaluateIn,
    StrategyEvaluateOut,
    StrategyItemOut,
    StrategyListOut,
    StrategyUpdateIn,
)
from app.services import market_regime_service, regulatory_anomaly, regulatory_anomaly_service
from app.services import strategy_engine as engine
from app.services.strategy_engine import StockSnapshotRow

logger = logging.getLogger(__name__)

_EVAL_CACHE_TTL = 120
_BACKTEST_CACHE_TTL = 300
_SNAPSHOT_MEM_TTL = 600.0
_SNAPSHOT_MEM_MAX = 4
_RETURNS_MEM_MAX = 600
_BACKTEST_SEMAPHORE = asyncio.Semaphore(2)
_SNAPSHOT_LOCK = asyncio.Lock()


@dataclass(frozen=True)
class _DailySnapshotBundle:
    created_mono: float
    as_of: date
    rows: tuple[StockSnapshotRow, ...]
    sid_by_symbol: dict[str, int]
    mv_entries: tuple[tuple[str | None, float], ...]


_SNAPSHOT_CACHE: dict[tuple[date, int], _DailySnapshotBundle] = {}
_RETURNS_60D_CACHE: dict[tuple[date, str], list[float]] = {}


def clear_strategy_memory_caches() -> None:
    """Clear in-process snapshot & 60D return caches (useful for tests/refresh)."""
    _SNAPSHOT_CACHE.clear()
    _RETURNS_60D_CACHE.clear()


_TS_SUFFIX: dict[str, str] = {
    "Shanghai_Stocks": ".SH",
    "Shenzen_Stocks": ".SZ",
    "Beijing_Stocks": ".BJ",
}


class StrategyNotFoundError(Exception):
    """Raised when a user strategy ID does not exist."""


class StrategyForbiddenError(Exception):
    """Raised when accessing another user's strategy."""


class TemplateImmutableError(Exception):
    """Raised when attempting to modify or delete a built-in template."""


def _to_uuid(uid: uuid.UUID | str) -> uuid.UUID:
    return uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))


def _to_ts_code(symbol: str, exchange: str) -> str:
    return f"{symbol}{_TS_SUFFIX.get(exchange, '')}"


def _config_hash(config: StrategyConfig) -> str:
    raw = orjson.dumps(config.model_dump(mode="json"), option=orjson.OPT_SORT_KEYS)
    return hashlib.sha256(raw).hexdigest()[:16]


def _to_item_out(row: UserStrategy) -> StrategyItemOut:
    return StrategyItemOut(
        id=str(row.id),
        name=row.name,
        description=row.description or "",
        style_tag=engine.TEMPLATE_STYLE_TAGS.get(row.base_template_key, "自定义策略"),
        is_template=False,
        base_template_key=row.base_template_key,
        config=StrategyConfig.model_validate(row.config),
        updated_at=row.updated_at,
    )


# ── CRUD ──────────────────────────────────────────────────────────────────────


async def list_strategies(db: AsyncSession, user_id: uuid.UUID | str | None) -> StrategyListOut:
    items: list[StrategyItemOut] = list(engine.STRATEGY_TEMPLATES)
    if user_id is not None:
        uid = _to_uuid(user_id)
        stmt = (
            select(UserStrategy)
            .where(UserStrategy.user_id == uid)
            .order_by(UserStrategy.updated_at.desc(), UserStrategy.id.desc())
        )
        rows = (await db.execute(stmt)).scalars().all()
        items.extend(_to_item_out(r) for r in rows)
    return StrategyListOut(items=items)


async def create_strategy(
    db: AsyncSession, user_id: uuid.UUID | str, payload: StrategyCreateIn
) -> StrategyItemOut:
    obj = UserStrategy(
        user_id=_to_uuid(user_id),
        name=payload.name.strip(),
        description=payload.description.strip() or None,
        base_template_key=payload.base_template_key,
        config=payload.config.model_dump(mode="json"),
    )
    db.add(obj)
    await db.commit()
    await db.refresh(obj)
    return _to_item_out(obj)


async def _load_owned_strategy(
    db: AsyncSession, user_id: uuid.UUID | str, strategy_id: str
) -> UserStrategy:
    if strategy_id.startswith("tpl:") or strategy_id in engine.TEMPLATE_BY_ID:
        raise TemplateImmutableError("内置策略模板不可修改或删除，请另存为自定义策略。")
    try:
        sid = int(strategy_id)
    except ValueError as exc:
        raise StrategyNotFoundError(f"Strategy {strategy_id} not found") from exc

    row = await db.get(UserStrategy, sid)
    if row is None:
        raise StrategyNotFoundError(f"Strategy {strategy_id} not found")
    if row.user_id != _to_uuid(user_id):
        raise StrategyForbiddenError("无权操作其他用户的策略")
    return row


async def update_strategy(
    db: AsyncSession, user_id: uuid.UUID | str, strategy_id: str, payload: StrategyUpdateIn
) -> StrategyItemOut:
    row = await _load_owned_strategy(db, user_id, strategy_id)
    if payload.name is not None:
        row.name = payload.name.strip()
    if payload.description is not None:
        row.description = payload.description.strip() or None
    if payload.config is not None:
        row.config = payload.config.model_dump(mode="json")
    await db.commit()
    await db.refresh(row)
    return _to_item_out(row)


async def delete_strategy(
    db: AsyncSession, user_id: uuid.UUID | str, strategy_id: str
) -> dict[str, object]:
    row = await _load_owned_strategy(db, user_id, strategy_id)
    await db.delete(row)
    await db.commit()
    return {"deleted": True, "id": strategy_id}


# ── Shared DB Loaders ─────────────────────────────────────────────────────────


def _build_l1_name_map(classes: Sequence[SwIndustryClass]) -> dict[str, str]:
    by_code = {c.industry_code: c for c in classes}
    out: dict[str, str] = {}
    for code, node in by_code.items():
        cur: SwIndustryClass | None = node
        for _ in range(4):
            if cur is None:
                break
            if cur.level == 1:
                out[code] = cur.industry_name
                break
            cur = by_code.get(cur.parent_code) if cur.parent_code else None
    return out


async def _load_sw_l1_by_symbol(db: AsyncSession) -> dict[str, str]:
    classes = (await db.execute(select(SwIndustryClass))).scalars().all()
    l1_map = _build_l1_name_map(classes)
    members = (
        await db.execute(select(SwIndustryMember.symbol, SwIndustryMember.industry_code))
    ).all()
    return {str(sym): l1_map[code] for sym, code in members if code in l1_map}


def _read_regime_snapshot(
    as_of: date | None,
) -> tuple[str, bool, int | None, str | None]:
    try:
        r = market_regime_service.read_regime(latest_trade_date=as_of)
    except Exception:
        logger.warning("Failed to read market regime history", exc_info=True)
        return "中性", False, None, None
    if r.state is None:
        return "中性", False, None, None
    return r.state, True, r.duration_days, r.as_of.isoformat() if r.as_of else None


def _read_regime_series_map() -> dict[date, str]:
    try:
        raw = json.loads(market_regime_service.HISTORY_PATH.read_text(encoding="utf-8"))
        series = raw.get("series") if isinstance(raw, dict) else None
        if not isinstance(series, list):
            return {}
        return {
            date.fromisoformat(str(item["date"])): str(item["state"])
            for item in series
            if isinstance(item, dict) and item.get("date") and item.get("state")
        }
    except Exception:
        return {}


async def _read_sentiment_pct(db: AsyncSession, as_of: date | None) -> float | None:
    if as_of is None:
        return None
    try:
        stmt = (
            select(IndustryMetric.value)
            .where(
                IndustryMetric.industry_key == "market",
                IndustryMetric.metric_key == "market_sentiment_composite",
                IndustryMetric.period <= as_of,
                IndustryMetric.value.is_not(None),
            )
            .order_by(IndustryMetric.period.desc())
            .limit(250)
        )
        vals = [float(v) for v in (await db.execute(stmt)).scalars().all() if v is not None]
        if len(vals) < 20:
            return None
        latest = vals[0]
        return round(sum(1 for v in vals if v <= latest) / len(vals) * 100.0, 2)
    except Exception:
        return None


async def _load_regulatory_symbols(cache: CacheClient) -> set[str]:
    try:
        radar = await asyncio.wait_for(regulatory_anomaly_service.get_radar(cache), timeout=2.0)
        items = radar.get("items") or []
        return {
            str(it["symbol"])
            for it in items
            if (
                isinstance(it, dict)
                and it.get("symbol")
                and it.get("status") in ("triggered", "near")
            )
        }
    except Exception:
        return set()


# ── Evaluate ──────────────────────────────────────────────────────────────────


async def _load_user_watchlist_symbols(db: AsyncSession, user_id: uuid.UUID | str) -> list[str]:
    try:
        uid = _to_uuid(user_id)
        stmt = (
            select(UserWatchlistItem.symbol)
            .join(UserWatchlist, UserWatchlistItem.watchlist_id == UserWatchlist.id)
            .where(UserWatchlist.user_id == uid)
            .distinct()
        )
        return [str(s) for s in (await db.execute(stmt)).scalars().all() if s]
    except Exception:
        logger.warning("Failed to load user watchlist symbols for strategy diff", exc_info=True)
        return []


async def _load_dossier_red_flags(
    db: AsyncSession, as_of: date
) -> tuple[dict[int, float], set[int]]:
    """Return (latest_pledge_ratio_by_sid, non_std_audit_sids) gracefully."""
    pledge_by_sid: dict[int, float] = {}
    non_std_audit_sids: set[int] = set()
    try:
        p_stmt = (
            select(CompanyPledgeStat.stock_id, CompanyPledgeStat.pledge_ratio)
            .where(
                CompanyPledgeStat.end_date <= as_of,
                CompanyPledgeStat.pledge_ratio.is_not(None),
            )
            .distinct(CompanyPledgeStat.stock_id)
            .order_by(CompanyPledgeStat.stock_id, CompanyPledgeStat.end_date.desc())
        )
        for sid, pr in (await db.execute(p_stmt)).all():
            if pr is not None:
                pledge_by_sid[int(sid)] = float(pr)
    except Exception:
        logger.debug("CompanyPledgeStat unavailable; skipping pledge red-flag filter")
    try:
        a_stmt = (
            select(CompanyAuditOpinion.stock_id, CompanyAuditOpinion.audit_result)
            .where(
                func.coalesce(CompanyAuditOpinion.ann_date, CompanyAuditOpinion.end_date) <= as_of,
            )
            .distinct(CompanyAuditOpinion.stock_id)
            .order_by(CompanyAuditOpinion.stock_id, CompanyAuditOpinion.end_date.desc())
        )
        for sid, res in (await db.execute(a_stmt)).all():
            if res and "标准无保留" not in str(res):
                non_std_audit_sids.add(int(sid))
    except Exception:
        logger.debug("CompanyAuditOpinion unavailable; skipping audit red-flag filter")
    return pledge_by_sid, non_std_audit_sids


async def _load_native_60d_features(
    db: AsyncSession, as_of: date
) -> dict[int, tuple[float | None, float | None, bool | None, float | None]]:
    """Compute 20D avg amount (yi) + 60D R2, MA20>MA60, and annualized vol natively in Postgres."""
    sql = text(
        """
        WITH d60 AS (
            SELECT trade_date, row_number() OVER (ORDER BY trade_date ASC) AS rn
            FROM (
                SELECT DISTINCT trade_date FROM daily_quotes
                WHERE trade_date <= :as_of
                ORDER BY trade_date DESC LIMIT 60
            ) t
        )
        SELECT
            q.stock_id,
            avg(q.amount) FILTER (WHERE d.rn > 40) / 100000.0 AS avg_amount_yi,
            regr_r2((q.close * coalesce(q.adj_factor, 1))::float8, d.rn::float8) AS trend_r2,
            (avg(q.close * coalesce(q.adj_factor, 1)) FILTER (WHERE d.rn > 40)
             > avg(q.close * coalesce(q.adj_factor, 1))) AS ma_bullish,
            stddev_samp(q.pct_chg::float8 / 100.0) * sqrt(252.0) AS annual_vol
        FROM daily_quotes q
        JOIN d60 d ON d.trade_date = q.trade_date
        WHERE q.trade_date >= (SELECT min(trade_date) FROM d60)
          AND q.trade_date <= :as_of
          AND q.close > 0
        GROUP BY q.stock_id
        """
    )
    out: dict[int, tuple[float | None, float | None, bool | None, float | None]] = {}
    for r in (await db.execute(sql, {"as_of": as_of})).all():
        out[int(r.stock_id)] = (
            float(r.avg_amount_yi) if r.avg_amount_yi is not None else None,
            float(r.trend_r2) if r.trend_r2 is not None else None,
            bool(r.ma_bullish) if r.ma_bullish is not None else None,
            float(r.annual_vol) if r.annual_vol is not None else None,
        )
    return out


async def _get_or_load_daily_snapshot(
    db: AsyncSession, cache: CacheClient, as_of: date, unlock_days: int
) -> _DailySnapshotBundle:
    """Load daily cross-section snapshot ONCE per (as_of, unlock_days) across all slider drags."""
    key = (as_of, unlock_days)
    now = time.monotonic()
    cached = _SNAPSHOT_CACHE.get(key)
    if cached is not None and (now - cached.created_mono) < _SNAPSHOT_MEM_TTL:
        return cached

    async with _SNAPSHOT_LOCK:
        cached = _SNAPSHOT_CACHE.get(key)
        if cached is not None and (time.monotonic() - cached.created_mono) < _SNAPSHOT_MEM_TTL:
            return cached

        feat_date = (
            await db.execute(
                select(func.max(StockFeature.asof_date)).where(
                    StockFeature.asof_date <= as_of, StockFeature.window_days == 60
                )
            )
        ).scalar_one_or_none()

        # Always compute native 60D Postgres features (covers avg_amount_yi + fallback when
        # stock_features is not yet materialized, returning only ~5.5k rows in ~0.5s once/day)
        native_60d = await _load_native_60d_features(db, as_of)

        core_stmt = (
            select(
                Stock.id,
                Stock.symbol,
                Stock.name,
                Stock.exchange,
                Stock.list_date,
                DailyBasicIndicator.close.label("db_close"),
                DailyBasicIndicator.pe_ttm,
                DailyBasicIndicator.pb,
                DailyBasicIndicator.dv_ratio,
                DailyBasicIndicator.total_mv,
                DailyQuote.close.label("q_close"),
                DailyQuote.pct_chg,
                StockFeature.trend_r2,
                StockFeature.ma_bullish,
                StockFeature.annual_volatility,
                StockFeature.total_return,
            )
            .outerjoin(
                DailyBasicIndicator,
                (DailyBasicIndicator.stock_id == Stock.id)
                & (DailyBasicIndicator.trade_date == as_of),
            )
            .outerjoin(
                DailyQuote,
                (DailyQuote.stock_id == Stock.id) & (DailyQuote.trade_date == as_of),
            )
            .outerjoin(
                StockFeature,
                (StockFeature.stock_id == Stock.id)
                & (StockFeature.window_days == 60)
                & (StockFeature.asof_date == feat_date if feat_date is not None else False),
            )
            .where(
                (Stock.list_status == "L") | (Stock.list_status.is_(None)),
                (Stock.delist_date.is_(None)) | (Stock.delist_date > as_of),
            )
        )
        core_rows = (await db.execute(core_stmt)).all()

        # Single PIT query for both ROE and OCF/NetProfit (bounded to recent 550d reports)
        ann_expr = func.coalesce(FinancialReportVersion.f_ann_date, FinancialReportVersion.ann_date)
        fin_stmt = (
            select(
                FinancialMetric.stock_id,
                FinancialMetric.metric_key,
                FinancialMetric.value,
                ann_expr.label("ann_date"),
            )
            .join(
                FinancialReportVersion,
                FinancialMetric.report_version_id == FinancialReportVersion.id,
            )
            .where(
                FinancialMetric.metric_key.in_(("roe", "ocf_to_net_profit")),
                FinancialMetric.value.is_not(None),
                ann_expr.is_not(None),
                ann_expr <= as_of,
                FinancialReportVersion.end_date >= as_of - timedelta(days=550),
            )
            .distinct(FinancialMetric.stock_id, FinancialMetric.metric_key)
            .order_by(
                FinancialMetric.stock_id,
                FinancialMetric.metric_key,
                FinancialReportVersion.end_date.desc(),
                ann_expr.desc(),
                FinancialReportVersion.id.desc(),
            )
        )
        roe_by_sid: dict[int, tuple[float, date]] = {}
        ocf_by_sid: dict[int, float] = {}
        for sid, mkey, val, ann in (await db.execute(fin_stmt)).all():
            s_id = int(sid)
            if mkey == "roe":
                roe_by_sid[s_id] = (float(val), ann)
            elif mkey == "ocf_to_net_profit":
                ocf_by_sid[s_id] = float(val)

        sw_l1_by_sym = await _load_sw_l1_by_symbol(db)
        pledge_by_sid, non_std_audit_sids = await _load_dossier_red_flags(db, as_of)

        unlock_ts_codes: set[str] = set()
        if unlock_days > 0:
            unlock_end = as_of + timedelta(days=unlock_days)
            unlock_ts_codes = {
                str(tc)
                for tc in (
                    await db.execute(
                        select(ShareFloat.ts_code)
                        .where(ShareFloat.float_date > as_of, ShareFloat.float_date <= unlock_end)
                        .distinct()
                    )
                )
                .scalars()
                .all()
            }
        reg_symbols = await _load_regulatory_symbols(cache)

        rows: list[StockSnapshotRow] = []
        sid_by_symbol: dict[str, int] = {}
        mv_entries: list[tuple[str | None, float]] = []

        for r in core_rows:
            sid_i = int(r.id)
            sym = str(r.symbol)
            exch = str(r.exchange)
            ts_code = _to_ts_code(sym, exch)
            sw_l1 = sw_l1_by_sym.get(sym)
            close_val = (
                float(r.q_close)
                if r.q_close is not None
                else (float(r.db_close) if r.db_close is not None else None)
            )
            roe_entry = roe_by_sid.get(sid_i)
            sid_by_symbol[sym] = sid_i
            if r.total_mv is not None and float(r.total_mv) > 0:
                mv_entries.append((sw_l1, float(r.total_mv)))

            nat = native_60d.get(sid_i)
            nat_amt, nat_r2, nat_ma, nat_vol = nat if nat is not None else (None, None, None, None)

            rows.append(
                StockSnapshotRow(
                    symbol=sym,
                    ts_code=ts_code,
                    name=str(r.name),
                    exchange=exch,
                    list_date=r.list_date,
                    is_st=regulatory_anomaly.is_st_name(r.name),
                    sw_l1=sw_l1,
                    close=close_val,
                    change_pct=float(r.pct_chg) if r.pct_chg is not None else None,
                    pe_ttm=float(r.pe_ttm) if r.pe_ttm is not None else None,
                    pb=float(r.pb) if r.pb is not None else None,
                    dv_ratio=float(r.dv_ratio) if r.dv_ratio is not None else None,
                    avg_amount_yi=nat_amt,
                    roe=roe_entry[0] if roe_entry else None,
                    report_ann_date=roe_entry[1] if roe_entry else None,
                    trend_r2=float(r.trend_r2) if r.trend_r2 is not None else nat_r2,
                    ma_bullish=bool(r.ma_bullish) if r.ma_bullish is not None else nat_ma,
                    annual_volatility=(
                        float(r.annual_volatility) if r.annual_volatility is not None else nat_vol
                    ),
                    total_return_60d=(
                        float(r.total_return) if r.total_return is not None else None
                    ),
                    has_upcoming_unlock=ts_code in unlock_ts_codes,
                    is_regulatory_anomaly=sym in reg_symbols,
                    ocf_to_net_profit=ocf_by_sid.get(sid_i),
                    pledge_ratio_pct=pledge_by_sid.get(sid_i),
                    has_non_std_audit=sid_i in non_std_audit_sids,
                )
            )

        bundle = _DailySnapshotBundle(
            created_mono=time.monotonic(),
            as_of=as_of,
            rows=tuple(rows),
            sid_by_symbol=sid_by_symbol,
            mv_entries=tuple(mv_entries),
        )
        if len(_SNAPSHOT_CACHE) >= _SNAPSHOT_MEM_MAX:
            oldest = min(_SNAPSHOT_CACHE, key=lambda k: _SNAPSHOT_CACHE[k].created_mono)
            _SNAPSHOT_CACHE.pop(oldest, None)
        _SNAPSHOT_CACHE[key] = bundle
        return bundle


async def _load_returns_60d_cached(
    db: AsyncSession, as_of: date, symbols: Sequence[str], sid_by_symbol: dict[str, int]
) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    missing: list[str] = []
    for s in symbols:
        hit = _RETURNS_60D_CACHE.get((as_of, s))
        if hit is not None:
            out[s] = hit
        elif s in sid_by_symbol:
            missing.append(s)

    if missing:
        miss_sids = [sid_by_symbol[s] for s in missing]
        sym_by_sid = {sid_by_symbol[s]: s for s in missing}
        since_60d = as_of - timedelta(days=110)
        q_stmt = (
            select(
                DailyQuote.stock_id,
                DailyQuote.trade_date,
                DailyQuote.close,
                DailyQuote.adj_factor,
            )
            .where(
                DailyQuote.stock_id.in_(miss_sids),
                DailyQuote.trade_date >= since_60d,
                DailyQuote.trade_date <= as_of,
            )
            .order_by(DailyQuote.stock_id, DailyQuote.trade_date.asc())
        )
        closes_by_sym: dict[str, list[float]] = {}
        for sid, _td, cl, af in (await db.execute(q_stmt)).all():
            sym_val = sym_by_sid.get(int(sid))
            if sym_val and cl is not None and float(cl) > 0:
                closes_by_sym.setdefault(sym_val, []).append(float(cl) * float(af or 1.0))
        if len(_RETURNS_60D_CACHE) > _RETURNS_MEM_MAX:
            _RETURNS_60D_CACHE.clear()
        for sym in missing:
            series = closes_by_sym.get(sym, [])
            tail = series[-61:]
            rets = (
                [
                    (tail[i] - tail[i - 1]) / tail[i - 1]
                    for i in range(1, len(tail))
                    if tail[i - 1] > 0
                ]
                if len(tail) >= 11
                else []
            )
            _RETURNS_60D_CACHE[(as_of, sym)] = rets
            if rets:
                out[sym] = rets
    return out


async def evaluate_strategy(
    db: AsyncSession,
    cache: CacheClient,
    payload: StrategyEvaluateIn,
    *,
    user_id: uuid.UUID | str | None = None,
) -> StrategyEvaluateOut:
    as_of = (
        await db.execute(select(func.max(DailyBasicIndicator.trade_date)))
    ).scalar_one_or_none()
    if as_of is None:
        as_of = (await db.execute(select(func.max(DailyQuote.trade_date)))).scalar_one_or_none()

    reg_state, reg_avail, reg_dur, reg_as_of = _read_regime_snapshot(as_of)
    sentiment_pct = await _read_sentiment_pct(db, as_of)

    if as_of is None:
        return engine.evaluate_snapshot(
            [],
            payload.config,
            as_of=None,
            regime_state=reg_state,
            regime_available=reg_avail,
            regime_duration_days=reg_dur,
            sentiment_pct=sentiment_pct,
            regime_as_of=reg_as_of,
            returns_60d_by_symbol={},
            benchmark_industry_weights={},
        )

    held_symbols: list[str] = []
    if payload.held_symbols is not None:
        held_symbols = [s.strip() for s in payload.held_symbols if s and s.strip()]
    elif payload.compare_watchlist and user_id is not None:
        held_symbols = await _load_user_watchlist_symbols(db, user_id)

    held_hash = (
        hashlib.sha256(",".join(sorted(set(held_symbols))).encode()).hexdigest()[:8]
        if held_symbols
        else "none"
    )
    cache_key = (
        f"strategy:eval:v3:{as_of.isoformat()}:{_config_hash(payload.config)}:"
        f"{payload.benchmark}:{held_hash}"
    )
    if (cached := await cache.get(cache_key)) is not None:
        return StrategyEvaluateOut.model_validate(cached)

    bundle = await _get_or_load_daily_snapshot(
        db, cache, as_of, payload.config.universe.exclude_unlock_days
    )

    mv_entries = bundle.mv_entries
    if payload.benchmark == "000300.SH" and len(mv_entries) > 300:
        mv_pool = sorted(mv_entries, key=lambda x: -x[1])[:300]
    else:
        mv_pool = list(mv_entries)
    tot_mv = sum(mv for _, mv in mv_pool)
    bench_weights: dict[str, float] = {}
    if tot_mv > 0:
        for ind, mv in mv_pool:
            key = ind or "未分类"
            bench_weights[key] = bench_weights.get(key, 0.0) + (mv / tot_mv) * 100.0

    top_syms = await asyncio.to_thread(
        engine.select_top_candidate_symbols,
        bundle.rows,
        payload.config,
        as_of=as_of,
        limit=30,
    )
    returns_60d = await _load_returns_60d_cached(db, as_of, top_syms, bundle.sid_by_symbol)

    out = await asyncio.to_thread(
        engine.evaluate_snapshot,
        bundle.rows,
        payload.config,
        as_of=as_of,
        regime_state=reg_state,
        regime_available=reg_avail,
        regime_duration_days=reg_dur,
        sentiment_pct=sentiment_pct,
        regime_as_of=reg_as_of,
        returns_60d_by_symbol=returns_60d,
        benchmark_industry_weights=bench_weights,
        held_symbols=held_symbols,
    )
    await cache.set(cache_key, out.model_dump(mode="json"), ttl=_EVAL_CACHE_TTL)
    return out


# ── Backtest ──────────────────────────────────────────────────────────────────


async def backtest_strategy(
    db: AsyncSession, cache: CacheClient, payload: StrategyBacktestIn
) -> StrategyBacktestOut:
    cache_key = (
        f"strategy:bt:v3:{_config_hash(payload.config)}:{payload.benchmark}:"
        f"{payload.lookback_years}:{payload.oos_ratio}:{payload.rebalance_days}"
    )
    if (cached := await cache.get(cache_key)) is not None:
        return StrategyBacktestOut.model_validate(cached)

    async with _BACKTEST_SEMAPHORE:
        if (cached := await cache.get(cache_key)) is not None:
            return StrategyBacktestOut.model_validate(cached)

        end_date = (
            await db.execute(
                select(func.max(IndexDaily.trade_date)).where(
                    IndexDaily.ts_code == payload.benchmark
                )
            )
        ).scalar_one_or_none()
        if end_date is None:
            return engine.run_portfolio_backtest(
                [],
                {},
                {},
                {},
                {},
                payload.config,
                benchmark=payload.benchmark,
                oos_ratio=payload.oos_ratio,
                rebalance_days=payload.rebalance_days,
                pit_verified=True,
            )

        start_date = end_date - timedelta(days=int(payload.lookback_years * 366))
        idx_rows = (
            await db.execute(
                select(IndexDaily.trade_date, IndexDaily.close)
                .where(
                    IndexDaily.ts_code == payload.benchmark,
                    IndexDaily.trade_date >= start_date,
                    IndexDaily.trade_date <= end_date,
                )
                .order_by(IndexDaily.trade_date.asc())
            )
        ).all()
        window_idx = [(td, float(cl)) for td, cl in idx_rows if cl is not None and float(cl) > 0]
        trading_dates = [td for td, _ in window_idx]
        benchmark_prices = dict(window_idx)

        if len(trading_dates) < 20:
            return engine.run_portfolio_backtest(
                trading_dates,
                {},
                benchmark_prices,
                {},
                {},
                payload.config,
                benchmark=payload.benchmark,
                oos_ratio=payload.oos_ratio,
                rebalance_days=payload.rebalance_days,
                pit_verified=True,
            )

        rebal_dates = [
            trading_dates[i] for i in range(0, len(trading_dates), payload.rebalance_days)
        ]

        # 1. Universe (including delisted stocks alive during window -> zero survivorship bias)
        stocks = (
            (
                await db.execute(
                    select(Stock).where(
                        (Stock.delist_date.is_(None)) | (Stock.delist_date >= start_date)
                    )
                )
            )
            .scalars()
            .all()
        )
        stock_by_id = {s.id: s for s in stocks}
        sid_by_sym = {s.symbol: s.id for s in stocks}

        # 2. SCD2 SW industry periods (fallback to SwIndustryMember if SCD2 empty)
        classes = (await db.execute(select(SwIndustryClass))).scalars().all()
        l1_map = _build_l1_name_map(classes)
        scd2_rows = (
            await db.execute(
                select(
                    SwIndustryMemberPeriod.symbol,
                    SwIndustryMemberPeriod.industry_code,
                    SwIndustryMemberPeriod.effective_from,
                    SwIndustryMemberPeriod.effective_to,
                )
            )
        ).all()
        scd2_by_sym: dict[str, list[tuple[date, date | None, str]]] = {}
        for sym, code, ef, et in scd2_rows:
            if code in l1_map:
                scd2_by_sym.setdefault(str(sym), []).append((ef, et, l1_map[code]))
        static_sw = {}
        if not scd2_by_sym:
            static_sw = await _load_sw_l1_by_symbol(db)

        def _sw_on_date(sym: str, d: date) -> str | None:
            periods = scd2_by_sym.get(sym)
            if periods:
                for ef, et, name in periods:
                    if ef <= d and (et is None or et > d):
                        return name
                return None
            return static_sw.get(sym)

        # 3. Rebalance-date daily_basic_indicators, daily_quotes, stock_features
        db_rows = (
            await db.execute(
                select(
                    DailyBasicIndicator.stock_id,
                    DailyBasicIndicator.trade_date,
                    DailyBasicIndicator.close,
                    DailyBasicIndicator.pe_ttm,
                    DailyBasicIndicator.pb,
                    DailyBasicIndicator.dv_ratio,
                ).where(DailyBasicIndicator.trade_date.in_(rebal_dates))
            )
        ).all()
        db_map: dict[
            tuple[int, date], tuple[float | None, float | None, float | None, float | None]
        ] = {
            (int(sid), td): (
                float(cl) if cl is not None else None,
                float(pe) if pe is not None else None,
                float(pb) if pb is not None else None,
                float(dv) if dv is not None else None,
            )
            for sid, td, cl, pe, pb, dv in db_rows
        }

        q_rebal_rows = (
            await db.execute(
                select(
                    DailyQuote.stock_id,
                    DailyQuote.trade_date,
                    DailyQuote.close,
                    DailyQuote.pct_chg,
                    DailyQuote.amount,
                ).where(DailyQuote.trade_date.in_(rebal_dates))
            )
        ).all()
        q_rebal_map: dict[tuple[int, date], tuple[float, float | None, float | None]] = {
            (int(sid), td): (
                float(cl),
                float(pct) if pct is not None else None,
                float(amt) / 100000.0 if amt is not None else None,
            )
            for sid, td, cl, pct, amt in q_rebal_rows
        }

        feat_rows = (
            await db.execute(
                select(
                    StockFeature.stock_id,
                    StockFeature.asof_date,
                    StockFeature.trend_r2,
                    StockFeature.ma_bullish,
                    StockFeature.annual_volatility,
                    StockFeature.total_return,
                ).where(
                    StockFeature.window_days == 60,
                    StockFeature.asof_date.in_(rebal_dates),
                )
            )
        ).all()
        feat_map: dict[
            tuple[int, date], tuple[float | None, bool | None, float | None, float | None]
        ] = {
            (int(sid), ad): (
                float(r2) if r2 is not None else None,
                bool(ma) if ma is not None else None,
                float(vol) if vol is not None else None,
                float(tr) if tr is not None else None,
            )
            for sid, ad, r2, ma, vol, tr in feat_rows
        }

        # 4. Bounded PIT financial ROE + OCF/NetProfit series (trimmed to lookback window)
        ann_expr = func.coalesce(FinancialReportVersion.f_ann_date, FinancialReportVersion.ann_date)
        fin_rows = (
            await db.execute(
                select(
                    FinancialMetric.stock_id,
                    FinancialMetric.metric_key,
                    ann_expr.label("ann_date"),
                    FinancialReportVersion.end_date,
                    FinancialMetric.value,
                )
                .join(
                    FinancialReportVersion,
                    FinancialMetric.report_version_id == FinancialReportVersion.id,
                )
                .where(
                    FinancialMetric.metric_key.in_(("roe", "ocf_to_net_profit")),
                    FinancialMetric.value.is_not(None),
                    ann_expr.is_not(None),
                    ann_expr <= end_date,
                    FinancialReportVersion.end_date >= start_date - timedelta(days=450),
                )
                .order_by(
                    FinancialMetric.stock_id,
                    ann_expr.asc(),
                    FinancialReportVersion.end_date.asc(),
                )
            )
        ).all()
        pit_verified = len(fin_rows) > 0
        roe_dates_by_sid: dict[int, list[date]] = {}
        roe_vals_by_sid: dict[int, list[tuple[float, date]]] = {}
        ocf_dates_by_sid: dict[int, list[date]] = {}
        ocf_vals_by_sid: dict[int, list[float]] = {}
        for sid, mkey, ann, _ed, val in fin_rows:
            s_id = int(sid)
            if mkey == "roe":
                roe_dates_by_sid.setdefault(s_id, []).append(ann)
                roe_vals_by_sid.setdefault(s_id, []).append((float(val), ann))
            elif mkey == "ocf_to_net_profit":
                ocf_dates_by_sid.setdefault(s_id, []).append(ann)
                ocf_vals_by_sid.setdefault(s_id, []).append(float(val))

        pledge_by_sid, non_std_audit_sids = (
            await _load_dossier_red_flags(db, end_date)
            if payload.config.universe.exclude_company_red_flags
            else ({}, set())
        )

        def _pit_roe(sid: int, d: date) -> tuple[float | None, date | None]:
            ds = roe_dates_by_sid.get(sid)
            if not ds:
                return None, None
            idx = bisect.bisect_right(ds, d) - 1
            if idx < 0:
                return None, None
            return roe_vals_by_sid[sid][idx]

        def _pit_ocf(sid: int, d: date) -> float | None:
            ds = ocf_dates_by_sid.get(sid)
            if not ds:
                return None
            idx = bisect.bisect_right(ds, d) - 1
            return ocf_vals_by_sid[sid][idx] if idx >= 0 else None

        # If historical stock_features table is not materialized yet, evaluate backtest
        # on PIT fundamentals + valuation + liquidity without wiping out the universe
        bt_config = payload.config
        if not feat_map and (
            bt_config.factors.min_trend_r2 is not None or bt_config.factors.require_ma_bullish
        ):
            bt_config = bt_config.model_copy(
                update={
                    "factors": bt_config.factors.model_copy(
                        update={"min_trend_r2": None, "require_ma_bullish": False}
                    )
                }
            )

        def _build_candidates_and_pool() -> tuple[dict[date, list[StockSnapshotRow]], set[int]]:
            relaxed_cfg = bt_config.model_copy(
                update={
                    "factors": bt_config.factors.model_copy(
                        update={
                            "min_roe": (
                                max(-50.0, bt_config.factors.min_roe - 4.0)
                                if bt_config.factors.min_roe is not None
                                else None
                            ),
                            "max_pe_ttm": (
                                min(300.0, bt_config.factors.max_pe_ttm + 6.0)
                                if bt_config.factors.max_pe_ttm is not None
                                else None
                            ),
                        }
                    )
                }
            )
            cands: dict[date, list[StockSnapshotRow]] = {}
            q_sids: set[int] = set()
            for rd in rebal_dates:
                day_rows: list[StockSnapshotRow] = []
                for sid, s in stock_by_id.items():
                    if s.list_date is not None and s.list_date > rd:
                        continue
                    if s.delist_date is not None and s.delist_date <= rd:
                        continue
                    db_entry = db_map.get((sid, rd))
                    q_entry = q_rebal_map.get((sid, rd))
                    if db_entry is None and q_entry is None:
                        continue
                    feat_entry = feat_map.get((sid, rd))
                    roe_val, ann_dt = _pit_roe(sid, rd)
                    cl_val = q_entry[0] if q_entry else (db_entry[0] if db_entry else None)
                    day_rows.append(
                        StockSnapshotRow(
                            symbol=s.symbol,
                            ts_code=_to_ts_code(s.symbol, s.exchange),
                            name=s.name,
                            exchange=s.exchange,
                            list_date=s.list_date,
                            is_st=regulatory_anomaly.is_st_name(s.name),
                            sw_l1=_sw_on_date(s.symbol, rd),
                            close=cl_val,
                            change_pct=q_entry[1] if q_entry else None,
                            pe_ttm=db_entry[1] if db_entry else None,
                            pb=db_entry[2] if db_entry else None,
                            dv_ratio=db_entry[3] if db_entry else None,
                            avg_amount_yi=q_entry[2] if q_entry else None,
                            roe=roe_val,
                            report_ann_date=ann_dt,
                            trend_r2=feat_entry[0] if feat_entry else None,
                            ma_bullish=feat_entry[1] if feat_entry else None,
                            annual_volatility=feat_entry[2] if feat_entry else None,
                            total_return_60d=feat_entry[3] if feat_entry else None,
                            has_upcoming_unlock=False,
                            is_regulatory_anomaly=False,
                            ocf_to_net_profit=_pit_ocf(sid, rd),
                            pledge_ratio_pct=pledge_by_sid.get(sid),
                            has_non_std_audit=sid in non_std_audit_sids,
                        )
                    )
                cands[rd] = day_rows
                for q_sym in engine.select_top_candidate_symbols(
                    day_rows, relaxed_cfg, as_of=rd, limit=60
                ):
                    if (q_sid := sid_by_sym.get(q_sym)) is not None:
                        q_sids.add(q_sid)
            return cands, q_sids

        candidates_by_date, qualified_sids = await asyncio.to_thread(_build_candidates_and_pool)

        # 5. Fetch daily adjusted closes ONLY for the candidate pool that ever qualified
        price_by_symbol: dict[str, dict[date, float]] = {}
        if qualified_sids:
            px_stmt = select(
                DailyQuote.stock_id,
                DailyQuote.trade_date,
                DailyQuote.close,
                DailyQuote.adj_factor,
            ).where(
                DailyQuote.stock_id.in_(list(qualified_sids)),
                DailyQuote.trade_date >= start_date,
                DailyQuote.trade_date <= end_date,
            )
            for sid, td, cl, af in (await db.execute(px_stmt)).all():
                s_obj = stock_by_id.get(int(sid))
                if s_obj and cl is not None and float(cl) > 0:
                    price_by_symbol.setdefault(s_obj.symbol, {})[td] = float(cl) * float(af or 1.0)

        regime_by_date = _read_regime_series_map()
        out = await asyncio.to_thread(
            engine.run_portfolio_backtest,
            trading_dates,
            price_by_symbol,
            benchmark_prices,
            regime_by_date,
            candidates_by_date,
            bt_config,
            benchmark=payload.benchmark,
            oos_ratio=payload.oos_ratio,
            rebalance_days=payload.rebalance_days,
            pit_verified=pit_verified,
        )
        await cache.set(cache_key, out.model_dump(mode="json"), ttl=_BACKTEST_CACHE_TTL)
        return out
