"""Index daily repository: kline, latest snapshot, and bulk upsert."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select

from app.models.index_daily import IndexDaily
from app.models.quote import DailyQuote
from app.repositories import _pg

DB = _pg.DB
ID = IndexDaily
_IDX_COLS = "ts_code trade_date open high low close pre_close volume amount".split()

get_kline = _pg.series_by_fn(ID, ID.ts_code, ID.trade_date)
get_latest_single = _pg.latest_by_fn(ID, ID.ts_code, ID.trade_date)
upsert_index_dailies = _pg.upsert_orm_fn(ID, _IDX_COLS, "uq_index_dailies_code_date", _IDX_COLS[2:])


async def get_latest(db: DB, ts_codes: list[str]) -> list[ID]:
    if not ts_codes:
        return []
    s = select(ID.ts_code, func.max(ID.trade_date).label("md")).where(ID.ts_code.in_(ts_codes))
    sub = s.group_by(ID.ts_code).subquery()
    q = select(ID).join(sub, (ID.ts_code == sub.c.ts_code) & (ID.trade_date == sub.c.md))
    return await _pg.scalars_all(db, q)


async def max_trade_date_by_code(db: DB, ts_codes: list[str]) -> dict[str, date]:
    if not ts_codes:
        return {}
    q = (
        select(ID.ts_code, func.max(ID.trade_date))
        .where(ID.ts_code.in_(ts_codes))
        .group_by(ID.ts_code)
    )
    return {str(c): d for c, d in (await db.execute(q)).all() if d is not None}


async def list_recent_quote_days(db: DB, as_of: date, limit: int) -> list[date]:
    return await _pg.recent_dates_upto(db, DailyQuote.trade_date, as_of, limit)


async def trade_dates_by_code(
    db: DB, ts_codes: list[str], start: date, end: date
) -> dict[str, set[date]]:
    if not ts_codes:
        return {}
    q = select(ID.ts_code, ID.trade_date).where(
        ID.ts_code.in_(ts_codes), ID.trade_date.between(start, end)
    )
    out: dict[str, set[date]] = {}
    for c, d in (await db.execute(q)).all():
        out.setdefault(str(c), set()).add(d)
    return out
