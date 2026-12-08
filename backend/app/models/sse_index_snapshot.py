"""SseIndexSnapshot ORM model."""

from __future__ import annotations

from datetime import date

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class SseIndexSnapshot(Base):
    __tablename__ = "sse_index_snapshots"
    __table_args__ = t.tbl(
        "u:uq_sse_snapshots_code_time:code,collect_time "
        "i:idx_sse_snapshots_code_date:code,trade_date i:idx_sse_snapshots_date:trade_date"
    )
    id: Mapped[t.IntPK]
    code: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    name: Mapped[t.Str32]
    trade_date: Mapped[date] = mapped_column(nullable=False)
    collect_time: Mapped[t.DtTZ]
    prev_close: Mapped[t.Num12_4]
    open: Mapped[t.Num12_4]
    high: Mapped[t.Num12_4]
    low: Mapped[t.Num12_4]
    last: Mapped[t.ReqNum12_4]
    chg_rate: Mapped[t.Num8_4]
    created_at: Mapped[t.CreatedAt]
