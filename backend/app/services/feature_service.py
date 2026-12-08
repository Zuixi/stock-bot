"""Feature service: radar chart and feature history."""

from __future__ import annotations

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import CacheClient
from app.repositories import feature_repo, stock_repo
from app.schemas.feature import RadarAxis, RadarChartData, StockFeatureOut

_RADAR_AXES = [
    ("total_return", "累计收益"),
    ("annual_volatility", "年化波动率"),
    ("max_drawdown", "最大回撤"),
    ("trend_slope", "趋势斜率"),
    ("avg_volume", "平均成交量"),
]


async def get_radar_data(
    db: AsyncSession, cache: CacheClient, exchange: str, symbol: str, window_days: int = 60
) -> RadarChartData | None:
    if (stock := await stock_repo.get_stock_by_symbol(db, exchange, symbol)) is None:
        return None
    ck = f"feature:radar:{exchange}:{symbol}:{window_days}"
    if cached := await cache.get(ck):
        return RadarChartData(**cached)
    if (feat := await feature_repo.get_latest_features(db, stock.id, window_days)) is None:
        return None
    out = RadarChartData(
        symbol=symbol,
        name=stock.name,
        exchange=exchange,
        asof_date=feat.asof_date,
        window_days=window_days,
        axes=[RadarAxis(name=lb, value=getattr(feat, f)) for f, lb in _RADAR_AXES],
    )
    await cache.set(ck, out.model_dump(mode="json"), ttl=600)
    return out


async def get_feature_history(
    db: AsyncSession,
    cache: CacheClient,
    exchange: str,
    symbol: str,
    window_days: int = 60,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[StockFeatureOut] | None:
    if (stock := await stock_repo.get_stock_by_symbol(db, exchange, symbol)) is None:
        return None
    rows = await feature_repo.get_feature_history(db, stock.id, window_days, start_date, end_date)
    return [StockFeatureOut.model_validate(f) for f in rows]
