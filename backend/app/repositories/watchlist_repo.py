"""Watchlist repository: DB operations for UserWatchlist and UserWatchlistItem."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import selectinload

from app.models.watchlist import UserWatchlist, UserWatchlistItem
from app.repositories import _pg

DB = _pg.DB
WL = UserWatchlist
WLI = UserWatchlistItem


def _wl_stmt(*conds: object) -> object:
    return select(WL).options(selectinload(WL.items)).where(*conds)  # type: ignore[arg-type]


async def get_or_create_default_watchlist(db: DB, user_id: UUID) -> WL:
    if (
        wl := await _pg.scalar_opt(db, _wl_stmt(WL.user_id == user_id, WL.is_default.is_(True)))
    ) is not None:
        return cast(WL, wl)
    new_wl = WL(user_id=user_id, name="默认自选", is_default=True)
    db.add(new_wl)
    await db.flush()
    await db.refresh(new_wl, attribute_names=["items"])
    return new_wl


async def list_user_watchlists(db: DB, user_id: UUID) -> list[WL]:
    q = select(WL).options(selectinload(WL.items)).where(WL.user_id == user_id)
    q = q.order_by(WL.is_default.desc(), WL.created_at.asc())
    return await _pg.scalars_all(db, q) or [await get_or_create_default_watchlist(db, user_id)]


async def get_watchlist(db: DB, user_id: UUID, watchlist_id: UUID) -> WL | None:
    q = _wl_stmt(WL.user_id == user_id, WL.id == watchlist_id)
    return cast(WL | None, await _pg.scalar_opt(db, q))


async def _resolve_wl(
    db: DB, user_id: UUID, wl_id: UUID | None, *, strict: bool = False
) -> WL | None:
    if wl_id is None:
        return await get_or_create_default_watchlist(db, user_id)
    if (wl := await get_watchlist(db, user_id, wl_id)) is None and strict:
        raise ValueError(f"Watchlist {wl_id} not found for user")
    return wl


async def add_item_to_watchlist(
    db: DB,
    user_id: UUID,
    symbol: str,
    exchange: str | None = None,
    notes: str | None = None,
    sort_order: int | None = None,
    watchlist_id: UUID | None = None,
) -> WLI:
    sym = symbol.strip().upper()
    wl = await _resolve_wl(db, user_id, watchlist_id, strict=True)
    assert wl is not None
    q = select(WLI).where(WLI.watchlist_id == wl.id, WLI.symbol == sym)
    if (item := await _pg.scalar_opt(db, q)) is not None:
        for attr, val in (("exchange", exchange), ("notes", notes), ("sort_order", sort_order)):
            if val is not None:
                setattr(item, attr, val)
    else:
        if sort_order is None:
            mq = select(func.coalesce(func.max(WLI.sort_order), -1)).where(
                WLI.watchlist_id == wl.id
            )
            sort_order = (await db.execute(mq)).scalar_one() + 1
        item = WLI(
            watchlist_id=wl.id, symbol=sym, exchange=exchange, sort_order=sort_order, notes=notes
        )
        db.add(item)
    await db.flush()
    await db.refresh(item)
    return cast(WLI, item)


async def remove_item_from_watchlist(
    db: DB, user_id: UUID, symbol: str, watchlist_id: UUID | None = None
) -> bool:
    sym = symbol.strip().upper()
    if watchlist_id is not None:
        if (wl := await get_watchlist(db, user_id, watchlist_id)) is None:
            return False
        cond = WLI.watchlist_id == wl.id
    else:
        cond = WLI.watchlist_id.in_(select(WL.id).where(WL.user_id == user_id))
    return (await _pg.exec_rowcount(db, delete(WLI).where(cond, WLI.symbol == sym))) > 0


async def reorder_items(
    db: DB, user_id: UUID, symbols: list[str], watchlist_id: UUID | None = None
) -> None:
    if (wl := await _resolve_wl(db, user_id, watchlist_id)) is None:
        return
    imap = {
        it.symbol: it
        for it in await _pg.scalars_all(db, select(WLI).where(WLI.watchlist_id == wl.id))
    }
    for i, sym in enumerate(symbols):
        if (norm := sym.strip().upper()) in imap:
            imap[norm].sort_order = i
    await db.flush()
