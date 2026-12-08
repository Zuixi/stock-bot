"""Shenwan L1 industry performance schemas."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from app.schemas.market import AsOfQuality


class SwPerformanceItemOut(BaseModel):
    code: str
    name: str
    member_count: int
    avg_pct_chg: float
    total_amount: float | None = None
    up_count: int
    down_count: int


class SwPerformanceResponseOut(BaseModel):
    as_of: date
    as_of_quality: AsOfQuality = "complete"
    as_of_reason: str | None = None
    items: list[SwPerformanceItemOut]
