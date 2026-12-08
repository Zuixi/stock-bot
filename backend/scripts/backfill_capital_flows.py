#!/usr/bin/env python3
"""回补 spec §S1.7（资金流四件套）到 `industry_metrics`。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripts._common as c  # noqa: E402

c.ensure_tushare_token()
from app.services import capital_flows_service as svc  # noqa: E402


def main() -> int:
    return c.metric_cli(
        __doc__,
        default_lookback=1400,
        upsert_fn=lambda db, a: c.range_upsert(
            db, a, lambda _db: svc.latest_etf_share_day(), svc.upsert_capital_flows_range
        ),
        coverage_fn=lambda db, lo, hi: svc.capital_flows_coverage(db, day_lo=lo, day_hi=hi),
        col_width=32,
        show_missing=False,
        fail_null=True,
        pit_audit_kw={"filter_keys": svc.ALL_METRIC_KEYS},
    )


if __name__ == "__main__":
    sys.exit(main())
