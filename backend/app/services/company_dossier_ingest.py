"""Company Phase 2 dossier ingest service (on-demand sync + full-universe worker backfill)."""

from __future__ import annotations

import asyncio
import logging
import math
import weakref
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.providers.tushare_client import TuShareClient, get_tushare_client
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
from app.models.daily_basic import DailyBasicIndicator
from app.models.stock import Stock

logger = logging.getLogger(__name__)

DEFAULT_DOSSIER_TTL_DAYS = 7
_EXCHANGE_SUFFIX = {
    "Shanghai_Stocks": "SH",
    "Shenzen_Stocks": "SZ",
    "Beijing_Stocks": "BJ",
}

# WeakValueDictionary avoids unbounded per-stock lock retention across 5,500+ symbols
_SYNC_LOCKS: weakref.WeakValueDictionary[int, asyncio.Lock] = weakref.WeakValueDictionary()
_INFLIGHT_STOCKS: set[int] = set()
_BG_TASKS: set[asyncio.Task[Any]] = set()
_BG_SYNC_SEM = asyncio.Semaphore(2)


def _get_lock(stock_id: int) -> asyncio.Lock:
    lock = _SYNC_LOCKS.get(stock_id)
    if lock is None:
        lock = asyncio.Lock()
        _SYNC_LOCKS[stock_id] = lock
    return lock


def is_background_sync_inflight(stock_id: int) -> bool:
    return stock_id in _INFLIGHT_STOCKS


def schedule_background_dossier_sync(
    stock_id: int,
    symbol: str,
    cache: CacheClient | None = None,
    *,
    ttl_days: int = DEFAULT_DOSSIER_TTL_DAYS,
) -> bool:
    """Fire-and-forget coalesced background sync with its own short DB session (SWR)."""
    if stock_id in _INFLIGHT_STOCKS:
        return False
    _INFLIGHT_STOCKS.add(stock_id)

    async def _runner() -> None:
        from app.core.database import async_session_factory  # noqa: PLC0415

        try:
            async with _BG_SYNC_SEM:
                async with async_session_factory() as bg_db:
                    stock = await bg_db.get(Stock, stock_id)
                    if stock is None:
                        return
                    await CompanyDossierIngestService().sync_stock_dossier(
                        bg_db, stock, ttl_days=ttl_days
                    )
            if cache is not None:
                await cache.delete(f"company:analysis:v4:{symbol}")
        except Exception as exc:
            logger.warning("Background dossier sync failed for %s: %s", symbol, exc)
        finally:
            _INFLIGHT_STOCKS.discard(stock_id)

    task = asyncio.create_task(_runner(), name=f"dossier-sync-{symbol}")
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)
    return True


