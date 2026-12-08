"""Backfill daily_quotes.pct_chg/pre_close from TuShare `daily`."""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import date, timedelta

from sqlalchemy import text

from app.core.database import async_session_factory
from app.core.providers.tushare_client import get_tushare_client
from app.repositories import quote_repo
from app.services.tushare_ingest import TuShareIngestService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


async def main(years: int, limit: int, start_date: date | None, end_date: date | None) -> None:
    client, end = get_tushare_client(), end_date or date.today()
    start = start_date or (end - timedelta(days=365 * years))
    q = text(
        "SELECT DISTINCT trade_date FROM daily_quotes "
        "WHERE trade_date >= :s AND trade_date <= :e ORDER BY trade_date DESC"
    )
    async with async_session_factory() as db:
        dates = list((await db.execute(q, {"s": start, "e": end})).scalars().all())
        id_map = await TuShareIngestService(client=client, data_saver=None)._build_stock_id_map(db)
    dates = dates[:limit] if limit > 0 else dates
    total = 0
    for td in dates:
        df = await client.fetch_daily(trade_date=f"{td:%Y%m%d}")
        if df.empty:
            continue
        rows = [
            (sid, r.get("pre_close"), r.get("pct_chg"))
            for r in df.to_dict("records")
            if (sid := id_map.get(str(r.get("ts_code", "")))) is not None
            and r.get("pct_chg") is not None
        ]
        async with async_session_factory() as db:
            total += (u := await quote_repo.update_pct_chg_for_date(db, td, rows))
            await db.commit()
        logger.info("%s: updated=%d", td, u)
    logger.info("Finished: %d date(s), %d row(s) updated", len(dates), total)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--years", type=int, default=3)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--start-date", type=date.fromisoformat, default=None)
    p.add_argument("--end-date", type=date.fromisoformat, default=None)
    a = p.parse_args()
    asyncio.run(main(a.years, a.limit, a.start_date, a.end_date))
