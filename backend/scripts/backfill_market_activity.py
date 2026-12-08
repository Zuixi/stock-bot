#!/usr/bin/env python3
"""回补 spec §S1.9（交易活跃度与杠杆资金）+ §S1.11（估值与风险溢价）到 `industry_metrics`。"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripts._common as c  # noqa: E402

c.ensure_tushare_token()
from app.services import market_activity_service as svc  # noqa: E402


async def _upsert(db, args):
    if (hi := args.day_to or await c.latest_quote_day(db)) is None:
        print("✘ daily_quotes 为空", file=sys.stderr)
        return None
    lo = args.day_from or (hi - timedelta(days=args.lookback))
    rows = await svc.ingest_erp_pe(db, lo, hi)
    if args.pe_only:
        await db.commit()
        print(json.dumps({"pe_rows_upserted": rows}, ensure_ascii=False, indent=2))
        return lo, hi
    return await c.range_upsert(db, args, c.latest_quote_day, svc.upsert_metric_range)


if __name__ == "__main__":
    sys.exit(
        c.metric_cli(
            __doc__,
            default_lookback=1900,
            upsert_fn=_upsert,
            coverage_fn=lambda db, lo, hi: svc.metric_coverage(db, day_lo=lo, day_hi=hi),
            extra_args=lambda p: p.add_argument("--pe-only", action="store_true"),
            pit_audit_kw={"col_width": 30, "warn_others": False, "warn_whole": True},
        )
    )
