"""Regulatory anomaly radar read-only repository."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date
from typing import Any, cast

from sqlalchemy import bindparam, text
from sqlalchemy.engine import RowMapping

from app.models.quote import DailyQuote
from app.repositories import _pg

DB = _pg.DB
_QBASE = (
    "SELECT q.stock_id, s.symbol, s.name, s.market, s.exchange, q.trade_date, q.close, q.pre_close "
    "FROM daily_quotes q JOIN stocks s ON s.id = q.stock_id "
    "WHERE q.trade_date BETWEEN :start AND :end"
)
_TURNOVER_HITS_SQL = """
WITH days AS (
  SELECT trade_date, row_number() OVER (ORDER BY trade_date DESC) AS rn FROM (
    SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date <= :as_of
    ORDER BY trade_date DESC LIMIT 9) recent
), db AS (
  SELECT b.stock_id, b.turnover_rate, d.rn FROM daily_basic_indicators b
  JOIN days d ON d.trade_date = b.trade_date WHERE b.turnover_rate IS NOT NULL
), agg AS (
  SELECT stock_id, count(*) FILTER (WHERE rn <= 3) AS n3,
    count(*) FILTER (WHERE rn BETWEEN 4 AND 8) AS n5,
    sum(turnover_rate) FILTER (WHERE rn <= 3) AS sum3,
    sum(turnover_rate) FILTER (WHERE rn BETWEEN 4 AND 8) AS sum5
  FROM db GROUP BY stock_id
)
SELECT s.symbol, s.name, s.market, s.exchange, q.close, q.pre_close, a.sum3, a.sum5,
  a.sum3 / 3.0 AS avg3, a.sum5 / 5.0 AS avg5, (a.sum3 / 3.0) / NULLIF(a.sum5 / 5.0, 0) AS ratio
FROM agg a JOIN stocks s ON s.id = a.stock_id
JOIN daily_quotes q ON q.stock_id = a.stock_id AND q.trade_date = :as_of
WHERE a.n3 = 3 AND a.n5 = 5 AND a.sum5 > 0
  AND (a.sum3 / 3.0) >= 30.0 * (a.sum5 / 5.0) AND a.sum3 >= 20.0
ORDER BY ratio DESC, s.symbol"""


async def list_market_days(db: DB, as_of: date, limit: int) -> list[date]:
    return await _pg.recent_dates_upto(db, DailyQuote.trade_date, as_of, limit)


async def load_quotes(
    db: DB, start: date, end: date, stock_ids: list[int] | None = None
) -> list[dict[str, Any]]:
    if stock_ids is not None and not stock_ids:
        return []
    p: dict[str, Any] = {"start": start, "end": end}
    extra = " AND q.stock_id IN :stock_ids" if stock_ids is not None else ""
    stmt = text(f"{_QBASE}{extra} ORDER BY q.stock_id, q.trade_date")
    if stock_ids is not None:
        p["stock_ids"] = stock_ids
        stmt = stmt.bindparams(bindparam("stock_ids", expanding=True))
    return await _pg.mappings_all(db, stmt, p)


async def stream_quotes(db: DB, start: date, end: date) -> AsyncIterator[RowMapping]:
    stmt = text(f"{_QBASE} ORDER BY q.stock_id, q.trade_date").execution_options(
        max_row_buffer=5000
    )
    async for row in (await db.stream(stmt, {"start": start, "end": end})).mappings():
        yield row


async def load_index_pct(
    db: DB, codes: list[str], start: date, end: date
) -> dict[str, dict[date, float]]:
    if not codes:
        return {}
    stmt = text(
        "WITH idx AS (SELECT ts_code, trade_date, close, "
        "lag(close) OVER (PARTITION BY ts_code ORDER BY trade_date) AS prev_close "
        "FROM index_dailies WHERE ts_code IN :codes AND trade_date BETWEEN :start AND :end) "
        "SELECT ts_code, trade_date, close, prev_close FROM idx "
        "WHERE prev_close IS NOT NULL AND prev_close > 0"
    ).bindparams(bindparam("codes", expanding=True))
    out: dict[str, dict[date, float]] = {}
    for r in await _pg.mappings_all(db, stmt, {"codes": codes, "start": start, "end": end}):
        pct = (float(r["close"]) / float(r["prev_close"]) - 1.0) * 100.0
        out.setdefault(str(r["ts_code"]), {})[r["trade_date"]] = pct
    return out


async def oldest_recent_trade_day(db: DB, limit: int) -> date | None:
    sql = text(
        "SELECT trade_date FROM (SELECT DISTINCT trade_date FROM daily_quotes "
        "ORDER BY trade_date DESC LIMIT :limit) recent ORDER BY trade_date ASC LIMIT 1"
    )
    return cast(date | None, await _pg.scalar_opt(db, sql, {"limit": limit}))


async def load_price_limits(db: DB, as_of: date) -> dict[int, dict[str, float]]:
    sql = text(
        "SELECT l.stock_id, l.pre_close, l.up_limit, l.down_limit, q.close "
        "FROM stock_price_limits l JOIN daily_quotes q "
        "ON q.stock_id = l.stock_id AND q.trade_date = l.trade_date WHERE l.trade_date = :as_of"
    )
    ks = ("pre_close", "up_limit", "down_limit", "close")
    rows = await _pg.mappings_all(db, sql, {"as_of": as_of})
    return {int(r["stock_id"]): {k: float(r[k] or 0.0) for k in ks} for r in rows}


async def turnover_data_as_of(db: DB, as_of: date) -> date | None:
    sql = text("SELECT max(trade_date) FROM daily_basic_indicators WHERE trade_date <= :as_of")
    return cast(date | None, await _pg.scalar_opt(db, sql, {"as_of": as_of}))


async def load_turnover_only_hits(db: DB, as_of: date) -> list[dict[str, Any]]:
    return await _pg.mappings_all(db, text(_TURNOVER_HITS_SQL), {"as_of": as_of})


async def load_limit_up_facts(db: DB, as_of: date) -> dict[int, dict[str, Any]]:
    sql = text(
        "SELECT stock_id, streak, prev_is_lu, days_span, boards_in_window "
        "FROM market_limit_up_stock_daily WHERE trade_date = :as_of"
    )
    ni = lambda v: None if v is None else int(v)  # noqa: E731
    return {
        int(r["stock_id"]): {
            "streak": ni(r["streak"]),
            "prev_is_lu": bool(r["prev_is_lu"]),
            "days_span": ni(r["days_span"]),
            "boards_in_window": ni(r["boards_in_window"]),
        }
        for r in await _pg.mappings_all(db, sql, {"as_of": as_of})
    }
