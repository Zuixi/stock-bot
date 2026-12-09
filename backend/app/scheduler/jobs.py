"""Scheduled job definitions for SSE index snapshot + daily data backfill."""

from __future__ import annotations

import asyncio
import importlib
import logging
import random
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from typing import Any, get_args
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)
JITTER_SEC, _SH_TZ = 30, ZoneInfo("Asia/Shanghai")
RECONCILE_JOB_IDS = ("startup_reconcile", "reconcile_post_chain", "reconcile_weekend_catchup")
RECONCILE_RETRY_TICKS = (("reconcile_retry_1830", 18, 30), ("reconcile_retry_2000", 20, 0))
RECONCILE_RETRY_JOB_IDS = tuple(t[0] for t in RECONCILE_RETRY_TICKS)


def _is_workday() -> bool:
    return datetime.now(_SH_TZ).weekday() < 5


def _in_trading_hours() -> bool:
    return dt_time(9, 25) <= datetime.now(_SH_TZ).time() <= dt_time(15, 5)


def _res_day(res: dict[str, Any] | None) -> date | None:
    return date.fromisoformat(str(raw)) if (raw := (res or {}).get("expected_latest")) else None


async def _alert_job_failure(job_ids: str | tuple[str, ...], exc: BaseException) -> None:
    from app.services import retry_queue_service as rqs
    from app.services.job_alert_service import record_job_failure

    for jid in (job_ids,) if isinstance(job_ids, str) else job_ids:
        await record_job_failure(jid, repr(exc))
        if jid in RETRYABLE_JOBS:
            await (rqs.retry_or_dead(jid, repr(exc)) if rqs.IN_RETRY.get() else rqs.enqueue(jid))


async def _optional_cache(label: str) -> Any:
    from app.core.redis import CacheClient, get_redis_pool

    try:
        return CacheClient(await get_redis_pool())
    except Exception:
        logger.warning("%s: cache unavailable", label, exc_info=True)
        return None


async def _run_db_job(
    job_id: str | tuple[str, ...],
    fn: Callable[[Any], Awaitable[Any]],
    *,
    workday: bool = False,
    trading_hours: bool = False,
    commit: bool = True,
    eod_check: bool = False,
) -> Any:
    from app.core import database

    if (workday and not _is_workday()) or (trading_hours and not _in_trading_hours()):
        return None
    try:
        async with database.async_session_factory() as db:
            res = await fn(db)
            if commit:
                await db.commit()
        logger.info("%s done: %s", job_id, res)
    except Exception as exc:
        logger.exception("%s failed", job_id)
        await _alert_job_failure(job_id, exc)
        return None
    if eod_check:
        from app.services import market_data_service

        if shortfalls := market_data_service.eod_alert_reasons(res):
            await _alert_job_failure(job_id, RuntimeError("; ".join(shortfalls)))
    return res


def _make_svc_job(
    job_id: str,
    mod_path: str,
    attr: str,
    flags: str = "",
    extra_fn: Callable[[Any], Any] | None = None,
) -> Callable[[], Awaitable[Any]]:
    async def _job() -> Any:
        mod = importlib.import_module(mod_path)
        op = (lambda db: extra_fn(mod)(db)) if extra_fn else (lambda db: getattr(mod, attr)(db))
        return await _run_db_job(
            job_id,
            op,
            workday="w" in flags,
            trading_hours="t" in flags,
            commit="n" not in flags,
            eod_check="e" in flags,
        )

    _job.__name__ = f"{job_id}_job"
    return _job


async def _collect_sse_snapshots(job_ids: str | tuple[str, ...] = "sse_trade_hours") -> None:
    from app.services import sse_scraper_service

    try:
        logger.info("SSE snapshot complete: %d rows", await sse_scraper_service.fetch_and_save())
    except Exception as exc:
        logger.exception("SSE snapshot collection failed")
        await _alert_job_failure(job_ids, exc)


async def sse_trade_hours_job() -> None:
    if _is_workday() and _in_trading_hours():
        await asyncio.sleep(random.uniform(0, JITTER_SEC))
        await _collect_sse_snapshots(("sse_trade_hours", "sse_trade_close"))


async def sse_post_close_job() -> None:
    if _is_workday():
        await _collect_sse_snapshots("sse_post_close")


