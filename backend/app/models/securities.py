"""Industry securities ORM models (ETF & convertible bond daily bars)."""

from __future__ import annotations

from sqlalchemy.orm import Mapped

from app.core.database import Base
from app.models import _types as t


class _SecurityDailyBase(Base):
    __abstract__ = True
    id: Mapped[t.IntPK]
    ts_code: Mapped[t.Str12]
    trade_date: Mapped[t.DateCol]
    open: Mapped[t.Num12_4]
    high: Mapped[t.Num12_4]
    low: Mapped[t.Num12_4]
    close: Mapped[t.ReqNum12_4]
    pre_close: Mapped[t.Num12_4]
    volume: Mapped[t.Num20_2]
    amount: Mapped[t.Num20_4]
    created_at: Mapped[t.CreatedAt]


class FundEtfDaily(_SecurityDailyBase):
    __tablename__ = "fund_etf_daily"
    __table_args__ = t.tbl(
        "u:uq_fund_etf_daily_code_date:ts_code,trade_date "
        "i:idx_fund_etf_daily_code_date:ts_code,trade_date"
    )


class CbDaily(_SecurityDailyBase):
    __tablename__ = "cb_daily"
    __table_args__ = t.tbl(
        "u:uq_cb_daily_code_date:ts_code,trade_date i:idx_cb_daily_code_date:ts_code,trade_date"
    )
