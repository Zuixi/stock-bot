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
from app.models.stock import Stock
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
    """季度覆盖对账：`{季末: 行数}` + 最新季末。"""
    m = IndustryMetric
    rows = (await db.execute(select(m.period, m.id).where(m.metric_key == _KEY))).all()
    per_q: dict[date, int] = {}
    for p, _ in rows:
        per_q[p] = per_q.get(p, 0) + 1
    return {"per_quarter": dict(sorted(per_q.items())), "rows": len(rows)}


_HOLDINGS_CALIBER_NOTE = (
    "香港中央结算有限公司（CCASS 名义持有人汇总账户 · 陆股通季度持仓，季末后第 5 个北向交易日披露）"
)


async def get_northbound_holdings_snapshot(db: AsyncSession, *, limit: int = 10) -> dict[str, Any]:
    """全市场「香港中央结算有限公司（陆股通）季度持仓」只读快照（取最新已落库季末）。

    遵循 Ruling 19：明确标注名义持有人汇总账户（陆股通持仓）；缺数据时返回空集合。
    """
    periods_res = await db.execute(
        select(IndustryMetric.period, func.max(IndustryMetric.published_at))
        .where(IndustryMetric.metric_key == "northbound_holding_quarterly")
        .group_by(IndustryMetric.period)
        .order_by(IndustryMetric.period.desc())
        .limit(2)
    )
    period_rows = periods_res.all()
    if not period_rows:
        return {
            "as_of": None,
            "published_at": None,
            "caliber_note": _HOLDINGS_CALIBER_NOTE,
            "total_stocks": 0,
            "top_holdings": [],
            "top_industries": [],
        }

    latest_period, published_at = period_rows[0]
    prev_period = period_rows[1][0] if len(period_rows) > 1 else None

    prev_map: dict[int, float] = {}
    if prev_period is not None:
        prev_q = await db.execute(
            select(IndustryMetric.stock_id, IndustryMetric.value).where(
                IndustryMetric.metric_key == "northbound_holding_quarterly",
                IndustryMetric.period == prev_period,
                IndustryMetric.stock_id.is_not(None),
            )
        )
        for sid, val in prev_q.all():
            if sid is not None and val is not None:
                prev_map[int(sid)] = float(val)

    cur_q = await db.execute(
        select(
            IndustryMetric.stock_id,
            IndustryMetric.value,
            IndustryMetric.extra,
            Stock.symbol,
            Stock.name,
            Stock.industry,
        )
        .outerjoin(Stock, Stock.id == IndustryMetric.stock_id)
        .where(
            IndustryMetric.metric_key == "northbound_holding_quarterly",
            IndustryMetric.period == latest_period,
        )
    )
    cur_rows = cur_q.all()

    # 拉取全市场最新交易日收盘价以估算持仓市值（亿元），缺日或无行情时仅展示万股与持股比
    latest_quote_date = (
        await db.execute(text("SELECT MAX(trade_date) FROM daily_quotes"))
    ).scalar_one_or_none()
    close_map: dict[int, float] = {}
    if latest_quote_date is not None:
        q_rows = (
            await db.execute(
                text(
                    "SELECT stock_id, close FROM daily_quotes "
                    "WHERE trade_date = :d AND close IS NOT NULL"
                ),
                {"d": latest_quote_date},
            )
        ).all()
        close_map = {int(sid): float(c) for sid, c in q_rows}

    records: list[dict[str, Any]] = []
    industry_agg: dict[str, dict[str, Any]] = {}
    for sid, val, extra, symbol, stock_name, industry in cur_rows:
        if val is None:
            continue
        vol_wan = float(val)
        meta = extra if isinstance(extra, dict) else {}
        ts_code = str(meta.get("ts_code") or symbol or "")
        name = str(stock_name or meta.get("name") or ts_code)
        ratio_raw = meta.get("ratio_pct")
        ratio_pct = float(ratio_raw) if ratio_raw is not None else None
        ind_name = str(industry or "其他")

        close = close_map.get(int(sid)) if sid is not None else None
        mv_yi = round(vol_wan * 1e4 * close / 1e8, 2) if close is not None else None

        prev_vol = prev_map.get(int(sid)) if sid is not None else None
        qoq_pct = (
            round((vol_wan - prev_vol) / prev_vol * 100, 2)
            if (prev_vol is not None and prev_vol > 0)
            else None
        )

        records.append(
            {
                "symbol": str(symbol or ts_code.split(".")[0]),
                "ts_code": ts_code,
                "name": name,
                "industry": ind_name,
                "shares_wan": round(vol_wan, 2),
                "ratio_pct": round(ratio_pct, 2) if ratio_pct is not None else None,
                "market_value_yi": mv_yi,
                "qoq_pct": qoq_pct,
            }
        )

        agg = industry_agg.setdefault(
            ind_name,
            {"industry": ind_name, "stock_count": 0, "market_value_yi": 0.0, "has_mv": False},
        )
        agg["stock_count"] += 1
        if mv_yi is not None:
            agg["market_value_yi"] = round(agg["market_value_yi"] + mv_yi, 2)
            agg["has_mv"] = True

    records.sort(
        key=lambda r: (
            r["market_value_yi"] if r["market_value_yi"] is not None else -1.0,
            r["ratio_pct"] if r["ratio_pct"] is not None else -1.0,
            r["shares_wan"],
        ),
        reverse=True,
    )
    industries_list = [
        {
            "industry": v["industry"],
            "stock_count": v["stock_count"],
            "market_value_yi": v["market_value_yi"] if v["has_mv"] else None,
        }
        for v in industry_agg.values()
    ]
    industries_list.sort(
        key=lambda i: (
            i["market_value_yi"] if i["market_value_yi"] is not None else -1.0,
            i["stock_count"],
        ),
        reverse=True,
    )

    return {
        "as_of": latest_period.isoformat(),
        "published_at": published_at.isoformat() if published_at is not None else None,
        "caliber_note": _HOLDINGS_CALIBER_NOTE,
        "total_stocks": len(records),
        "top_holdings": records[:limit],
        "top_industries": industries_list[:8],
    }
