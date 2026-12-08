"""Backfill historical SSE index snapshots for a date range."""

import argparse
import asyncio
import logging
from datetime import date

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
DEFAULT_START, DEFAULT_END = date(2026, 4, 1), date(2026, 4, 21)


async def main(start_date: date, end_date: date) -> None:
    from app.services.sse_scraper_service import batch_backfill, close_http_client

    try:
        total = await batch_backfill(start_date, end_date)
        logging.info("Backfill finished: %d rows saved (%s → %s)", total, start_date, end_date)
    finally:
        await close_http_client()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Backfill SSE index snapshots")
    p.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
    p.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
    a = p.parse_args()
    asyncio.run(main(a.start, a.end))
