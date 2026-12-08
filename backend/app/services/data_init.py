"""首次启动数据初始化与近 3 年日线 / 1 年基本面及指数增量补齐。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select

from app.core.database import async_session_factory
from app.core.providers import tushare_client as tc
from app.models.daily_basic import DailyBasicIndicator
from app.models.stock import Stock
from app.repositories import index_repo
from app.services.universe_ingest import AnyDict, OptDate

if TYPE_CHECKING:
    from app.services.tushare_ingest import TuShareIngestService

logger = logging.getLogger(__name__)
EXCHANGES = ["Shanghai_Stocks", "Shenzen_Stocks", "Beijing_Stocks"]
DAILY_BACKFILL_YEARS, DAILY_BACKFILL_CONCURRENCY, DAILY_BACKFILL_BATCH_SIZE = 3, 3, 100
QUOTE_BACKFILL_TOLERANCE_DAYS, INDEX_BACKFILL_OVERLAP_DAYS, INDEX_RECENT_COVERAGE_DAYS = 10, 7, 35
_init_task: asyncio.Task[None] | None = None
_Win = tuple[str, str] | None


async def maybe_seed_on_startup() -> None:
    global _init_task
    try:
        from app.core.redis import get_redis_pool  # noqa: PLC0415

        r = await get_redis_pool()
        if not await r.set("data_init:startup_lock", "1", nx=True, ex=300):
            logger.info("data_init: another worker holds startup lock — skipping duplicate seed")
            return
    except Exception:
        pass
    try:
        async with async_session_factory() as db:
            count = (await db.execute(select(func.count()).select_from(Stock))).scalar_one()
    except Exception:
        logger.warning("data_init: cannot query stocks table — skipping seed check", exc_info=True)
        return
    try:
        from app.services import sw_industry_service as sw  # noqa: PLC0415

        if not await sw.is_sw_data_loaded():
            logger.info(f"data_init: SW industry import -> {await sw.import_all()}")
        await sw.import_custom_tags_from_sql()
    except Exception:
        logger.warning("data_init: SW industry check/import failed", exc_info=True)
    logger.info(f"data_init: {count} stocks in DB — starting background task")
    _init_task = asyncio.create_task(_seed_database(skip_universe=count > 0))


async def _seed_database(skip_universe: bool) -> None:
    from app.services.tushare_ingest import TuShareIngestService  # noqa: PLC0415

    try:
        svc = TuShareIngestService(client=tc.get_tushare_client())
    except Exception:
        logger.error("data_init: TuShare client init failed — check TUSHARE_TOKEN", exc_info=True)
        return
    if not skip_universe:
        for exch in EXCHANGES:
            try:
                async with async_session_factory() as db:
                    r = await svc.ingest_stock_universe(db, exch)
                    logger.info(f"data_init: universe {exch} -> {r}")
            except Exception:
                logger.error(f"data_init: universe ingest failed for {exch}", exc_info=True)
    t1 = asyncio.create_task(_ensure_trailing_three_year_daily_quotes(svc), name="quotes-bf")
    t2 = asyncio.create_task(_ensure_trailing_one_year_daily_basic(svc), name="basic-bf")
    await asyncio.gather(t1, t2)
    await _ensure_trailing_one_year_index_daily(svc)
    logger.info("data_init: seed complete")


def last_completed_trading_day(today: OptDate = None) -> date:
    from app.services.market_service import last_weekday  # noqa: PLC0415

    return last_weekday((today or date.today()) - timedelta(days=1))


def _quote_backfill_start(item: AnyDict) -> date:
    exp, cmax, cmin = item["expected_start"], item.get("current_max"), item.get("current_min")
    if cmax is None or (cmin is not None and (cmin - exp).days > QUOTE_BACKFILL_TOLERANCE_DAYS):
        return exp  # type: ignore[no-any-return]
    return cmax + timedelta(days=1)  # type: ignore[no-any-return]


async def _run_batches(
    items: list[Any], bsize: int, conc: int, worker: Callable[[Any], Awaitable[int]], label: str
) -> tuple[int, int]:
    sem, tot_up, failed = asyncio.Semaphore(conc), 0, 0

    async def _go(x: Any) -> int:
        async with sem:
            return await worker(x)

    batches = [items[i : i + bsize] for i in range(0, len(items), bsize)]
    for idx, batch in enumerate(batches, 1):
        b_up = b_fail = 0
        for r in await asyncio.gather(*(_go(x) for x in batch), return_exceptions=True):
            if isinstance(r, BaseException):
                b_fail += 1
                logger.warning(f"data_init: {label} task failed: {r}")
            else:
                b_up += int(r)
        tot_up, failed = tot_up + b_up, failed + b_fail
        logger.info(f"data_init: {label} batch {idx}/{len(batches)} up={b_up} fail={b_fail}")
    return tot_up, failed


async def _ensure_trailing_three_year_daily_quotes(service: TuShareIngestService) -> None:
    asof = last_completed_trading_day()
    async with async_session_factory() as db:
        missing = await service.list_stocks_missing_daily_coverage(
            db, years=DAILY_BACKFILL_YEARS, asof_date=asof
        )
    if not missing:
        return

    async def _one(it: AnyDict) -> int:
        async with async_session_factory() as db:
            res = await service.ingest_daily_quotes_for_stock(
                db,
                stock_id=it["stock_id"],
                exchange=it["exchange"],
                symbol=it["symbol"],
                start_date=_quote_backfill_start(it),
                end_date=it["asof_date"],
                save_raw=False,
            )
            await db.commit()
            return int(res.get("upserted", 0))

    b, c = DAILY_BACKFILL_BATCH_SIZE, DAILY_BACKFILL_CONCURRENCY
    up, fail = await _run_batches(missing, b, c, _one, "quotes")
    logger.info(f"data_init: quotes backfill done stocks={len(missing)} up={up} fail={fail}")


def _index_fetch_window(existing: OptDate, asof: date) -> _Win:
    floor = asof - timedelta(days=365)
    if existing is None:
        return f"{floor:%Y%m%d}", f"{asof:%Y%m%d}"
    if existing >= asof:
        return None
    s = max(existing - timedelta(days=INDEX_BACKFILL_OVERLAP_DAYS), floor)
    return f"{s:%Y%m%d}", f"{asof:%Y%m%d}"


def _recent_coverage_window(recent_days: list[date], covered: set[date], asof: date) -> _Win:
    if not (missing := [d for d in recent_days if d not in covered]):
        return None
    s = max(min(missing) - timedelta(days=INDEX_BACKFILL_OVERLAP_DAYS), asof - timedelta(days=365))
    return f"{s:%Y%m%d}", f"{asof:%Y%m%d}"


def _merge_windows(a: _Win, b: _Win) -> _Win:
    if a is None or b is None:
        return b if a is None else a
    return min(a[0], b[0]), max(a[1], b[1])


async def _ensure_trailing_one_year_index_daily(service: TuShareIngestService) -> None:
    from app.services.market_service import _TARGET_INDICES  # noqa: PLC0415

    asof, codes = last_completed_trading_day(), [idx["ts_code"] for idx in _TARGET_INDICES]
    async with async_session_factory() as db:
        existing = await index_repo.max_trade_date_by_code(db, codes)
        recent = await index_repo.list_recent_quote_days(db, asof, INDEX_RECENT_COVERAGE_DAYS)
        covered = await index_repo.trade_dates_by_code(db, codes, recent[0], asof) if recent else {}
    todo: list[tuple[str, str, str]] = []
    for code in codes:
        win = _index_fetch_window(existing.get(code), asof)
        if existing.get(code) is not None:
            gap = _recent_coverage_window(recent, covered.get(code, set()), asof)
            win = _merge_windows(win, gap)
        if win is not None:
            todo.append((code, win[0], win[1]))
    if not todo:
        logger.info(f"data_init: {len(codes)} indices cover through {asof} — 0 API calls")
        return
    for code, s, e in todo:
        try:
            async with async_session_factory() as db:
                res = await service.ingest_index_daily(db, ts_code=code, start_date=s, end_date=e)
                logger.info(f"data_init: index {code} [{s}..{e}] -> up={res.get('upserted', 0)}")
        except Exception:
            logger.error(f"data_init: index ingest failed for {code}", exc_info=True)


async def _ensure_trailing_one_year_daily_basic(service: TuShareIngestService) -> None:
    asof, start = (a := last_completed_trading_day()), a - timedelta(days=370)
    try:
        s, e = f"{start:%Y%m%d}", f"{asof:%Y%m%d}"
        df = await service.client.fetch_trade_cal(
            exchange="SSE", start_date=s, end_date=e, is_open="1"
        )
        if df.empty:
            return
        trade_dates = sorted(df["cal_date"].astype(str).tolist())
    except Exception as exc:
        logger.warning(f"data_init: trade_cal failed for daily_basic backfill: {exc}")
        return
    async with async_session_factory() as db:
        q = select(DailyBasicIndicator.trade_date).distinct()
        existing = {d for (d,) in (await db.execute(q)).all()}
    missing = [td for td in trade_dates if datetime.strptime(td, "%Y%m%d").date() not in existing]
    if not missing:
        return

    async def _one(td: str) -> int:
        async with async_session_factory() as db:
            res = await service.ingest_daily_basic(db, td)
            await db.commit()
            return int(res.get("upserted", 0))

    up, fail = await _run_batches(missing, 20, 4, _one, "daily_basic")
    logger.info(f"data_init: daily_basic backfill done dates={len(missing)} up={up} fail={fail}")
