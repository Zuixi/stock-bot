"""User-saved strategy configuration ORM model."""

from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class UserStrategy(Base):
    """Persisted user strategy configuration derived from an institutional template."""

    __tablename__ = "user_strategies"
    __table_args__ = t.tbl("i:idx_user_strategies_user_updated:user_id,updated_at")

    id: Mapped[t.BigIntPK]
    user_id: Mapped[t.UuidCol]
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[t.OptText]
    base_template_key: Mapped[t.Str32]
    config: Mapped[t.ReqJson]
    created_at: Mapped[t.CreatedAt]
    updated_at: Mapped[t.UpdatedAt]
