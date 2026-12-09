"""Industry research repository: metric upsert/queries, reference points, signals."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from functools import partial
from typing import Any, cast

from sqlalchemy import delete, desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models import industry_research as ir
from app.repositories import _pg

DB = _pg.DB
IM = ir.IndustryMetric
IRP = ir.IndustryReferencePoint
IS = ir.IndustrySignal
IIS = ir.IndustryIngestState


def _pit(as_of: date) -> Any:
    return func.coalesce(func.date(IM.published_at), IM.period) <= as_of


async def upsert_metrics(db: DB, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    cols = frozenset(k for row in rows for k in row)
    vals = [{c: row.get(c) for c in cols} for row in rows]
    ex = lambda e: {  # noqa: E731
        "published_at": func.coalesce(e.published_at, IM.published_at),
        "caliber_version": func.coalesce(e.caliber_version, IM.caliber_version),
    }
    uq, uc = "uq_industry_metrics_key", "source_tier value unit extra"
    return await _pg.pg_upsert(
        db, IM, vals, constraint=uq, update_cols=uc, extra_set=ex, flush=False
    )


async def latest_rows_by_metric(
    db: DB, scope_keys: list[str] | None = None, as_of: date | None = None
) -> dict[str, list[IM]]:
    q = select(IM).where(IM.stock_id == 0)
    if scope_keys is not None:
        q = q.where(IM.industry_key.in_(scope_keys))
    if as_of is not None:
        q = q.where(_pit(as_of))
    keys = (IM.industry_key, IM.metric_key, IM.source, IM.freq)
    out: dict[str, list[IM]] = {}
    for row in await _pg.scalars_all(db, q.distinct(*keys).order_by(*keys, desc(IM.period))):
        out.setdefault(row.metric_key, []).append(row)
    return out


async def _metric_series(
    db: DB,
    industry_key: str,
    metric_key: str,
    limit: int = 240,
    freq: str | None = None,
    source: str | None = None,
    as_of: date | None = None,
    *,
    company: bool = False,
    period_from: date | None = None,
    period_to: date | None = None,
) -> list[IM]:
    conds: list[Any] = [
        IM.industry_key == industry_key,
        IM.stock_id > 0 if company else IM.stock_id == 0,
        IM.metric_key == metric_key,
    ]
    if period_from is not None:
        conds.append(IM.period >= period_from)
    if period_to is not None:
        conds.append(IM.period <= period_to)
    if freq:
        conds.append(IM.freq == freq)
    if source:
        conds.append(IM.source == source)
    if as_of is not None:
        conds.append(_pit(as_of))
    q = select(IM).where(*conds).order_by(desc(IM.period)).limit(limit)
    return list(reversed(await _pg.scalars_all(db, q)))


get_metric_history = _metric_series
get_metric_window = partial(_metric_series, limit=5000)
get_company_metric_history = partial(_metric_series, limit=4000, company=True)


async def latest_company_rows(db: DB, industry_key: str) -> dict[tuple[int, str], list[IM]]:
    keys = (IM.stock_id, IM.metric_key, IM.source, IM.freq)
    q = select(IM).where(IM.industry_key == industry_key, IM.stock_id > 0)
    out: dict[tuple[int, str], list[IM]] = {}
    for row in await _pg.scalars_all(db, q.distinct(*keys).order_by(*keys, desc(IM.period))):
        out.setdefault((row.stock_id, row.metric_key), []).append(row)
    return out


async def list_reference_points(db: DB, industry_key: str, metric_key: str) -> list[IRP]:
    q = select(IRP).where(IRP.industry_key == industry_key, IRP.metric_key == metric_key)
    return await _pg.scalars_all(db, q.order_by(IRP.effective_from))


async def upsert_reference_points(db: DB, rows: list[dict[str, Any]]) -> int:
    uq = "uq_industry_reference_points"
    return await _pg.pg_upsert(db, IRP, rows, constraint=uq, update_cols="value note", flush=False)


def applicable_reference(points: list[IRP], as_of: date | None = None) -> IRP | None:
    d = as_of or date.today()
    app = [p for p in points if p.effective_from <= d]
    return app[-1] if app else None


async def upsert_signal(db: DB, row: dict[str, Any]) -> IS:
    ins = pg_insert(IS)
    smap = {c: getattr(ins.excluded, c) for c in "phase signal_type positions reason basis".split()}
    q = ins.values(row).on_conflict_do_update(constraint="uq_industry_signals_date", set_=smap)
    return (await db.execute(q.returning(IS))).scalar_one()


async def list_signals(db: DB, industry_key: str, limit: int = 20) -> list[IS]:
    q = select(IS).where(IS.industry_key == industry_key).order_by(desc(IS.effective_date))
    return await _pg.scalars_all(db, q.limit(limit))


async def latest_signal(db: DB, industry_key: str) -> IS | None:
    rows = await list_signals(db, industry_key, limit=1)
    return rows[0] if rows else None


async def delete_rows_by_source(
    db: DB, industry_key: str, sources: list[str], metric_keys: list[str] | None = None
) -> int:
    if not sources:
        return 0
    q = delete(IM).where(IM.industry_key == industry_key, IM.stock_id == 0, IM.source.in_(sources))
    q = q.where(IM.metric_key.in_(metric_keys)) if metric_keys is not None else q
    return await _pg.exec_rowcount(db, q, flush=False)


async def list_metric_rows(db: DB, industry_key: str, source: str) -> list[IM]:
    q = select(IM).where(IM.industry_key == industry_key, IM.source == source).order_by(IM.period)
    return await _pg.scalars_all(db, q)


async def get_ingest_state(db: DB, industry_key: str, source: str) -> IIS | None:
    q = select(IIS).where(IIS.industry_key == industry_key, IIS.source == source)
    return cast(IIS | None, await _pg.scalar_opt(db, q))


async def upsert_ingest_state(db: DB, row: dict[str, Any]) -> IIS:
    state = await get_ingest_state(db, row["industry_key"], row["source"])
    if state is None:
        state = IIS(industry_key=row["industry_key"], source=row["source"])
        db.add(state)
    for k, v in row.items():
        if k not in ("industry_key", "source"):
            setattr(state, k, v)
    await db.flush()
    return state


async def touch_ingest_state(
    db: DB, industry_key: str, source: str, *, last_checked_at: datetime
) -> None:
    if (state := await get_ingest_state(db, industry_key, source)) is not None:
        state.last_checked_at = last_checked_at
        await db.flush()


async def fetch_market_metric_series(
    db: DB, metric_keys: Sequence[str], *, start_date: date
) -> list[Any]:
    """SSOT market-scope series query (hardcodes industry_key='market' and stock_id == 0)."""
    if not metric_keys:
        return []
    q = (
        select(IM.metric_key, IM.period, IM.value, IM.caliber_version, IM.extra)
        .where(
            IM.industry_key == "market",
            IM.stock_id == 0,
            IM.metric_key.in_(metric_keys),
            IM.period >= start_date,
        )
        .order_by(IM.period.asc())
    )
    return list((await db.execute(q)).all())


async def fetch_latest_market_metric_value(db: DB, metric_key: str) -> Any | None:
    """SSOT latest market-scope scalar value (hardcodes industry_key='market' and stock_id == 0)."""
    q = (
        select(IM.value)
        .where(
            IM.industry_key == "market",
            IM.stock_id == 0,
            IM.metric_key == metric_key,
            IM.value.is_not(None),
        )
        .order_by(desc(IM.period))
        .limit(1)
    )
    return (await db.execute(q)).scalar_one_or_none()
