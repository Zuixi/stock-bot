"""跌停事实回补（P5）：把 `market_limit_down_stock_daily` 补到与涨停事实同长度。

```bash
cd backend
uv run python scripts/backfill_limit_down.py --dry-run      # 只读闸门，不写库
uv run python scripts/backfill_limit_down.py                # 2025-10-15 → 最新行情日
uv run python scripts/backfill_limit_down.py --limit 5      # 冒烟：最近 5 个交易日
```

口径与纪律（与 `backfill_market_history.py --domain limit_up_stocks` 对齐）：

1. **逐日升序**：`streak` 是"截至当日"的连续跌停数，回看窗口取自 `daily_quotes` 的真实交易日；
   乱序写入不会算错（每天独立重算窗口），但升序让 `prev_is_dt` 与本日行集在同一事务里自洽。
2. **窗口完备守卫**：当日无任何限价行 → `price_limits_missing`；当日行情行数
   < `PARTIAL_QUOTE_FLOOR` → `partial_day`；两者都**不写半截事实**。
3. **Ruling 18**：实时行（`fact_source='local_calc'`）永不被回补改写；
   `backfill_only=True` 的 upsert 只在存量行也是 `backfill` 时才 DO UPDATE。
4. 本脚本**不写** `market_sentiment_daily`：`dt_count` 由既有情绪链路负责，
   两侧口径由 `test_limit_down_facts.py` 的对账断言守着。

对账：写入后 `count(is_dt) per day` 必须 == `market_sentiment_daily.dt_count`（同一天）。
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_factory
from app.repositories import limit_down_repo
from app.services import limit_down_facts
from app.services.limit_up_calculator import is_partial

logger = logging.getLogger("backfill_limit_down")

BACKFILL_FACT_SOURCE = limit_down_repo.BACKFILL_SOURCE
DEFAULT_START = date(2025, 10, 15)  # 限价历史第 16 个交易日（窗口完备起点），与涨停事实一致

REASON_OK = "ok"
REASON_WOULD_WRITE = "would_write"
REASON_PRICE_LIMITS_MISSING = "price_limits_missing"
REASON_PARTIAL_DAY = "partial_day"
REASON_NO_ROWS = "no_rows"
REASON_ERROR = "error"


@dataclass
class Summary:
    """逐日原因计数 + 写入行数（供 CLI 打印与断言）。"""

    domain: str = "limit_down_stocks"
    dry_run: bool = False
    days: int = 0
    written_days: int = 0
    rows: int = 0
    reason_counts: Counter[str] = field(default_factory=Counter)
    errors: list[str] = field(default_factory=list)

    def add(self, reason: str, rows: int = 0) -> None:
        self.reason_counts[reason] += 1
        if reason in (REASON_OK, REASON_WOULD_WRITE):
            self.written_days += 1
            self.rows += rows

    def format_table(self) -> str:
        width = max((len(r) for r in self.reason_counts), default=8)
        lines = [f"{'reason'.ljust(width)}  days    rows"]
        for reason, days in sorted(self.reason_counts.items()):
            written = self.rows if reason in (REASON_OK, REASON_WOULD_WRITE) else 0
            lines.append(f"{reason.ljust(width)}  {days:5d}  {written:6d}")
        return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="回补跌停个股事实（market_limit_down_stock_daily）"
    )
    parser.add_argument("--from", dest="from_date", type=date.fromisoformat, default=DEFAULT_START)
    parser.add_argument("--to", dest="to_date", type=date.fromisoformat, default=None)
    parser.add_argument("--limit", type=int, default=0, help="只跑最近 N 个交易日（0 = 全部）")
    parser.add_argument("--dry-run", action="store_true", help="只读：跑闸门与计算，不写库")
    return parser.parse_args(argv)


async def _trade_dates(db: AsyncSession, start: date, end: date) -> list[date]:
    """区间内真实有行情的交易日（升序）。"""
    from sqlalchemy import select

    from app.models.quote import DailyQuote

    stmt = (
        select(DailyQuote.trade_date)
        .where(DailyQuote.trade_date >= start, DailyQuote.trade_date <= end)
        .group_by(DailyQuote.trade_date)
        .order_by(DailyQuote.trade_date)
    )
    return list((await db.execute(stmt)).scalars().all())


async def _write_day(db: AsyncSession, as_of: date, dates: list[date]) -> tuple[str, int]:
    """单日回补：返回 (reason, rows)。事务在调用方管理。"""
    from app.repositories import limit_up_repo

    if not await limit_up_repo.has_price_limits(db, as_of):
        return REASON_PRICE_LIMITS_MISSING, 0
    breadth = await limit_up_repo.fetch_day_breadth(db, as_of)
    if is_partial(breadth):
        return REASON_PARTIAL_DAY, 0

    window_rows = await limit_down_facts.fetch_down_window(db, dates[0], as_of)
    rows = limit_down_facts.build_down_fact_rows(window_rows, dates, as_of)
    if not rows:
        return REASON_NO_ROWS, 0
    for row in rows:
        row["fact_source"] = BACKFILL_FACT_SOURCE
    written = await limit_down_repo.upsert_limit_down_stock_daily(db, rows, backfill_only=True)
    return REASON_OK, written


async def run(db: AsyncSession, ns: argparse.Namespace) -> Summary:
    from app.repositories import limit_up_repo

    end = ns.to_date or await limit_up_repo.latest_quote_date(db)
    if end is None:
        raise SystemExit("无法确定回补终点：daily_quotes 为空")
    all_dates = await _trade_dates(db, ns.from_date, end)
    if ns.limit and ns.limit > 0:
        all_dates = all_dates[-ns.limit :]
    if not all_dates:
        raise SystemExit(f"{ns.from_date}..{end} 区间内没有行情交易日")

    summary = Summary(dry_run=ns.dry_run, days=len(all_dates))
    lookback = limit_down_facts.LOOKBACK_DAYS + 1
    start = all_dates[0]
    window_start = (await _trade_dates(db, date.min, start))[-lookback:]
    context_dates = window_start + [d for d in all_dates if d > start]

    for as_of in all_dates:
        idx = context_dates.index(as_of)
        dates = context_dates[max(0, idx - lookback + 1) : idx + 1]
        try:
            if ns.dry_run:
                reason, rows = await _dry_run_day(db, as_of, dates)
                summary.add(REASON_WOULD_WRITE if reason == REASON_OK else reason, rows)
            else:
                reason, rows = await _write_day(db, as_of, dates)
                await db.commit()
                summary.add(reason, rows)
        except Exception as exc:  # noqa: BLE001 — 单日失败记录原因、回滚，不中断整段
            await db.rollback()
            summary.add(REASON_ERROR)
            summary.errors.append(f"{as_of}: {exc}")
            logger.exception("backfill limit_down failed on %s", as_of)
            continue
        logger.info("backfill limit_down %s → %s", as_of, reason)
    return summary


async def _dry_run_day(db: AsyncSession, as_of: date, dates: list[date]) -> tuple[str, int]:
    from app.repositories import limit_up_repo

    if not await limit_up_repo.has_price_limits(db, as_of):
        return REASON_PRICE_LIMITS_MISSING, 0
    breadth = await limit_up_repo.fetch_day_breadth(db, as_of)
    if is_partial(breadth):
        return REASON_PARTIAL_DAY, 0
    window_rows = await limit_down_facts.fetch_down_window(db, dates[0], as_of)
    rows = limit_down_facts.build_down_fact_rows(window_rows, dates, as_of)
    return (REASON_OK if rows else REASON_NO_ROWS), len(rows)


def exit_code(summary: Summary) -> int:
    return 1 if summary.errors else 0


async def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ns = parse_args(argv)
    async with async_session_factory() as db:
        summary = await run(db, ns)
    print(
        f"=== backfill summary: domain={summary.domain} dry_run={summary.dry_run} "
        f"days={summary.days} written_days={summary.written_days} rows={summary.rows} ==="
    )
    print(summary.format_table())
    if summary.errors:
        print("\n".join(summary.errors[:10]))
    return exit_code(summary)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
