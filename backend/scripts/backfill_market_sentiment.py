#!/usr/bin/env python3
"""回补 spec §S1.8 的 6 个全市场情绪/宽度指标到 `industry_metrics`。"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripts._common as c  # noqa: E402
from app.services import market_sentiment_service as svc  # noqa: E402


async def _upsert(db, a):
    if a.day_from or a.day_to:
        if (hi := a.day_to or await c.latest_quote_day(db)) is None:
            print("✘ daily_quotes 为空", file=sys.stderr)
            return None
        lo = a.day_from or (hi - timedelta(days=a.lookback))
        st, bounds = await svc.upsert_metric_range(db, lo, hi, warmup_days=a.warmup), (lo, hi)
        await db.commit()
    else:
        st = await svc.backfill_sentiment_metrics(
            db, lookback_days=a.lookback, warmup_days=a.warmup
        )
        bounds = (st.day_lo, st.day_hi)
    print(json.dumps(st.as_dict(), ensure_ascii=False, indent=2))
    if not st.quote_days:
        print("✘ 区间无交易日", file=sys.stderr)
        return None
    return bounds


if __name__ == "__main__":
    sys.exit(
        c.metric_cli(
            __doc__,
            default_lookback=400,
            upsert_fn=_upsert,
            coverage_fn=lambda db, lo, hi: svc.metric_coverage(db, day_lo=lo, day_hi=hi),
            extra_args=lambda p: p.add_argument("--warmup", type=int, default=60),
            validate=lambda a: "--warmup 须 >= 30" if a.warmup < 30 else None,
        )
    )
