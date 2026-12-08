"""IndexDaily ORM model."""

from __future__ import annotations

from datetime import date

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class IndexDaily(Base):
    __tablename__ = "index_dailies"
    __table_args__ = t.tbl(
        "u:uq_index_dailies_code_date:ts_code,trade_date "
        "i:idx_index_dailies_ts_date:ts_code,trade_date i:idx_index_dailies_date:trade_date"
    )
    id: Mapped[t.IntPK]
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(nullable=False)
    open: Mapped[t.Num12_4]
    high: Mapped[t.Num12_4]
    low: Mapped[t.Num12_4]
    close: Mapped[t.ReqNum12_4]
    pre_close: Mapped[t.Num12_4]
    volume: Mapped[t.Num20_2]
    amount: Mapped[t.Num20_2]
    created_at: Mapped[t.CreatedAt]
