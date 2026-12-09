"""Feature service: radar chart and feature history."""

from __future__ import annotations

import math
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import CacheClient
from app.models.feature import StockFeature
from app.repositories import cross_section_repo, feature_repo, stock_repo
from app.repositories._pg import pg_upsert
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


async def materialize_stock_features_for_date(db: AsyncSession, as_of: date) -> int:
    """Compute 60D cross-sectional features and idempotently upsert into stock_features."""
    native = await cross_section_repo.load_native_60d_features(db, as_of)
    if not native:
        return 0
    rows: list[dict[str, object]] = []
    for sid, (_avg_amt_yi, trend_r2, ma_bullish, annual_vol) in native.items():
        r2_val = round(trend_r2, 4) if trend_r2 is not None and math.isfinite(trend_r2) else None
        vol_val = (
            round(annual_vol, 6) if annual_vol is not None and math.isfinite(annual_vol) else None
        )
        if r2_val is None and ma_bullish is None and vol_val is None:
            continue
        rows.append(
            {
                "stock_id": sid,
                "asof_date": as_of,
                "window_days": 60,
                "trend_r2": r2_val,
                "ma_bullish": ma_bullish,
                "annual_volatility": vol_val,
            }
        )
    if not rows:
        return 0
    return await pg_upsert(
        db,
        StockFeature,
        rows,
        constraint="uq_stock_features_key",
        update_cols=("trend_r2", "ma_bullish", "annual_volatility"),
        chunk_size=500,
    )
