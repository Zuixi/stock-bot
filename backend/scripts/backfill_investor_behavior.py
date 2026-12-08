#!/usr/bin/env python3
"""回补 spec §S1.12（情绪 · 投资者行为）到 `industry_metrics`。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripts._common as c  # noqa: E402
from app.services import investor_behavior_service as svc  # noqa: E402


async def _upsert(db, a):
    off = svc.load_offline_months(a.offline_months) if a.offline_months else None
    st = await svc.backfill_investor_behavior(
        db, month_hi=a.month_to, lookback_months=a.lookback_months, offline_months=off
    )
    print(json.dumps(st.as_dict(), ensure_ascii=False, indent=2, default=str))
    if not st.rows_upserted:
        print("✘ 无落库", file=sys.stderr)
        return None
    return st.period_lo, st.period_hi


if __name__ == "__main__":
    cov = lambda db, lo, hi: svc.investor_behavior_coverage(db, period_lo=lo, period_hi=hi)  # noqa: E731
    sys.exit(
        c.metric_cli(
            __doc__,
            default_lookback=None,
            upsert_fn=_upsert,
            coverage_fn=cov,
            col_width=32,
            show_missing=False,
            fail_null=True,
            pit_audit_kw={"filter_keys": svc.ALL_METRIC_KEYS},
            extra_args=lambda p: (
                p.add_argument("--lookback-months", type=int, default=60),
                p.add_argument("--offline-months"),
            ),
            validate=lambda a: "--lookback-months 须 > 0" if a.lookback_months <= 0 else None,
            with_from=False,
            to_dest="month_to",
        )
    )
