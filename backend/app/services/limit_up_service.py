"""连板梯队与市场情绪：快照编排、落库、东财增强与情绪趋势/分位。"""

from __future__ import annotations

import logging
import statistics
from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.core.database import async_session_factory
from app.repositories import limit_up_repo
from app.schemas.limit_up import MIN_PERCENTILE_SAMPLES, PERCENTILE_FIELDS
from app.services import _market_common as mc
from app.services import limit_up_calculator as calc
from app.services import market_day_service
from app.services._market_common import Cache, Db, OptDate, OptStr, Row, Rows, kv, window_meta
from app.services.market_data_service import _today_sh

logger = logging.getLogger(__name__)
SNAPSHOT_TTL, CALENDAR_TTL, INTRADAY_TTL, TRENDS_TTL, _WINDOW_BUFFER = 300, 900, 60, 900, 6
_CALENDAR_CACHE_PATTERN = "market:limit-up:calendar:*"
_METRIC_CACHE_PATTERN = "market:limit-up:metric:*"
_PULSE_CACHE_PATTERN = "market:limit-up:pulse:*"
_TRENDS_CACHE_KEY = "market:limit-up:trends:{days}"
SnapshotMode = Literal["close", "intraday"]

ENRICH_REASON_POOL_FAILED, ENRICH_REASON_EMPTY_POOL = "pool_fetch_failed", "empty_pool"
ENRICH_REASON_NO_ROWS, ENRICH_REASON_WRITE_FAILED = "no_fact_rows", "enrich_write_failed"

_PERCENTILE_VALIDITY: dict[str, str] = {f: f for f in PERCENTILE_FIELDS}
_PERCENTILE_POINTS: tuple[int, ...] = (0, 10, 25, 50, 75, 90, 100)
_SKIP_REASONS = (
    "price_limits_missing",
    "partial_day",
    "no_quotes",
    "insufficient_trade_days",
    "no_limit_up_rows",
)
_SERIES_FIELDS = (
    "zt_count dt_count zb_count broken_rate yzt_avg_pct yzt_avg_open_premium "
    "yzt_n promo_1to2 promo_1to2_n promo_2to3 promo_2to3_n max_streak"
).split()
_PERSIST_COLS = (
    "zt_count dt_count zb_count broken_rate yzt_avg_pct promo_1to2 "
    "promo_1to2_n promo_2to3 promo_2to3_n max_streak"
).split()
_EMPTY_KEYS = (
    "as_of as_of_prev as_of_quality source limits_present is_partial sw_coverage "
    "degraded_reason market_days breadth kpis echelons sectors yesterday"
)
_FACT_KEYS = (
    "trade_date stock_id symbol is_lu touched is_zb prev_is_lu streak days_span "
    "boards_in_window missing_days seal_time seal_fund break_count fact_source enrich_source"
)
_ITEM_K = (
    "stock_id symbol name sw_l3_name sw_l1_name streak days_span "
    "boards_in_window missing_days seal_time seal_fund break_count"
)
_as_date = mc.as_date


def window_trade_days(lookback: int) -> int:
    return lookback + _WINDOW_BUFFER


async def window_limits_complete(
    db: Db, as_of: date, lookback: int = calc.LOOKBACK_TRADE_DAYS
) -> bool:
    needed = window_trade_days(lookback)
    days = await limit_up_repo.list_recent_trade_dates(db, as_of, needed)
    return (
        len(days) >= needed
        and days[-1] == as_of
        and not await limit_up_repo.missing_price_limit_dates(db, days)
    )


def _intraday_cache_key(trade_date: date) -> str:
    return f"market:limit-up:intra:{trade_date.isoformat()}"


def _now_sh() -> datetime:
    return datetime.now(ZoneInfo("Asia/Shanghai"))


def _empty(as_of: OptDate, reason: OptStr) -> Row:
    b0 = {"zt_count": 0, "dt_count": 0, "zb_count": 0, "quoted": 0}
    v1: tuple[Any, ...] = (as_of, None, "partial", "local_calc", False, False, None, reason, [])
    return kv(
        _EMPTY_KEYS,
        (*v1, b0, {}, [], {"items": [], "unclassified_count": 0}, {"kpis": {}, "items": []}),
    )


