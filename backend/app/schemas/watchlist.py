"""User watchlist request/response schemas."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class WatchlistItemIn(BaseModel):
    """Schema for adding/updating a stock in a watchlist."""

    symbol: str = Field(..., min_length=1, max_length=10, description="Stock code / symbol")
    exchange: str | None = Field(default=None, max_length=32, description="Exchange code if known")
    notes: str | None = Field(default=None, description="Optional user notes")
    sort_order: int | None = Field(default=None, ge=0, description="Sort position")


class WatchlistItemOut(BaseModel):
    """Schema for returning a single watchlist stock item."""

    id: uuid.UUID
    watchlist_id: uuid.UUID
    symbol: str
    exchange: str | None = None
    sort_order: int = 0
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class WatchlistCreateIn(BaseModel):
    """Schema for creating a new named watchlist."""

    name: str = Field(..., min_length=1, max_length=64)
    is_default: bool = False


class WatchlistOut(BaseModel):
    """Schema for returning a watchlist container with items."""

    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    is_default: bool
    items: list[WatchlistItemOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class WatchlistReorderIn(BaseModel):
    """Schema for reordering symbols within a watchlist."""

    symbols: list[str] = Field(..., description="Ordered list of stock symbols")


# ── 自选 × 今日涨停态叠加读面（``GET /watchlists/market-status``）───────────────
# 以下模型是**追加**：既有「自选 CRUD」模型（含 `WatchlistItemOut.notes`）保持不变，
# 避免改坏已经在用的端点的响应契约。

#: 今日态（与 `limit_up_stock_history_service` 的单元格状态 1:1）。
WatchStatus = Literal["limit_up", "broken", "dropped", "none"]


class WatchEpisodeOut(BaseModel):
    """最近一轮（episode）的契约子集。"""

    start_date: date
    days: int
    boards: int
    max_streak: int
    age: int
    stage: str


class WatchMarketItemOut(BaseModel):
    """一只自选股的今日态 + 异动分类 + 最近一轮 episode。"""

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
    """自选今日态总览；`degraded_reason` 描述数据状态而不是请求错误。"""

    as_of: date | None = None
    source: Literal["local_calc", "eastmoney_intraday"] = "local_calc"
    items: list[WatchMarketItemOut] = []
    changed_count: int = 0
    degraded_reason: Literal["no_fact_rows", "no_watchlist", "intraday_partial"] | None = None
    #: 盘中池不可用 → 响应是**收盘**口径（前端必须显示"已回落收盘"，不得当盘中态）。
    intraday_fallback: bool = False
