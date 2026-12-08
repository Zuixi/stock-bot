"""Quarterly Stock Connect holdings (hk_hold by exchange) -> industry_metrics."""

from __future__ import annotations

import calendar
import logging
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Any

import pandas as pd
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.industry_research import IndustryMetric
from app.services import _market_common as mc
from app.services import industry_registry as reg
from app.services import market_activity_service
from app.services._market_common import Row

logger = logging.getLogger(__name__)
_CN_TZ, _EXCHANGE_OF = mc.CN_TZ, mc.MARKET_TO_EXCHANGE
HK_HOLD_ROW_CAP, MAINLAND_EXCHANGES = 4200, ("SH", "SZ")
PUBLISH_TRADING_DAYS_AFTER_QUARTER_END, PUBLISH_AT, SHARES_TO_WAN = 5, dtime(21, 0), 1e-4
_KEY = "northbound_holding_quarterly"


def quarter_end(day: date) -> date:
    for m in (12, 9, 6, 3):
        if (eom := date(day.year, m, calendar.monthrange(day.year, m)[1])) <= day:
            return eom
    return date(day.year - 1, 12, 31)


def recent_quarter_ends(today: date, count: int) -> list[date]:
    ends, cur = [], quarter_end(today)
    for _ in range(count):
        ends.append(cur)
        cur = quarter_end(cur - timedelta(days=1))
    return sorted(ends)


def publish_day(quarter_last_day: date, trading_days: list[date]) -> date:
    after = [d for d in trading_days if d > quarter_last_day]
    if len(after) < PUBLISH_TRADING_DAYS_AFTER_QUARTER_END:
        raise RuntimeError(
            f"{quarter_last_day} 之后只有 {len(after)} 个交易日"
            f"（< {PUBLISH_TRADING_DAYS_AFTER_QUARTER_END}）—— 不得猜 published_at"
        )
    return after[PUBLISH_TRADING_DAYS_AFTER_QUARTER_END - 1]


async def fetch_quarter_holdings(client: Any, quarter_last_day: date) -> dict[str, Row]:
    stamp, out = quarter_last_day.strftime("%Y%m%d"), {}
    for ex in MAINLAND_EXCHANGES:
        df = await client.fetch_hk_hold(trade_date=stamp, exchange=ex)
        if len(df) >= HK_HOLD_ROW_CAP:
            raise RuntimeError(
                f"hk_hold({stamp}, exchange={ex}) 回了 {len(df)} 行 = "
                f"上限 {HK_HOLD_ROW_CAP} ⇒ 被截断"
            )
        for row in df.itertuples():
            ts, vol = str(getattr(row, "ts_code", "")), getattr(row, "vol", None)
            if not ts or vol is None or pd.isna(vol):
                continue
            r = getattr(row, "ratio", None)
            out[ts] = {
                "vol": float(vol),
                "ratio": None if r is None else float(r),
                "name": getattr(row, "name", None),
                "exchange": ex,
            }
    return out


def holding_row(
    ts_code: str, stock_id: int, meta: Row, quarter_last_day: date, published: datetime
) -> Row:
    ex = {
        "ts_code": ts_code,
        "exchange": meta["exchange"],
        "ratio_pct": meta["ratio"],
        "name": meta["name"],
        "holder_nature": "ccass_participants_aggregate",
    }
    mv = mc.MetricValue(_KEY, round(meta["vol"] * SHARES_TO_WAN, 4), None, ex)
    return mc.metric_row(
        quarter_last_day,
        mv,
        reg.NORTHBOUND_HOLDING_SOURCE,
        "official",
        "万股",
        published,
        reg.NORTHBOUND_HOLDING_CALIBER_VERSION,
        "quarterly",
        stock_id,
    )


async def ingest_quarter(
    db: AsyncSession, quarter_last_day: date, *, client: Any = None
) -> dict[str, int]:
    if quarter_last_day != quarter_end(quarter_last_day):
        raise ValueError(f"{quarter_last_day} 不是季末日")
    holdings = await fetch_quarter_holdings(mc.tushare_client(client), quarter_last_day)
    sql = text(
        "SELECT DISTINCT trade_date FROM daily_quotes "
        "WHERE trade_date >= :a AND trade_date <= :b ORDER BY trade_date"
    )
    days = await mc.scalars(
        db, sql, {"a": quarter_last_day, "b": quarter_last_day + timedelta(days=40)}
    )
    published = datetime.combine(publish_day(quarter_last_day, days), PUBLISH_AT, tzinfo=_CN_TZ)
    by_ex = await mc.resolve_stock_ids_by_exchange(db, (c.split(".")[0] for c in holdings))
    rows, non_stock, unresolved = [], 0, 0
    for ts, meta in holdings.items():
        sym, _, mkt = ts.partition(".")
        sid = by_ex.get((exp, sym)) if (exp := _EXCHANGE_OF.get(mkt)) else None
        if sid is not None:
            rows.append(holding_row(ts, sid, meta, quarter_last_day, published))
        elif not (len(sym) == 6 and sym.isdigit()):
            non_stock += 1
        else:
            unresolved += 1
            logger.info("northbound: 股票 %s 在 stocks 里解析不到 —— 跳过", ts)
    written = await market_activity_service.upsert_metric_rows(db, rows) if rows else 0
    return {
        "holdings": len(holdings),
        "rows": written,
        "non_stock": non_stock,
        "unresolved": unresolved,
    }


async def quarter_is_ingested(
    db: AsyncSession, quarter_last_day: date, *, min_rows: int = 3000
) -> bool:
    m = IndustryMetric
    stmt = select(func.count(m.id)).where(m.metric_key == _KEY, m.period == quarter_last_day)
    return int((await db.execute(stmt)).scalar_one()) >= min_rows


async def coverage(db: AsyncSession) -> Row:
    m = IndustryMetric
    rows = (await db.execute(select(m.period, m.id).where(m.metric_key == _KEY))).all()
    per_q: dict[date, int] = {}
    for p, _ in rows:
        per_q[p] = per_q.get(p, 0) + 1
    return {"per_quarter": dict(sorted(per_q.items())), "rows": len(rows)}
