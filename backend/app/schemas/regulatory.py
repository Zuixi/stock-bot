"""Regulatory anomaly radar response schemas."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.common import SymbolName

Direction = Literal["up", "down"]
Status = Literal["triggered", "near", "watch"]
AsOfQuality = Literal["complete", "partial", "fallback", "requested"]


class _RegStock(SymbolName):
    board: str


class NextTriggerOut(BaseModel):
    price: float
    needed_pct: float
    partial_pct: float
    limit_pct: float
    feasible: bool


class RegulatoryItemOut(_RegStock):
    is_st: bool
    direction: Direction
    status: Status
    close: float
    day_pct: float | None = None
    threshold_pct: float
    dev3_pct: float | None = None
    dev10_pct: float | None = None
    dev30_pct: float | None = None
    events_10d: int
    severe_flags: list[str] = []
    streak: int | None = None
    days_span: int | None = None
    boards_in_window: int | None = None
    limit_up: bool = False
    limit_down: bool = False
    benchmark_code: str
    benchmark_name: str
    next_trigger: NextTriggerOut | None = None


class HistoryItemOut(_RegStock):
    direction: Direction
    dev3_pct: float


class HistoryDayOut(BaseModel):
    trade_date: date
    items: list[HistoryItemOut] = []


class TurnoverOnlyOut(_RegStock):
    is_st: bool
    close: float
    day_pct: float | None = None
    turnover_3d_pct: float
    turnover_3d_avg_pct: float
    turnover_prev5_avg_pct: float
    turnover_ratio: float


class RegulatorySummaryOut(BaseModel):
    up_triggered: int = 0
    up_near: int = 0
    down_triggered: int = 0
    down_near: int = 0
    severe: int = 0
    limit_up: int = 0
    limit_down: int = 0


class ThresholdOut(BaseModel):
    board: str
    exchange: str
    threshold_pct: float
    st_threshold_pct: float | None = None
    price_limit_pct: float
    st_price_limit_pct: float | None = None
    benchmark_code: str
    benchmark_name: str


class RegulatoryRadarOut(BaseModel):
    as_of: date | None = None
    as_of_quality: AsOfQuality = "partial"
    stale_days: int | None = None
    degraded_reason: str | None = None
    summary: RegulatorySummaryOut = RegulatorySummaryOut()
    items: list[RegulatoryItemOut] = []
    history: list[HistoryDayOut] = []
    turnover_only: list[TurnoverOnlyOut] = []
    turnover_available: bool = False
    turnover_as_of: date | None = None
    thresholds: list[ThresholdOut] = []
    caveats: list[str] = []
