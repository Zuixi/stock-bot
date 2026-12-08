"""Task repository: create and update async task state."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from app.models.task import Task
from app.repositories._pg import DB, get_by_pk_fn, scalars_all

get_task = get_by_pk_fn(Task)


def _conds(task_type: str | None, status: str | None) -> list[Any]:
    return [
        c
        for c in (
            Task.type == task_type if task_type else None,
            Task.status == status if status else None,
        )
        if c is not None
    ]


async def create_task(
    db: DB, task_type: str, payload: dict[str, Any] | None, requested_by: uuid.UUID | None = None
) -> Task:
    task = Task(type=task_type, payload=payload, status="pending", requested_by=requested_by)
    db.add(task)
    await db.flush()
    return task


async def update_task_status(
    db: DB,
    task_id: uuid.UUID,
    status: str,
    progress: int | None = None,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> Task | None:
    if (task := await db.get(Task, task_id)) is None:
        return None
    task.status = status
    for attr, val in (("progress", progress), ("result", result), ("error", error)):
        if val is not None:
            setattr(task, attr, val)
    if status == "running" and task.started_at is None:
        task.started_at = datetime.now(UTC)
    if status in ("completed", "failed", "cancelled"):
        task.finished_at = datetime.now(UTC)
    await db.flush()
    return task


async def list_tasks(
    db: DB,
    task_type: str | None = None,
    status: str | None = None,
    offset: int = 0,
    limit: int = 20,
) -> list[Task]:
    q = select(Task).where(*_conds(task_type, status)).order_by(Task.created_at.desc())
    return await scalars_all(db, q.offset(offset).limit(limit))


async def count_tasks(db: DB, task_type: str | None = None, status: str | None = None) -> int:
    q = select(func.count()).select_from(Task).where(*_conds(task_type, status))
    return (await db.execute(q)).scalar_one()