async def get_snapshot(
    cache: Cache,
    as_of: OptDate = None,
    lookback: int = calc.LOOKBACK_TRADE_DAYS,
    *,
    mode: SnapshotMode = "close",
    enrich: bool = True,
) -> Row:
    if mode == "intraday":
        if as_of is not None and as_of != _today_sh():
            raise ValueError(
                f"mode=intraday does not accept historical as_of={as_of}; "
                "intraday is today-only by design"
            )
        return await _get_intraday_snapshot(cache)

    async with async_session_factory() as db:
        quality: market_day_service.MarketQuality = "partial"
        if as_of is not None:
            target: OptDate = as_of
        else:
            md = await market_day_service.resolve_latest_complete_day(db, cache=cache)
            target = md.day if md is not None else None
            if md is not None:
                quality = md.quality
        if target is None:
            return _empty(None, "no_quotes")
        key = f"market:limit-up:snapshot:{target.isoformat()}:{lookback}"
        if cache is not None and (hit := await cache.get(key)):
            return {**hit, "as_of_quality": quality}
        days = await limit_up_repo.list_recent_trade_dates(db, target, window_trade_days(lookback))
        if len(days) < 2:
            return _empty(target, "insufficient_trade_days")
        breadth, has_lim = (
            await limit_up_repo.fetch_day_breadth(db, target),
            await limit_up_repo.has_price_limits(db, target),
        )
        snap = _empty(target, None)
        v_s = (quality, days[-2], has_lim, calc.is_partial(breadth), breadth, days)
        snap.update(
            kv("as_of_quality as_of_prev limits_present is_partial breadth market_days", v_s)
        )
        if not has_lim:
            snap["degraded_reason"] = "price_limits_missing"
            return snap
        rows = await limit_up_repo.fetch_limit_up_window(
            db, as_of=target, as_of_prev=days[-2], window_start=days[0]
        )
        if not rows:
            snap["degraded_reason"] = "no_limit_up_rows"
            return snap

    echelons = calc.ladder(rows, target)
    items: Rows = []
    for b in echelons:
        for s in b["stocks"]:
            span, boards = calc.n_day_m_board(rows, s["stock_id"], target, days, lookback)
            miss = calc.missing_days(rows, s["stock_id"], days)
            v1 = (s["stock_id"], s["symbol"], s["name"], s.get("sw_l3_name"), s.get("sw_l1_name"))
            items.append(kv(_ITEM_K, (*v1, s["streak_upto"], span, boards, miss, None, None, None)))
    yest, by_id = (
        calc.yesterday_limit_up(rows, days[-2], target, days),
        {i["stock_id"]: i for i in items},
    )
    mapped = sum(1 for i in items if i["sw_l3_name"])
    p12, p23 = (
        calc.promotion_rate(rows, days[-2], target, level=1),
        calc.promotion_rate(rows, days[-2], target, level=2),
    )
    ech_out = [
        {
            "streak": b["streak"],
            "label": b["label"],
            "stocks": [by_id[s["stock_id"]] for s in b["stocks"]],
        }
        for b in echelons
    ]
    kpis = calc.sentiment_kpis(
        breadth, yest["kpis"], p12, p23, [{"streak": b["streak"]} for b in echelons]
    )
    sw_cov = round(mapped / len(items), 4) if items else None
    snap.update(
        echelons=ech_out,
        sectors=calc.sector_ladder(rows, target),
        yesterday=yest,
        kpis=kpis,
        sw_coverage=sw_cov,
    )
    if snap["is_partial"] and snap["degraded_reason"] is None:
        snap["degraded_reason"] = "partial_day"
    if enrich and snap["degraded_reason"] is None:
        snap = await enrich_from_web(snap, target.strftime("%Y%m%d"))
    if cache is not None and snap["degraded_reason"] is None:
        await cache.set(key, snap, ttl=SNAPSHOT_TTL)
    return snap


async def _get_intraday_snapshot(cache: Cache) -> Row:
    from app.services import intraday_sentiment_service as its

    today = _today_sh()
    intra_key = _intraday_cache_key(today)
    if cache is not None and (hit := await cache.get(intra_key)) is not None:
        return dict(hit)
    captured_at = _now_sh()
    try:
        pool_rows = await its.fetch_intraday_pool(today.strftime("%Y%m%d"))
    except Exception:  # noqa: BLE001
        logger.warning("intraday: eastmoney pool failed; falling back to close", exc_info=True)
        snap = await get_snapshot(cache, as_of=None, mode="close")
        raw = snap.get("as_of")
        fb = raw if isinstance(raw, str) else (raw.isoformat() if raw is not None else None)
        snap["as_of_label"] = (
            "盘中不可用，且没有可回落的完整交易日"
            if fb is None
            else f"盘中不可用，已回落到 {fb} 收盘口径"
        )
        snap["intraday_fallback"] = True
    else:
        snap = its.build_intraday_snapshot(pool_rows, as_of=today, captured_at=captured_at)
    if cache is not None:
        await cache.set(intra_key, snap, ttl=INTRADAY_TTL)
    return snap


