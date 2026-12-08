"""StockFeature ORM model — partitioned by asof_date."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class StockFeature(Base):
    __tablename__ = "stock_features"
    __table_args__ = t.tbl(
        "u:uq_stock_features_key:stock_id,asof_date,window_days "
        "i:idx_stock_features_stock_date:stock_id,asof_date "
        "i:idx_stock_features_window:asof_date,window_days"
    )
    id: Mapped[t.IntPK]
    stock_id: Mapped[t.ReqInt]
    asof_date: Mapped[date] = mapped_column(nullable=False)
    window_days: Mapped[t.ReqInt]
    total_return: Mapped[t.Num12_6]
    return_percentile: Mapped[t.Num8_4]
    annual_volatility: Mapped[t.Num12_6]
    max_drawdown: Mapped[t.Num12_6]
    downside_vol: Mapped[t.Num12_6]
    trend_slope: Mapped[t.Num12_6]
    trend_r2: Mapped[t.Num8_4]
    ma_bullish: Mapped[bool | None]
    trend_reversals: Mapped[int | None]
    avg_volume: Mapped[t.Num20_2]
    volume_volatility: Mapped[t.Num12_6]
    extra: Mapped[t.OptJson]
    created_at: Mapped[t.CreatedAt]
