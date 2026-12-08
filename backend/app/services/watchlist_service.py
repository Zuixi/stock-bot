"""Watchlist service: user watchlists, caching, and mutations (cache invalidation after commit)."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import CacheClient
from app.repositories import watchlist_repo
from app.schemas.watchlist import (
    WatchlistItemIn,
    WatchlistItemOut,
    WatchlistOut,
    WatchlistReorderIn,
)


def _to_uuid(uid: uuid.UUID | str) -> uuid.UUID:
    return uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))


def watchlists_cache_key(user_id: uuid.UUID | str) -> str:
    return f"user:{_to_uuid(user_id)}:watchlists"


async def list_user_watchlists(
    db: AsyncSession, cache: CacheClient, user_id: uuid.UUID | str
) -> list[WatchlistOut]:
    uid = _to_uuid(user_id)
    ck = watchlists_cache_key(uid)
    if (cached := await cache.get(ck)) is not None:
        return [WatchlistOut(**w) for w in cached]
    result = [
        WatchlistOut.model_validate(w) for w in await watchlist_repo.list_user_watchlists(db, uid)
    ]
    await cache.set(ck, [w.model_dump(mode="json") for w in result], ttl=300)
    return result


async def add_watchlist_item(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    item_in: WatchlistItemIn,
    watchlist_id: uuid.UUID | None = None,
) -> WatchlistItemOut:
    item = await watchlist_repo.add_item_to_watchlist(
        db,
        user_id=_to_uuid(user_id),
        symbol=item_in.symbol,
        exchange=item_in.exchange,
        notes=item_in.notes,
        sort_order=item_in.sort_order,
        watchlist_id=watchlist_id,
    )
    return WatchlistItemOut.model_validate(item)


async def remove_watchlist_item(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    symbol: str,
    watchlist_id: uuid.UUID | None = None,
) -> bool:
    return await watchlist_repo.remove_item_from_watchlist(
        db, user_id=_to_uuid(user_id), symbol=symbol, watchlist_id=watchlist_id
    )


async def reorder_watchlist_items(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    reorder_in: WatchlistReorderIn,
    watchlist_id: uuid.UUID | None = None,
) -> None:
    await watchlist_repo.reorder_items(
        db, user_id=_to_uuid(user_id), symbols=reorder_in.symbols, watchlist_id=watchlist_id
    )
