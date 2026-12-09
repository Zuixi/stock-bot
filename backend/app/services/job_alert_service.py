"""定时任务失败登记（Redis hash job:failures，7 天保留，异常静默降级）。"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from redis.asyncio import Redis

from app.core.redis import get_redis_pool
from app.services.universe_ingest import read_redis_json_hash

logger = logging.getLogger(__name__)
JOB_FAILURES_KEY = "job:failures"
JOB_FAILURES_TTL = 604800
MAX_ERROR_CHARS = 500
RETENTION = timedelta(days=7)
_SH_TZ = ZoneInfo("Asia/Shanghai")


async def record_job_failure(job_id: str, error: str, *, client: Redis | None = None) -> None:
    """登记一次 job 失败（单 job 仅保留最新一条），任何异常静默降级。"""
    at = datetime.now(_SH_TZ).isoformat(timespec="microseconds")
    entry = {"job_id": job_id, "error": error[:MAX_ERROR_CHARS], "at": at}
    try:
        r = client if client is not None else await get_redis_pool()
        await r.hset(JOB_FAILURES_KEY, job_id, json.dumps(entry, ensure_ascii=False))
        await r.expire(JOB_FAILURES_KEY, JOB_FAILURES_TTL)
    except Exception:  # noqa: BLE001
        logger.warning("job failure alert dropped (job_id=%s)", job_id, exc_info=True)


async def list_job_failures(
    limit: int = 20, *, client: Redis | None = None
) -> list[dict[str, Any]]:
    """按时间倒序返回 7 天内最近失败的 job（Redis 不可用返回空列表）。"""
    try:
        r = client if client is not None else await get_redis_pool()
        items = await read_redis_json_hash(r, JOB_FAILURES_KEY)
    except Exception:  # noqa: BLE001
        logger.warning("job failure list unavailable", exc_info=True)
        return []
    cutoff = (datetime.now(_SH_TZ) - RETENTION).isoformat(timespec="microseconds")
    out = [
        {**e, "error": str(e["error"])[:MAX_ERROR_CHARS]}
        for e in items
        if {"job_id", "error", "at"} <= set(e) and str(e["at"]) >= cutoff
    ]
    out.sort(key=lambda e: str(e["at"]), reverse=True)
    return out[:limit]
