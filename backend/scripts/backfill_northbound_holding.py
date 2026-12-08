#!/usr/bin/env python3
"""回补 §S1.7 陆股通持仓（季度，逐交易所取）到 `industry_metrics`。"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripts._common as c  # noqa: E402
from app.services import northbound_holding_service as svc  # noqa: E402


async def _run(args: argparse.Namespace) -> int:
    from app.core.database import async_session_factory  # noqa: PLC0415

    if not args.coverage_only:
        if args.quarters <= 0:
            print("✘ --quarters 须 > 0", file=sys.stderr)
            return 1
        targets = [args.date] if args.date else svc.recent_quarter_ends(date.today(), args.quarters)
        total = 0
        for idx, q in enumerate(targets, 1):
            async with async_session_factory() as db:
                res = await svc.ingest_quarter(db, q)
                await db.commit()
            total += int(res.get("rows", 0))
            print(f"  [{idx}/{len(targets)}] {q} → {res}")
            if idx < len(targets) and args.sleep:
                await asyncio.sleep(args.sleep)
        if not total:
            print("✘ 整轮一行都没落库", file=sys.stderr)
            return 1
    async with async_session_factory() as db:
        cov = await svc.coverage(db)
    print(f"northbound_holding_quarterly: rows={cov['rows']} 逐季={cov['per_quarter']}")
    return 0 if (not args.coverage_only or cov["rows"]) else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--date", type=c.parse_day)
    p.add_argument("--quarters", type=int, default=4)
    p.add_argument("--sleep", type=float, default=0.5)
    p.add_argument("--coverage-only", action="store_true")
    sys.exit(c.run_cli(lambda: _run(p.parse_args())))
