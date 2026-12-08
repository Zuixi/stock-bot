"""一次性修复 CLI：清理未收盘当日脏行、幂等重拉 `daily_quotes`、回补缺失复权因子。"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import date, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_factory
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.repositories import limit_up_repo
from app.services.data_init import last_completed_trading_day
from app.services.market_day_service import MIN_ROW_RATIO

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)
MARKET_CACHE_PATTERN, KLINE_CACHE_PATTERN = "market:*", "quote:kline:*"


def _parse_day(raw: str) -> date:
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise argparse.ArgumentTypeError(f"invalid date {raw!r}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="一次性修复 market 日级数据")
    p.add_argument("--purge-incomplete-today", action="store_true")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--backfill", nargs="+", type=_parse_day)
    p.add_argument("--adj-factor", nargs=2, type=_parse_day)
    p.add_argument("--as-of", type=_parse_day)
    return p.parse_args()


async def _universe_count(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count()).select_from(Stock))).scalar_one())


async def _rows_on(db: AsyncSession, day: date) -> int:
    q = select(func.count()).select_from(DailyQuote).where(DailyQuote.trade_date == day)
    return int((await db.execute(q)).scalar_one())


async def _pct_chg_rows_on(db: AsyncSession, day: date) -> int:
    q = select(func.count(DailyQuote.pct_chg)).where(DailyQuote.trade_date == day)
    return int((await db.execute(q)).scalar_one())


async def incomplete_latest_day_rows(
    db: AsyncSession, *, today: date | None = None
) -> tuple[date | None, int]:
    cand = await limit_up_repo.latest_quote_date(db)
    if (
        not cand
        or cand <= last_completed_trading_day(today)
        or (u := await _universe_count(db)) <= 0
    ):
        return None, 0
    rows = await _rows_on(db, cand)
    return (cand, rows) if rows < MIN_ROW_RATIO * u else (None, 0)


async def purge_incomplete_latest_day(
    db: AsyncSession, *, today: date | None = None
) -> tuple[date | None, int]:
    day, rows = await incomplete_latest_day_rows(db, today=today)
    if day is None:
        return None, 0
    logger.warning("repair: deleting %d incomplete row(s) on %s", rows, day)
    res = await db.execute(delete(DailyQuote).where(DailyQuote.trade_date == day))
    await db.commit()
    return day, int(res.rowcount or 0)


async def backfill_days(
    days: list[date], *, today: date | None = None
) -> dict[date, tuple[int, int]]:
    cutoff = last_completed_trading_day(today)
    safe = [d for d in sorted(days) if d <= cutoff or logger.warning("skip %s > %s", d, cutoff)]
    if not safe:
        return {}
    from app.core.providers.tushare_client import get_tushare_client  # noqa: PLC0415
    from app.services.tushare_ingest import TuShareIngestService  # noqa: PLC0415

    svc, cov = TuShareIngestService(client=get_tushare_client()), {}
    for day in safe:
        async with async_session_factory() as db:
            await svc.ingest_daily_quotes(db, day.strftime("%Y%m%d"))
            await db.commit()
            cov[day] = (await _rows_on(db, day), await _pct_chg_rows_on(db, day))
    return cov


async def repair_adj_factors(
    start: date, end: date, *, today: date | None = None
) -> dict[str, int]:
    from app.services.quote_service import backfill_missing_adj_factors  # noqa: PLC0415

    end = min(end, last_completed_trading_day(today))
    if start > end:
        return {"stocks": 0, "rows": 0, "failed": 0, "unfilled": 0, "remaining": 0}
    async with async_session_factory() as db:
        return await backfill_missing_adj_factors(db, start=start, end=end)


async def _invalidate_pattern(pattern: str, *, label: str) -> int:
    from app.core.redis import CacheClient, get_redis_pool  # noqa: PLC0415

    try:
        return await CacheClient(await get_redis_pool()).delete_pattern(pattern)
    except Exception:
        logger.warning("repair: %s cache invalidation failed", label, exc_info=True)
        return 0


async def _invalidate_market_caches() -> int:
    return await _invalidate_pattern(MARKET_CACHE_PATTERN, label="market")


async def _invalidate_kline_caches() -> int:
    return await _invalidate_pattern(KLINE_CACHE_PATTERN, label="kline")


async def main() -> None:
    args = parse_args()
    if not (args.purge_incomplete_today or args.backfill or args.adj_factor):
        sys.exit(2)
    asof = args.as_of or date.today()
    if args.purge_incomplete_today:
        async with async_session_factory() as db:
            day, rows = await incomplete_latest_day_rows(db, today=asof)
            if day and not args.yes:
                logger.warning("[DRY RUN] would delete %d row(s) on %s", rows, day)
            elif day and (await purge_incomplete_latest_day(db, today=asof))[1]:
                await _invalidate_market_caches()
    if args.backfill and await backfill_days(args.backfill, today=asof):
        await _invalidate_market_caches()
    if args.adj_factor:
        s, e = args.adj_factor
        if s > e:
            sys.exit(2)
        if (await repair_adj_factors(s, e, today=asof)).get("rows"):
            await _invalidate_kline_caches()


if __name__ == "__main__":
    asyncio.run(main())
