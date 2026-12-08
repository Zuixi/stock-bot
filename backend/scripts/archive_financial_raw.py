#!/usr/bin/env python
"""归档并清理过期的财务原始响应（`financial_raw_records` 导出 gzip JSONL 后删除）。"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings

DEFAULT_DAYS = 365
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "data" / "financial_raw_archive"
_W = "WHERE fetched_at < now() - (:days * interval '1 day')"
_COLS = (
    "id, source, dataset, stock_id, ts_code, request_params, "
    "source_record_key, payload, payload_hash, fetched_at"
)


async def main_async(args: argparse.Namespace) -> None:
    engine = create_async_engine(settings.database_url)
    try:
        async with async_sessionmaker(bind=engine, expire_on_commit=False)() as db:
            sel_c = "SELECT count(*), COALESCE(sum(pg_column_size(payload)), 0)"
            q = text(f"{sel_c} FROM financial_raw_records {_W}")
            total, nbytes = (await db.execute(q, {"days": args.days})).one()
            print(f"expired rows={total} payload_bytes={nbytes} days={args.days}")
            if not args.apply or not total:
                return
            sel = text(f"SELECT {_COLS} FROM financial_raw_records {_W} ORDER BY fetched_at")
            buckets: dict[str, list[dict[str, object]]] = defaultdict(list)
            for r in (await db.execute(sel, {"days": args.days})).mappings():
                f = r["fetched_at"]
                buckets[f.strftime("%Y-%m") if f else "unknown"].append(dict(r))
            args.out.mkdir(parents=True, exist_ok=True)
            for month, items in sorted(buckets.items()):
                target = args.out / f"{month}.jsonl.gz"
                with gzip.open(target, "wt", encoding="utf-8") as fh:
                    for item in items:
                        if isinstance(item.get("fetched_at"), datetime):
                            item["fetched_at"] = item["fetched_at"].isoformat()
                        fh.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")
                print(f"archived {len(items):>5} rows → {target}")
            ids = [x["id"] for xs in buckets.values() for x in xs]
            q = text("DELETE FROM financial_raw_records WHERE id = ANY(:ids)")
            res = await db.execute(q, {"ids": ids})
            await db.commit()
            print(f"deleted {res.rowcount} rows")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--days", type=int, default=DEFAULT_DAYS)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    asyncio.run(main_async(p.parse_args()))
