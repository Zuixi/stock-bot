"""Task service: create, list, cancel tasks and dispatch messages to RabbitMQ."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.mq import publish_message
from app.core.redis import CacheClient
from app.repositories import task_repo
from app.schemas.common import PageParams
from app.schemas.task import FetchFinancialRequest, TaskOut
from app.services.universe_ingest import AnyDict, Sess

logger = logging.getLogger(__name__)
_TERMINAL = ("completed", "failed", "cancelled")


def _msg(tid: uuid.UUID, ttype: str, payload: AnyDict, by: uuid.UUID | None) -> AnyDict:
    return {
        "task_id": str(tid),
        "type": ttype,
        "payload": payload,
        "requested_by": str(by) if by else None,
    }


def _make_trigger(
    task_type: str, queue: str, note: Callable[[Any], str] | None = None
) -> Callable[[Sess, Any, uuid.UUID | None], Awaitable[TaskOut]]:
    async def _fn(db: Sess, req: Any, requested_by: uuid.UUID | None = None) -> TaskOut:
        payload = (
            {"type": req.type, **(req.params or {})}
            if task_type == "fetch_market_data"
            else req.model_dump(exclude_none=True)
        )
        task = await task_repo.create_task(db, task_type, payload, requested_by=requested_by)
        await db.commit()
        try:
            await publish_message(queue, _msg(task.id, task_type, payload, requested_by))
        except Exception as exc:
            await task_repo.update_task_status(
                db, task.id, "failed", error=f"publish failed: {exc}"
            )
            await db.commit()
            raise
        logger.info(f"Dispatched {task_type} task {task.id}{note(req) if note else ''}")
        return TaskOut.model_validate(task)

    return _fn


trigger_fetch_universe = _make_trigger(
    "fetch_universe", "universe.fetch", lambda r: f" for exchange={r.exchange}"
)
trigger_fetch_quotes = _make_trigger("fetch_quotes", "quotes.fetch")
trigger_fetch_daily_basic = _make_trigger("fetch_daily_basic", "daily_basic.fetch")
trigger_clustering = _make_trigger(
    "run_clustering", "clustering.run", lambda r: f", algorithm={r.algorithm}"
)
trigger_fetch_industry_metrics = _make_trigger(
    "fetch_industry_metrics", "industry_metrics.fetch", lambda r: f", industry={r.industry_key}"
)
trigger_fetch_securities = _make_trigger(
    "fetch_securities",
    "securities.fetch",
    lambda r: f", industry={r.industry_key} backfill_days={r.backfill_days}",
)
trigger_fetch_market_data = _make_trigger(
    "fetch_market_data", "market_data.fetch", lambda r: f", type={r.type}"
)


async def trigger_fetch_financial(
    db: Sess, req: FetchFinancialRequest, requested_by: uuid.UUID | None = None
) -> TaskOut:
    payload = req.model_dump(exclude_none=True)
    task = await task_repo.create_task(db, "fetch_financial", payload, requested_by=requested_by)
    await publish_message(
        "financial.fetch", _msg(task.id, "fetch_financial", payload, requested_by)
    )
    logger.info(f"Dispatched fetch_financial task {task.id} for {req.exchange}/{req.symbol}")
    return TaskOut.model_validate(task)


async def get_task(db: Sess, cache: CacheClient, task_id: uuid.UUID) -> TaskOut | None:
    key = f"task:status:{task_id}"
    if (cached := await cache.get(key)) and (out := TaskOut(**cached)).status in _TERMINAL:
        return out
    if (task := await task_repo.get_task(db, task_id)) is None:
        return None
    out = TaskOut.model_validate(task)
    await cache.set(key, out.model_dump(mode="json"), ttl=3600 if out.status in _TERMINAL else 10)
    return out


async def list_tasks(
    db: Sess,
    cache: CacheClient,
    type: str | None = None,
    status: str | None = None,
    page_params: PageParams | None = None,
) -> tuple[list[TaskOut], int]:
    pp = page_params or PageParams()
    tasks = await task_repo.list_tasks(
        db, task_type=type, status=status, offset=pp.offset, limit=pp.page_size
    )
    total = await task_repo.count_tasks(db, task_type=type, status=status)
    return [TaskOut.model_validate(t) for t in tasks], total


async def cancel_task(db: Sess, cache: CacheClient, task_id: uuid.UUID) -> bool:
    task = await task_repo.get_task(db, task_id)
    if task is None or task.status not in ("pending", "running"):
        return False
    await task_repo.update_task_status(db, task_id, "cancelled")
    await cache.delete(f"task:status:{task_id}")
    logger.info(f"Cancelled task {task_id}")
    return True
