#!/usr/bin/env python3
"""回补巨潮公告历史（report / event / equity_change）到 `announcements` 表。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text  # noqa: E402

import scripts._common as c  # noqa: E402
from app.core.providers.cninfo_client import ANNOUNCEMENT_CATEGORIES  # noqa: E402
from app.services import announcement_service  # noqa: E402


async def _run(args, windows) -> int:
    from app.core.database import async_session_factory  # noqa: PLC0415

    cats = tuple(args.categories or ANNOUNCEMENT_CATEGORIES)
    if windows is not None:
        step = lambda db, s, e: announcement_service.ingest_announcements_window(  # noqa: E731
            db, f"{s}~{e}", categories=cats
        )
        totals = await c.run_chunked_windows(windows, step, keys=cats, sleep=args.sleep)
        print("合计：", totals)
        if sum(totals.values()) == 0:
            print("✘ 整段一行都没入库", file=sys.stderr)
            return 1
    q = text(
        "SELECT category, count(*), min(announce_time)::date, max(announce_time)::date "
        "FROM announcements GROUP BY category ORDER BY category"
    )
    async with async_session_factory() as db:
        cov = {str(r[0]): (int(r[1]), r[2], r[3]) for r in (await db.execute(q)).all()}
    for cat in ANNOUNCEMENT_CATEGORIES:
        cnt, lo, hi = cov.get(cat, (0, None, None))
        print(f"{cat:<20} {cnt:>8}  {str(lo or '-'):<12} {str(hi or '-'):<12}")
    if miss := [k for k in cats if cov.get(k, (0, None, None))[0] == 0]:
        print(f"✘ 0 行类目：{', '.join(miss)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    extra = lambda p: p.add_argument(  # noqa: E731
        "--categories", nargs="+", choices=list(ANNOUNCEMENT_CATEGORIES)
    )
    sys.exit(c.chunk_cli(__doc__, lookback=90, chunk_days=7, run_fn=_run, extra_args=extra))
