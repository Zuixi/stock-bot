"""Watchlist endpoints: market status, list, add, remove, reorder."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CacheDep, CurrentUserDep, DbDep
from app.schemas import watchlist as sw
from app.services import risk_service, watchlist_market_service
from app.services import watchlist_service as ws

router = APIRouter()


@router.get("/market-status", response_model=sw.WatchMarketStatusOut)
async def get_watchlist_market_status(
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    days: int = Query(default=watchlist_market_service.DEFAULT_DAYS, ge=5, le=60),
    mode: Literal["close", "intraday"] = "close",
) -> sw.WatchMarketStatusOut:
    assert user.user_id is not None
    payload = await watchlist_market_service.get_market_status(
        db, cache, user.user_id, days=days, mode=mode
    )
    return sw.WatchMarketStatusOut.model_validate(payload)


@router.get("", response_model=list[sw.WatchlistOut])
async def list_watchlists(
    db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> list[sw.WatchlistOut]:
    assert user.user_id is not None
    return await ws.list_user_watchlists(db, cache, user.user_id)


@router.post("/items", response_model=sw.WatchlistItemOut, status_code=201)
async def add_watchlist_item(
    item_in: sw.WatchlistItemIn,
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    watchlist_id: uuid.UUID | None = None,
) -> sw.WatchlistItemOut:
    assert user.user_id is not None
    try:
        item = await ws.add_watchlist_item(db, user.user_id, item_in, watchlist_id=watchlist_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await db.commit()
    await cache.delete(ws.watchlists_cache_key(user.user_id))
    await risk_service.invalidate_user_risk_cache(cache, user.user_id)
    return item


@router.delete("/items/{symbol}", response_model=dict)
async def remove_watchlist_item(
    symbol: str,
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    watchlist_id: uuid.UUID | None = None,
) -> dict:
    assert user.user_id is not None
    if not await ws.remove_watchlist_item(db, user.user_id, symbol, watchlist_id=watchlist_id):
        raise HTTPException(404, f"Stock {symbol} not found in watchlist")
    await db.commit()
    await cache.delete(ws.watchlists_cache_key(user.user_id))
    await risk_service.invalidate_user_risk_cache(cache, user.user_id)
    return {"deleted": True, "symbol": symbol}


@router.put("/items/reorder", response_model=dict)
async def reorder_watchlist_items(
    reorder_in: sw.WatchlistReorderIn,
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    watchlist_id: uuid.UUID | None = None,
) -> dict:
    assert user.user_id is not None
    await ws.reorder_watchlist_items(db, user.user_id, reorder_in, watchlist_id=watchlist_id)
    await db.commit()
    await cache.delete(ws.watchlists_cache_key(user.user_id))
    return {"success": True}
