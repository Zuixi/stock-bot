"""Unified market list / hot boards response envelopes."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

AsOfQuality = Literal["complete", "partial", "fallback"]
HotBoardSource = Literal["eastmoney_boards", "local_grouping"]


class MarketListOut(BaseModel):
    as_of: date | None = None
    as_of_quality: AsOfQuality = "partial"
    as_of_reason: str | None = None
    items: list[dict[str, Any]] = Field(default_factory=list)


class HotBoardsOut(MarketListOut):
    source: HotBoardSource
    degraded_reason: str | None = None


class BoardStockOut(BaseModel):
    symbol: str
    name: str | None = None
    pct_change: float | None = None
    main_net_inflow: float | None = None
