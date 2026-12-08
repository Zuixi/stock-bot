"""Daily basic indicator response schemas."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.common import ExSymName, OrmModel


class _DailyBasicCore(BaseModel):
    trade_date: date
    turnover_rate: float | None = None
    volume_ratio: float | None = None
    pe: float | None = None
    pe_ttm: float | None = None
    pb: float | None = None
    ps: float | None = None
    ps_ttm: float | None = None
    dv_ratio: float | None = None
    dv_ttm: float | None = None
    total_share: float | None = None
    float_share: float | None = None
    total_mv: float | None = None
    circ_mv: float | None = None


class DailyBasicOut(_DailyBasicCore, OrmModel):
    close: float | None = None
    free_share: float | None = None


class DailyBasicLatestOut(_DailyBasicCore, ExSymName):
    updated_at: datetime | None = None


class DailyBasicListResponse(ExSymName):
    data: list[DailyBasicOut]
