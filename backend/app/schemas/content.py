"""Content feed and user content state schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ContentStateStatus = Literal["read", "processed", "ignored", "archived"]


class ContentEntityOut(BaseModel):
    entity_type: str
    entity_id: str


class ContentMetricOut(BaseModel):
    metric_key: str
    period: str | None = None
    value: float | None = None
    value_text: str | None = None
    unit: str | None = None
    source_span: dict[str, Any]


class ContentItemOut(BaseModel):
    id: int
    content_type: str
    source_name: str
    publisher_tier: str
    publisher: str | None = None
    title: str
    published_at: datetime
    ingested_at: datetime
    url: str
    extracted: dict[str, Any] = Field(default_factory=dict)
    review_status: str
    user_state: str | None = None
    entities: list[ContentEntityOut] = Field(default_factory=list)
    metrics: list[ContentMetricOut] = Field(default_factory=list)
    effective: bool | None = None
    ineffective_reasons: list[str] = Field(default_factory=list)


class ContentStateIn(BaseModel):
    status: ContentStateStatus
    note: str | None = Field(default=None, max_length=2000)
