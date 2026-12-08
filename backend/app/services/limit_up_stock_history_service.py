"""短线热度股追踪：个股涨停事实的「股票 × 交易日」多日读面（无缓存，不插值）。"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.repositories import limit_up_repo
from app.services._market_common import Db, Row, Rows, kv

DEFAULT_DAYS, DEFAULT_MIN_STREAK, DEFAULT_LIMIT = 20, 2, 300
CELL_STATUSES = ("limit_up", "broken", "dropped", "none")
_EMPTY_CELL: Row = {"status": "none", "streak": None}
_ROW_K = (
    "symbol name max_streak boards broken_days last_limit_up current_status current_streak cells"
)
_OUT_K = "as_of window dates min_streak total truncated degraded_reason missing_dates rows"


def _cell_status(f: Row) -> str:
    return (
        "limit_up"
        if f["is_lu"]
        else ("broken" if f["is_zb"] else ("dropped" if f["prev_is_lu"] else "none"))
    )


def build_stock_history_rows(
    facts: Rows, dates: list[date], *, min_streak: int, limit: int
) -> tuple[Rows, int, bool]:
    if not dates or not facts:
        return [], 0, False
    d_idx = {d: i for i, d in enumerate(dates)}
    by_sym: dict[str, Row] = {}
    for f in facts:
        if (idx := d_idx.get(f["trade_date"])) is None:
            continue
        sym = f["symbol"]
        empty = [dict(_EMPTY_CELL) for _ in dates]
        row = by_sym.setdefault(sym, {"symbol": sym, "name": f["name"] or sym, "cells": empty})
        st = _cell_status(f)
        row["cells"][idx] = {"status": st, "streak": int(f["streak"]) if st == "limit_up" else None}

    rows: Rows = []
    for row in by_sym.values():
        cells = row["cells"]
        lus = [c["streak"] for c in cells if c["status"] == "limit_up"]
        lc = cells[-1]
        last_lu = next(
            (d for d, c in zip(reversed(dates), reversed(cells)) if c["status"] == "limit_up"), None
        )
        brks = sum(1 for c in cells if c["status"] == "broken")
        cs = lc["streak"] if lc["status"] == "limit_up" else 0
        v = (
            row["symbol"],
            row["name"],
            max(lus, default=0),
            len(lus),
            brks,
            last_lu,
            lc["status"],
            cs,
            cells,
        )
        rows.append(kv(_ROW_K, v))
    kept = sorted(
        (r for r in rows if r["max_streak"] >= min_streak),
        key=lambda r: (
            -r["current_streak"],
            -r["max_streak"],
            -r["boards"],
            -(r["last_limit_up"].toordinal() if r["last_limit_up"] else 0),
            r["symbol"],
        ),
    )
    return kept[:limit], len(kept), len(kept) > limit


async def get_stock_history(
    db: Db,
    *,
    days: int = DEFAULT_DAYS,
    min_streak: int = DEFAULT_MIN_STREAK,
    limit: int = DEFAULT_LIMIT,
) -> Row:
    as_of = await limit_up_repo.latest_limit_up_stock_date(
        db
    ) or await limit_up_repo.latest_quote_date(db)
    if as_of is None:
        w0 = {"days": days, "start": None, "end": None, "samples": 0}
        v0: tuple[Any, ...] = (None, w0, [], min_streak, 0, False, "no_fact_rows", [], [])
        return kv(_OUT_K, v0)
    tdays = await limit_up_repo.list_recent_trade_dates(db, as_of, days)
    facts = (
        await limit_up_repo.list_limit_up_stock_facts_in_range(db, tdays[0], tdays[-1])
        if tdays
        else []
    )
    fdates = sorted({f["trade_date"] for f in facts})
    miss = [d for d in tdays if d not in set(fdates)]
    rows, total, trunc = build_stock_history_rows(facts, fdates, min_streak=min_streak, limit=limit)
    deg = "no_fact_rows" if not facts else ("facts_gap" if miss else None)
    win = kv(
        "days start end samples",
        (days, fdates[0] if fdates else None, fdates[-1] if fdates else None, len(fdates)),
    )
    return kv(_OUT_K, (as_of, win, fdates, min_streak, total, trunc, deg, miss, rows))
