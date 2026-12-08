"""A-share market panorama read-only repository."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import desc, func, select, text

from app.models import market_data as md
from app.repositories import market_data_repo as mdr
from app.repositories._pg import DB, agg_date_fn, recent_fn, scalars_all

MBD, MBB = md.MarketBreadthDaily, md.MarketBreadthBucketDaily
MID, SM = md.MarketIndustryDaily, md.SectorMoneyflowSnapshot

_STRUCTURE_SQL = """
WITH recent AS (
  SELECT DISTINCT trade_date FROM market_industry_daily ORDER BY trade_date DESC LIMIT :days
), base AS (
  SELECT d.trade_date, d.industry_code, d.amount, d.pct_chg,
    sum(d.amount) OVER (PARTITION BY d.trade_date) AS total_amount,
    row_number() OVER (
      PARTITION BY d.trade_date ORDER BY d.amount DESC NULLS LAST, d.industry_code) AS rn
  FROM market_industry_daily d JOIN recent r ON r.trade_date = d.trade_date
)
SELECT trade_date,
  round((sum(amount) FILTER (WHERE rn <= 3) / nullif(sum(amount), 0))::numeric, 6) AS top3_share,
  round(sum(power(amount / nullif(total_amount, 0), 2))::numeric, 6) AS hhi,
  round(stddev_pop(pct_chg)::numeric, 4) AS dispersion
FROM base GROUP BY trade_date ORDER BY trade_date"""

list_breadth_days = recent_fn(MBD, MBD.trade_date)
latest_breadth_day = agg_date_fn(func.max, MBD.trade_date)
latest_industry_day = agg_date_fn(func.max, MID.trade_date)
earliest_eod_flow_day = mdr.earliest_sector_moneyflow_complete_day


async def latest_eod_flow_day(db: DB, dimension: str) -> date | None:
    return await mdr._sm_day(db, func.max, dimension, mdr.EOD_FULL_CAPTURE)


async def list_buckets(db: DB, trade_date: date) -> list[md.MarketBreadthBucketDaily]:
    return await scalars_all(db, select(MBB).where(MBB.trade_date == trade_date).order_by(MBB.id))


async def list_structure_days(db: DB, days: int) -> list[Any]:
    return list((await db.execute(text(_STRUCTURE_SQL), {"days": max(days, 0)})).mappings().all())


async def list_recent_industries(db: DB, days: int = 2) -> list[md.MarketIndustryDaily]:
    dates = select(MID.trade_date).order_by(MID.trade_date.desc()).distinct().limit(max(days, 0))
    q = select(MID).where(MID.trade_date.in_(select(dates.subquery().c.trade_date)))
    return await scalars_all(db, q.order_by(MID.trade_date, MID.industry_code))


async def list_eod_flow_rows(
    db: DB, trade_date: date, dimension: str
) -> list[md.SectorMoneyflowSnapshot]:
    q = select(SM).where(
        SM.trade_date == trade_date,
        SM.dimension == dimension,
        SM.capture_kind == mdr.EOD_FULL_CAPTURE,
    )
    return await scalars_all(db, q.order_by(desc(SM.main_net_inflow)))


_num = lambda value: None if value is None else float(value)  # noqa: E731