async def _run_reconcile(
    only: set[str] | None, job_ids: str | tuple[str, ...], *, window_days: int | None = None
) -> dict[str, Any] | None:
    from app.services import reconciliation_service as rs

    kw: dict[str, Any] = {"only": only, "cache": await _optional_cache("Reconcile")}
    if window_days is not None:
        kw["window_days"] = window_days
    res: dict[str, Any] | None = await _run_db_job(
        job_ids, lambda db: rs.reconcile_market_data(db, **kw), commit=False
    )
    return res


def _mk_reconcile(
    job_id: str, only: set[str] | None, *, workday: bool = True, window_days: int | None = None
) -> Callable[[], Awaitable[None]]:
    async def _job() -> None:
        if not workday or _is_workday():
            if window_days is not None:
                await _run_reconcile(only=only, job_ids=job_id, window_days=window_days)
            else:
                await _run_reconcile(only=only, job_ids=job_id)

    return _job


daily_quotes_backfill_job = _mk_reconcile("daily_quotes_backfill", {"daily_quotes"})
daily_basic_backfill_job = _mk_reconcile("daily_basic_backfill", {"daily_basic"})
reconcile_weekly_deep_job = _mk_reconcile(
    "reconcile_weekly_deep", None, workday=False, window_days=90
)


async def _refresh_panorama(day: date) -> None:
    await _run_panorama_for_day(day)


async def _refresh_limit_up_facts() -> None:
    await limit_up_stock_facts_job()


async def _run_data_quality(day: date) -> None:
    from app.services import artifacts_service, data_expectations

    if artifacts_service.stale_artifacts(day):
        fn = lambda db: artifacts_service.refresh_stale_artifacts(db, day)  # noqa: E731
        await _run_db_job("artifacts_refresh", fn, commit=False)
    out = await _run_db_job(
        "data_quality", lambda db: data_expectations.run_for_day(db, day=day), commit=False
    )
    if out and (blk := [i.key for i in out if i.severity == "block" and i.status == "fail"]):
        await _alert_job_failure("data_quality", RuntimeError("; ".join(blk)))


async def _materialize_stock_features(day: date) -> None:
    from app.core import database
    from app.services import feature_service

    try:
        async with database.async_session_factory() as db:
            count = await feature_service.materialize_stock_features_for_date(db, day)
            await db.commit()
        logger.info("stock_features materialize done for %s: %d rows", day, count)
    except Exception:
        logger.warning("stock_features materialize failed for %s", day, exc_info=True)


async def reconcile_market_data_job(*, job_ids: str | tuple[str, ...] = RECONCILE_JOB_IDS) -> None:
    res = await _run_reconcile(only=None, job_ids=job_ids)
    day = _res_day(res)
    if day is not None:
        await _refresh_panorama(day)
    await _converge_derived_metrics(res)
    await _refresh_limit_up_facts()
    if day is not None:
        await _run_data_quality(day)
        await _materialize_stock_features(day)


async def _run_panorama_for_day(day: date | None) -> None:
    from app.services import market_day_service, market_panorama_ingest_service

    box: list[date] = []

    async def _op(db: Any) -> tuple[int, int] | None:
        t = day
        if t is None:
            if (md := await market_day_service.resolve_latest_complete_day(db)) is None:
                return None
            t = md.day
        box.append(t)
        return await market_panorama_ingest_service.refresh_day(db, t)

    res = await _run_db_job("market_panorama_daily", _op)
    if res is not None and res[0] == 0:
        await _alert_job_failure(
            "market_panorama_daily", RuntimeError(f"{box[0]} 没有可写的广度行")
        )


async def market_panorama_daily_job() -> None:
    if _is_workday():
        await _run_panorama_for_day(None)


async def _converge_derived_metrics(res: dict[str, Any] | None) -> None:
    from app.services import derived_metrics_service

    target: date | None = None
    if res and (target := _res_day(res)) is None:
        return
    try:
        out = await derived_metrics_service.converge(
            target=target, alert_job_id="market_metrics_refresh"
        )
        logger.info("Derived metrics converge done: %s", out.get("status"))
    except Exception as exc:
        logger.exception("Derived metrics converge failed")
        await _alert_job_failure("market_metrics_refresh", exc)


