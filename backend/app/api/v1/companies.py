"""Company analysis aggregation endpoints (public read-only, aligned with ADR 0008)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CacheDep, DbDep, ReadDbDep, limit_concurrency
from app.schemas import company as sc
from app.services import company_service as cs

router = APIRouter()


@router.get("/screener", response_model=sc.CompanyScreenerResponseOut)
async def list_company_screener(
    db: ReadDbDep,
    cache: CacheDep,
    keyword: str | None = None,
    sw_l1: str | None = None,
    exclude_red_flags: bool = False,
    quality_only: bool = False,
    no_upcoming_unlock: bool = False,
    sort_by: str = "market_cap_yi",
    sort_order: str = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 30,
) -> sc.CompanyScreenerResponseOut:
    return await cs.list_company_screener(
        db,
        cache,
        keyword=keyword,
        sw_l1=sw_l1,
        exclude_red_flags=exclude_red_flags,
        quality_only=quality_only,
        no_upcoming_unlock=no_upcoming_unlock,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get("/compare", response_model=sc.CompanyCompareResponseOut)
async def compare_companies(
    db: ReadDbDep,
    symbols: Annotated[str, Query(description="Comma-separated stock symbols, up to 8")],
) -> sc.CompanyCompareResponseOut:
    sym_list = [s.strip() for s in symbols.split(",") if s.strip()]
    return await cs.compare_companies(db, sym_list)


@router.get("/{symbol}/analysis", response_model=sc.CompanyAnalysisOut)
async def get_company_analysis(
    symbol: str, db: ReadDbDep, cache: CacheDep
) -> sc.CompanyAnalysisOut:
    try:
        return await cs.get_company_analysis(db, cache, symbol)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post(
    "/{symbol}/sync-dossier",
    dependencies=[limit_concurrency("company_sync_dossier", 2)],
)
async def sync_company_dossier(symbol: str, db: DbDep, cache: CacheDep) -> dict[str, object]:
    try:
        return await cs.sync_company_dossier_now(db, cache, symbol)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/{symbol}/statements", response_model=sc.CompanyStatementsMatrixOut)
async def get_company_statements(
    symbol: str,
    db: ReadDbDep,
    basis: sc.StatementBasis = "q",
    period_count: Annotated[int, Query(ge=1, le=20)] = 8,
) -> sc.CompanyStatementsMatrixOut:
    try:
        return await cs.get_company_statements_matrix(
            db, symbol, basis=basis, period_count=period_count
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
