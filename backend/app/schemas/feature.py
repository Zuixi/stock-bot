"""Feature engineering request/response schemas."""

from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.common import ExSymName, OrmModel


class StockFeatureOut(OrmModel):
    stock_id: int
    asof_date: date
    window_days: int
    total_return: float | None
    return_percentile: float | None
    annual_volatility: float | None
    max_drawdown: float | None
    downside_vol: float | None
    trend_slope: float | None
    trend_r2: float | None
    ma_bullish: bool | None
    trend_reversals: int | None
    avg_volume: float | None
    volume_volatility: float | None
    created_at: datetime


class RadarAxis(BaseModel):
    name: str
    value: float | None
    percentile: float | None = None


class RadarChartData(ExSymName):
    asof_date: date
    window_days: int
    axes: list[RadarAxis]
