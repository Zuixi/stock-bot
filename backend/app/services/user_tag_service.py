"""Service for managing user-defined custom tags on stocks with user isolation."""

from __future__ import annotations

import uuid
from typing import cast

from sqlalchemy import CursorResult, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.stock import Stock, StockUserTag
from app.schemas.stock import StockOut, TagSummary, UserTagOut


def _to_uuid(uid: uuid.UUID | str) -> uuid.UUID:
    return uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))


async def get_stock_tags(
    db: AsyncSession, user_id: uuid.UUID | str, symbol: str
) -> list[UserTagOut]:
    t = StockUserTag
    rows = (
        (
            await db.execute(
                select(t)
                .where(t.user_id == _to_uuid(user_id), t.symbol == symbol)
                .order_by(t.tag_name)
            )
        )
        .scalars()
        .all()
    )
    return [UserTagOut.model_validate(r) for r in rows]


async def add_stock_tag(
    db: AsyncSession, user_id: uuid.UUID | str, symbol: str, tag_name: str
) -> UserTagOut:
    uid, tag_name = _to_uuid(user_id), tag_name.strip()
    if not tag_name:
        raise ValueError("Tag name cannot be empty")
    if len(tag_name) > 64:
        raise ValueError("Tag name too long (max 64 chars)")
    t = StockUserTag
    existing = (
        await db.execute(
            select(t).where(t.user_id == uid, t.symbol == symbol, t.tag_name == tag_name)
        )
    ).scalar_one_or_none()
    if existing:
        return UserTagOut.model_validate(existing)
    tag = StockUserTag(user_id=uid, symbol=symbol, tag_name=tag_name)
    db.add(tag)
    await db.flush()
    await db.refresh(tag)
    return UserTagOut.model_validate(tag)


async def remove_stock_tag(
    db: AsyncSession, user_id: uuid.UUID | str, symbol: str, tag_name: str
) -> bool:
    t = StockUserTag
    res = await db.execute(
        delete(t).where(t.user_id == _to_uuid(user_id), t.symbol == symbol, t.tag_name == tag_name)
    )
    await db.flush()
    return cast(CursorResult, res).rowcount > 0


async def list_all_tags(db: AsyncSession, user_id: uuid.UUID | str) -> list[TagSummary]:
    t = StockUserTag
    rows = (
        await db.execute(
            select(t.tag_name, func.count(t.id).label("stock_count"))
            .where(t.user_id == _to_uuid(user_id))
            .group_by(t.tag_name)
            .order_by(func.count(t.id).desc(), t.tag_name)
        )
    ).all()
    return [TagSummary(tag_name=r.tag_name, stock_count=r.stock_count) for r in rows]


async def get_stocks_by_tag(
    db: AsyncSession, user_id: uuid.UUID | str, tag_name: str
) -> list[StockOut]:
    t = StockUserTag
    rows = (
        (
            await db.execute(
                select(Stock)
                .join(t, t.symbol == Stock.symbol)
                .where(t.user_id == _to_uuid(user_id), t.tag_name == tag_name)
                .order_by(Stock.symbol)
            )
        )
        .scalars()
        .all()
    )
    return [StockOut.model_validate(r) for r in rows]
