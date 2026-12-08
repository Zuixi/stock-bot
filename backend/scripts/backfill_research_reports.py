#!/usr/bin/env python3
"""回补东财卖方研报到内容事实层（`content_items`，`content_type='report'`）。"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripts._common as c  # noqa: E402
from app.services.content_ingest.research_report import (  # noqa: E402
    SOURCE_NAME,
    ingest_research_reports,
)

_windows = c.chunk_windows


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Backfill Eastmoney sell-side research reports")
    p.add_argument("--from", "--start", dest="day_from", type=c.parse_day)
    p.add_argument("--to", "--end", dest="day_to", type=c.parse_day)
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--chunk-days", type=int, default=7)
    p.add_argument("--page-size", type=int, default=100)
    p.add_argument("--max-pages", type=int, default=50)
    p.add_argument("--sleep", type=float, default=0.5)
    a = p.parse_args(argv)
    a.day_to = a.day_to or date.today()
    a.day_from = a.day_from or (a.day_to - timedelta(days=a.days - 1))
    if a.day_from > a.day_to:
        p.error("--from/--start 不能晚于 --to/--end")
    if min(a.chunk_days, a.page_size, a.max_pages) < 1:
        p.error("--chunk-days/--page-size/--max-pages 必须 >= 1")
    return a


def main(argv: list[str] | None = None) -> int:
    a = _parse_args(argv)
    step = lambda db, s, e: ingest_research_reports(  # noqa: E731
        db, s, e, page_size=a.page_size, max_pages=a.max_pages
    )
    totals = asyncio.run(
        c.run_chunked_windows(
            _windows(a.day_from, a.day_to, a.chunk_days),
            step,
            keys=("fetched", "inserted", "skipped"),
            sleep=a.sleep,
        )
    )
    print(f"done source={SOURCE_NAME} range={a.day_from}~{a.day_to} {totals}")
    return 0 if totals["fetched"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