async def _fetch_web_pool(trade_date: str) -> Rows:
    from app.core.providers.eastmoney_client import get_eastmoney_client

    return await get_eastmoney_client().fetch_limit_up_pool(trade_date)


def apply_web_enrichment(snapshot: Row, web_rows: Rows) -> Row:
    by_sym = {r["symbol"]: r for r in web_rows}
    for ech in snapshot.get("echelons", []):
        for st in ech["stocks"]:
            if (w := by_sym.get(st["symbol"])) is not None:
                st.update(
                    seal_time=w["seal_time"], seal_fund=w["seal_fund"], break_count=w["break_count"]
                )
    return snapshot


async def enrich_from_web(snapshot: Row, trade_date: str) -> Row:
    if not snapshot.get("echelons") or snapshot.get("degraded_reason"):
        return snapshot
    try:
        web_rows = await _fetch_web_pool(trade_date)
    except Exception:  # noqa: BLE001
        logger.warning("limit-up web enrichment failed; seal fields stay null", exc_info=True)
        return snapshot
    return apply_web_enrichment(snapshot, web_rows)


def _snap_head(snap: Row) -> Row:
    v = (
        snap["as_of"],
        snap.get("as_of_quality", "partial"),
        snap["source"],
        snap["degraded_reason"],
        snap.get("as_of_label"),
        bool(snap.get("intraday_fallback", False)),
    )
    return kv("as_of as_of_quality source degraded_reason as_of_label intraday_fallback", v)


def sector_payload(snap: Row, sw_l1: OptStr = None) -> Row:
    items = [i for i in snap["sectors"]["items"] if not sw_l1 or i["l1_code"] == sw_l1]
    return {
        **_snap_head(snap),
        "unclassified_count": snap["sectors"]["unclassified_count"],
        "items": items,
    }


def yesterday_payload(snap: Row) -> Row:
    y = snap.get("yesterday") or {"kpis": {}, "items": []}
    return {
        **_snap_head(snap),
        "as_of_prev": snap["as_of_prev"],
        "kpis": y.get("kpis", {}),
        "items": y.get("items", []),
    }


async def _invalidate_calendar_cache() -> int:
    from app.core.redis import CacheClient, get_redis_pool

    cache = CacheClient(await get_redis_pool())
    pats = (_CALENDAR_CACHE_PATTERN, _METRIC_CACHE_PATTERN, _PULSE_CACHE_PATTERN)
    return sum([await cache.delete_pattern(p) for p in pats])


async def persist_snapshot(
    db: Db | None,
    cache: Cache,
    as_of: OptDate = None,
    *,
    fact_source: str = "local_calc",
    enrich: bool = True,
) -> Row:
    snap = await get_snapshot(cache, as_of, enrich=enrich)
    if snap.get("is_partial"):
        return {"status": "skipped", "reason": "partial_day"}
    if snap["degraded_reason"] in _SKIP_REASONS:
        return {"status": "skipped", "reason": snap["degraded_reason"]}

    k, leaders = snap["kpis"], (snap["echelons"][0]["stocks"] if snap["echelons"] else [])
    td = date.fromisoformat(str(snap["as_of"]))
    row = {
        "trade_date": td,
        **{f: k[f] for f in _PERSIST_COLS},
        "yzt_avg_open_premium": k.get("yzt_avg_open_premium"),
        "yzt_n": k.get("yzt_n", 0),
        "max_streak_symbol": leaders[0]["symbol"] if leaders else None,
        "source": fact_source,
    }
    bf = fact_source == limit_up_repo.BACKFILL_SOURCE
    src = limit_up_repo.BACKFILL_SOURCE if bf else "local_calc"

    async def _write(sess: Db, commit: bool) -> int:
        up = await limit_up_repo.upsert_sentiment_daily(sess, row, backfill_only=bf)
        if commit:
            await sess.commit()
        st = "accepted" if up else "partial"
        await mc.record_batch_safe(
            sess, "sentiment", td, src, {"as_of": td.isoformat()}, 1, 1 if up else 0, st
        )
        return up

    if db is None:
        async with async_session_factory() as session:
            upserted = await _write(session, True)
    else:
        upserted = await _write(db, False)
    await _invalidate_calendar_cache()
    return kv(
        "status trade_date zt_count upserted kept_realtime",
        ("ok", td, k["zt_count"], upserted, bf and upserted == 0),
    )


