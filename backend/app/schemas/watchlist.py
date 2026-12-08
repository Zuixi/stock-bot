"""User watchlist request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmModel


class WatchlistItemIn(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=10)
    exchange: str | None = Field(default=None, max_length=32)
    notes: str | None = None
    sort_order: int | None = Field(default=None, ge=0)


class WatchlistItemOut(OrmModel):
    id: uuid.UUID
    watchlist_id: uuid.UUID
    symbol: str
    exchange: str | None = None
    sort_order: int = 0
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class WatchlistCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    is_default: bool = False


class WatchlistOut(OrmModel):
    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    is_default: bool
    items: list[WatchlistItemOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class WatchlistReorderIn(BaseModel):
    symbols: list[str]
