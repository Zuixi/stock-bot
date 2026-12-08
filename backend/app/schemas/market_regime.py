"""Market regime response schemas."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class RegimeForwardOut(BaseModel):
    n: int = 0
    median_pct: float | None = None
    p05_pct: float | None = None


class MarketRegimeOut(BaseModel):
    state: str | None
    since: date | None
    duration_days: int
    transition: dict[str, float]
    forward: dict[str, RegimeForwardOut | None]
    notes: list[str]
    as_of: date | None = None
    version: str | None = None
