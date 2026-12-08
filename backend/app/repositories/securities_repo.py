"""Securities (ETF / convertible-bond) daily repository."""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, select

from app.models.securities import CbDaily, FundEtfDaily
from app.repositories._pg import DB, pg_upsert, scalars_all

SECURITIES_CONFLICT_COLS = ("ts_code", "trade_date")
_OHLCV_COLS = "open high low close pre_close volume amount"


async def upsert_fund_etf_daily(db: DB, rows: list[dict[str, Any]]) -> int:
    return await pg_upsert(
        db,
        FundEtfDaily,
        rows,
        constraint="uq_fund_etf_daily_code_date",
        update_cols=_OHLCV_COLS,
        flush=False,
    )


async def upsert_cb_daily(db: DB, rows: list[dict[str, Any]]) -> int:
    return await pg_upsert(
        db, CbDaily, rows, constraint="uq_cb_daily_code_date", update_cols=_OHLCV_COLS, flush=False
    )


async def get_daily_series(db: DB, model: type[Any], ts_code: str, limit: int = 90) -> list[Any]:
    q = select(model).where(model.ts_code == ts_code).order_by(desc(model.trade_date)).limit(limit)
    return list(reversed(await scalars_all(db, q)))
