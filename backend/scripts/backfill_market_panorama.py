"""回补「A股全景」三张日表：广度 / 11 桶 / 申万一级行业。"""

from __future__ import annotations

import argparse
import asyncio
from datetime import date

from sqlalchemy import text

from app.core.database import async_session_factory
from app.services import market_panorama_ingest_service as ingest

DEFAULT_START = date(2025, 10, 15)


async def main(args: argparse.Namespace) -> int:
    async with async_session_factory() as db:
        q = text("SELECT min(trade_date), max(trade_date) FROM daily_quotes")
        lo, hi = (await db.execute(q)).one()
        start, end = args.from_date or (max(lo, DEFAULT_START) if lo else None), args.to_date or hi
        if not start or not end:
            print("daily_quotes 为空")
            return 0
        breadth = await ingest.compute_breadth_rows(db, start, end)
        industry = await ingest.compute_industry_rows(db, start, end)
        print(f"范围 {start} → {end}：广度 {len(breadth)} 天，行业 {len(industry)} 行")
        if not args.dry_run:
            await ingest.upsert_rows(db, breadth, industry, source="backfill")
            await db.commit()
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--from", dest="from_date", type=date.fromisoformat)
    p.add_argument("--to", dest="to_date", type=date.fromisoformat)
    p.add_argument("--dry-run", action="store_true")
    raise SystemExit(asyncio.run(main(p.parse_args())))
