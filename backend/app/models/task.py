"""Async task state ORM model."""

from __future__ import annotations

from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t

TASK_STATUS_CHECK = t.ck(
    "chk_task_status", "status IN ('pending', 'running', 'completed', 'failed', 'cancelled')"
)


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = t.tbl(
        "i:idx_tasks_status:status i:idx_tasks_type:type "
        "i:idx_tasks_created:created_at i:idx_tasks_requested_by:requested_by",
        TASK_STATUS_CHECK,
    )
    id: Mapped[t.UuidPK]
    type: Mapped[str] = mapped_column(nullable=False)
    payload: Mapped[t.OptJson]
    status: Mapped[str] = mapped_column(default="pending", nullable=False)
    progress: Mapped[int] = mapped_column(default=0)
    result: Mapped[t.OptJson]
    error: Mapped[t.OptText]
    requested_by: Mapped[t.OptUuid]
    started_at: Mapped[t.OptDtTZ]
    finished_at: Mapped[t.OptDtTZ]
    created_at: Mapped[t.CreatedAt]
