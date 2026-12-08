#!/usr/bin/env python3
"""回补 spec §S1.10（波动率与衍生品）11 个指标到 `industry_metrics`。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripts._common as c  # noqa: E402

c.ensure_tushare_token()
from app.services import volatility_derivatives_service as svc  # noqa: E402


def _check_cov(cov) -> int:
    if empty := [x.metric_key for x in cov if x.rows == 0]:
        print(f"\n✘ 以下指标一行都没有：{empty}", file=sys.stderr)
        return 1
    if holes := {x.metric_key: x.missing_days for x in cov if x.missing_days}:
        for k, days in holes.items():
            print(
                f"✘ {k} 缺 {len(days)} 个交易日（如 {[str(d) for d in days[:5]]}）", file=sys.stderr
            )
        return 1
    return 0


if __name__ == "__main__":
    up = lambda db, a: c.range_upsert(  # noqa: E731
        db, a, lambda _db: svc.latest_source_day(), svc.upsert_metric_range, require_trade_days=True
    )
    sys.exit(
        c.metric_cli(
            __doc__,
            default_lookback=6100,
            upsert_fn=up,
            coverage_fn=lambda db, lo, hi: svc.metric_coverage(db, day_lo=lo, day_hi=hi),
            col_width=20,
            post_cov_fn=_check_cov,
            pit_audit_kw={
                "filter_keys": svc.INGEST_METRIC_KEYS,
                "col_width": 22,
                "warn_others": False,
            },
        )
    )
