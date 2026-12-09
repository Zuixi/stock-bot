"""Abstract base class and shared helpers for RabbitMQ consumer workers."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Any

from aio_pika.abc import AbstractIncomingMessage

from app.core.database import async_session_factory
from app.core.mq import QUEUES, get_mq_channel
from app.repositories import task_repo

logger = logging.getLogger(__name__)


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def require_date_range(payload: dict[str, Any]) -> tuple[date, date]:
    start, end = parse_date(payload.get("start_date")), parse_date(payload.get("end_date"))
    if start is None or end is None:
        raise ValueError("'start_date' and 'end_date' are required (YYYY-MM-DD)")
    if start > end:
        raise ValueError("start_date must be <= end_date")
    return start, end


class BaseWorker(ABC):
    """Consumes messages from a named queue and updates task state."""

    queue_key: str

    @abstractmethod
    async def process(self, task_id: uuid.UUID, payload: dict[str, Any]) -> dict[str, Any]: ...

    async def _commit_run(self, fn: Callable[[Any], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
        async with async_session_factory() as db:
            res = await fn(db)
            await db.commit()
        return {"status": "completed", **res}

    async def handle_message(self, message: AbstractIncomingMessage) -> None:
        async with message.process(requeue=False):
            try:
                body = json.loads(message.body)
                task_id, payload = uuid.UUID(body["task_id"]), body.get("payload", {})
            except (json.JSONDecodeError, KeyError, ValueError) as e:
                logger.error("Malformed message: %s — %s", message.body, e)
                return
            # Short-lived DB session to mark running -> release connection BEFORE long process()
            async with async_session_factory() as db:
                if await task_repo.update_task_status(db, task_id, "running") is None:
                    logger.warning("Task %s row not found when marking running", task_id)
                await db.commit()
            try:
                res = await self.process(task_id, payload)
                async with async_session_factory() as done_db:
                    await task_repo.update_task_status(
                        done_db, task_id, "completed", progress=100, result=res
                    )
                    await done_db.commit()
            except Exception as e:
                logger.exception("Task %s failed: %s", task_id, e)
                async with async_session_factory() as err_db:
                    await task_repo.update_task_status(err_db, task_id, "failed", error=str(e))
                    await err_db.commit()

    async def run(self) -> None:
        qname = QUEUES[self.queue_key]
        queue = await (await get_mq_channel()).get_queue(qname)
        logger.info("%s listening on %s", type(self).__name__, qname)
        await queue.consume(self.handle_message)
        await asyncio.get_event_loop().create_future()


class TuShareDateRangeWorker(BaseWorker):
    """Shared date-range TuShare ingestion worker (Quotes & DailyBasic)."""

    ingest_method: str

    async def _run_date_range(
        self, task_id: uuid.UUID, start: date, end: date, extra: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        from app.services.tushare_ingest import TuShareIngestService

        svc = TuShareIngestService()
        dates, fn = await self._get_trade_dates(svc, start, end), getattr(svc, self.ingest_method)
        upserted, saved, failed = 0, 0, []
        async with async_session_factory() as db:
            for td in dates:
                try:
                    res = await fn(db, td)
                    upserted += res.get("upserted", 0)
                    saved += res.get("saved", 0)
                except Exception as exc:
                    logger.warning("%s: failed for trade_date=%s: %s", type(self).__name__, td, exc)
                    failed.append(td)
        out: dict[str, Any] = {
            "status": "completed",
            **(extra or {}),
            "trade_dates_processed": len(dates),
            "trade_dates_failed": len(failed),
            "total_upserted": upserted,
            "total_saved": saved,
        }
        return {**out, "failed_dates": failed} if failed else out

    async def _get_trade_dates(self, service: Any, start: date, end: date) -> list[str]:
        s, e = start.strftime("%Y%m%d"), end.strftime("%Y%m%d")
        try:
            df = await service.client.fetch_trade_cal(
                exchange="SSE", start_date=s, end_date=e, is_open="1"
            )
            if not df.empty:
                return sorted(df["cal_date"].astype(str).tolist())
        except Exception as exc:
            logger.warning("%s: trade_cal failed, using weekdays: %s", type(self).__name__, exc)
        return [
            (start + timedelta(days=i)).strftime("%Y%m%d")
            for i in range((end - start).days + 1)
            if (start + timedelta(days=i)).weekday() < 5
        ]