async def reconcile_retry_job() -> None:
    if not _is_workday():
        return
    from app.core import database
    from app.services import market_day_service, market_sentiment_composite_service

    cache, today = await _optional_cache("Reconcile retry"), datetime.now(_SH_TZ).date()
    try:
        expected, _ = await market_day_service.resolve_expected_day(cache)
    except Exception:
        expected = None
    if expected is not None and expected != today:
        return
    if expected == today and expected is not None:
        try:
            async with database.async_session_factory() as db:
                if await market_day_service.day_is_complete(
                    db, expected
                ) and await market_sentiment_composite_service.is_composite_published(db, expected):  # noqa: E501
                    return
        except Exception:
            logger.warning("Reconcile retry: completeness probe failed", exc_info=True)
    await reconcile_market_data_job(job_ids=RECONCILE_RETRY_JOB_IDS)


async def limit_up_stock_facts_job() -> None:
    from app.services import limit_up_service, market_day_service

    box: list[date] = []

    async def _op(db: Any) -> dict[str, Any] | None:
        if (md := await market_day_service.resolve_latest_complete_day(db)) is None:
            return None
        box.append(md.day)
        return await limit_up_service.persist_and_enrich_stock_facts(db, md.day)

    res = await _run_db_job("limit_up_stock_facts", _op, workday=True)
    if res and (reason := res.get("enrich_reason")):
        msg = f"EOD enrichment {reason} (trade_date={box[0]})"
        await _alert_job_failure("limit_up_stock_facts", RuntimeError(msg))


async def intraday_sentiment_poll_job() -> None:
    from app.repositories import market_data_repo
    from app.services import intraday_sentiment_service

    now_sh = datetime.now(_SH_TZ)
    today = now_sh.date()

    async def _op(db: Any) -> int:
        if not (
            rows := await intraday_sentiment_service.fetch_intraday_pool(today.strftime("%Y%m%d"))
        ):
            return 0
        await market_data_repo.upsert_intraday_snapshot(db, today, captured_at=now_sh, rows=rows)
        return len(rows)

    await _run_db_job("intraday_sentiment_poll", _op, workday=True, trading_hours=True)


async def sector_moneyflow_capture_job() -> None:
    if datetime.now(_SH_TZ).time() > dt_time(16, 30):
        return
    from app.services import market_data_service as mds

    await _run_db_job(
        "sector_moneyflow_capture", mds.ingest_sector_moneyflow_if_missing, eod_check=True
    )


async def retry_dispatch_job() -> None:
    from app.services import retry_queue_service as rqs

    # "retry_dispatcher" job id registered in runner.py
    for jid in await rqs.due_jobs():
        if (job := RETRYABLE_JOBS.get(jid)) is None:
            await rqs.retry_or_dead(jid, "job not in RETRYABLE_JOBS")
            continue
        tok = rqs.IN_RETRY.set(True)
        try:
            await job()
            if not await rqs.is_queued(jid):
                await rqs.clear(jid)
        except Exception as exc:
            logger.exception("Retry dispatch failed: %s", jid)
            await rqs.retry_or_dead(jid, repr(exc))
        finally:
            rqs.IN_RETRY.reset(tok)


async def independent_verify_job() -> None:
    from app.core import database
    from app.services import market_day_service, verification_service

    async with database.async_session_factory() as db:
        if (latest := await market_day_service.resolve_latest_complete_day(db)) is None:
            return
        res = await verification_service.verify_day(db, day=latest.day)
        await verification_service.persist(db, res)
    if res.status in ("fail", "error"):
        from app.services.job_alert_service import record_job_failure

        msg = f"cross-source verification {res.status}: {res.matched}/{res.checked} ratio={res.ratio:.3f}"  # noqa: E501
        await record_job_failure("independent_verify", msg)


async def universe_refresh_job() -> None:
    from app.core.redis import CacheClient, get_redis_pool
    from app.models.stock import ExchangeName
    from app.services.tushare_ingest import TuShareIngestService

    svc = TuShareIngestService()
    for ex in get_args(ExchangeName):
        await _run_db_job("universe_refresh", lambda db: svc.ingest_stock_universe(db, ex))  # noqa: B023
    try:
        cache = CacheClient(await get_redis_pool())
        await cache.delete_pattern("stock:list:*")
        await cache.delete_pattern("stock:categories:*")
    except Exception as exc:
        logger.exception("Universe refresh cache invalidation failed")
        await _alert_job_failure("universe_refresh", exc)


