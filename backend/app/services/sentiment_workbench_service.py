"""Sentiment workbench orchestration, versioned Redis caching, and post-close prewarm.

Pure math/quant lives in `sentiment_quant_engine.py`; SQL/materialization lives in
`sentiment_workbench_repo.py` and `industry_metric_repo.py`.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import orjson

from app.repositories import index_repo, industry_metric_repo, limit_up_repo
from app.repositories import sentiment_workbench_repo as sw_repo
from app.schemas import sentiment_workbench as sw
from app.services import _market_common as mc
from app.services import industry_metric_service as im_svc
from app.services import industry_registry as registry
from app.services import limit_up_service as lu_svc
from app.services import market_regime_service as regime_svc
from app.services import market_sentiment_composite_service as composite_svc
from app.services import sentiment_quant_engine as quant
from app.services._market_common import Cache, Db, OptFloat

# Re-export pure helpers & repo materialization for backward compatibility.
BACKTEST_HORIZONS = quant.BACKTEST_HORIZONS
BACKTEST_MIN_SAMPLES = quant.BACKTEST_MIN_SAMPLES
BENCHMARK_MAP = quant.BENCHMARK_MAP
DEFAULT_BENCHMARK = quant.DEFAULT_BENCHMARK
HIST_EDGES = quant.HIST_EDGES
HIST_LABELS = quant.HIST_LABELS
IC_MIN_SAMPLES = quant.IC_MIN_SAMPLES
SECTOR_MIN_HISTORY = quant.SECTOR_MIN_HISTORY
_regime_tag_from_score = quant._regime_tag_from_score
_trailing_pctile_series = quant._trailing_pctile_series
_triple_summary = quant._triple_summary
build_sector_series_from_rows = quant.build_sector_series_from_rows
build_stock_sentiment_series = quant.build_stock_sentiment_series
classify_sector_regime = quant.classify_sector_regime
compute_clock_trail = quant.compute_clock_trail
compute_conditional_backtest = quant.compute_conditional_backtest
compute_leading_indicators = quant.compute_leading_indicators
compute_pillar_attribution = quant.compute_pillar_attribution
compute_rolling_percentiles = quant.compute_rolling_percentiles
detect_volume_turn_dates = quant.detect_volume_turn_dates
spearman_rank_ic = quant.spearman_rank_ic
refresh_sw_l1_sentiment_daily = sw_repo.refresh_sw_l1_sentiment_daily

logger = logging.getLogger(__name__)

# 24h TTL — actively overwritten after post-close convergence so warm reads stay hot all day.
ANALYTICS_CACHE_TTL = 86_400
CACHE_VERSION = "v2"
_LOCK_TTL_SECONDS = 15
_LOCK_WAIT_STEPS = 15
_LOCK_POLL_INTERVAL = 0.1

_BOOTSTRAP_METRIC_KEYS: list[str] = [
    m.key for m in registry.MARKET_SENTIMENT_METRICS_ALL if m.key != composite_svc.METRIC_KEY
]

# Process-local single-flight lock table to coalesce concurrent cold cache misses.
_FLIGHT_LOCKS: dict[str, asyncio.Lock] = {}


def _cache_key(kind: str, *parts: object) -> str:
    suffix = ":".join(str(p) for p in parts)
    return f"sentiment:workbench:{CACHE_VERSION}:{kind}" + (f":{suffix}" if suffix else "")


def _flight_lock(key: str) -> asyncio.Lock:
    lock = _FLIGHT_LOCKS.get(key)
    if lock is None:
        if len(_FLIGHT_LOCKS) > 512:
            for k in [k for k, lk in _FLIGHT_LOCKS.items() if not lk.locked()]:
                _FLIGHT_LOCKS.pop(k, None)
        lock = asyncio.Lock()
        _FLIGHT_LOCKS[key] = lock
    return lock


async def _read_raw_cache(cache: Cache, key: str) -> str | None:
    if cache is not None and hasattr(cache, "get_raw"):
        raw = await cache.get_raw(key)
        return str(raw) if raw is not None else None
    return None


async def _write_raw_cache(cache: Cache, key: str, raw_out: str, ttl: int) -> None:
    if cache is None:
        return
    if hasattr(cache, "set_raw"):
        await cache.set_raw(key, raw_out, ttl)
    else:
        await cache.set(key, orjson.loads(raw_out), ttl)


async def _wait_for_peer_lock(cache: Cache, key: str, lock_key: str) -> str | None:
    """If another worker holds the Redis lock, briefly poll get_raw up to ~1.5s."""
    if cache is None or not hasattr(cache, "exists") or not await cache.exists(lock_key):
        return None
    for _ in range(_LOCK_WAIT_STEPS):
        await asyncio.sleep(_LOCK_POLL_INTERVAL)
        if (raw := await _read_raw_cache(cache, key)) is not None:
            return raw
        if not await cache.exists(lock_key):
            return await _read_raw_cache(cache, key)
    return None


async def _single_flight_raw_with_meta(
    cache: Cache,
    key: str,
    compute_json: Callable[[], Awaitable[str]],
    *,
    ttl: int = ANALYTICS_CACHE_TTL,
) -> tuple[str, bool, float]:
    """Zero-copy raw JSON cache read with local + Redis single-flight coalescing."""
    t0 = time.perf_counter()
    if (raw := await _read_raw_cache(cache, key)) is not None:
        return raw, True, (time.perf_counter() - t0) * 1000.0

    async with _flight_lock(key):
        if (raw := await _read_raw_cache(cache, key)) is not None:
            return raw, True, (time.perf_counter() - t0) * 1000.0

        lock_key = f"{key}:lock"
        token: str | None = None
        if cache is not None and hasattr(cache, "acquire_lock"):
            token = await cache.acquire_lock(lock_key, ttl=_LOCK_TTL_SECONDS)
            if token is None:
                if (peer_raw := await _wait_for_peer_lock(cache, key, lock_key)) is not None:
                    return peer_raw, True, (time.perf_counter() - t0) * 1000.0

        try:
            raw_out = await compute_json()
            await _write_raw_cache(cache, key, raw_out, ttl)
            return raw_out, False, (time.perf_counter() - t0) * 1000.0
        finally:
            if token is not None and cache is not None and hasattr(cache, "release_lock"):
                await cache.release_lock(lock_key, token)


async def _single_flight_raw(
    cache: Cache,
    key: str,
    compute_json: Callable[[], Awaitable[str]],
    *,
    ttl: int = ANALYTICS_CACHE_TTL,
) -> str:
    raw, _, _ = await _single_flight_raw_with_meta(cache, key, compute_json, ttl=ttl)
    return raw


def _dump_json(obj: Any) -> str:
    return orjson.dumps(obj, default=str, option=orjson.OPT_NON_STR_KEYS).decode("utf-8")


async def _compute_sentiment_analytics(
    db: Db, *, days: int = 250, benchmark_code: str = DEFAULT_BENCHMARK
) -> sw.SentimentAnalyticsOut:
    lookback_start = mc.today_sh() - timedelta(days=max(days * 2, 1200))
    need_keys = [
        composite_svc.METRIC_KEY,
        *composite_svc.CONSTITUENT_KEYS,
        "market_turnover_amount",
        "erp_10y",
        "im_discount_rate",
        "ic_discount_rate",
    ]
    rows = await industry_metric_repo.fetch_market_metric_series(
        db, need_keys, start_date=lookback_start
    )
    bm_start = (rows[0].period if rows else lookback_start) - timedelta(days=10)
    bm_rows = await index_repo.get_kline(db, benchmark_code, start_date=bm_start)
    bm_dates = [r.trade_date for r in bm_rows if mc.to_float(r.close) is not None]
    bm_closes = [float(r.close) for r in bm_rows if mc.to_float(r.close) is not None]
    return quant.build_analytics_from_rows(
        rows=rows,
        composite_metric_key=composite_svc.METRIC_KEY,
        bm_dates=bm_dates,
        bm_closes=bm_closes,
        days=days,
        benchmark_code=benchmark_code,
    )


async def get_sentiment_analytics_raw_with_meta(
    db: Db, cache: Cache, *, days: int = 250, benchmark_code: str = DEFAULT_BENCHMARK
) -> tuple[str, bool, float]:
    if benchmark_code not in BENCHMARK_MAP:
        raise KeyError(benchmark_code)
    key = _cache_key("analytics", benchmark_code, days)

    async def _build() -> str:
        out = await _compute_sentiment_analytics(db, days=days, benchmark_code=benchmark_code)
        return _dump_json(out.model_dump(mode="json"))

    return await _single_flight_raw_with_meta(cache, key, _build)


async def get_sentiment_analytics_raw(
    db: Db, cache: Cache, *, days: int = 250, benchmark_code: str = DEFAULT_BENCHMARK
) -> str:
    return (
        await get_sentiment_analytics_raw_with_meta(
            db, cache, days=days, benchmark_code=benchmark_code
        )
    )[0]


async def get_sentiment_analytics(
    db: Db, cache: Cache, *, days: int = 250, benchmark_code: str = DEFAULT_BENCHMARK
) -> sw.SentimentAnalyticsOut:
    raw = await get_sentiment_analytics_raw(db, cache, days=days, benchmark_code=benchmark_code)
    return sw.SentimentAnalyticsOut.model_validate(orjson.loads(raw))


async def get_sector_sentiments_raw_with_meta(
    db: Db, cache: Cache, *, days: int = 120
) -> tuple[str, bool, float]:
    key = _cache_key("sectors", days)

    async def _build() -> str:
        grouped, mkt_amount, latest = await sw_repo.load_sector_daily(db, days=days)
        out = quant.build_sector_list_out(grouped, mkt_amount, latest, days)
        return _dump_json(out.model_dump(mode="json"))

    return await _single_flight_raw_with_meta(cache, key, _build)


async def get_sector_sentiments_raw(db: Db, cache: Cache, *, days: int = 120) -> str:
    return (await get_sector_sentiments_raw_with_meta(db, cache, days=days))[0]


async def get_sector_sentiments(
    db: Db, cache: Cache, *, days: int = 120
) -> sw.SectorSentimentListOut:
    return sw.SectorSentimentListOut.model_validate(
        orjson.loads(await get_sector_sentiments_raw(db, cache, days=days))
    )


async def get_sector_sentiment_detail_raw_with_meta(
    db: Db, cache: Cache, *, industry_code: str, days: int = 120
) -> tuple[str, bool, float]:
    key = _cache_key("sector", industry_code, days)

    async def _build() -> str:
        grouped, mkt_amount, latest = await sw_repo.load_sector_daily(
            db, days=days, l1_filter=industry_code
        )
        rows = grouped.get(industry_code)
        if not rows or latest is None:
            raise KeyError(industry_code)
        summary, series = build_sector_series_from_rows(rows[-days:], mkt_amount)
        top_rows = await sw_repo.fetch_sector_top_stocks(
            db, industry_code=industry_code, as_of=latest
        )
        out = sw.SectorSentimentDetailOut(
            summary=summary, series=series, top_stocks=quant.build_sector_top_stocks(top_rows)
        )
        return _dump_json(out.model_dump(mode="json"))

    return await _single_flight_raw_with_meta(cache, key, _build)


async def get_sector_sentiment_detail_raw(
    db: Db, cache: Cache, *, industry_code: str, days: int = 120
) -> str:
    return (
        await get_sector_sentiment_detail_raw_with_meta(
            db, cache, industry_code=industry_code, days=days
        )
    )[0]


async def get_sector_sentiment_detail(
    db: Db, cache: Cache, *, industry_code: str, days: int = 120
) -> sw.SectorSentimentDetailOut:
    raw = await get_sector_sentiment_detail_raw(db, cache, industry_code=industry_code, days=days)
    return sw.SectorSentimentDetailOut.model_validate(orjson.loads(raw))


async def get_stock_sentiment_detail_raw_with_meta(
    db: Db, cache: Cache, *, symbol: str, days: int = 120
) -> tuple[str, bool, float]:
    sym = symbol.strip().upper()
    key = _cache_key("stock", sym, days)

    async def _build() -> str:
        stock = await sw_repo.fetch_stock_by_symbol(db, sym)
        if stock is None:
            raise KeyError(sym)
        start_date = mc.today_sh() - timedelta(days=max(days * 2, 360))
        rows = await sw_repo.fetch_stock_sentiment_rows(
            db, stock_id=stock.id, start_date=start_date
        )
        if not rows:
            raise KeyError(sym)

        mkt_raw = await industry_metric_repo.fetch_latest_market_metric_value(
            db, composite_svc.METRIC_KEY
        )
        mkt_score = mc.round_opt(mc.to_float(mkt_raw), 1)
        l1_info = await sw_repo.fetch_stock_l1_sector(db, stock.symbol)
        sec_code, sec_name = (l1_info[0], l1_info[1]) if l1_info else (None, None)
        sec_score: OptFloat = None
        if sec_code:
            try:
                sec_detail = await get_sector_sentiment_detail(
                    db, cache, industry_code=sec_code, days=min(days, 120)
                )
                sec_score = sec_detail.summary.score
            except KeyError:
                sec_score = None

        out = quant.build_stock_detail_out(
            symbol=stock.symbol,
            name=stock.name or stock.symbol,
            rows=rows,
            days=days,
            mkt_score=mkt_score,
            sec_code=sec_code,
            sec_name=sec_name,
            sec_score=sec_score,
        )
        return _dump_json(out.model_dump(mode="json"))

    return await _single_flight_raw_with_meta(cache, key, _build)


async def get_stock_sentiment_detail_raw(
    db: Db, cache: Cache, *, symbol: str, days: int = 120
) -> str:
    return (await get_stock_sentiment_detail_raw_with_meta(db, cache, symbol=symbol, days=days))[0]


async def get_stock_sentiment_detail(
    db: Db, cache: Cache, *, symbol: str, days: int = 120
) -> sw.StockSentimentDetailOut:
    raw = await get_stock_sentiment_detail_raw(db, cache, symbol=symbol, days=days)
    return sw.StockSentimentDetailOut.model_validate(orjson.loads(raw))


async def get_sentiment_bootstrap_raw_with_meta(db: Db, cache: Cache) -> tuple[str, bool, float]:
    """1-RTT BFF bootstrap payload combining all first-paint /sentiment reads in a single JSON."""
    key = _cache_key("bootstrap")

    async def _build() -> str:
        composite = await composite_svc.get_composite_hero(cache=cache)
        metrics = [
            m.model_dump(mode="json")
            for m in await im_svc.get_latest_metrics_across_scopes(
                db, scope_keys=["market"], metric_keys=_BOOTSTRAP_METRIC_KEYS
            )
        ]
        series = (await im_svc.get_series(db, "market", composite_svc.METRIC_KEY, "1y")).model_dump(
            mode="json"
        )
        trends = await lu_svc.get_sentiment_trends(cache, days=250)
        analytics = orjson.loads(
            await get_sentiment_analytics_raw(db, cache, days=250, benchmark_code=DEFAULT_BENCHMARK)
        )
        latest_q = await limit_up_repo.latest_quote_date(db)
        reg_view = regime_svc.read_regime(latest_trade_date=latest_q)
        regime_dict = {
            "state": reg_view.state,
            "since": mc.iso_or_none(reg_view.since),
            "duration_days": reg_view.duration_days,
            "transition": reg_view.transition,
            "forward": reg_view.forward,
            "notes": reg_view.notes,
            "as_of": mc.iso_or_none(reg_view.as_of),
            "version": reg_view.version,
        }
        return _dump_json(
            {
                "composite": composite,
                "metrics": metrics,
                "composite_series": series,
                "trends": trends,
                "analytics": analytics,
                "regime": regime_dict,
            }
        )

    return await _single_flight_raw_with_meta(cache, key, _build)


async def get_sentiment_bootstrap_raw(db: Db, cache: Cache) -> str:
    return (await get_sentiment_bootstrap_raw_with_meta(db, cache))[0]


async def prewarm_sentiment_workbench(db: Db, cache: Cache) -> dict[str, Any]:
    """Post-close active prewarm: materialize SW L1 daily table & refresh 24h Redis caches."""
    mat_rows = 0
    try:
        mat_rows = await refresh_sw_l1_sentiment_daily(db, days=120)
    except Exception:  # noqa: BLE001
        logger.warning("sentiment prewarm: sw_l1_sentiment_daily refresh skipped", exc_info=True)
        await db.rollback()

    warmed: list[str] = []
    if cache is not None:
        await cache.delete(
            _cache_key("bootstrap"),
            _cache_key("analytics", DEFAULT_BENCHMARK, 250),
            _cache_key("sectors", 120),
        )
    for name, fn in (
        ("analytics", lambda: get_sentiment_analytics_raw(db, cache, days=250)),
        ("sectors", lambda: get_sector_sentiments_raw(db, cache, days=120)),
        ("bootstrap", lambda: get_sentiment_bootstrap_raw(db, cache)),
    ):
        try:
            await fn()
            warmed.append(name)
        except Exception:  # noqa: BLE001
            logger.warning("sentiment prewarm: %s failed", name, exc_info=True)
    return {"materialized_rows": mat_rows, "warmed": warmed}
