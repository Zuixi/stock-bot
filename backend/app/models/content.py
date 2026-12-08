"""Content fact layer & user content state ORM models."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import Index, Numeric, String, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class ContentItem(Base):
    __tablename__ = "content_items"
    __table_args__ = t.tbl(
        "u:uq_content_items_source_hash:source_name,raw_hash "
        "i:ix_content_items_type_published:content_type,published_at "
        "i:ix_content_items_published:published_at i:ix_content_items_review:review_status",
        t.ck(
            "chk_content_items_review_status",
            "review_status IN ('auto','pending','confirmed','rejected')",
        ),
    )
    id: Mapped[t.BigIntPK]
    content_type: Mapped[t.Str24]
    source_name: Mapped[t.Str32]
    publisher_tier: Mapped[t.Str16]
    publisher: Mapped[t.OptStr128]
    title: Mapped[t.ReqText]
    published_at: Mapped[t.DtTZ]
    ingested_at: Mapped[t.CreatedAt]
    url: Mapped[t.ReqText]
    raw_hash: Mapped[t.Str64]
    extracted: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    extract_version: Mapped[t.OptInt]
    extract_confidence: Mapped[float | None] = mapped_column(Numeric(4, 3))
    review_status: Mapped[str] = t.sdef("auto")
    created_at: Mapped[t.CreatedAt]


class ContentEntity(Base):
    __tablename__ = "content_entities"
    __table_args__ = t.tbl("i:ix_content_entities_entity:entity_type,entity_id")
    content_id: Mapped[int] = t.fk("content_items.id", big=True, pk=True)
    entity_type: Mapped[str] = mapped_column(String(24), primary_key=True)
    entity_id: Mapped[str] = mapped_column(String(64), primary_key=True)


class ContentMetric(Base):
    __tablename__ = "content_metrics"
    __table_args__ = t.tbl(
        "u:uq_content_metrics_key:content_id,entity_id,metric_key,period "
        "i:ix_content_metrics_entity:entity_type,entity_id,metric_key",
        Index(
            "uq_content_metrics_key_nullperiod",
            "content_id",
            "entity_id",
            "metric_key",
            unique=True,
            postgresql_where=text("period IS NULL"),
        ),
    )
    id: Mapped[t.BigIntPK]
    content_id: Mapped[int] = t.fk("content_items.id", big=True)
    entity_type: Mapped[t.Str24]
    entity_id: Mapped[t.Str64]
    metric_key: Mapped[t.Str64]
    period: Mapped[t.OptStr16]
    value: Mapped[t.Num18_4]
    value_text: Mapped[t.OptText]
    unit: Mapped[t.OptStr16]
    source_span: Mapped[t.ReqJson]
    created_at: Mapped[t.CreatedAt]


class UserContentState(Base):
    __tablename__ = "user_content_state"
    __table_args__ = (
        t.ck(
            "chk_user_content_state_status",
            "status IN ('new','read','processed','ignored','archived')",
        ),
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    content_id: Mapped[int] = t.fk("content_items.id", big=True, pk=True)
    status: Mapped[str] = t.sdef("new")
    note: Mapped[t.OptText]
    updated_at: Mapped[t.UpdatedAt]
