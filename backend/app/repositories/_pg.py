"""Shared PostgreSQL upsert and query helpers for repositories."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator, Sequence
from datetime import date
from typing import Any, TypeVar, cast

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

DB = AsyncSession
UPSERT_CHUNK = 500
RowT = TypeVar("RowT")
ModelT = TypeVar("ModelT")


def chunk_rows(rows: Sequence[RowT], size: int = UPSERT_CHUNK) -> Iterator[list[RowT]]:
    if size <= 0:
        raise ValueError(f"chunk size must be positive, got {size}")
    for i in range(0, len(rows), size):
        yield list(rows[i : i + size])


def orm_dicts(objs: Sequence[Any], cols: Sequence[str] | str) -> list[dict[str, Any]]:
    cs = cols.split() if isinstance(cols, str) else cols
    return [{c: getattr(o, c) for c in cs} for o in objs]


async def _exec(db: DB, stmt: Any, params: dict[str, Any] | None = None) -> Any:
    return await db.execute(stmt, params) if params is not None else await db.execute(stmt)


async def scalars_all(db: DB, stmt: Any, params: dict[str, Any] | None = None) -> list[Any]:
    r = await _exec(db, stmt, params)
    return list(r.scalars().all()) if hasattr(r, "scalars") else [x[0] for x in r.all()]


async def scalar_opt(db: DB, stmt: Any, params: dict[str, Any] | None = None) -> Any:
    return (await _exec(db, stmt, params)).scalar_one_or_none()


async def mappings_all(db: DB, stmt: Any, params: dict[str, Any] | None = None) -> list[Any]:
    r = await _exec(db, stmt, params)
    return (
        [dict(x) for x in r.mappings().all()]
        if hasattr(r, "mappings")
        else [dict(x) for x in r.all()]
    )


async def agg_date(db: DB, fn: Any, col: Any, *conds: Any) -> date | None:
    q = select(fn(col)).where(*conds) if conds else select(fn(col))
    return cast(date | None, await scalar_opt(db, q))


async def date_series(
    db: DB,
    model: type[ModelT],
    dcol: Any,
    *conds: Any,
    start: date | None = None,
    end: date | None = None,
) -> list[ModelT]:
    q = select(model).where(*conds).order_by(dcol)
    if start:
        q = q.where(dcol >= start)
    if end:
        q = q.where(dcol <= end)
    return await scalars_all(db, q)


async def latest_row(db: DB, model: type[ModelT], dcol: Any, *conds: Any) -> ModelT | None:
    return cast(
        ModelT | None,
        await scalar_opt(db, select(model).where(*conds).order_by(dcol.desc()).limit(1)),
    )


async def recent_dates_upto(db: DB, dcol: Any, as_of: date, limit: int) -> list[date]:
    q = select(dcol).where(dcol <= as_of).group_by(dcol).order_by(dcol.desc()).limit(limit)
    return sorted(await scalars_all(db, q))


async def exec_rowcount(
    db: DB, stmt: Any, params: dict[str, Any] | None = None, *, flush: bool = True
) -> int:
    res = await _exec(db, stmt, params)
    if flush:
        await db.flush()
    return int(cast("CursorResult[Any]", res).rowcount or 0)


async def missing_dates_for(db: DB, date_col: Any, dates: list[date]) -> list[date]:
    if not dates:
        return []
    q = select(date_col).where(date_col.in_(dates)).group_by(date_col)
    present = set(await scalars_all(db, q))
    return [d for d in dates if d not in present]


async def pg_upsert(
    db: DB,
    model: type[Any],
    rows: Sequence[dict[str, Any]],
    *,
    constraint: str | None = None,
    index_elements: Sequence[str] | None = None,
    index_where: Any = None,
    update_cols: Sequence[str] | str | None = None,
    extra_set: dict[str, Any] | Callable[[Any], dict[str, Any]] | None = None,
    where: Any = None,
    chunk_size: int | None = None,
    flush: bool = True,
) -> int:
    if not rows:
        return 0
    tgt: dict[str, Any] = {}
    if constraint is not None:
        tgt["constraint"] = constraint
    if index_elements is not None:
        tgt["index_elements"] = list(index_elements)
    if index_where is not None:
        tgt["index_where"] = index_where
    ucols = update_cols.split() if isinstance(update_cols, str) else update_cols
    total = 0
    for batch in chunk_rows(rows, chunk_size) if chunk_size else [list(rows)]:
        # Normalize heterogeneous dict keys in multi-row INSERT to avoid SQLAlchemy 2.0 CompileError
        all_keys = list(dict.fromkeys(k for r in batch for k in r))
        if any(len(r) != len(all_keys) for r in batch):
            batch = [{k: r.get(k) for k in all_keys} for r in batch]
        ins = pg_insert(model)
        stmt = ins.values(batch)
        if ucols is not None or extra_set is not None:
            smap: dict[str, Any] = {c: getattr(ins.excluded, c) for c in (ucols or ())}
            if extra_set is not None:
                smap.update(extra_set(ins.excluded) if callable(extra_set) else extra_set)
            kw = {"where": where} if where is not None else {}
            stmt = stmt.on_conflict_do_update(**tgt, set_=smap, **kw)
        else:
            stmt = stmt.on_conflict_do_nothing(**tgt)
        total += int(cast("CursorResult[Any]", await db.execute(stmt)).rowcount or 0)
    if flush:
        await db.flush()
    return total


def agg_date_fn(fn: Any, col: Any, *conds: Any) -> Callable[[DB], Awaitable[date | None]]:
    return lambda db: agg_date(db, fn, col, *conds)


def recent_fn(model: type[ModelT], col: Any) -> Callable[[DB, int], Awaitable[list[ModelT]]]:
    async def _f(db: DB, days: int) -> list[ModelT]:
        return list(
            reversed(await scalars_all(db, select(model).order_by(col.desc()).limit(max(days, 0))))
        )

    return _f


def series_by_fn(model: type[ModelT], kcol: Any, dcol: Any) -> Any:
    def _f(
        db: DB,
        key: Any,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> Awaitable[list[ModelT]]:
        return date_series(db, model, dcol, kcol == key, start=start_date, end=end_date)

    return _f


def latest_by_fn(
    model: type[ModelT], kcol: Any, dcol: Any
) -> Callable[[DB, Any], Awaitable[ModelT | None]]:
    return lambda db, key: latest_row(db, model, dcol, kcol == key)


def date_exists_fn(dcol: Any) -> Callable[[DB, date], Awaitable[bool]]:
    async def _f(db: DB, td: date) -> bool:
        return (await db.execute(select(exists().where(dcol == td)))).scalar() is True

    return _f


def get_by_pk_fn(model: type[ModelT]) -> Callable[[DB, Any], Awaitable[ModelT | None]]:
    return lambda db, pk: db.get(model, pk)


def missing_dates_fn(col: Any) -> Callable[[DB, list[date]], Awaitable[list[date]]]:
    return lambda db, dates: missing_dates_for(db, col, dates)


def upsert_orm_fn(
    model: type[Any], cols: Sequence[str], uq: str, ucols: Sequence[str], extra: Any = None
) -> Callable[[DB, list[Any]], Awaitable[int]]:
    return lambda db, objs: pg_upsert(
        db, model, orm_dicts(objs, cols), constraint=uq, update_cols=ucols, extra_set=extra
    )
