#!/usr/bin/env python3
"""生成市场状态机历史产物（`app/services/market_regime_history.json`，只读、可复跑）。"""

from __future__ import annotations

import asyncio
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

import scripts._common as c  # noqa: E402
from app.services import market_regime_service as svc  # noqa: E402

OUT_PATH: Path = svc.HISTORY_PATH
_SQL = text(f"""
WITH base AS (
    SELECT q.stock_id, q.trade_date, q.close, q.amount,
           CASE WHEN q.pre_close > 0 THEN q.pre_close END AS pre_close,
           lag(q.close) OVER w AS prev_close,
           count(*) OVER (w ROWS BETWEEN :nh_days PRECEDING AND 1 PRECEDING) AS history_rows,
           max(q.close) OVER (w ROWS BETWEEN :nh_days PRECEDING AND 1 PRECEDING) AS high_before
    FROM daily_quotes q WHERE q.close > 0
    WINDOW w AS (PARTITION BY q.stock_id ORDER BY q.trade_date)
),
feat AS (
    SELECT trade_date, close, amount, history_rows, high_before,
           CASE WHEN pre_close IS NOT NULL THEN close / pre_close - 1
                WHEN prev_close > 0 THEN close / prev_close - 1 END AS ret
    FROM base
)
SELECT trade_date, sum(amount), count(*) FILTER (WHERE ret > 0), count(*) FILTER (WHERE ret < 0),
       {c.med_sql("ret")} * 100,
       count(*) FILTER (WHERE history_rows >= :nh_days AND close > high_before),
       count(*) FILTER (WHERE history_rows >= :nh_days)
FROM feat GROUP BY trade_date ORDER BY trade_date
""")


async def build(session: AsyncSession) -> dict[str, Any]:
    nh = int(svc.REGIME_THRESHOLDS["new_high_window"])
    dailies, returns = [], {}
    for td, amt, adv, dec, med, nh_c, u in (await session.execute(_SQL, {"nh_days": nh})).all():
        if med is None:
            continue
        day = td if isinstance(td, date) else date.fromisoformat(str(td))
        dailies.append(
            svc.DailyRaw(day, float(amt or 0.0), int(adv), int(dec), float(med), int(nh_c), int(u))
        )
        returns[day] = float(med) / 100.0
    if not dailies:
        raise RuntimeError("daily_quotes 为空")
    return svc.build_document(dailies, returns)


def write_document(document: dict[str, Any], path: Path = OUT_PATH) -> Path:
    path.write_text(svc.dump_document(document), encoding="utf-8")
    return path


async def main() -> int:
    doc = await c.run_readonly_build(build)
    written = write_document(doc)
    s, cnt = doc["series"], Counter(p["state"] for p in doc["series"])
    print(f"v={doc['version']} | {len(s)} 日 {s[0]['date']}→{doc['as_of']} | {written}")
    for st in svc.STATES:
        n = cnt.get(st, 0)
        print(f"  {c.pad_cjk(st, 10)} {n:>5} ({n / len(s):.1%})")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
