"""DailyBasicIndicator ORM model."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class DailyBasicIndicator(Base):
    __tablename__ = "daily_basic_indicators"
    __table_args__ = t.tbl(
        "u:uq_daily_basic_stock_date:stock_id,trade_date "
        "i:idx_daily_basic_stock_date:stock_id,trade_date "
        "i:idx_daily_basic_trade_date:trade_date "
        "i:idx_daily_basic_date_turnover:trade_date,turnover_rate"
    )
    id: Mapped[t.IntPK]
    stock_id: Mapped[int] = mapped_column(nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(nullable=False)
    close: Mapped[t.Num12_4]
    turnover_rate: Mapped[t.Num12_4]
    turnover_rate_f: Mapped[t.Num12_4]
    volume_ratio: Mapped[t.Num12_4]
    pe: Mapped[t.Num16_4]
    pe_ttm: Mapped[t.Num16_4]
    pb: Mapped[t.Num12_4]
    ps: Mapped[t.Num12_4]
    ps_ttm: Mapped[t.Num12_4]
    dv_ratio: Mapped[t.Num12_4]
    dv_ttm: Mapped[t.Num12_4]
    total_share: Mapped[t.Num20_4]
    float_share: Mapped[t.Num20_4]
    free_share: Mapped[t.Num20_4]
    total_mv: Mapped[t.Num20_2]
    circ_mv: Mapped[t.Num20_2]
    source: Mapped[t.OptStr64]
    created_at: Mapped[t.CreatedAt]
