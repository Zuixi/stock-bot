"""Ingestion ledger and data-quality ORM models."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class IngestBatch(Base):
    __tablename__ = "ingest_batches"
    __table_args__ = t.tbl(
        "u:uq_ingest_batches_partition:domain,business_date,source,capture_kind,params_hash "
        "i:ix_ingest_batches_domain_date:domain,business_date "
        "i:ix_ingest_batches_status:status,started_at"
    )
    id: Mapped[t.BigIntPK]
    domain: Mapped[t.Str48]
    business_date: Mapped[t.DateCol]
    source: Mapped[t.Str32]
    capture_kind: Mapped[str] = t.src("eod_full", 16)
    params_hash: Mapped[t.Str64]
    raw_path: Mapped[t.OptText]
    content_hash: Mapped[t.OptStr64]
    rows_fetched: Mapped[t.Int0]
    rows_accepted: Mapped[t.Int0]
    rows_quarantined: Mapped[t.Int0]
    status: Mapped[str] = t.src("pending", 16)
    started_at: Mapped[t.CreatedAt]
    finished_at: Mapped[t.OptDtTZ]
    error: Mapped[t.OptText]


class IngestQuarantine(Base):
    __tablename__ = "ingest_quarantine"
    __table_args__ = t.tbl(
        "i:ix_ingest_quarantine_domain_date:domain,business_date "
        "i:ix_ingest_quarantine_reason:reason_code,created_at"
    )
    id: Mapped[t.BigIntPK]
    batch_id: Mapped[int | None] = t.fk("ingest_batches.id", big=True, null=True)
    domain: Mapped[t.Str48]
    business_date: Mapped[t.DateCol]
    reason_code: Mapped[t.Str64]
    row_key: Mapped[t.OptStr64]
    payload: Mapped[t.ReqJson]
    created_at: Mapped[t.CreatedAt]


class DataQualityRun(Base):
    __tablename__ = "data_quality_runs"
    __table_args__ = t.tbl(
        "i:ix_data_quality_runs_key_checked:expectation_key,checked_at "
        "i:ix_data_quality_runs_run:run_id"
    )
    id: Mapped[t.BigIntPK]
    run_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    expectation_key: Mapped[str] = mapped_column(String(96), nullable=False)
    domain: Mapped[t.Str48]
    business_date: Mapped[t.OptDate]
    severity: Mapped[t.Str8]
    status: Mapped[t.Str8]
    observed: Mapped[t.Num20_4]
    threshold: Mapped[t.Num20_4]
    detail: Mapped[t.OptJson]
    checked_at: Mapped[t.CreatedAt]
