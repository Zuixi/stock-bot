"""Stock repository: CRUD + filtering — all symbol lookups require exchange."""

from __future__ import annotations

from typing import cast

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.models.stock import Stock, StockHistory
from app.repositories._pg import DB, get_by_pk_fn, scalar_opt, scalars_all
from app.schemas.stock import StockListParams

_STOCK_COLS = (
    "exchange symbol name area industry full_name enname cnspell market curr_type "
    "list_status list_date delist_date is_hs act_name act_ent_type category "
    "csrc_code csrc_desc province status detail asof"
).split()
_TS_SUFFIX = {"Shanghai_Stocks": ".SH", "Shenzen_Stocks": ".SZ", "Beijing_Stocks": ".BJ"}

get_stock_by_id = get_by_pk_fn(Stock)


async def list_stocks(
    db: DB, params: StockListParams, offset: int, limit: int
) -> tuple[list[Stock], int]:
    kw = f"%{params.keyword}%" if params.keyword else ""
    conds = [
        c
        for c in (
            Stock.exchange == params.exchange if params.exchange else None,
            Stock.category == params.category if params.category else None,
            or_(Stock.symbol.ilike(kw), Stock.name.ilike(kw)) if kw else None,
        )
        if c is not None
    ]
    total = (await db.execute(select(func.count()).select_from(Stock).where(*conds))).scalar_one()
    return await scalars_all(db, select(Stock).where(*conds).offset(offset).limit(limit)), total


async def get_stock_by_symbol(db: DB, exchange: str, symbol: str) -> Stock | None:
    q = select(Stock).where(Stock.exchange == exchange, Stock.symbol == symbol)
    return cast(Stock | None, await scalar_opt(db, q))


async def list_exchanges(db: DB) -> list[str]:
    return await scalars_all(db, select(Stock.exchange).distinct())


async def list_all_stocks(db: DB) -> list[Stock]:
    return await scalars_all(db, select(Stock).order_by(Stock.id))


async def list_categories(db: DB, exchange: str | None = None) -> list[tuple[str, str, int]]:
    q = select(Stock.exchange, Stock.category, func.count().label("c"))
    q = q.group_by(Stock.exchange, Stock.category).order_by(Stock.exchange, Stock.category)
    rows = await db.execute(q.where(Stock.exchange == exchange) if exchange else q)
    return [(cast(str, r.exchange), cast(str, r.category), cast(int, r.c)) for r in rows]


async def upsert_stock(db: DB, stock: Stock) -> Stock:
    vals = {c: getattr(stock, c) for c in _STOCK_COLS}
    smap = {k: v for k, v in vals.items() if k not in ("exchange", "symbol")}
    q = (
        insert(Stock)
        .values(**vals)
        .on_conflict_do_update(constraint="uq_stocks_exchange_symbol", set_=smap)
    )
    res = await db.execute(q.returning(Stock))
    await db.flush()
    return res.fetchone()[0]  # type: ignore[index, no-any-return]


async def insert_stock_history(db: DB, record: StockHistory) -> None:
    db.add(record)
    await db.flush()


async def build_ts_code_to_stock_id(db: DB) -> dict[str, int]:
    res = await db.execute(select(Stock.id, Stock.exchange, Stock.symbol))
    return {f"{r.symbol}{_TS_SUFFIX.get(r.exchange, '')}": r.id for r in res}  # type: ignore[misc]
