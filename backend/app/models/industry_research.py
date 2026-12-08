"""Industry research workbench ORM models."""

from __future__ import annotations

from sqlalchemy import Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class _IndBase(Base):
    __abstract__ = True
    id: Mapped[t.IntPK]
    industry_key: Mapped[t.Str32]
    created_at: Mapped[t.CreatedAt]


class IndustryMetric(_IndBase):
    __tablename__ = "industry_metrics"
    __table_args__ = t.tbl(
        "u:uq_industry_metrics_key:industry_key,stock_id,metric_key,source,freq,period "
        "i:idx_industry_metrics_lookup:industry_key,metric_key,period "
        "i:idx_industry_metrics_industry:industry_key"
    )
    stock_id: Mapped[t.Int0S]
    metric_key: Mapped[t.Str64]
    source: Mapped[str] = t.src("mock")
    source_tier: Mapped[str] = t.src("manual", 16)
    freq: Mapped[str] = t.src("monthly", 16)
    period: Mapped[t.DateCol]
    published_at: Mapped[t.OptDtTZ]
    caliber_version: Mapped[t.OptStr32]
    value: Mapped[t.Num18_4]
    unit: Mapped[t.OptStr16]
    extra: Mapped[t.OptJson]


class IndustryReferencePoint(_IndBase):
    __tablename__ = "industry_reference_points"
    __table_args__ = t.tbl(
        "u:uq_industry_reference_points:industry_key,metric_key,label,effective_from "
        "i:idx_industry_reference_lookup:industry_key,metric_key,effective_from"
    )
    metric_key: Mapped[t.Str64]
    label: Mapped[t.Str64]
    value: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    effective_from: Mapped[t.DateCol]
    note: Mapped[t.OptText]


class IndustrySignal(_IndBase):
    __tablename__ = "industry_signals"
    __table_args__ = t.tbl(
        "u:uq_industry_signals_date:industry_key,effective_date "
        "i:idx_industry_signals_lookup:industry_key,effective_date"
    )
    phase: Mapped[t.Str16]
    signal_type: Mapped[t.Str16]
    positions: Mapped[list | None] = mapped_column(JSONB)
    reason: Mapped[t.OptText]
    basis: Mapped[t.OptJson]
    effective_date: Mapped[t.DateCol]


class IndustryKnowledge(_IndBase):
    __tablename__ = "industry_knowledge"
    __table_args__ = t.tbl("i:idx_industry_knowledge_lookup:industry_key,kind,sort")
    kind: Mapped[t.Str16]
    payload: Mapped[t.ReqJson]
    sort: Mapped[t.Int0S]


class IndustryIngestState(_IndBase):
    __tablename__ = "industry_ingest_state"
    __table_args__ = t.tbl("u:uq_ingest_state_source:industry_key,source")
    source: Mapped[t.Str32]
    last_success_at: Mapped[t.OptDtTZ]
    last_checked_at: Mapped[t.OptDtTZ]
    last_period: Mapped[t.OptDate]
    content_hash: Mapped[t.OptStr64]
    next_due_at: Mapped[t.OptDtTZ]
    stats: Mapped[t.OptJson]
    updated_at: Mapped[t.UpdatedAt]
