"""Concept board read endpoints (`/api/v1/concepts`)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query

from app.api.deps import CacheDep, DbDep
from app.core.exceptions import not_found_response
from app.schemas.concept import ConceptBySymbolOut, ConceptDetailOut, ConceptListOut
from app.schemas.stock import StockEnrichedOut
from app.services import concept_service as cs

router = APIRouter(tags=["concepts"])


@router.get("", response_model=ConceptListOut)
async def list_concepts(
    db: DbDep,
    cache: CacheDep,
    sort: Literal["pct", "inflow"] = "pct",
    limit: int = Query(default=50, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> ConceptListOut:
    return ConceptListOut(**await cs.list_boards(db, cache, sort, limit, offset))


@router.get("/by-symbol/{symbol}", response_model=ConceptBySymbolOut)
async def list_concepts_by_symbol(symbol: str, db: DbDep, cache: CacheDep) -> ConceptBySymbolOut:
    return ConceptBySymbolOut(**await cs.get_concepts_by_symbol(db, symbol, cache))


@router.get("/{board_code}/stocks", response_model=list[StockEnrichedOut])
async def list_board_stocks(board_code: str, db: DbDep) -> list[StockEnrichedOut]:
    return [StockEnrichedOut(**r) for r in await cs.get_board_stocks(db, board_code)]


@router.get("/{board_code}", response_model=ConceptDetailOut)
async def get_board_detail(board_code: str, db: DbDep, cache: CacheDep) -> ConceptDetailOut:
    if (body := await cs.get_board_detail(db, board_code, cache)) is None:
        raise not_found_response("concept board", board_code)
    return ConceptDetailOut(**body)
