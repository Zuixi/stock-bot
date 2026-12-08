"""Backtest run ledger ORM model."""

from __future__ import annotations

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class BacktestRun(Base):
    __tablename__ = "backtest_runs"
    __table_args__ = t.tbl("i:idx_backtest_runs_rule:rule_key,window_to")
    id: Mapped[t.IntPK]
    rule_key: Mapped[t.Str32]
    rule_version: Mapped[t.Str32]
    scope_type: Mapped[str] = t.src("industry", 16)
    scope_keys: Mapped[list[str]] = mapped_column(ARRAY(String(32)), nullable=False)
    window_from: Mapped[t.DateCol]
    window_to: Mapped[t.DateCol]
    horizons: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False)
    benchmark: Mapped[t.Str16]
    split: Mapped[t.ReqJson]
    pit_enforced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stats: Mapped[t.ReqJson]
    created_at: Mapped[t.CreatedAt]
