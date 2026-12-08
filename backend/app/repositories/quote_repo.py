"""Quote repository: kline, latest quote, and bulk upsert/update queries."""

from __future__ import annotations

from datetime import date
from typing import cast

from sqlalchemy import Integer, Numeric, Table, Values, column, desc, func, select, text, update

from app.models.quote import DailyQuote
from app.repositories import _pg

DB = _pg.DB
DQ = DailyQuote
_QCOLS = (
    "stock_id trade_date open high low close pre_close pct_chg volume amount adj_factor source"
).split()
_ADJ_EX = lambda e: {"adj_factor": func.coalesce(e.adj_factor, DQ.__table__.c.adj_factor)}  # noqa: E731

get_kline = _pg.series_by_fn(DQ, DQ.stock_id, DQ.trade_date)
get_latest_quote = _pg.latest_by_fn(DQ, DQ.stock_id, DQ.trade_date)
trade_date_exists = _pg.date_exists_fn(DQ.trade_date)
upsert_quotes = _pg.upsert_orm_fn(DQ, _QCOLS, "uq_daily_quotes_stock_date", _QCOLS[2:10], _ADJ_EX)


async def get_trade_date_bounds_for_stocks(
    db: DB, stock_ids: list[int], start_date: date, end_date: date
) -> dict[int, tuple[date, date, int]]:
    if not stock_ids:
        return {}
    q = (
        select(
            DQ.stock_id,
            func.min(DQ.trade_date).label("lo"),
            func.max(DQ.trade_date).label("hi"),
            func.count().label("n"),
        )
        .where(DQ.stock_id.in_(stock_ids), DQ.trade_date.between(start_date, end_date))
        .group_by(DQ.stock_id)
    )
    return {
        r.stock_id: (r.lo, r.hi, int(r.n)) for r in (await db.execute(q)).all() if r.lo and r.hi
    }


async def update_pct_chg_for_date(
    db: DB, trade_date: date, rows: list[tuple[int, float | None, float | None]]
) -> int:
    if not rows:
        return 0
    tbl = cast(Table, DQ.__table__)
    v = Values(
        column("stock_id", Integer),
        column("pre_close", Numeric(12, 4)),
        column("pct_chg", Numeric(8, 4)),
        name="v",
    ).data(rows)
    q = update(tbl).where(tbl.c.stock_id == v.c.stock_id, tbl.c.trade_date == trade_date)
    return await _pg.exec_rowcount(db, q.values(pre_close=v.c.pre_close, pct_chg=v.c.pct_chg))


async def latest_adj_factor_present(db: DB, stock_id: int) -> bool:
    q = select(DQ.adj_factor).where(DQ.stock_id == stock_id).order_by(desc(DQ.trade_date)).limit(1)
    return (await _pg.scalar_opt(db, q)) is not None


async def list_missing_adj_factor_pairs(db: DB, start: date, end: date) -> list[tuple[int, date]]:
    ever = select(DQ.stock_id).where(DQ.adj_factor.is_not(None)).distinct()
    q = select(DQ.stock_id, DQ.trade_date).where(
        DQ.trade_date >= start, DQ.trade_date <= end, DQ.adj_factor.is_(None), DQ.stock_id.in_(ever)
    )
    return [
        (int(s), d) for s, d in (await db.execute(q.order_by(DQ.stock_id, DQ.trade_date))).all()
    ]


async def list_missing_adj_factor_dates_for_stocks(
    db: DB, stock_ids: list[int]
) -> list[tuple[int, date]]:
    if not stock_ids:
        return []
    q = select(DQ.stock_id, DQ.trade_date).where(
        DQ.stock_id.in_(stock_ids), DQ.adj_factor.is_(None)
    )
    return [
        (int(s), d) for s, d in (await db.execute(q.order_by(DQ.stock_id, DQ.trade_date))).all()
    ]


async def update_adj_factors(db: DB, stock_id: int, factors: list[tuple[date, float]]) -> int:
    if not factors:
        return 0
    vals = ", ".join(f"({stock_id}, '{d.isoformat()}'::date, {f})" for d, f in factors)
    sql = text(
        f"UPDATE daily_quotes AS dq SET adj_factor = v.adj_factor "
        f"FROM (VALUES {vals}) AS v(stock_id, trade_date, adj_factor) "
        "WHERE dq.stock_id = v.stock_id AND dq.trade_date = v.trade_date"
    )
    return await _pg.exec_rowcount(db, sql)
