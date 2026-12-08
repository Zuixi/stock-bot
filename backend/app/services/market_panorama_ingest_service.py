"""Market panorama daily table writer (breadth, 11 buckets, SW L1 industries)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

BUCKETS = tuple("跌停 >-7% -5~-7% -3~-5% -1~-3% 0~-1% 0~1% 1~3% 3~5% >5% 涨停".split())
_CUTS = (-9.5, -7, -5, -3, -1, 0, 1, 3, 5, 9.5)
_PRED_LIST = (
    f"q.pct_chg <= {_CUTS[0]}",
    *(
        f"q.pct_chg {'>' if i == 0 else '>='} {_CUTS[i]} AND q.pct_chg < {_CUTS[i + 1]}"
        for i in range(len(_CUTS) - 1)
    ),
    f"q.pct_chg >= {_CUTS[-1]}",
)
_BUCKET_SQL = ", ".join(f"count(*) FILTER (WHERE {p}) AS b{i}" for i, p in enumerate(_PRED_LIST))
_BREADTH_COLS = (
    "trade_date up_count down_count flat_count limit_up_count "
    "limit_down_count median_pct mean_pct amount"
).split()
_I_COLS = (
    "trade_date industry_code industry_name pct_chg up_count down_count "
    "flat_count limit_up_count amount breadth"
).split()
_LU = (
    "CASE WHEN count(l.stock_id) = 0 THEN NULL ELSE "
    "count(*) FILTER (WHERE l.up_limit IS NOT NULL AND q.close >= l.up_limit - 0.005) END"
)
_LD = (
    "CASE WHEN count(l.stock_id) = 0 THEN NULL ELSE "
    "count(*) FILTER (WHERE l.down_limit IS NOT NULL AND q.close <= l.down_limit + 0.005) END"
)
_B_SET = ", ".join(f"{c} = EXCLUDED.{c}" for c in (*_BREADTH_COLS[1:], "source"))
_I_SET = ", ".join(f"{c} = EXCLUDED.{c}" for c in (*_I_COLS[2:], "source"))

_BREADTH_SQL = text(
    "SELECT q.trade_date, count(*) FILTER (WHERE q.pct_chg >= 1) AS up_count, "
    "count(*) FILTER (WHERE q.pct_chg < 0) AS down_count, "
    "count(*) FILTER (WHERE q.pct_chg >= 0 AND q.pct_chg < 1) AS flat_count, "
    f"{_LU} AS limit_up_count, {_LD} AS limit_down_count, "
    "percentile_cont(0.5) WITHIN GROUP (ORDER BY q.pct_chg) AS median_pct, "
    f"avg(q.pct_chg) AS mean_pct, sum(q.amount) AS amount, {_BUCKET_SQL} FROM daily_quotes q "
    "LEFT JOIN stock_price_limits l ON l.trade_date = q.trade_date AND l.stock_id = q.stock_id "
    "WHERE q.trade_date BETWEEN :start AND :end AND q.pct_chg IS NOT NULL "
    "GROUP BY q.trade_date ORDER BY q.trade_date"
)
_INDUSTRY_SQL = text(
    "WITH stock_l1 AS (SELECT m.symbol, min(c1.industry_code) AS code, "
    "min(c1.industry_name) AS name FROM sw_industry_members m "
    "JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3 "
    "JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2 "
    "JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code AND c1.level = 1 "
    "GROUP BY m.symbol) SELECT q.trade_date, sl.code AS industry_code, sl.name AS industry_name, "
    "avg(q.pct_chg) AS pct_chg, count(*) FILTER (WHERE q.pct_chg >= 1) AS up_count, "
    "count(*) FILTER (WHERE q.pct_chg < 0) AS down_count, "
    "count(*) FILTER (WHERE q.pct_chg >= 0 AND q.pct_chg < 1) AS flat_count, "
    f"{_LU} AS limit_up_count, sum(q.amount) AS amount, CASE WHEN count(*) = 0 THEN NULL ELSE "
    "count(*) FILTER (WHERE q.pct_chg >= 1)::float / count(*) END AS breadth FROM daily_quotes q "
    "JOIN stocks s ON s.id = q.stock_id JOIN stock_l1 sl ON sl.symbol = s.symbol "
    "LEFT JOIN stock_price_limits l ON l.trade_date = q.trade_date AND l.stock_id = q.stock_id "
    "WHERE q.trade_date BETWEEN :start AND :end AND q.pct_chg IS NOT NULL "
    "GROUP BY q.trade_date, sl.code, sl.name ORDER BY q.trade_date, sl.code"
)
_UPSERT_BREADTH = text(
    f"INSERT INTO market_breadth_daily ({', '.join(_BREADTH_COLS)}, source) "
    f"VALUES ({', '.join(':' + c for c in _BREADTH_COLS)}, :source) "
    f"ON CONFLICT ON CONSTRAINT uq_market_breadth_daily_date "
    f"DO UPDATE SET {_B_SET}, observed_at = now()"
)
_UPSERT_BUCKET = text(
    "INSERT INTO market_breadth_bucket_daily (trade_date, bucket, count) "
    "VALUES (:trade_date, :bucket, :count) "
    "ON CONFLICT ON CONSTRAINT uq_market_breadth_bucket_daily_date_bucket "
    "DO UPDATE SET count = EXCLUDED.count"
)
_UPSERT_INDUSTRY = text(
    f"INSERT INTO market_industry_daily ({', '.join(_I_COLS)}, attribution, source) "
    f"VALUES ({', '.join(':' + c for c in _I_COLS)}, 'current_sw_snapshot', :source) "
    f"ON CONFLICT ON CONSTRAINT uq_market_industry_daily_date_code "
    f"DO UPDATE SET {_I_SET}, attribution = 'current_sw_snapshot', observed_at = now()"
)


async def compute_breadth_rows(db: AsyncSession, start: date, end: date) -> list[Any]:
    return list((await db.execute(_BREADTH_SQL, {"start": start, "end": end})).mappings().all())


async def compute_industry_rows(db: AsyncSession, start: date, end: date) -> list[Any]:
    return list((await db.execute(_INDUSTRY_SQL, {"start": start, "end": end})).mappings().all())


async def upsert_rows(
    db: AsyncSession, breadth_rows: list[Any], industry_rows: list[Any], *, source: str
) -> None:
    for row in breadth_rows:
        d = dict(row)
        await db.execute(
            _UPSERT_BREADTH, {**{k: d.get(k) for k in _BREADTH_COLS}, "source": source}
        )
        for i, b in enumerate(BUCKETS):
            p = {"trade_date": d["trade_date"], "bucket": b, "count": int(d[f"b{i}"] or 0)}
            await db.execute(_UPSERT_BUCKET, p)
    for row in industry_rows:
        await db.execute(_UPSERT_INDUSTRY, {**dict(row), "source": source})


async def refresh_day(
    db: AsyncSession, day: date, *, source: str = "local_calc"
) -> tuple[int, int]:
    b, i = await compute_breadth_rows(db, day, day), await compute_industry_rows(db, day, day)
    await upsert_rows(db, b, i, source=source)
    return len(b), len(i)
