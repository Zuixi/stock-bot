"""User watchlist request/response schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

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


WatchStatus = Literal["limit_up", "broken", "dropped", "none"]


class WatchEpisodeOut(BaseModel):
    start_date: date
    days: int
    boards: int
    max_streak: int
    age: int
    stage: str


class WatchMarketItemOut(BaseModel):
    symbol: str
    name: str
    note: str | None = None
    watchlist_id: str | None = None
    status: WatchStatus = "none"
    streak: int = 0
    seal_time: str | None = None
    seal_ratio: float | None = None
    changed: Literal["promoted", "new", "revived", "broken", "dropped"] | None = None
    last_limit_up: date | None = None
    episode: WatchEpisodeOut | None = None


class WatchMarketStatusOut(BaseModel):
    as_of: date | None = None
    source: Literal["local_calc", "eastmoney_intraday"] = "local_calc"
    items: list[WatchMarketItemOut] = []
    changed_count: int = 0
    degraded_reason: Literal["no_fact_rows", "no_watchlist", "intraday_partial"] | None = None
    intraday_fallback: bool = False
