#!/usr/bin/env python3
"""回补 spec §S11.1 解禁日历（`share_floats`）：按 `float_date` 分批分页回填与覆盖率对账。"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripts._common as c  # noqa: E402

c.ensure_tushare_token()
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.core.database import async_session_factory  # noqa: E402
from app.repositories import market_data_repo  # noqa: E402
from app.services import market_data_service  # noqa: E402

_SH, _add_months = ZoneInfo("Asia/Shanghai"), c.shift_months
PAGE_SIZE, MAX_OFFSET = 6000, 100_000
DEFAULT_PAST_MONTHS, DEFAULT_FUTURE_MONTHS = 24, 6
DEFAULT_CHUNK_DAYS, MAX_CHUNK_DAYS = 30, 90
FetchPage = Callable[[date, date, int], Awaitable[pd.DataFrame]]
_INT_F = {"stocks_with_unlock", "universe", "rows", "upcoming_30d", "upcoming_90d", "future_rows"}
_COV_SQL = text(
    "SELECT count(DISTINCT ts_code) AS stocks_with_unlock,"
    " (SELECT count(id) FROM stocks) AS universe, count(id) AS rows,"
    " min(ann_date) AS ann_date_from, max(ann_date) AS ann_date_to,"
    " min(float_date) AS float_date_from, max(float_date) AS float_date_to,"
    " count(DISTINCT ts_code) FILTER (WHERE float_date>:t AND float_date<=:t30) AS upcoming_30d,"
    " count(DISTINCT ts_code) FILTER (WHERE float_date>:t AND float_date<=:t90) AS upcoming_90d,"
    " count(id) FILTER (WHERE float_date > :t) AS future_rows FROM share_floats"
)


class _WindowTooLarge(RuntimeError):
    pass


@dataclass
class BackfillStats:
    windows: int = 0
    pages: int = 0
    splits: int = 0
    rows_fetched: int = 0
    rows_inserted: int = 0
    rows_existing: int = 0
    last_ok_window: tuple[date, date] | None = None
    failures: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        d, w = asdict(self), self.last_ok_window
        d["last_ok_window"] = f"{w[0]}..{w[1]}" if w else None
        return d


def _today_sh() -> date:
    return datetime.now(_SH).date()


def default_window() -> tuple[date, date]:
    t = _today_sh()
    return _add_months(t, -DEFAULT_PAST_MONTHS), _add_months(t, DEFAULT_FUTURE_MONTHS)


def chunk_windows(start: date, end: date, chunk_days: int) -> list[tuple[date, date]]:
    if not 1 <= chunk_days <= MAX_CHUNK_DAYS:
        raise ValueError(f"--chunk-days 必须在 1..{MAX_CHUNK_DAYS}")
    return c.chunk_windows(start, end, chunk_days)


def _dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        seen.setdefault(
            (r.get("ann_date"), r["ts_code"], r.get("holder_name"), r.get("share_type")), r
        )
    return list(seen.values())


async def backfill_window(
    fetch: FetchPage, db: AsyncSession, start: date, end: date, stats: BackfillStats
) -> None:
    try:
        offset = 0
        while True:
            df = await fetch(start, end, offset)
            stats.pages += 1
            rows = (
                market_data_service._map_share_float_rows(df) if df is not None and len(df) else []
            )
            if rows:
                uniq = _dedupe(rows)
                ins = await market_data_repo.upsert_share_floats(db, uniq)
                stats.rows_fetched += len(rows)
                stats.rows_inserted += ins
                stats.rows_existing += len(uniq) - ins
                await db.commit()
            if len(df) < PAGE_SIZE:
                stats.last_ok_window = (start, end)
                return
            offset += PAGE_SIZE
            if offset > MAX_OFFSET:
                raise _WindowTooLarge(f"{start}..{end} > offset={MAX_OFFSET}")
    except _WindowTooLarge:
        if start >= end:
            raise
        mid = start + (end - start) // 2
        stats.splits += 1
        await backfill_window(fetch, db, start, mid, stats)
        await backfill_window(fetch, db, mid + timedelta(1), end, stats)


async def backfill_range(
    fetch: FetchPage,
    db: AsyncSession,
    start: date,
    end: date,
    *,
    chunk_days: int = DEFAULT_CHUNK_DAYS,
    stats: BackfillStats | None = None,
) -> BackfillStats:
    stats = stats or BackfillStats()
    for ws, we in chunk_windows(start, end, chunk_days):
        stats.windows += 1
        try:
            await backfill_window(fetch, db, ws, we, stats)
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            stats.failures.append(f"{ws}..{we}: {type(exc).__name__}: {exc}")
            print(f"[FAIL] {stats.failures[-1]}", file=sys.stderr)
        print(f"[OK  ] {ws}..{we} ins={stats.rows_inserted} dup={stats.rows_existing}", flush=True)
    return stats


@dataclass(frozen=True)
class Coverage:
    stocks_with_unlock: int
    universe: int
    rows: int
    ann_date_from: date | None
    ann_date_to: date | None
    float_date_from: date | None
    float_date_to: date | None
    upcoming_30d: int
    upcoming_90d: int
    future_rows: int

    @property
    def share_pct(self) -> float:
        return self.stocks_with_unlock / self.universe * 100.0 if self.universe else 0.0


async def coverage(db: AsyncSession) -> Coverage:
    t = _today_sh()
    p = {"t": t, "t30": t + timedelta(30), "t90": t + timedelta(90)}
    raw = dict((await db.execute(_COV_SQL, p)).mappings().one())
    return Coverage(**{k: int(v or 0) if k in _INT_F else v for k, v in raw.items()})


def print_coverage(cov: Coverage, stats: BackfillStats | None = None) -> None:
    last = stats.last_ok_window if stats and stats.last_ok_window else "—"
    print(f"=== S11 解禁覆盖率 === {cov.stocks_with_unlock}/{cov.universe} ({cov.share_pct:.1f}%)")
    print(f"rows={cov.rows} future={cov.future_rows} 30/90d={cov.upcoming_30d}/{cov.upcoming_90d}")
    print(
        f"ann={cov.ann_date_from}…{cov.ann_date_to} float={cov.float_date_from}…{cov.float_date_to}"
    )
    print(f"window={last}")
    if cov.stocks_with_unlock < 1000:
        print("⚠ 覆盖不足（spec §S11.4 达标线 ≥1000）", file=sys.stderr)


async def _run(args: argparse.Namespace) -> int:
    async with async_session_factory() as db:
        if args.coverage:
            print_coverage(await coverage(db))
            return 0
        ds, de = default_window()
        start, end = args.day_from or ds, args.day_to or de
        if start > end:
            print(f"✘ --from {start} 晚于 --to {end}", file=sys.stderr)
            return 1
        from app.core.providers.tushare_client import get_tushare_client  # noqa: PLC0415

        cli = get_tushare_client()
        fetch = lambda s, e, off: cli._query(  # noqa: E731
            "share_float",
            start_date=f"{s:%Y%m%d}",
            end_date=f"{e:%Y%m%d}",
            offset=off,
            limit=PAGE_SIZE,
        )
        stats = await backfill_range(fetch, db, start, end, chunk_days=args.chunk_days)
        print(stats.as_dict())
        print_coverage(await coverage(db), stats)
        return 1 if stats.failures else 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--from", dest="day_from", type=date.fromisoformat)
    p.add_argument("--to", dest="day_to", type=date.fromisoformat)
    p.add_argument("--chunk-days", type=int, default=DEFAULT_CHUNK_DAYS)
    p.add_argument("--coverage", action="store_true")
    return c.run_cli(lambda: _run(p.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
