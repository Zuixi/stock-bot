"""存储维护：月分区自动创建与账本/快照保留期清理（P6）。"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from sqlalchemy import text

logger = logging.getLogger(__name__)
_AGE = "< now() - (:days * interval '1 day')"
RETENTION_DAYS: dict[str, int] = {
    "ingest_quarantine": 90,
    "data_quality_runs": 180,
    "ingest_batches": 365,
    "sector_moneyflow_poll": 90,
    "financial_raw_records": 365,
}
_POLL_W = "capture_kind = 'poll' AND trade_date < current_date - (:days_int)::int"
_RULES = (
    ("ingest_quarantine", "ingest_quarantine", f"created_at {_AGE}"),
    ("data_quality_runs", "data_quality_runs", f"checked_at {_AGE}"),
    ("ingest_batches", "ingest_batches", f"started_at {_AGE}"),
    ("sector_moneyflow_poll", "sector_moneyflow_snapshots", _POLL_W),
    ("financial_raw_records", "financial_raw_records", f"fetched_at {_AGE}"),
)
_nxt = lambda v: date(v.year + v.month // 12, v.month % 12 + 1, 1)  # noqa: E731


async def ensure_daily_quotes_partitions(
    db: Any, *, through: date | None = None, parent: str = "daily_quotes"
) -> list[str]:
    rk = (
        await db.execute(text("SELECT relkind FROM pg_class WHERE relname = :t"), {"t": parent})
    ).scalar_one_or_none()
    if (rk.decode() if isinstance(rk, (bytes, bytearray)) else rk) != "p":
        return []
    today = date.today()
    end = (through or _nxt(_nxt(today))).replace(day=1)
    q = (
        "SELECT c.relname FROM pg_class c JOIN pg_inherits i ON i.inhrelid = c.oid "
        "WHERE i.inhparent = CAST(:p AS regclass)"
    )
    existing = set((await db.execute(text(q), {"p": parent})).scalars())
    created, cur = [], today.replace(day=1)
    while cur <= end:
        name, nxt = f"{parent}_{cur:%Y_%m}", _nxt(cur)
        if name not in existing:
            ddl = (
                f"CREATE TABLE IF NOT EXISTS {name} PARTITION OF {parent} "
                f"FOR VALUES FROM ('{cur}') TO ('{nxt}')"
            )
            await db.execute(text(ddl))
            created.append(name)
        cur = nxt
    return created


async def run_retention(db: Any, *, dry_run: bool = False) -> dict[str, int]:
    out: dict[str, int] = {}
    for key, tbl, where in _RULES:
        days = RETENTION_DAYS[key]
        sql = f"{'SELECT count(*)' if dry_run else 'DELETE'} FROM {tbl} WHERE {where}"
        res = await db.execute(text(sql), {"days": days, "days_int": days})
        cnt = int(res.scalar_one()) if dry_run else int(res.rowcount or 0)
        out[key] = cnt
        if cnt:
            logger.info(f"RETENTION {key} deleted={cnt} days={days}")
    return out
