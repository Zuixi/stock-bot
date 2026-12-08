"""User Watchlist and WatchlistItem ORM models."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import _types as t


class UserWatchlist(Base):
    __tablename__ = "user_watchlists"
    __table_args__ = t.tbl(
        "u:uq_user_watchlist_name:user_id,name i:idx_user_watchlists_user_id:user_id"
    )
    id: Mapped[t.UuidPK]
    user_id: Mapped[t.UuidCol]
    name: Mapped[str] = t.src("默认自选", 64)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[t.CreatedAt]
    updated_at: Mapped[t.UpdatedAt]
    items: Mapped[list[UserWatchlistItem]] = relationship(
        "UserWatchlistItem",
        back_populates="watchlist",
        cascade="all, delete-orphan",
        order_by="UserWatchlistItem.sort_order",
    )


class UserWatchlistItem(Base):
    __tablename__ = "user_watchlist_items"
    __table_args__ = t.tbl(
        "u:uq_watchlist_item_symbol:watchlist_id,symbol "
        "i:idx_watchlist_items_watchlist_id:watchlist_id i:idx_watchlist_items_symbol:symbol"
    )
    id: Mapped[t.UuidPK]
    watchlist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_watchlists.id", ondelete="CASCADE"), nullable=False
    )
    symbol: Mapped[t.Str10]
    exchange: Mapped[t.OptStr32]
    sort_order: Mapped[t.Int0]
    notes: Mapped[t.OptText]
    created_at: Mapped[t.CreatedAt]
    updated_at: Mapped[t.UpdatedAt]
    watchlist: Mapped[UserWatchlist] = relationship("UserWatchlist", back_populates="items")
