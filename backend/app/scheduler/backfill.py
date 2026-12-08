"""One-off full-market financial backfill (`python -m app.scheduler.backfill`)."""

from __future__ import annotations

import argparse
import asyncio
import logging

from app.core.database import async_session_factory
from app.services.financial_backfill import backfill_financial_batch

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(message)s")
logger = logging.getLogger(__name__)


async def _run(*, batch: int, max_batches: int | None) -> None:
    done = failed = rounds = 0
    while max_batches is None or rounds < max_batches:
        async with async_session_factory() as db:
            res = await backfill_financial_batch(db, batch_size=batch)
            await db.commit()
        p, f = res["processed"], res["failed"]
        done, failed, rounds = done + p, failed + f, rounds + 1
        logger.info("backfill round=%d processed=%d failed=%d (cum=%d)", rounds, p, f, done)
        if p == 0:
            break
    logger.info("backfill finished: rounds=%d processed=%d failed=%d", rounds, done, failed)


def main() -> None:
    p = argparse.ArgumentParser(description="Full-market financial backfill")
    p.add_argument("--batch", type=int, default=200)
    p.add_argument("--max-batches", type=int, default=None)
    a = p.parse_args()
    asyncio.run(_run(batch=a.batch, max_batches=a.max_batches))


if __name__ == "__main__":
    main()
