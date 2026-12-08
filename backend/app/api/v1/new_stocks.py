"""New-stock board endpoint (`GET /api/v1/new-stocks`)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CacheDep, DbDep
from app.schemas.concept import NewStocksOut
from app.services import new_stock_service

router = APIRouter(tags=["new-stocks"])


@router.get("", response_model=NewStocksOut)
async def get_new_stocks(db: DbDep, cache: CacheDep) -> NewStocksOut:
    return NewStocksOut(**await new_stock_service.get_new_stock_board(db, cache))
