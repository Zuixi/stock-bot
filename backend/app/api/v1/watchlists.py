"""Watchlist endpoints: list watchlists, add/remove/reorder watchlist items."""

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CacheDep, CurrentUserDep, DbDep
from app.schemas.watchlist import (
    WatchlistItemIn,
    WatchlistItemOut,
    WatchlistOut,
    WatchlistReorderIn,
    WatchMarketStatusOut,
)
from app.services import watchlist_market_service, watchlist_service

router = APIRouter()


# ⚠️ 静态路径必须声明在任何 `/{symbol}` 形式的路径参数路由**之前**：FastAPI 按声明
# 顺序匹配，`/{symbol}` 在前会把 `/market-status` 当成 symbol="market-status"。
# 本 router 目前没有 `/{symbol}` 路由（只有 `/items/{symbol}`），但新增时务必守住这条。
@router.get("/market-status", response_model=WatchMarketStatusOut)
async def get_watchlist_market_status(
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    days: int = Query(default=watchlist_market_service.DEFAULT_DAYS, ge=5, le=60),
    mode: Literal["close", "intraday"] = "close",
) -> WatchMarketStatusOut:
    """当前用户的自选 + 今日涨停态（只读叠加读面；不写库、不缓存结果）。

    无自选 → `degraded_reason="no_watchlist"`；事实表空 → `no_fact_rows` 且仍逐只回
    symbol。两者都回 200：这是数据状态，不是请求错误。
    """
    assert user.user_id is not None
    payload = await watchlist_market_service.get_market_status(
        db, cache, user.user_id, days=days, mode=mode
    )
    return WatchMarketStatusOut.model_validate(payload)


@router.get("", response_model=list[WatchlistOut])
async def list_watchlists(
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
) -> list[WatchlistOut]:
    """List all watchlists and their items for the current authenticated user."""
    assert user.user_id is not None
    return await watchlist_service.list_user_watchlists(db, cache, user.user_id)


@router.post(
    "/items",
    response_model=WatchlistItemOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_watchlist_item(
    item_in: WatchlistItemIn,
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    watchlist_id: uuid.UUID | None = Query(
        None, description="Target watchlist ID (default if omitted)"
    ),
) -> WatchlistItemOut:
    """Add a stock symbol to the user's watchlist."""
    assert user.user_id is not None
    try:
        item = await watchlist_service.add_watchlist_item(
            db, user.user_id, item_in, watchlist_id=watchlist_id
        )
        await db.commit()
        # **commit 之后**才失效：事务内失效会被并发读把旧列表写回缓存（TTL 300s），
        # 表现为"刚加的自选时有时无 / 刚删的还在"（2026-10-19）。
        await cache.delete(watchlist_service.watchlists_cache_key(user.user_id))
        return item
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete(
    "/items/{symbol}",
    response_model=dict,
)
async def remove_watchlist_item(
    symbol: str,
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    watchlist_id: uuid.UUID | None = Query(
        None, description="Target watchlist ID (all if omitted)"
    ),
) -> dict:
    """Remove a stock symbol from the user's watchlist(s)."""
    assert user.user_id is not None
    deleted = await watchlist_service.remove_watchlist_item(
        db, user.user_id, symbol, watchlist_id=watchlist_id
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Stock {symbol} not found in watchlist",
        )
    await db.commit()
    await cache.delete(watchlist_service.watchlists_cache_key(user.user_id))
    return {"deleted": True, "symbol": symbol}


@router.put(
    "/items/reorder",
    response_model=dict,
)
async def reorder_watchlist_items(
    reorder_in: WatchlistReorderIn,
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    watchlist_id: uuid.UUID | None = Query(
        None, description="Target watchlist ID (default if omitted)"
    ),
) -> dict:
    """Update sort order for symbols in the user's watchlist."""
    assert user.user_id is not None
    await watchlist_service.reorder_watchlist_items(
        db, user.user_id, reorder_in, watchlist_id=watchlist_id
    )
    await db.commit()
    await cache.delete(watchlist_service.watchlists_cache_key(user.user_id))
    return {"success": True}
