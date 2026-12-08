"""Daily Basic worker: fetches fundamental indicators via TuShare daily_basic API."""

from __future__ import annotations

import uuid
from typing import Any

from app.workers.base_worker import TuShareDateRangeWorker, require_date_range


class DailyBasicWorker(TuShareDateRangeWorker):
    queue_key = "daily_basic.fetch"
    ingest_method = "ingest_daily_basic"

    async def process(self, task_id: uuid.UUID, payload: dict[str, Any]) -> dict[str, Any]:
        start, end = require_date_range(payload)
        return await self._run_date_range(task_id, start, end)