def _num(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _int(v: Any) -> int | None:
    f = _num(v)
    return int(round(f)) if f is not None else None


def _s(v: Any, max_len: int | None = None) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return None
    txt = str(v).strip()
    if not txt or txt.lower() in ("nan", "none", "null"):
        return None
    return txt[:max_len] if max_len else txt


def _d(v: Any) -> date | None:
    txt = _s(v)
    if not txt:
        return None
    digits = txt.replace("-", "").replace("/", "")[:8]
    if len(digits) != 8 or not digits.isdigit():
        return None
    try:
        return date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
    except ValueError:
        return None


def _ts_code_of(stock: Stock) -> str:
    suf = _EXCHANGE_SUFFIX.get(stock.exchange, "SH")
    return f"{stock.symbol}.{suf}"


async def _upsert_rows(
    db: AsyncSession,
    model: type[Any],
    rows: list[dict[str, Any]],
    conflict_cols: list[str],
    update_cols: list[str],
) -> int:
    if not rows:
        return 0
    # Deduplicate by conflict_cols (keep last) to prevent PG CardinalityViolationError
    dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        key = tuple(r[c] for c in conflict_cols)
        dedup[key] = r
    clean = list(dedup.values())
    for i in range(0, len(clean), 300):
        chunk = clean[i : i + 300]
        stmt = pg_insert(model).values(chunk)
        stmt = stmt.on_conflict_do_update(
            index_elements=conflict_cols,
            set_={c: getattr(stmt.excluded, c) for c in update_cols},
        )
        await db.execute(stmt)
    return len(clean)


def _df_records(df: pd.DataFrame | None) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    return [dict(r) for r in df.to_dict("records")]


def _extract_main_business(
    stock_id: int, df_p: pd.DataFrame | None, df_d: pd.DataFrame | None
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for bz_type, df in (("P", df_p), ("D", df_d)):
        recs = _df_records(df)
        periods = sorted({d for r in recs if (d := _d(r.get("end_date")))}, reverse=True)[:4]
        keep = set(periods)
        for r in recs:
            ed = _d(r.get("end_date"))
            item = _s(r.get("bz_item"), 200)
            if ed not in keep or not item:
                continue
            rows.append(
                {
                    "stock_id": stock_id,
                    "end_date": ed,
                    "bz_type": bz_type,
                    "bz_item": item,
                    "bz_sales": _num(r.get("bz_sales")),
                    "bz_profit": _num(r.get("bz_profit")),
                    "bz_cost": _num(r.get("bz_cost")),
                }
            )
    return rows


def _extract_executives(
    stock_id: int, df_mgr: pd.DataFrame | None, df_rew: pd.DataFrame | None
) -> list[dict[str, Any]]:
    # Index latest rewards by executive name
    reward_by_name: dict[str, tuple[date | None, float | None, float | None]] = {}
    for r in _df_records(df_rew):
        name = _s(r.get("name"), 80)
        if not name:
            continue
        ed = _d(r.get("end_date"))
        rew = _num(r.get("reward"))
        hold = _num(r.get("hold_vol"))
        prev = reward_by_name.get(name)
        if prev is None or (ed is not None and (prev[0] is None or ed > prev[0])):
            reward_by_name[name] = (ed, rew, hold)

    cutoff = date.today() - timedelta(days=730)
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for r in _df_records(df_mgr):
        name = _s(r.get("name"), 80)
        title = _s(r.get("title"), 200) or "高管"
        if not name:
            continue
        ed = _d(r.get("end_date"))
        # Keep active executives (end_date is None) and recent departures within 2y
        if ed is not None and ed < cutoff:
            continue
        rew_info = reward_by_name.get(name)
        merged[(name, title)] = {
            "stock_id": stock_id,
            "name": name,
            "title": title,
            "lev": _s(r.get("lev"), 40),
            "gender": _s(r.get("gender"), 16),
            "edu": _s(r.get("edu"), 64),
            "birthday": _s(r.get("birthday"), 20),
            "begin_date": _d(r.get("begin_date")),
            "end_date": ed,
            "reward_wan": rew_info[1] if rew_info else None,
            "hold_vol": rew_info[2] if rew_info else None,
            "reward_period": rew_info[0] if rew_info else None,
        }

    # Include latest-period reward holders not present in active stk_managers
    if not merged and df_rew is not None and not df_rew.empty:
        recs = _df_records(df_rew)
        latest_ed = max((d for r in recs if (d := _d(r.get("end_date")))), default=None)
        for r in recs:
            if _d(r.get("end_date")) != latest_ed:
                continue
            name = _s(r.get("name"), 80)
            title = _s(r.get("title"), 200) or "高管"
            if not name:
                continue
            merged[(name, title)] = {
                "stock_id": stock_id,
                "name": name,
                "title": title,
                "lev": None,
                "gender": None,
                "edu": None,
                "birthday": None,
                "begin_date": None,
                "end_date": None,
                "reward_wan": _num(r.get("reward")),
                "hold_vol": _num(r.get("hold_vol")),
                "reward_period": latest_ed,
            }
    return list(merged.values())[:60]


def _extract_dividends(stock_id: int, df: pd.DataFrame | None) -> list[dict[str, Any]]:
    cutoff = date.today() - timedelta(days=3650)
    rows: list[dict[str, Any]] = []
    for r in _df_records(df):
        ed = _d(r.get("end_date"))
        if ed is None or ed < cutoff:
            continue
        ann = _d(r.get("ann_date"))
        proc = _s(r.get("div_proc"), 32) or ""
        rows.append(
            {
                "stock_id": stock_id,
                "end_date": ed,
                "ann_date": ann,
                "ann_date_key": ann.isoformat() if ann else "",
                "div_proc": proc,
                "cash_div_tax": _num(r.get("cash_div_tax")),
                "cash_div": _num(r.get("cash_div")),
                "stk_div": _num(r.get("stk_div")),
                "record_date": _d(r.get("record_date")),
                "ex_date": _d(r.get("ex_date")),
                "pay_date": _d(r.get("pay_date")),
            }
        )
    return rows


def _extract_top_holders(
    stock_id: int, df_top: pd.DataFrame | None, df_flt: pd.DataFrame | None
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for kind, df in (("top10", df_top), ("float10", df_flt)):
        recs = _df_records(df)
        periods = sorted({d for r in recs if (d := _d(r.get("end_date")))}, reverse=True)[:4]
        keep = set(periods)
        for r in recs:
            ed = _d(r.get("end_date"))
            name = _s(r.get("holder_name"), 240)
            if ed not in keep or not name:
                continue
            rows.append(
                {
                    "stock_id": stock_id,
                    "holder_kind": kind,
                    "end_date": ed,
                    "ann_date": _d(r.get("ann_date")),
                    "holder_name": name,
                    "holder_type": _s(r.get("holder_type"), 64),
                    "hold_amount": _num(r.get("hold_amount")),
                    "hold_ratio": _num(r.get("hold_ratio")),
                    "hold_float_ratio": _num(r.get("hold_float_ratio")),
                    "hold_change": _num(r.get("hold_change")),
                }
            )
    return rows


def _extract_holder_numbers(stock_id: int, df: pd.DataFrame | None) -> list[dict[str, Any]]:
    recs = _df_records(df)
    by_date: dict[date, dict[str, Any]] = {}
    for r in recs:
        ed = _d(r.get("end_date"))
        num = _int(r.get("holder_num"))
        if ed is None or num is None or num <= 0:
            continue
        by_date[ed] = {
            "stock_id": stock_id,
            "end_date": ed,
            "ann_date": _d(r.get("ann_date")),
            "holder_num": num,
        }
    latest = sorted(by_date.keys(), reverse=True)[:16]
    return [by_date[d] for d in latest]


def _extract_holder_trades(stock_id: int, df: pd.DataFrame | None) -> list[dict[str, Any]]:
    cutoff = date.today() - timedelta(days=1095)
    rows: list[dict[str, Any]] = []
    for r in _df_records(df):
        ann = _d(r.get("ann_date"))
        name = _s(r.get("holder_name"), 240)
        in_de = _s(r.get("in_de"), 8)
        if ann is None or ann < cutoff or not name or not in_de:
            continue
        rows.append(
            {
                "stock_id": stock_id,
                "ann_date": ann,
                "holder_name": name,
                "holder_type": _s(r.get("holder_type"), 16),
                "in_de": in_de,
                "change_vol": _num(r.get("change_vol")),
                "change_ratio": _num(r.get("change_ratio")),
                "after_share": _num(r.get("after_share")),
                "after_ratio": _num(r.get("after_ratio")),
                "avg_price": _num(r.get("avg_price")),
            }
        )
    rows.sort(key=lambda x: x["ann_date"], reverse=True)
    return rows[:40]


def _extract_pledge_stats(stock_id: int, df: pd.DataFrame | None) -> list[dict[str, Any]]:
    by_date: dict[date, dict[str, Any]] = {}
    for r in _df_records(df):
        ed = _d(r.get("end_date"))
        if ed is None:
            continue
        by_date[ed] = {
            "stock_id": stock_id,
            "end_date": ed,
            "pledge_count": _int(r.get("pledge_count")),
            "unrest_pledge": _num(r.get("unrest_pledge")),
            "rest_pledge": _num(r.get("rest_pledge")),
            "total_share": _num(r.get("total_share")),
            "pledge_ratio": _num(r.get("pledge_ratio")),
        }
    latest = sorted(by_date.keys(), reverse=True)[:24]
    return [by_date[d] for d in latest]


def _extract_audit_opinions(stock_id: int, df: pd.DataFrame | None) -> list[dict[str, Any]]:
    by_date: dict[date, dict[str, Any]] = {}
    for r in _df_records(df):
        ed = _d(r.get("end_date"))
        res = _s(r.get("audit_result"), 80)
        if ed is None or not res:
            continue
        by_date[ed] = {
            "stock_id": stock_id,
            "end_date": ed,
            "ann_date": _d(r.get("ann_date")),
            "audit_result": res,
            "audit_fees": _num(r.get("audit_fees")),
            "audit_agency": _s(r.get("audit_agency"), 160),
            "audit_sign": _s(r.get("audit_sign"), 200),
        }
    latest = sorted(by_date.keys(), reverse=True)[:5]
    return [by_date[d] for d in latest]


def _extract_earnings_events(
    stock_id: int, df_fc: pd.DataFrame | None, df_ex: pd.DataFrame | None
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for r in _df_records(df_fc)[:12]:
        ed, ann = _d(r.get("end_date")), _d(r.get("ann_date"))
        if ed is None or ann is None:
            continue
        np_min = _num(r.get("net_profit_min"))
        np_max = _num(r.get("net_profit_max"))
        # TuShare forecast net_profit is in 万元 -> convert to 亿元 (/ 1e4)
        rows.append(
            {
                "stock_id": stock_id,
                "event_kind": "forecast",
                "end_date": ed,
                "ann_date": ann,
                "event_type": _s(r.get("type"), 40),
                "p_change_min": _num(r.get("p_change_min")),
                "p_change_max": _num(r.get("p_change_max")),
                "net_profit_min_yi": round(np_min / 1e4, 4) if np_min is not None else None,
                "net_profit_max_yi": round(np_max / 1e4, 4) if np_max is not None else None,
                "revenue_yi": None,
                "eps": None,
                "summary": _s(r.get("summary") or r.get("change_reason"), 800),
            }
        )
    for r in _df_records(df_ex)[:8]:
        ed, ann = _d(r.get("end_date")), _d(r.get("ann_date"))
        if ed is None or ann is None:
            continue
        rev = _num(r.get("revenue"))
        ni = _num(r.get("n_income"))
        # TuShare express revenue & n_income are in 元 -> convert to 亿元 (/ 1e8)
        rows.append(
            {
                "stock_id": stock_id,
                "event_kind": "express",
                "end_date": ed,
                "ann_date": ann,
                "event_type": "业绩快报",
                "p_change_min": _num(r.get("yoy_net_profit"))
                if (
                    _num(r.get("yoy_net_profit")) is not None
                    and abs(_num(r.get("yoy_net_profit")) or 0) < 10000
                )
                else None,
                "p_change_max": None,
                "net_profit_min_yi": round(ni / 1e8, 4) if ni is not None else None,
                "net_profit_max_yi": None,
                "revenue_yi": round(rev / 1e8, 4) if rev is not None else None,
                "eps": _num(r.get("diluted_eps")),
                "summary": _s(r.get("perf_summary"), 800),
            }
        )
    return rows


def _extract_latest_goodwill(df_gw: pd.DataFrame | None) -> tuple[float | None, date | None]:
    best_ed: date | None = None
    best_val: float | None = None
    for r in _df_records(df_gw):
        ed = _d(r.get("end_date"))
        if ed is None:
            continue
        if best_ed is None or ed > best_ed:
            best_ed = ed
            gw = _num(r.get("goodwill"))
            best_val = round(gw / 1e8, 4) if gw is not None else 0.0
    return best_val, best_ed


class CompanyDossierIngestService:
    """Fetches & upserts Phase 2 dossier data per stock from TuShare Pro."""

    def __init__(self, client: TuShareClient | None = None) -> None:
        self.client = client or get_tushare_client()

    async def is_stale(
        self, db: AsyncSession, stock_id: int, *, ttl_days: int = DEFAULT_DOSSIER_TTL_DAYS
    ) -> bool:
        state = await db.get(CompanyDossierSyncState, stock_id)
        if state is None or state.status == "error":
            return True
        return state.synced_at < datetime.now(UTC) - timedelta(days=ttl_days)

    async def sync_stock_dossier(
        self,
        db: AsyncSession,
        stock: Stock,
        *,
        force: bool = False,
        ttl_days: int = DEFAULT_DOSSIER_TTL_DAYS,
    ) -> dict[str, Any]:
        """Single-flight lazy or forced sync of all Phase 2 dossier endpoints for one stock."""
        async with _get_lock(stock.id):
            if not force and not await self.is_stale(db, stock.id, ttl_days=ttl_days):
                return {"stock_id": stock.id, "symbol": stock.symbol, "skipped": True}

            ts_code = _ts_code_of(stock)
            sem = asyncio.Semaphore(4)
            errors: list[str] = []

            async def _fetch(name: str, coro: Any) -> pd.DataFrame | None:
                async with sem:
                    try:
                        return await coro
                    except Exception as exc:
                        errors.append(f"{name}:{type(exc).__name__}")
                        logger.warning("Dossier sub-fetch failed (%s %s): %s", ts_code, name, exc)
                        return None

            (
                df_bz_p,
                df_bz_d,
                df_mgr,
                df_rew,
                df_div,
                df_top,
                df_flt,
                df_hnum,
                df_htrade,
                df_pledge,
                df_audit,
                df_fc,
                df_ex,
                df_gw,
            ) = await asyncio.gather(
                _fetch("fina_mainbz_p", self.client.fetch_fina_mainbz(ts_code, "P")),
                _fetch("fina_mainbz_d", self.client.fetch_fina_mainbz(ts_code, "D")),
                _fetch("stk_managers", self.client.fetch_stk_managers(ts_code)),
                _fetch("stk_rewards", self.client.fetch_stk_rewards(ts_code)),
                _fetch("dividend", self.client.fetch_dividend(ts_code)),
                _fetch("top10_holders", self.client.fetch_top10_holders(ts_code)),
                _fetch("top10_floatholders", self.client.fetch_top10_floatholders(ts_code)),
                _fetch("stk_holdernumber", self.client.fetch_stk_holdernumber(ts_code)),
                _fetch("stk_holdertrade", self.client.fetch_stk_holdertrade(ts_code)),
                _fetch("pledge_stat", self.client.fetch_pledge_stat(ts_code)),
                _fetch("fina_audit", self.client.fetch_fina_audit(ts_code)),
                _fetch("forecast", self.client.fetch_forecast(ts_code)),
                _fetch("express", self.client.fetch_express(ts_code)),
                _fetch(
                    "goodwill",
                    self.client._query(
                        "balancesheet",
                        ts_code=ts_code,
                        fields="ts_code,end_date,goodwill",
                    ),
                ),
            )

            counts: dict[str, int] = {}
            counts["main_business"] = await _upsert_rows(
                db,
                CompanyMainBusiness,
                _extract_main_business(stock.id, df_bz_p, df_bz_d),
                ["stock_id", "end_date", "bz_type", "bz_item"],
                ["bz_sales", "bz_profit", "bz_cost"],
            )
            counts["executives"] = await _upsert_rows(
                db,
                CompanyExecutive,
                _extract_executives(stock.id, df_mgr, df_rew),
                ["stock_id", "name", "title"],
                [
                    "lev",
                    "gender",
                    "edu",
                    "birthday",
                    "begin_date",
                    "end_date",
                    "reward_wan",
                    "hold_vol",
                    "reward_period",
                ],
            )
            counts["dividends"] = await _upsert_rows(
                db,
                CompanyDividend,
                _extract_dividends(stock.id, df_div),
                ["stock_id", "end_date", "div_proc", "ann_date_key"],
                [
                    "ann_date",
                    "cash_div_tax",
                    "cash_div",
                    "stk_div",
                    "record_date",
                    "ex_date",
                    "pay_date",
                ],
            )
            counts["top_holders"] = await _upsert_rows(
                db,
                CompanyTopHolder,
                _extract_top_holders(stock.id, df_top, df_flt),
                ["stock_id", "holder_kind", "end_date", "holder_name"],
                [
                    "ann_date",
                    "holder_type",
                    "hold_amount",
                    "hold_ratio",
                    "hold_float_ratio",
                    "hold_change",
                ],
            )
            counts["holder_numbers"] = await _upsert_rows(
                db,
                CompanyHolderNumber,
                _extract_holder_numbers(stock.id, df_hnum),
                ["stock_id", "end_date"],
                ["ann_date", "holder_num"],
            )
            counts["holder_trades"] = await _upsert_rows(
                db,
                CompanyHolderTrade,
                _extract_holder_trades(stock.id, df_htrade),
                ["stock_id", "ann_date", "holder_name", "in_de"],
                [
                    "holder_type",
                    "change_vol",
                    "change_ratio",
                    "after_share",
                    "after_ratio",
                    "avg_price",
                ],
            )
            counts["pledge_stats"] = await _upsert_rows(
                db,
                CompanyPledgeStat,
                _extract_pledge_stats(stock.id, df_pledge),
                ["stock_id", "end_date"],
                ["pledge_count", "unrest_pledge", "rest_pledge", "total_share", "pledge_ratio"],
            )
            counts["audit_opinions"] = await _upsert_rows(
                db,
                CompanyAuditOpinion,
                _extract_audit_opinions(stock.id, df_audit),
                ["stock_id", "end_date"],
                ["ann_date", "audit_result", "audit_fees", "audit_agency", "audit_sign"],
            )
            counts["earnings_events"] = await _upsert_rows(
                db,
                CompanyEarningsEvent,
                _extract_earnings_events(stock.id, df_fc, df_ex),
                ["stock_id", "event_kind", "end_date", "ann_date"],
                [
                    "event_type",
                    "p_change_min",
                    "p_change_max",
                    "net_profit_min_yi",
                    "net_profit_max_yi",
                    "revenue_yi",
                    "eps",
                    "summary",
                ],
            )

            gw_yi, gw_period = _extract_latest_goodwill(df_gw)
            status = "ok" if not errors else ("error" if len(errors) >= 12 else "partial")
            sync_stmt = pg_insert(CompanyDossierSyncState).values(
                stock_id=stock.id,
                synced_at=datetime.now(UTC),
                status=status,
                error="; ".join(errors)[:500] if errors else None,
                goodwill_yi=gw_yi,
                goodwill_period=gw_period,
            )
            sync_stmt = sync_stmt.on_conflict_do_update(
                index_elements=["stock_id"],
                set_={
                    "synced_at": sync_stmt.excluded.synced_at,
                    "status": sync_stmt.excluded.status,
                    "error": sync_stmt.excluded.error,
                    "goodwill_yi": sync_stmt.excluded.goodwill_yi,
                    "goodwill_period": sync_stmt.excluded.goodwill_period,
                },
            )
            await db.execute(sync_stmt)
            await db.commit()
            return {
                "stock_id": stock.id,
                "symbol": stock.symbol,
                "status": status,
                "counts": counts,
                "errors": errors,
            }


async def backfill_company_dossiers(
    db_factory: Callable[[], Any],
    *,
    batch_size: int = 40,
    only_unsynced: bool = True,
    ttl_days: int = DEFAULT_DOSSIER_TTL_DAYS,
    concurrency: int = 3,
    delay_sec: float = 0.05,
    chain_next: bool = True,
) -> dict[str, Any]:
    """Chunked, resumable worker backfill (<=40 stocks/chunk -> ~2 min, zero 30m MQ timeout)."""
    cutoff = datetime.now(UTC) - timedelta(days=ttl_days)

    def _base_filter(stmt: Any) -> Any:
        if not only_unsynced:
            return stmt
        return stmt.outerjoin(
            CompanyDossierSyncState, CompanyDossierSyncState.stock_id == Stock.id
        ).where(
            (CompanyDossierSyncState.stock_id.is_(None))
            | (CompanyDossierSyncState.status == "error")
            | (CompanyDossierSyncState.synced_at < cutoff)
        )

    async with db_factory() as db:
        total_remaining = int(
            (
                await db.execute(
                    _base_filter(select(func.count(Stock.id)).where(Stock.list_status == "L"))
                )
            ).scalar()
            or 0
        )
        latest_db_date = (
            await db.execute(select(func.max(DailyBasicIndicator.trade_date)))
        ).scalar()
        mv_sub = (
            select(DailyBasicIndicator.stock_id, DailyBasicIndicator.total_mv)
            .where(DailyBasicIndicator.trade_date == latest_db_date)
            .subquery()
            if latest_db_date is not None
            else None
        )
        stmt = _base_filter(select(Stock.id).where(Stock.list_status == "L"))
        if mv_sub is not None:
            stmt = stmt.outerjoin(mv_sub, mv_sub.c.stock_id == Stock.id).order_by(
                desc(mv_sub.c.total_mv).nulls_last(), Stock.symbol
            )
        else:
            stmt = stmt.order_by(Stock.symbol)
        if batch_size > 0:
            stmt = stmt.limit(batch_size)
        stock_ids = [int(r[0]) for r in (await db.execute(stmt)).all()]

    chunk_len = len(stock_ids)
    logger.info(
        "Starting company dossier chunk: %d stocks (remaining universe: %d)",
        chunk_len,
        total_remaining,
    )
    if not stock_ids:
        return {
            "batch_size": 0,
            "synced": 0,
            "failed": 0,
            "remaining": 0,
            "next_task_id": None,
        }

    svc = CompanyDossierIngestService()
    queue: asyncio.Queue[int] = asyncio.Queue()
    for sid in stock_ids:
        queue.put_nowait(sid)

    synced = 0
    failed = 0
    processed = 0

    async def _worker() -> None:
        nonlocal synced, failed, processed
        while True:
            try:
                sid = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            try:
                async with db_factory() as db:
                    stock = await db.get(Stock, sid)
                    if stock is not None:
                        res = await svc.sync_stock_dossier(
                            db, stock, force=not only_unsynced, ttl_days=ttl_days
                        )
                        if res.get("status") == "error":
                            failed += 1
                        else:
                            synced += 1
            except Exception as exc:
                failed += 1
                logger.warning("Backfill stock_id=%s failed: %s", sid, exc)
            finally:
                processed += 1
                if processed % 10 == 0 or processed == chunk_len:
                    logger.info(
                        "Company dossier chunk progress: %d/%d (synced=%d failed=%d remaining~=%d)",
                        processed,
                        chunk_len,
                        synced,
                        failed,
                        max(0, total_remaining - processed),
                    )
                queue.task_done()
            if delay_sec > 0:
                await asyncio.sleep(delay_sec)

    worker_cnt = min(max(1, concurrency), chunk_len)
    await asyncio.gather(*(_worker() for _ in range(worker_cnt)))

    # Chain next short chunk if unsynced stocks remain (yields queue between chunks)
    next_task_id: str | None = None
    remaining_after = max(0, total_remaining - synced)
    if chain_next and only_unsynced and remaining_after > 0 and synced > 0:
        from app.core.mq import publish_message  # noqa: PLC0415
        from app.repositories import task_repo  # noqa: PLC0415

        next_payload: dict[str, Any] = {
            "type": "company_dossier_backfill",
            "params": {
                "batch_size": batch_size,
                "only_unsynced": True,
                "ttl_days": ttl_days,
                "concurrency": concurrency,
                "delay_sec": delay_sec,
                "chain_next": True,
            },
        }
        async with db_factory() as next_db:
            next_task = await task_repo.create_task(next_db, "market_data.fetch", next_payload)
            await next_db.commit()
            next_task_id = str(next_task.id)
        await publish_message(
            "market_data.fetch", {"task_id": next_task_id, "payload": next_payload}
        )
        logger.info(
            "Chained next dossier chunk task %s (~%d remaining)", next_task_id, remaining_after
        )

    return {
        "batch_size": chunk_len,
        "synced": synced,
        "failed": failed,
        "remaining": remaining_after,
        "next_task_id": next_task_id,
    }


async def ingest_company_dossier_incremental(
    db: AsyncSession,
    *,
    days: int = 14,
    client: TuShareClient | None = None,
) -> dict[str, Any]:
    """Fast market-wide incremental refresh via TuShare date/period batch APIs (~10s total)."""
    cli = client or get_tushare_client()
    stocks = (await db.execute(select(Stock.id, Stock.symbol, Stock.exchange))).all()
    ts_to_id = {f"{sym}.{_EXCHANGE_SUFFIX.get(ex, 'SH')}": int(sid) for sid, sym, ex in stocks}

    today = date.today()
    start_s = (today - timedelta(days=days)).strftime("%Y%m%d")
    end_s = today.strftime("%Y%m%d")
    # Latest Friday for pledge_stat weekly snapshot
    days_since_fri = (today.weekday() - 4) % 7
    pledge_date = (today - timedelta(days=days_since_fri)).strftime("%Y%m%d")
    # Most recent annual/quarterly period for express
    express_period = f"{today.year - 1}1231"

    batch_res: list[Any] = list(
        await asyncio.gather(
            cli.fetch_pledge_stat(end_date=pledge_date),
            cli.fetch_stk_holdertrade(start_date=start_s, end_date=end_s),
            cli.fetch_stk_holdernumber(start_date=start_s, end_date=end_s),
            cli.fetch_express(period=express_period),
            return_exceptions=True,
        )
    )
    df_pledge, df_trades, df_hnum, df_express = batch_res

    counts: dict[str, int] = {}
    if isinstance(df_pledge, pd.DataFrame) and not df_pledge.empty:
        rows = []
        for r in _df_records(df_pledge):
            sid = ts_to_id.get(_s(r.get("ts_code")) or "")
            ed = _d(r.get("end_date"))
            if sid and ed:
                rows.append(
                    {
                        "stock_id": sid,
                        "end_date": ed,
                        "pledge_count": _int(r.get("pledge_count")),
                        "unrest_pledge": _num(r.get("unrest_pledge")),
                        "rest_pledge": _num(r.get("rest_pledge")),
                        "total_share": _num(r.get("total_share")),
                        "pledge_ratio": _num(r.get("pledge_ratio")),
                    }
                )
        counts["pledge_stats"] = await _upsert_rows(
            db,
            CompanyPledgeStat,
            rows,
            ["stock_id", "end_date"],
            ["pledge_count", "unrest_pledge", "rest_pledge", "total_share", "pledge_ratio"],
        )

    if isinstance(df_trades, pd.DataFrame) and not df_trades.empty:
        rows = []
        for r in _df_records(df_trades):
            sid = ts_to_id.get(_s(r.get("ts_code")) or "")
            ann = _d(r.get("ann_date"))
            name = _s(r.get("holder_name"), 240)
            in_de = _s(r.get("in_de"), 8)
            if sid and ann and name and in_de:
                rows.append(
                    {
                        "stock_id": sid,
                        "ann_date": ann,
                        "holder_name": name,
                        "holder_type": _s(r.get("holder_type"), 16),
                        "in_de": in_de,
                        "change_vol": _num(r.get("change_vol")),
                        "change_ratio": _num(r.get("change_ratio")),
                        "after_share": _num(r.get("after_share")),
                        "after_ratio": _num(r.get("after_ratio")),
                        "avg_price": _num(r.get("avg_price")),
                    }
                )
        counts["holder_trades"] = await _upsert_rows(
            db,
            CompanyHolderTrade,
            rows,
            ["stock_id", "ann_date", "holder_name", "in_de"],
            [
                "holder_type",
                "change_vol",
                "change_ratio",
                "after_share",
                "after_ratio",
                "avg_price",
            ],
        )

    if isinstance(df_hnum, pd.DataFrame) and not df_hnum.empty:
        rows = []
        for r in _df_records(df_hnum):
            sid = ts_to_id.get(_s(r.get("ts_code")) or "")
            ed = _d(r.get("end_date"))
            num = _int(r.get("holder_num"))
            if sid and ed and num and num > 0:
                rows.append(
                    {
                        "stock_id": sid,
                        "end_date": ed,
                        "ann_date": _d(r.get("ann_date")),
                        "holder_num": num,
                    }
                )
        counts["holder_numbers"] = await _upsert_rows(
            db,
            CompanyHolderNumber,
            rows,
            ["stock_id", "end_date"],
            ["ann_date", "holder_num"],
        )

    if isinstance(df_express, pd.DataFrame) and not df_express.empty:
        rows = []
        for r in _df_records(df_express):
            sid = ts_to_id.get(_s(r.get("ts_code")) or "")
            ed, ann = _d(r.get("end_date")), _d(r.get("ann_date"))
            if sid and ed and ann:
                rev, ni = _num(r.get("revenue")), _num(r.get("n_income"))
                yoy = _num(r.get("yoy_net_profit"))
                rows.append(
                    {
                        "stock_id": sid,
                        "event_kind": "express",
                        "end_date": ed,
                        "ann_date": ann,
                        "event_type": "业绩快报",
                        "p_change_min": yoy if (yoy is not None and abs(yoy) < 10000) else None,
                        "p_change_max": None,
                        "net_profit_min_yi": round(ni / 1e8, 4) if ni is not None else None,
                        "net_profit_max_yi": None,
                        "revenue_yi": round(rev / 1e8, 4) if rev is not None else None,
                        "eps": _num(r.get("diluted_eps")),
                        "summary": _s(r.get("perf_summary"), 800),
                    }
                )
        counts["earnings_events"] = await _upsert_rows(
            db,
            CompanyEarningsEvent,
            rows,
            ["stock_id", "event_kind", "end_date", "ann_date"],
            [
                "event_type",
                "p_change_min",
                "p_change_max",
                "net_profit_min_yi",
                "net_profit_max_yi",
                "revenue_yi",
                "eps",
                "summary",
            ],
        )

    return {"counts": counts, "pledge_date": pledge_date, "window": f"{start_s}..{end_s}"}
