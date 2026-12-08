#!/usr/bin/env python3
"""回补 §S1.7 董监高及关联人持股变动（沪深交易所）到 `industry_metrics`。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text  # noqa: E402

import scripts._common as c  # noqa: E402
from app.services import insider_change_service  # noqa: E402

METRIC_KEY = "insider_net_change_daily"


async def _run(args, windows) -> int:
    from app.core.database import async_session_factory  # noqa: PLC0415

    if windows is not None:
        keys = ("events", "rows", "unresolved_symbols", "rows_without_pit")
        totals = await c.run_chunked_windows(
            windows, insider_change_service.ingest_insider_range, keys=keys, sleep=args.sleep
        )
        print("合计：", totals)
        if totals["rows"] == 0:
            print("✘ 整段一行都没落库", file=sys.stderr)
            return 1
    q = text(
        "SELECT count(*), count(*) FILTER (WHERE published_at IS NULL), min(period), max(period) "
        "FROM industry_metrics WHERE metric_key = :k"
    )
    async with async_session_factory() as db:
        rows, no_pit, lo, hi = (await db.execute(q, {"k": METRIC_KEY})).one()
    print(f"{METRIC_KEY}: rows={rows} 无PIT={no_pit} 区间={lo}…{hi}")
    return 0 if (windows is not None or rows) else 1


if __name__ == "__main__":
    sys.exit(c.chunk_cli(__doc__, lookback=90, chunk_days=14, run_fn=_run))