def build_stock_fact_rows(
    window_rows: Rows,
    broken_rows: Rows,
    *,
    as_of: date,
    as_of_prev: date,
    market_days: list[date],
    lookback: int = calc.LOOKBACK_TRADE_DAYS,
    fact_source: str = "local_calc",
) -> Rows:
    t_by = {r["stock_id"]: r for r in window_rows if r["trade_date"] == as_of}
    p_by = {r["stock_id"]: r for r in window_rows if r["trade_date"] == as_of_prev}
    b_by = {r["stock_id"]: r for r in broken_rows}
    rows: Rows = []
    for sid in sorted(set(t_by) | set(b_by)):
        t, p = t_by.get(sid), p_by.get(sid)
        if t is not None:
            sym, is_lu, touched = t["symbol"], bool(t["is_lu"]), bool(t["touched"])
            span, boards = calc.n_day_m_board(window_rows, sid, as_of, market_days, lookback)
            miss: int | None = calc.missing_days(window_rows, sid, market_days)
        else:
            sym, is_lu, touched = b_by[sid]["symbol"], False, True
            span, boards, miss = None, None, None
        prev_lu = bool(p["is_lu"]) if p else False
        streak = int(t["streak_upto"]) if (t and is_lu) else 0
        v1 = (as_of, sid, sym, is_lu, touched, touched and not is_lu, prev_lu, streak)
        rows.append(kv(_FACT_KEYS, (*v1, span, boards, miss, None, None, None, fact_source, None)))
    return rows


async def persist_stock_facts(
    db: Db, as_of: date, *, fact_source: str = "local_calc"
) -> dict[str, int]:
    days = await limit_up_repo.list_recent_trade_dates(
        db, as_of, window_trade_days(calc.LOOKBACK_TRADE_DAYS)
    )
    if len(days) < 2 or days[-1] != as_of:
        logger.warning("persist_stock_facts skipped: as_of=%s not latest (%s)", as_of, days[-3:])
        return kv("rows is_lu is_zb prev_is_lu upserted kept_realtime", (0, 0, 0, 0, 0, False))
    w_rows = await limit_up_repo.fetch_limit_up_window(
        db, as_of=as_of, as_of_prev=days[-2], window_start=days[0]
    )
    b_rows = await limit_up_repo.fetch_day_broken_board_stocks(db, as_of)
    rows = build_stock_fact_rows(
        w_rows, b_rows, as_of=as_of, as_of_prev=days[-2], market_days=days, fact_source=fact_source
    )
    bf = fact_source == limit_up_repo.BACKFILL_SOURCE
    up, n = await limit_up_repo.upsert_limit_up_stock_daily(db, rows, backfill_only=bf), len(rows)
    p_arg = {"as_of": as_of.isoformat()}
    await mc.record_batch_safe(
        db, "limit_up_stock_daily", as_of, fact_source, p_arg, n, n, "accepted"
    )
    lu = sum(1 for r in rows if r["is_lu"])
    zb, pl = sum(1 for r in rows if r["is_zb"]), sum(1 for r in rows if r["prev_is_lu"])
    return kv(
        "rows upserted kept_realtime is_lu is_zb prev_is_lu",
        (n, up, bool(rows) and up < n, lu, zb, pl),
    )


async def enrich_stock_facts_from_pool(db: Db, as_of: date, pool_rows: Rows) -> int:
    from app.repositories import market_data_repo
    from app.services import intraday_sentiment_service

    enriched = intraday_sentiment_service.build_enriched_rows(pool_rows)
    return (
        await market_data_repo.enrich_limit_up_stock_daily_from_pool(db, as_of, enriched)
        if enriched
        else 0
    )


async def persist_and_enrich_stock_facts(
    db: Db, as_of: date, *, fact_source: str = "local_calc"
) -> Row:
    result = await persist_stock_facts(db, as_of, fact_source=fact_source)
    await db.commit()
    enriched, reason = await _enrich_stock_facts_day(db, as_of)
    return {**result, "enriched": enriched, "enrich_reason": reason}


