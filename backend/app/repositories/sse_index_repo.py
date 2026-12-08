"""SSE index snapshot repository: bulk upsert, latest, intraday, and daily summary."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select

from app.models.sse_index_snapshot import SseIndexSnapshot
from app.repositories._pg import DB, pg_upsert, scalars_all

S = SseIndexSnapshot
_SSE_UPD = "name prev_close open high low last chg_rate"


async def bulk_upsert_snapshots(db: DB, rows: list[dict[str, Any]]) -> int:
    return await pg_upsert(
        db, S, rows, constraint="uq_sse_snapshots_code_time", update_cols=_SSE_UPD
    )


async def get_latest_snapshots(db: DB, codes: list[str] | None = None) -> list[S]:
    sub = select(S.code, func.max(S.collect_time).label("mt"))
    lat = (sub.where(S.code.in_(codes)) if codes else sub).group_by(S.code).subquery()
    return await scalars_all(
        db, select(S).join(lat, (S.code == lat.c.code) & (S.collect_time == lat.c.mt))
    )


async def get_intraday_by_date(db: DB, code: str, trade_date: date) -> list[S]:
    q = select(S).where(S.code == code, S.trade_date == trade_date).order_by(S.collect_time)
    return await scalars_all(db, q)


async def get_daily_summary(
    db: DB,
    codes: list[str] | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[S]:
    sub = select(S.code, S.trade_date, func.max(S.collect_time).label("mt"))
    if codes:
        sub = sub.where(S.code.in_(codes))
    if start_date:
        sub = sub.where(S.trade_date >= start_date)
    if end_date:
        sub = sub.where(S.trade_date <= end_date)
    lat = sub.group_by(S.code, S.trade_date).subquery()
    q = select(S).join(lat, (S.code == lat.c.code) & (S.collect_time == lat.c.mt))
    return await scalars_all(db, q.order_by(S.trade_date.desc()))
