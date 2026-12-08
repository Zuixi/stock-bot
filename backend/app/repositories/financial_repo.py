"""Repository for financial statements, report versions and metrics."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.models import financial as mf
from app.repositories import _pg

DB = _pg.DB
FRR = mf.FinancialRawRecord
FRV = mf.FinancialReportVersion
FREV = mf.FinancialReportRevision
FM = mf.FinancialMetric
_VER_REV_COLS = "ann_date f_ann_date update_flag quality_status as_of raw_record_id".split()
_REV_COPY_COLS = ("stock_id", "end_date", "report_type", "comp_type", "source", *_VER_REV_COLS)
_METRIC_UPD = "value unit period_type calc_method quality_status as_of"

get_report_version = _pg.get_by_pk_fn(FRV)


async def save_raw_record(db: DB, **vals: Any) -> FRR:
    stmt = insert(FRR).values(**vals).on_conflict_do_nothing(constraint="uq_financial_raw_record")
    raw_id = (await db.execute(stmt.returning(FRR.id))).scalar_one_or_none()
    await db.flush()
    if raw_id is not None:
        return FRR(id=raw_id)
    q = select(FRR).where(
        FRR.source == vals["source"],
        FRR.dataset == vals["dataset"],
        FRR.source_record_key == vals["source_record_key"],
        FRR.payload_hash == vals["payload_hash"],
    )
    if (existing := await _pg.scalar_opt(db, q)) is None:
        raise RuntimeError("raw record missing after conflict-no-op")
    return cast(FRR, existing)


async def upsert_report_version(db: DB, **vals: Any) -> FRV:
    q = select(FRV).where(
        FRV.stock_id == vals["stock_id"],
        FRV.end_date == vals["end_date"],
        FRV.report_type == vals["report_type"],
        FRV.comp_type == vals["comp_type"],
        FRV.source == vals["source"],
    )
    existing = await _pg.scalar_opt(db, q)
    if existing is not None and any(getattr(existing, c) != vals[c] for c in _VER_REV_COLS):
        rev_data = {c: getattr(existing, c) for c in _REV_COPY_COLS}
        db.add(FREV(report_version_id=existing.id, **rev_data))
        await db.flush()
    ins = insert(FRV)
    smap = {c: getattr(ins.excluded, c) for c in _VER_REV_COLS}
    uq = "uq_financial_report_version"
    stmt = ins.values(**vals).on_conflict_do_update(constraint=uq, set_=smap)
    ver = (await db.execute(stmt.returning(FRV))).scalar_one()
    await db.flush()
    return ver


def _facts_upserter(
    model: type[Any], uq: str
) -> Callable[[DB, int, dict[str, Any]], Awaitable[None]]:
    async def _up(db: DB, report_version_id: int, facts: dict[str, Any]) -> None:
        facts["report_version_id"] = report_version_id
        cols = [k for k in facts if k != "report_version_id"]
        await _pg.pg_upsert(db, model, [facts], constraint=uq, update_cols=cols)

    return _up


upsert_income_facts = _facts_upserter(mf.IncomeStatementFacts, "uq_income_statement_facts_ver")
upsert_balance_facts = _facts_upserter(mf.BalanceSheetFacts, "uq_balance_sheet_facts_ver")
upsert_cashflow_facts = _facts_upserter(
    mf.CashFlowStatementFacts, "uq_cash_flow_statement_facts_ver"
)


async def upsert_metric(db: DB, **row: Any) -> None:
    await _pg.pg_upsert(
        db, FM, [row], constraint="uq_financial_metric_key", update_cols=_METRIC_UPD
    )


async def list_report_versions(
    db: DB, stock_id: int, *, limit: int = 32, source: str | None = None
) -> list[FRV]:
    q = select(FRV).where(FRV.stock_id == stock_id).order_by(FRV.end_date.desc()).limit(limit)
    return await _pg.scalars_all(db, q.where(FRV.source == source) if source else q)


async def get_latest_report_version(
    db: DB, stock_id: int, *, source: str | None = None
) -> FRV | None:
    rows = await list_report_versions(db, stock_id, limit=1, source=source)
    return rows[0] if rows else None


async def get_statement_facts(
    db: DB, report_version_id: int
) -> tuple[
    mf.IncomeStatementFacts | None, mf.BalanceSheetFacts | None, mf.CashFlowStatementFacts | None
]:
    ms = (mf.IncomeStatementFacts, mf.BalanceSheetFacts, mf.CashFlowStatementFacts)
    inc, bal, cf = [
        await _pg.scalar_opt(db, select(m).where(m.report_version_id == report_version_id))
        for m in ms
    ]
    return inc, bal, cf


async def list_metrics(db: DB, stock_id: int, *, metric_keys: list[str] | None = None) -> list[FM]:
    q = select(FM).where(FM.stock_id == stock_id).order_by(FM.report_version_id)
    return await _pg.scalars_all(db, q.where(FM.metric_key.in_(metric_keys)) if metric_keys else q)


async def list_metrics_series(
    db: DB, stock_id: int, *, metric_keys: list[str] | None = None
) -> list[tuple[FM, date]]:
    q = select(FM, FRV.end_date).join(FRV, FM.report_version_id == FRV.id)
    q = q.where(FM.stock_id == stock_id).order_by(FRV.end_date.asc())
    if metric_keys:
        q = q.where(FM.metric_key.in_(metric_keys))
    return [(m, d) for m, d in (await db.execute(q)).all()]


async def list_report_revisions(db: DB, stock_id: int, end_date: date) -> list[FREV]:
    q = select(FREV).where(FREV.stock_id == stock_id, FREV.end_date == end_date)
    return await _pg.scalars_all(db, q.order_by(FREV.superseded_at.desc()))
