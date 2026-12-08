"""Create missing annual partitions for daily_quotes and stock_features."""

import argparse
import asyncio
import logging
from datetime import datetime

from sqlalchemy import text

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)
PARTITION_TABLES = ["daily_quotes", "stock_features"]


async def create_partitions(years: list[int]) -> None:
    from app.core.database import engine

    async with engine.begin() as conn:
        for table in PARTITION_TABLES:
            for year in years:
                sql = (
                    f"CREATE TABLE IF NOT EXISTS {table}_{year} PARTITION OF {table} "
                    f"FOR VALUES FROM ('{year}-01-01') TO ('{year + 1}-01-01');"
                )
                await conn.execute(text(sql))
                logger.info("Ensured partition: %s_%d", table, year)


if __name__ == "__main__":
    y = datetime.now().year
    p = argparse.ArgumentParser(description="Create annual table partitions")
    p.add_argument("--years", nargs="+", type=int, default=[y - 1, y, y + 1])
    asyncio.run(create_partitions(p.parse_args().years))
