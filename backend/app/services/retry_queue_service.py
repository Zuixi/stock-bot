"""失败任务指数退避重试队列与 dead letter（Redis，R1）。"""

from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.asyncio import Redis

from app.core import redis as redis_mod
from app.services.universe_ingest import AnyDict, read_redis_json_hash

logger = logging.getLogger(__name__)
IN_RETRY: ContextVar[bool] = ContextVar("retry_in_retry", default=False)
RETRY_KEY, ATTEMPTS_KEY, DEAD_KEY = "job:retry", "job:retry:attempts", "job:retry:dead"
DEAD_TTL, MAX_ATTEMPTS = 30 * 24 * 60 * 60, 5
BACKOFF_SECONDS: tuple[int, ...] = (60, 300, 900, 3600, 10800)


def _s(v: Any) -> str:
    return v.decode() if isinstance(v, bytes) else str(v)


async def _redis(c: Redis | None) -> Redis:
    return c if c is not None else await redis_mod.get_redis_pool()


async def enqueue(job_id: str, *, attempt: int = 0, client: Redis | None = None) -> datetime | None:
    try:
        r = await _redis(client)
        delay = BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)]
        next_at = datetime.now(UTC) + timedelta(seconds=delay)
        await r.zadd(RETRY_KEY, {job_id: next_at.timestamp()})
        await r.hset(ATTEMPTS_KEY, job_id, attempt + 1)
        logger.info(f"RETRY enqueued {job_id} attempt={attempt} at={next_at.isoformat()}")
        return next_at
    except Exception:  # noqa: BLE001
        logger.warning(f"retry enqueue dropped (job_id={job_id})", exc_info=True)
        return None


async def due_jobs(
    *, now: datetime | None = None, limit: int = 20, client: Redis | None = None
) -> list[str]:
    try:
        r, ts = await _redis(client), (now or datetime.now(UTC)).timestamp()
        ids = await r.zrangebyscore(RETRY_KEY, "-inf", ts, start=0, num=limit)
        if ids:
            await r.zrem(RETRY_KEY, *ids)
        return [_s(v) for v in ids]
    except Exception:  # noqa: BLE001
        logger.warning("retry due lookup failed", exc_info=True)
        return []


async def attempts_of(job_id: str, *, client: Redis | None = None) -> int:
    try:
        return int((await (await _redis(client)).hget(ATTEMPTS_KEY, job_id)) or 0)
    except Exception:  # noqa: BLE001
        return 0


async def is_queued(job_id: str, *, client: Redis | None = None) -> bool:
    try:
        return await (await _redis(client)).zscore(RETRY_KEY, job_id) is not None
    except Exception:  # noqa: BLE001
        return False


async def clear(job_id: str, *, client: Redis | None = None) -> None:
    try:
        r = await _redis(client)
        await r.hdel(ATTEMPTS_KEY, job_id)
        await r.zrem(RETRY_KEY, job_id)
    except Exception:  # noqa: BLE001
        logger.warning(f"retry clear failed (job_id={job_id})", exc_info=True)


async def retry_or_dead(job_id: str, error: str, *, client: Redis | None = None) -> str:
    attempt = await attempts_of(job_id, client=client)
    if attempt >= MAX_ATTEMPTS:
        try:
            r, at = await _redis(client), datetime.now(UTC).isoformat(timespec="seconds")
            entry = {"job_id": job_id, "error": error[:500], "attempts": attempt + 1, "at": at}
            await r.hset(DEAD_KEY, job_id, json.dumps(entry, ensure_ascii=False))
            await r.expire(DEAD_KEY, DEAD_TTL)
            await r.hdel(ATTEMPTS_KEY, job_id)
            await r.zrem(RETRY_KEY, job_id)
            logger.error(f"RETRY dead letter {job_id} attempts={attempt + 1}: {error[:200]}")
        except Exception:  # noqa: BLE001
            logger.warning(f"retry dead-letter write failed (job_id={job_id})", exc_info=True)
        return "dead"
    enq = await enqueue(job_id, attempt=attempt, client=client)
    return "retry" if enq is not None else "dropped"


async def list_queued(*, limit: int = 50, client: Redis | None = None) -> list[AnyDict]:
    try:
        items = await (await _redis(client)).zrange(RETRY_KEY, 0, limit - 1, withscores=True)
    except Exception:  # noqa: BLE001
        return []
    out: list[AnyDict] = []
    for m, sc in items:
        jid, at = _s(m), datetime.fromtimestamp(float(sc), tz=UTC).isoformat()
        att = await attempts_of(jid, client=client)
        out.append({"job_id": jid, "next_attempt_at": at, "attempts": att})
    return out


async def list_dead(*, limit: int = 50, client: Redis | None = None) -> list[AnyDict]:
    try:
        items = await read_redis_json_hash(client, DEAD_KEY)
    except Exception:  # noqa: BLE001
        return []
    return sorted(items, key=lambda i: str(i.get("at", "")), reverse=True)[:limit]
