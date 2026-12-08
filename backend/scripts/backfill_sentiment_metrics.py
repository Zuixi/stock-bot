"""补 `market_sentiment_daily` 两列：今开溢价均值与昨日涨停样本数。"""

from __future__ import annotations

import argparse
import asyncio
from datetime import date
from decimal import Decimal

from sqlalchemy import text

from app.core.database import async_session_factory

_PREM_SQL = text("""
WITH cal AS (
    SELECT DISTINCT trade_date FROM stock_price_limits
    WHERE trade_date BETWEEN CAST(:start AS date) - INTERVAL '15 days' AND :end
),
days AS (SELECT trade_date, lag(trade_date) OVER (ORDER BY trade_date) AS prev_date FROM cal),
lu AS (
    SELECT l.trade_date, l.stock_id FROM stock_price_limits l
    JOIN daily_quotes q USING (trade_date, stock_id) WHERE q.close >= l.up_limit - 0.005
)
SELECT d.trade_date, count(lu.stock_id) AS yzt_n,
       round(avg((q.open - l.pre_close) / l.pre_close * 100)::numeric, 4) AS premium
FROM days d JOIN lu ON lu.trade_date = d.prev_date
LEFT JOIN stock_price_limits l ON l.trade_date = d.trade_date AND l.stock_id = lu.stock_id
LEFT JOIN daily_quotes q ON q.trade_date = d.trade_date AND q.stock_id = lu.stock_id
WHERE d.trade_date BETWEEN :start AND :end GROUP BY d.trade_date
""")
_TGT_SQL = text(
    "SELECT trade_date FROM market_sentiment_daily WHERE trade_date BETWEEN :start AND :end "
    "AND (CAST(:force AS boolean) OR yzt_avg_open_premium IS NULL) ORDER BY trade_date"
)
_UPD_SQL = text(
    "UPDATE market_sentiment_daily SET yzt_avg_open_premium = :p, yzt_n = :n WHERE trade_date = :d"
)


async def main(args: argparse.Namespace) -> int:
    async with async_session_factory() as db:
        q = text("SELECT min(trade_date), max(trade_date) FROM market_sentiment_daily")
        lo, hi = (await db.execute(q)).one()
        start, end = args.from_date or lo, args.to_date or hi
        if not start or not end:
            return 0
        p = {"start": start, "end": end}
        comp = {r.trade_date: (r.yzt_n, r.premium) for r in (await db.execute(_PREM_SQL, p)).all()}
        tgts = (await db.execute(_TGT_SQL, {**p, "force": args.force})).scalars().all()
        upd = 0
        for day in [d for d in tgts if d in comp]:
            n, prem = comp[day]
            val = float(prem) if isinstance(prem, Decimal) else prem
            if not args.dry_run:
                await db.execute(_UPD_SQL, {"d": day, "p": val, "n": int(n or 0)})
            upd += 1
        if not args.dry_run:
            await db.commit()
    print(f"{'would update' if args.dry_run else 'updated'}: {upd}/{len(tgts)}")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--from", dest="from_date", type=date.fromisoformat)
    p.add_argument("--to", dest="to_date", type=date.fromisoformat)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true")
    raise SystemExit(asyncio.run(main(p.parse_args())))
