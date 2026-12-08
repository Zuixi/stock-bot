"""历史回补：一个脚本，两个域（`sentiment` / `limit_up_stocks`），升序执行并守卫实时行。"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy import text

from app.core.database import async_session_factory
from app.repositories import limit_up_repo
from app.services import limit_up_calculator as calc
from app.services import limit_up_service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("backfill_market_history")

DOMAIN_SENTIMENT, DOMAIN_LIMIT_UP_STOCKS = "sentiment", "limit_up_stocks"
DOMAINS = (DOMAIN_SENTIMENT, DOMAIN_LIMIT_UP_STOCKS)
DEFAULT_START = date(2025, 10, 15)
LOOKBACK, BACKFILL_FACT_SOURCE = calc.LOOKBACK_TRADE_DAYS, limit_up_repo.BACKFILL_SOURCE
REASON_OK, REASON_WOULD_WRITE = "ok", "would_write"
REASON_INSUFFICIENT_TRADE_DAYS = "insufficient_trade_days"
REASON_PRICE_LIMITS_MISSING = "price_limits_missing"
REASON_WINDOW_INCOMPLETE = "window_limits_incomplete"
REASON_PARTIAL_DAY, REASON_KEPT_REALTIME, REASON_ERROR = "partial_day", "kept_realtime", "error"
REASON_NO_LIMIT_UP_ROWS, REASON_NO_FACT_ROWS = "no_limit_up_rows", "no_fact_rows"
_TRADE_DATES_SQL = text(
    "SELECT DISTINCT trade_date FROM daily_quotes "
    "WHERE trade_date >= :start AND trade_date <= :end ORDER BY trade_date DESC"
)


@dataclass(frozen=True)
class DayOutcome:
    trade_date: date
    reason: str
    detail: str | None = None
    rows: int = 0


@dataclass
class BackfillSummary:
    domain: str
    dry_run: bool
    from_date: date
    to_date: date
    days: list[DayOutcome]
    elapsed_s: float = 0.0

    def reason_counts(self) -> dict[str, int]:
        cnt = Counter(o.reason for o in self.days)
        return dict(sorted(cnt.items(), key=lambda x: (-x[1], x[0])))

    def written_days(self) -> int:
        return sum(o.reason == REASON_OK for o in self.days)

    def skipped_kept_realtime(self) -> int:
        return sum(o.reason == REASON_KEPT_REALTIME for o in self.days)

    def rows(self) -> int:
        return sum(o.rows for o in self.days)

    def errors(self) -> int:
        return sum(o.reason == REASON_ERROR for o in self.days)

    def format_table(self) -> str:
        hdr = (
            f"=== backfill summary: domain={self.domain} dry_run={self.dry_run}"
            f" range={self.from_date}→{self.to_date} days={len(self.days)}"
            f" written_days={self.written_days()}"
            f" skipped_kept_realtime={self.skipped_kept_realtime()}"
            f" rows={self.rows()} elapsed={self.elapsed_s:.1f}s ==="
        )
        lines = [hdr, f"{'reason':<28}{'days':>6}{'rows':>8}"]
        lines += [
            f"{r:<28}{n:>6}{sum(o.rows for o in self.days if o.reason == r):>8}"
            for r, n in self.reason_counts().items()
        ]
        if skip := [o for o in self.days if o.reason not in (REASON_OK, REASON_WOULD_WRITE)]:
            lines.append("-- skipped / degraded days --")
            lines += [
                f"{o.trade_date}  {o.reason}" + (f"  ({o.detail})" if o.detail else "")
                for o in skip
            ]
        return "\n".join(lines)


async def list_trade_dates(
    db: AsyncSession, start: date, end: date, *, limit: int = 0
) -> list[date]:
    days = list((await db.execute(_TRADE_DATES_SQL, {"start": start, "end": end})).scalars().all())
    return sorted(days[:limit] if limit > 0 else days)


async def review_day(db: AsyncSession, trade_date: date, lookback: int = LOOKBACK) -> str | None:
    win = limit_up_service.window_trade_days(lookback)
    if len(await limit_up_repo.list_recent_trade_dates(db, trade_date, win)) < 2:
        return REASON_INSUFFICIENT_TRADE_DAYS
    if not await limit_up_repo.has_price_limits(db, trade_date):
        return REASON_PRICE_LIMITS_MISSING
    if not await limit_up_service.window_limits_complete(db, trade_date, lookback):
        return REASON_WINDOW_INCOMPLETE
    return None


async def _run_day(
    db: AsyncSession,
    td: date,
    dry_run: bool,
    persist_fn: Callable[[], Awaitable[dict[str, Any]]],
    ok_key: str,
    *,
    check_partial: bool = False,
) -> dict[str, Any] | DayOutcome:
    if (reason := await review_day(db, td)) is not None:
        return DayOutcome(td, reason)
    if check_partial and calc.is_partial(b := await limit_up_repo.fetch_day_breadth(db, td)):
        return DayOutcome(td, REASON_PARTIAL_DAY, detail=f"quoted={b['quoted']}")
    if dry_run:
        return DayOutcome(td, REASON_WOULD_WRITE)
    try:
        res = await persist_fn()
        if res.get(ok_key) == "ok" if ok_key == "status" else bool(res.get(ok_key)):
            await db.commit()
        return res
    except Exception as exc:  # noqa: BLE001
        await db.rollback()
        logger.error("backfill: %s failed: %s", td, exc, exc_info=True)
        return DayOutcome(td, REASON_ERROR, detail=f"{type(exc).__name__}: {exc}")


async def backfill_sentiment_day(
    db: AsyncSession, trade_date: date, *, dry_run: bool = False
) -> DayOutcome:
    persist = lambda: limit_up_service.persist_snapshot(  # noqa: E731
        db, None, trade_date, fact_source=BACKFILL_FACT_SOURCE, enrich=False
    )
    res = await _run_day(db, trade_date, dry_run, persist, "status")
    if isinstance(res, DayOutcome):
        return res
    if res.get("status") != "ok":
        return DayOutcome(trade_date, str(res.get("reason") or REASON_NO_LIMIT_UP_ROWS))
    up = int(res.get("upserted", 1))
    if res.get("kept_realtime"):
        return DayOutcome(trade_date, REASON_KEPT_REALTIME, f"守卫拒改（upserted={up}）", up)
    return DayOutcome(trade_date, REASON_OK, f"zt={res.get('zt_count')}", up)


async def backfill_stock_day(
    db: AsyncSession, trade_date: date, *, dry_run: bool = False
) -> DayOutcome:
    persist = lambda: limit_up_service.persist_stock_facts(  # noqa: E731
        db, trade_date, fact_source=BACKFILL_FACT_SOURCE
    )
    res = await _run_day(db, trade_date, dry_run, persist, "rows", check_partial=True)
    if isinstance(res, DayOutcome):
        return res
    if not res.get("rows"):
        return DayOutcome(trade_date, REASON_NO_FACT_ROWS)
    planned, up = int(res["rows"]), int(res.get("upserted", int(res["rows"])))
    detail = (
        f"is_lu={res['is_lu']} is_zb={res['is_zb']} "
        f"prev_is_lu={res['prev_is_lu']} upserted={up}/{planned}"
    )
    reason = REASON_KEPT_REALTIME if (res.get("kept_realtime") or up < planned) else REASON_OK
    return DayOutcome(trade_date, reason, detail, up)


async def run_backfill(
    db: AsyncSession, *, domain: str, start: date, end: date, limit: int = 0, dry_run: bool = False
) -> BackfillSummary:
    if end < start:
        raise ValueError(f"--from {start} is after --to {end}")
    if domain not in DOMAINS:
        raise ValueError(f"unknown domain {domain!r}")
    fn = backfill_sentiment_day if domain == DOMAIN_SENTIMENT else backfill_stock_day
    t0 = time.monotonic()
    outcomes = [
        await fn(db, td, dry_run=dry_run)
        for td in sorted(await list_trade_dates(db, start, end, limit=limit))
    ]
    return BackfillSummary(domain, dry_run, start, end, outcomes, time.monotonic() - t0)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="市场历史回补")
    p.add_argument("--domain", choices=DOMAINS, required=True)
    p.add_argument("--from", dest="from_date", type=date.fromisoformat, default=DEFAULT_START)
    p.add_argument("--to", dest="to_date", type=date.fromisoformat, default=None)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args(argv)


def exit_code(summary: BackfillSummary) -> int:
    bad = summary.errors() or (summary.written_days() == 0 and summary.skipped_kept_realtime() > 0)
    return 1 if bad else 0


async def main(args: argparse.Namespace) -> int:
    async with async_session_factory() as db:
        if (end := args.to_date or await limit_up_repo.latest_quote_date(db)) is None:
            logger.error("daily_quotes 为空")
            return 1
        kw = dict(
            domain=args.domain,
            start=args.from_date,
            end=end,
            limit=args.limit,
            dry_run=args.dry_run,
        )
        summary = await run_backfill(db, **kw)
    print(summary.format_table())
    return exit_code(summary)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(parse_args())))
