"""Feature repository: read and write stock features."""

from __future__ import annotations

from datetime import date

from app.models.feature import StockFeature
from app.repositories._pg import DB, date_series, latest_row, upsert_orm_fn

SF = StockFeature
_FEAT_COLS = (
    "stock_id asof_date window_days total_return return_percentile annual_volatility "
    "max_drawdown downside_vol trend_slope trend_r2 ma_bullish trend_reversals "
    "avg_volume volume_volatility extra"
).split()

upsert_features = upsert_orm_fn(SF, _FEAT_COLS, "uq_stock_features_key", _FEAT_COLS[3:])


async def get_latest_features(db: DB, stock_id: int, window_days: int) -> SF | None:
    return await latest_row(
        db, SF, SF.asof_date, SF.stock_id == stock_id, SF.window_days == window_days
    )


async def get_feature_history(
    db: DB,
    stock_id: int,
    window_days: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[SF]:
    return await date_series(
        db,
        SF,
        SF.asof_date,
        SF.stock_id == stock_id,
        SF.window_days == window_days,
        start=start_date,
        end=end_date,
    )
