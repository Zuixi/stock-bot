#!/usr/bin/env python3
"""回补 spec §S1.13「市场情绪综合指数」（`market_sentiment_composite`）到 `industry_metrics`。"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text  # noqa: E402

import scripts._common as c  # noqa: E402
from app.core.database import async_session_factory  # noqa: E402
from app.services import industry_registry as reg  # noqa: E402
from app.services import market_sentiment_composite_service as svc  # noqa: E402

KEYS = tuple(x.metric_key for x in reg.COMPOSITE_CONSTITUENTS)


async def _run(a: argparse.Namespace) -> int:
    async with async_session_factory() as db:
        lo, hi = a.day_from, a.day_to
        if not a.coverage_only:
            if lo is None and a.lookback is not None:
                q = (
                    "SELECT max(period) FROM industry_metrics "
                    "WHERE industry_key='market' AND stock_id=0 AND metric_key = ANY(:keys)"
                )
                if lat := (await db.execute(text(q), {"keys": list(KEYS)})).scalar_one():
                    lo = cast("date", lat) - timedelta(days=a.lookback)
            st = await svc.upsert_composite_range(db, day_lo=lo, day_hi=hi)
            await db.commit()
            print(json.dumps(st.as_dict(), ensure_ascii=False, indent=2))
        cov = await svc.composite_coverage(db, day_lo=lo, day_hi=hi)
        print(json.dumps(cov.as_dict(), ensure_ascii=False, indent=2))
        if cov.rows == 0:
            return 1
        extra = [e for e, v in (("period >= :lo", lo), ("period <= :hi", hi)) if v is not None]
        base = ["industry_key = 'market'", "stock_id = 0"]
        c_w = " AND ".join([*base, f"metric_key = '{reg.COMPOSITE_METRIC_KEY}'", *extra])
        k_w = " AND ".join([*base, f"metric_key IN ({', '.join(repr(k) for k in KEYS)})", *extra])
        sql = f"""
WITH c AS (SELECT period, published_at, caliber_version FROM industry_metrics WHERE {c_w}),
k AS (SELECT period, max(published_at) AS lp FROM industry_metrics WHERE {k_w} GROUP BY period),
j AS (SELECT c.published_at AS cp, k.lp FROM c JOIN k USING (period))
SELECT (SELECT count(*) FROM c) AS rows, (SELECT count(published_at) FROM c) AS with_pub,
       (SELECT count(caliber_version) FROM c) AS with_cv,
       (SELECT count(*) FROM c WHERE published_at::date < period) AS pub_before,
       (SELECT count(*) FROM j WHERE cp < lp) AS pit_early,
       (SELECT count(*) FROM j WHERE cp > lp) AS pit_late
"""
        r = (await db.execute(text(sql), {"lo": lo, "hi": hi})).one()
        print(f"PIT({reg.COMPOSITE_METRIC_KEY}): rows={r.rows} pub={r.with_pub} cv={r.with_cv}")
        ok = (
            r.with_pub == r.rows
            and r.with_cv == r.rows
            and not (r.pub_before or r.pit_early or r.pit_late)
        )
        if not ok:
            print("✘ PIT 审计不通过", file=sys.stderr)
        return 0 if ok else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--from", dest="day_from", type=c.parse_day)
    p.add_argument("--to", dest="day_to", type=c.parse_day)
    p.add_argument("--lookback", type=int)
    p.add_argument("--coverage-only", action="store_true")
    a = p.parse_args()
    if a.lookback is not None and a.lookback <= 0:
        sys.exit("✘ --lookback 须 > 0")
    sys.exit(c.run_cli(lambda: _run(a)))