async def _enrich_stock_facts_day(db: Db, as_of: date) -> tuple[int, OptStr]:
    from app.services import intraday_sentiment_service

    try:
        pool_rows = await intraday_sentiment_service.fetch_intraday_pool(as_of.strftime("%Y%m%d"))
    except Exception:  # noqa: BLE001
        logger.warning(
            "stock facts EOD enrichment: pool fetch failed (trade_date=%s)", as_of, exc_info=True
        )
        return 0, ENRICH_REASON_POOL_FAILED
    if not pool_rows:
        logger.warning("stock facts EOD enrichment: pool is empty (trade_date=%s)", as_of)
        return 0, ENRICH_REASON_EMPTY_POOL
    try:
        enriched = await enrich_stock_facts_from_pool(db, as_of, pool_rows)
    except Exception:  # noqa: BLE001
        logger.warning(
            "stock facts EOD enrichment: write failed (trade_date=%s)", as_of, exc_info=True
        )
        return 0, ENRICH_REASON_WRITE_FAILED
    if not enriched:
        logger.warning("stock facts EOD enrichment: 0 fact rows matched (trade_date=%s)", as_of)
        return 0, ENRICH_REASON_NO_ROWS
    return enriched, None


async def get_calendar(cache: Cache, days: int = 30) -> Rows:
    async def _load() -> Rows:
        async with async_session_factory() as db:
            return await limit_up_repo.list_sentiment_calendar(db, days)

    return await mc.cached(cache, f"market:limit-up:calendar:{days}", CALENDAR_TTL, _load, ok=bool)


def sentiment_series_row(row: Any) -> Row:
    return mc.pick_attrs(row, _SERIES_FIELDS, trade_date=_as_date(row.trade_date))


def percentile_from_series(series: Rows, field: str) -> Row | None:
    vals, stamps = [], []
    flag, key = ("promo_1to2_n" if field == "promo_1to2" else None), _PERCENTILE_VALIDITY[field]
    for r in series:
        if (v := r.get(key)) is None or (flag is not None and not r.get(flag)):
            continue
        vals.append(float(v))
        stamps.append(r["trade_date"])
    if not vals:
        return None
    vals.sort()
    pcts = {f"p{p}": mc.nearest_rank(vals, p) for p in _PERCENTILE_POINTS}
    return {"field": field, "sample_count": len(vals), "from": stamps[0], "to": stamps[-1], **pcts}


def zt_above_median_days(series: Rows) -> int:
    vals = [float(r["zt_count"]) for r in series if r.get("zt_count") is not None]
    if not vals:
        return 0
    med = statistics.median(vals)
    return sum(1 for v in vals if v > med)


def sentiment_trends_payload(
    rows: list[Any], *, as_of: OptDate, as_of_quality: str, days: int
) -> Row:
    series = sorted((sentiment_series_row(r) for r in rows), key=lambda r: r["trade_date"])
    n, insuff = len(series), len(series) < MIN_PERCENTILE_SAMPLES
    s0, s1 = (series[0]["trade_date"], series[-1]["trade_date"]) if series else (None, None)
    win = window_meta(days, s0, s1, n)
    p_fn = percentile_from_series
    pct = (
        None
        if insuff
        else {f: p for f in _PERCENTILE_VALIDITY if (p := p_fn(series, f)) is not None}
    )
    st = {"zt_above_median_days": zt_above_median_days(series)}
    k_t = "as_of as_of_quality window series percentile streak insufficient_history"
    return kv(k_t, (as_of, as_of_quality, win, series, pct, st, insuff))


async def get_sentiment_trends(cache: Cache, days: int = 250) -> Row:
    async def _load() -> Row:
        async with async_session_factory() as db:
            as_of = await limit_up_repo.latest_sentiment_day(db)
            rows = await limit_up_repo.list_sentiment_days(db, days)
            mkt = await market_day_service.resolve_latest_complete_day(db)
        return sentiment_trends_payload(
            rows, as_of=as_of, as_of_quality=mkt.quality if mkt else "partial", days=days
        )

    ck, ok = _TRENDS_CACHE_KEY.format(days=days), lambda p: bool(p["window"]["samples"])  # noqa: E731
    return await mc.cached(cache, ck, TRENDS_TTL, _load, ok=ok)
