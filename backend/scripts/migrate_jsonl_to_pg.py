"""Migrate existing JSONL universe snapshots into PostgreSQL."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)
_REQ = ("exchange", "symbol", "name", "category")
_OPT = ("full_name", "csrc_code", "csrc_desc", "province", "status", "detail")


def iter_records(snapshot: Path) -> Iterator[dict[str, Any]]:
    for jf in snapshot.glob("*/class=*.jsonl"):
        for raw in jf.read_text(encoding="utf-8").splitlines():
            if line := raw.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    logger.warning("Invalid JSON in %s: %s", jf, exc)


async def migrate_snapshot(snapshot: Path, dry_run: bool) -> int:
    from app.core.database import async_session_factory
    from app.models.stock import Stock, StockHistory
    from app.repositories import stock_repo
    from app.services.universe_ingest import parse_listing_date

    if dry_run:
        return sum(1 for _ in iter_records(snapshot))
    total = count = skipped = 0
    async with async_session_factory() as db:
        for rec in iter_records(snapshot):
            total += 1
            if not all(str(rec.get(k, "")).strip() for k in _REQ):
                skipped += 1
                continue
            try:
                raw = rec.get("asof")
                asof = (
                    datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                    if raw
                    else datetime.now(UTC)
                )
            except ValueError:
                skipped += 1
                continue
            row = {
                **{k: rec[k] for k in _REQ},
                **{k: rec.get(k) for k in _OPT},
                "list_date": parse_listing_date(rec.get("list_date")),
                "asof": asof,
            }
            await stock_repo.upsert_stock(db, Stock(**row))
            await stock_repo.insert_stock_history(
                db, StockHistory(**row, source_url=rec.get("source_url"), raw=rec.get("raw"))
            )
            count += 1
            if count % 250 == 0:
                await db.commit()
        await db.commit()
    logger.info("Migrated %d/%d from %s (skipped=%d)", count, total, snapshot.name, skipped)
    return count


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot-dir", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--latest-only", action="store_true")
    a = p.parse_args()
    base = Path(a.snapshot_dir)
    snaps = sorted(d for d in base.glob("snapshot=*") if d.is_dir()) if base.exists() else []
    if not snaps:
        sys.exit(1)
    for s in [snaps[-1]] if a.latest_only else snaps:
        await migrate_snapshot(s, a.dry_run)


if __name__ == "__main__":
    asyncio.run(main())
