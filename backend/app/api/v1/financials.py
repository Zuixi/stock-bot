"""Financial statements, metrics and valuation endpoints."""

from __future__ import annotations

from collections.abc import Awaitable
from datetime import date
from typing import Annotated, TypeVar

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import DbDep
from app.schemas import financial as sf
from app.services import financial_service as fs

router = APIRouter()
_T = TypeVar("_T")


async def _call(coro: Awaitable[_T]) -> _T:
    try:
        return await coro
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/{symbol}/financial-summary", response_model=sf.FinancialSummaryOut)
async def get_financial_summary(exchange: str, symbol: str, db: DbDep) -> sf.FinancialSummaryOut:
    return await _call(fs.get_financial_summary(db, exchange, symbol))


@router.get("/{symbol}/financial-statements", response_model=sf.FinancialStatementsOut)
async def get_financial_statements(
    exchange: str, symbol: str, db: DbDep, period_count: Annotated[int, Query(ge=1, le=40)] = 8
) -> sf.FinancialStatementsOut:
    return await _call(fs.get_financial_statements(db, exchange, symbol, period_count=period_count))


@router.get("/{symbol}/financial-metrics/history", response_model=list[sf.MetricHistoryOut])
async def get_financial_metrics_history(
    exchange: str,
    symbol: str,
    db: DbDep,
    metric_keys: str = "roe,gross_margin,net_margin,debt_to_asset",
) -> list[sf.MetricHistoryOut]:
    keys = [k.strip() for k in metric_keys.split(",") if k.strip()]
    return await _call(fs.get_metrics_history(db, exchange, symbol, metric_keys=keys))


@router.get("/{symbol}/valuation-history", response_model=sf.ValuationHistoryOut)
async def get_valuation_history(
    exchange: str, symbol: str, db: DbDep, metric: str = "pe_ttm", range: str = "3y"
) -> sf.ValuationHistoryOut:
    if range not in ("1y", "3y", "5y"):
        raise HTTPException(422, "range must be one of 1y/3y/5y")
    return await _call(fs.get_valuation_history(db, exchange, symbol, metric=metric, range_=range))


@router.get("/{symbol}/financial-reports/{end_date}/revisions")
async def get_report_revisions(exchange: str, symbol: str, end_date: date, db: DbDep) -> list[dict]:
    return await _call(fs.get_report_revisions(db, exchange, symbol, end_date))
