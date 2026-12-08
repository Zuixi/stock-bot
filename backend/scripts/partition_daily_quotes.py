#!/usr/bin/env python
"""把 `daily_quotes` 切换为按月 RANGE 分区表（默认 dry-run）。"""

from __future__ import annotations

import argparse
import asyncio
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings

OLD_TABLE, NEW_TABLE, TABLE = "daily_quotes_old", "daily_quotes_part", "daily_quotes"
INDEXES = (
    ("idx_daily_quotes_date", "(trade_date)"),
    ("idx_daily_quotes_date_pct", "(trade_date, pct_chg)"),
    ("idx_daily_quotes_date_amount", "(trade_date, amount)"),
    ("idx_daily_quotes_stock_id_adj_factor", "(stock_id) WHERE adj_factor IS NOT NULL"),
)
CONSTRAINTS = (
    ("daily_quotes_pkey", "PRIMARY KEY (id, trade_date)"),
    ("uq_daily_quotes_stock_date", "UNIQUE (stock_id, trade_date)"),
)


async def _exec_all(conn: Any, stmts: list[str]) -> None:
    for s in stmts:
        await conn.execute(text(s))


def _next_month(d: date) -> date:
    return date(d.year + d.month // 12, d.month % 12 + 1, 1)


async def _relkind(conn: Any) -> str | None:
    q = text("SELECT relkind FROM pg_class WHERE relname = :t")
    v = (await conn.execute(q, {"t": TABLE})).scalar_one_or_none()
    return v.decode() if isinstance(v, (bytes, bytearray)) else v


async def _ensure_partitions(conn: Any, *, start: date, end: date) -> list[str]:
    parent = TABLE if await _relkind(conn) == "p" else NEW_TABLE
    q = text(
        "SELECT c.relname FROM pg_class c JOIN pg_inherits i ON i.inhrelid = c.oid "
        "WHERE i.inhparent = CAST(:p AS regclass)"
    )
    existing = set((await conn.execute(q, {"p": parent})).scalars())
    created, cur, lim = [], start.replace(day=1), end.replace(day=1)
    while cur <= lim:
        nxt = _next_month(cur)
        if (name := f"{TABLE}_{cur:%Y_%m}") not in existing:
            s = f"CREATE TABLE IF NOT EXISTS {name} PARTITION OF {parent} "
            await conn.execute(text(s + f"FOR VALUES FROM ('{cur}') TO ('{nxt}')"))
            created.append(name)
        cur = nxt
    return created


async def _plan(conn: Any) -> dict[str, Any]:
    q = text(
        "SELECT count(*), min(trade_date), max(trade_date), count(DISTINCT trade_date), "
        "sum(stock_id), pg_size_pretty(pg_total_relation_size('daily_quotes')) FROM daily_quotes"
    )
    r, mn, mx, d, ssum, sz = (await conn.execute(q)).one()
    vals = (int(r), mn, mx, int(d or 0), int(ssum or 0), sz, await _relkind(conn))
    keys = ("rows", "min_date", "max_date", "days", "stock_id_sum", "size", "relkind")
    return dict(zip(keys, vals, strict=True))


async def _apply(conn: Any) -> None:
    plan, end = await _plan(conn), _next_month(date.today())
    if plan["relkind"] == "p":
        print("补建分区：", await _ensure_partitions(conn, start=plan["max_date"], end=end))
        return
    if not plan["rows"]:
        raise SystemExit("daily_quotes 为空，拒绝切换")
    like = (
        f"CREATE TABLE {NEW_TABLE} (LIKE {TABLE} INCLUDING DEFAULTS INCLUDING CONSTRAINTS "
        "INCLUDING STORAGE INCLUDING COMMENTS) PARTITION BY RANGE (trade_date)"
    )
    await _exec_all(
        conn,
        [
            f"DROP TABLE IF EXISTS {NEW_TABLE} CASCADE",
            like,
            *(f"ALTER TABLE {NEW_TABLE} ADD CONSTRAINT {n}_p {d}" for n, d in CONSTRAINTS),
        ],
    )
    await _ensure_partitions(conn, start=plan["min_date"], end=end)
    await _exec_all(
        conn,
        [
            *(f"CREATE INDEX {n}_p ON {NEW_TABLE} {d}" for n, d in INDEXES),
            f"INSERT INTO {NEW_TABLE} SELECT * FROM {TABLE}",
        ],
    )
    q = text(f"SELECT count(*), count(DISTINCT trade_date), sum(stock_id) FROM {NEW_TABLE}")
    c = (await conn.execute(q)).one()
    if (int(c[0]), int(c[1] or 0), int(c[2] or 0)) != (
        plan["rows"],
        plan["days"],
        plan["stock_id_sum"],
    ):
        raise SystemExit(f"复制校验失败：source={plan} copy={c}")
    await _exec_all(
        conn,
        [
            *(f"ALTER INDEX IF EXISTS {n} RENAME TO {n}_old" for n, _ in INDEXES),
            *(f"ALTER TABLE {TABLE} RENAME CONSTRAINT {n} TO {n}_old" for n, _ in CONSTRAINTS),
            f"ALTER TABLE {TABLE} RENAME TO {OLD_TABLE}",
            f"ALTER TABLE {NEW_TABLE} RENAME TO {TABLE}",
            *(f"ALTER TABLE {TABLE} RENAME CONSTRAINT {n}_p TO {n}" for n, _ in CONSTRAINTS),
            *(f"ALTER INDEX {n}_p RENAME TO {n}" for n, _ in INDEXES),
            f"ANALYZE {TABLE}",
        ],
    )
    print(f"切换完成。旧表保留为 {OLD_TABLE}。")


async def _rollback(conn: Any) -> None:
    q = text("SELECT count(*) FROM pg_class WHERE relname = :t")
    if await _relkind(conn) != "p" or not (await conn.execute(q, {"t": OLD_TABLE})).scalar_one():
        raise SystemExit(f"{TABLE} 不是分区表或 {OLD_TABLE} 不存在")
    await _exec_all(
        conn,
        [
            *(f"ALTER INDEX IF EXISTS {n} RENAME TO {n}_p" for n, _ in INDEXES),
            f"ALTER TABLE {TABLE} RENAME TO {NEW_TABLE}",
            f"ALTER TABLE {OLD_TABLE} RENAME TO {TABLE}",
            *(f"ALTER INDEX IF EXISTS {n}_old RENAME TO {n}" for n, _ in INDEXES),
        ],
    )
    print("已回滚到旧表。")


async def main_async(args: argparse.Namespace) -> None:
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.begin() as conn:
            if args.rollback:
                await _rollback(conn)
            elif args.cleanup:
                await conn.execute(text(f"DROP TABLE IF EXISTS {OLD_TABLE} CASCADE"))
            elif args.ensure_partitions:
                t = date.today()
                print("created:", await _ensure_partitions(conn, start=t, end=_next_month(t)))
            elif args.apply:
                await _apply(conn)
            else:
                print(await _plan(conn), "\n（dry-run；加 --apply 执行）")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group()
    for flag in ("--apply", "--rollback", "--cleanup", "--ensure-partitions"):
        g.add_argument(flag, action="store_true")
    asyncio.run(main_async(p.parse_args()))