_MODS = dict(
    p.split(":")
    for p in (
        "M:market_data_service S:storage_maintenance_service I:industry_metric_service "
        "L:limit_up_service A:announcement_service C:concept_service "
        "R:content_ingest.research_report E:securities_service F:financial_backfill"
    ).split()
)
_SVC_TABLE = """
industry_metrics_refresh_job "industry_metrics_refresh" I ingest_industry_metrics -
securities_refresh_job       "securities_refresh"       E ingest_industry_securities -
financial_backfill_job       "financial_backfill"       F backfill_financial_batch n
research_reports_daily_job   "research_reports_daily"   R ingest_research_reports -
global_index_daily_job       "global_index_daily"       M ingest_global_index_daily -
sector_moneyflow_job         "sector_moneyflow_poll"    M ingest_sector_moneyflow wt
board_snapshot_eod_job       "board_snapshot_eod"       M ingest_sector_moneyflow_eod_full we
board_snapshot_rewrite_job   "board_snapshot_rewrite"   M ingest_sector_moneyflow_if_missing we
market_moneyflow_daily_job   "market_moneyflow_daily"   M ingest_market_moneyflow_daily w
northbound_daily_job         "northbound_daily"         M ingest_northbound w
dragon_tiger_daily_job       "dragon_tiger_daily"       M ingest_dragon_tiger w
block_trade_daily_job        "block_trade_daily"        M ingest_block_trades w
share_float_daily_job        "share_float_daily"        M ingest_share_floats w
repurchase_daily_job         "repurchase_daily"         M ingest_repurchases w
price_limits_daily_job       "price_limits_daily"       M ingest_stock_price_limits w
sentiment_daily_job          "sentiment_daily"          L persist_snapshot w
announcements_poll_job       "announcements_poll"       A ingest_announcements -
concept_members_refresh_job  "concept_members_refresh"  C ingest_concept_members -
data_retention_job           "data_retention_weekly"    S run_retention -
partition_maintenance_job    "partition_maintenance"    S ensure_daily_quotes_partitions -
"""
_EXTRA: dict[str, Callable[[Any], Callable[[Any], Awaitable[Any]]]] = {
    "industry_metrics_refresh": lambda m: (
        lambda db: m.ingest_industry_metrics(db, "pig", force=False)
    ),
    "sentiment_daily": lambda m: lambda db: m.persist_snapshot(db, None),
    "securities_refresh": lambda m: (
        lambda db: m.ingest_industry_securities(db, "pig", backfill_days=m.SCHEDULED_BACKFILL_DAYS)
    ),  # noqa: E501
    "financial_backfill": lambda m: (
        lambda db: m.backfill_financial_batch(db, batch_size=m.DEFAULT_BATCH_SIZE)
    ),  # noqa: E501
    "research_reports_daily": lambda m: (
        lambda db: m.ingest_research_reports(
            db, (e := datetime.now(_SH_TZ).date()) - timedelta(days=3), e
        )
    ),  # noqa: E501
}
for _line in _SVC_TABLE.strip().splitlines():
    _fn, _qjid, _mk, _attr, _fl = _line.split()
    _jid = _qjid.strip('"')
    globals()[_fn] = _make_svc_job(
        _jid, f"app.services.{_MODS[_mk]}", _attr, "" if _fl == "-" else _fl, _EXTRA.get(_jid)
    )

_RETRYABLE_IDS = (
    "universe_refresh financial_backfill industry_metrics_refresh securities_refresh "
    "daily_quotes_backfill daily_basic_backfill price_limits_daily sentiment_daily "
    "limit_up_stock_facts market_panorama_daily global_index_daily market_moneyflow_daily "
    "northbound_daily block_trade_daily share_float_daily repurchase_daily "
    "research_reports_daily dragon_tiger_daily concept_members_refresh "
    "partition_maintenance independent_verify"
).split()
RETRYABLE_JOBS: dict[str, Callable[[], Awaitable[Any]]] = {
    **{k: globals()[f"{k}_job"] for k in _RETRYABLE_IDS},
    "data_retention_weekly": globals()["data_retention_job"],
}
