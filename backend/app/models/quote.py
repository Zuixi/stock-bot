"""DailyQuote ORM model — partitioned by trade_date."""

from __future__ import annotations

from datetime import date

from sqlalchemy import Index, Numeric, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class DailyQuote(Base):
    __tablename__ = "daily_quotes"
    __table_args__ = t.tbl(
        "u:uq_daily_quotes_stock_date:stock_id,trade_date i:idx_daily_quotes_date:trade_date "
        "i:idx_daily_quotes_date_pct:trade_date,pct_chg "
        "i:idx_daily_quotes_date_amount:trade_date,amount",
        t.ck("chk_ohlc", "high >= low AND open >= 0 AND close >= 0"),
        Index(
            "idx_daily_quotes_stock_id_adj_factor",
            "stock_id",
            postgresql_where=text("adj_factor IS NOT NULL"),
        ),
    )
    id: Mapped[t.IntPK]
    stock_id: Mapped[t.ReqInt]
    trade_date: Mapped[date] = mapped_column(primary_key=True, nullable=False)
    open: Mapped[t.Num12_4]
    high: Mapped[t.Num12_4]
    low: Mapped[t.Num12_4]
    close: Mapped[t.ReqNum12_4]
    pre_close: Mapped[t.Num12_4]
    pct_chg: Mapped[t.Num8_4]
    volume: Mapped[int | None]
    amount: Mapped[t.Num20_2]
    adj_factor: Mapped[float | None] = mapped_column(Numeric(12, 6), default=1.0)
    source: Mapped[str | None]
    created_at: Mapped[t.CreatedAt]
