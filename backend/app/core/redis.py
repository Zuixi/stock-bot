"""Redis client and graceful JSON cache helper."""

import logging
import uuid
from collections.abc import AsyncGenerator
from typing import Any, cast

import orjson
import redis
import redis.asyncio as aioredis
from redis.asyncio import Redis

from app.config import settings

logger = logging.getLogger(__name__)
_REDIS_ERR = (ConnectionError, redis.exceptions.ConnectionError, redis.exceptions.TimeoutError)
_redis_pool: Redis | None = None


async def get_redis_pool() -> Redis:
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = aioredis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
    return _redis_pool


async def close_redis_pool() -> None:
    global _redis_pool
    if _redis_pool is not None:
        await _redis_pool.close()
        _redis_pool = None


async def get_redis() -> AsyncGenerator[Redis, None]:
    yield await get_redis_pool()


_RELEASE_LOCK_LUA = (
    'if redis.call("get", KEYS[1]) == ARGV[1] then '
    'return redis.call("del", KEYS[1]) else return 0 end'
)


class CacheClient:
    """Graceful Redis JSON cache (connection / serialization errors degrade to miss/skip)."""

    def __init__(self, redis: Redis, default_ttl: int = settings.redis_default_ttl) -> None:
        self._redis, self._default_ttl = redis, default_ttl

    async def get(self, key: str) -> Any | None:
        try:
            raw = await self._redis.get(key)
            return None if raw is None else orjson.loads(raw)
        except (*_REDIS_ERR, orjson.JSONDecodeError):
            logger.warning("Cache miss/decode error for key %s", key)
            return None

    async def get_raw(self, key: str) -> str | None:
        """Read cached JSON string directly without deserializing (zero-copy HTTP pass-through)."""
        try:
            raw = await self._redis.get(key)
            return raw if isinstance(raw, str) else None
        except _REDIS_ERR:
            logger.warning("Cache raw get error for key %s", key)
            return None

    async def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        try:
            data = orjson.dumps(value, default=str, option=orjson.OPT_NON_STR_KEYS)
            await self._redis.set(key, data, ex=ttl if ttl is not None else self._default_ttl)
        except (*_REDIS_ERR, TypeError):
            logger.warning("Cache set skipped for key %s", key)

    async def set_raw(self, key: str, raw_json: str | bytes, ttl: int | None = None) -> None:
        try:
            await self._redis.set(key, raw_json, ex=ttl if ttl is not None else self._default_ttl)
        except _REDIS_ERR:
            logger.warning("Cache raw set skipped for key %s", key)

    async def delete(self, *keys: str) -> int:
        try:
            return await self._redis.delete(*keys)
        except _REDIS_ERR:
            return 0

    async def delete_pattern(self, pattern: str) -> int:
        try:
            keys = await self._redis.keys(pattern)
            return await self._redis.delete(*keys) if keys else 0
        except _REDIS_ERR:
            return 0

    async def exists(self, key: str) -> bool:
        try:
            return bool(await self._redis.exists(key))
        except _REDIS_ERR:
            return False

    async def acquire_lock(self, key: str, ttl: int = 15) -> str | None:
        """Acquire a best-effort distributed lock; returns token on success or None."""
        token = uuid.uuid4().hex
        try:
            acquired = await self._redis.set(key, token, nx=True, ex=ttl)
            return token if acquired else None
        except _REDIS_ERR:
            logger.warning("Distributed lock acquire skipped for key %s", key)
            return None

    async def release_lock(self, key: str, token: str) -> None:
        """Release distributed lock only if owned by token (fail-safe on Redis error)."""
        try:
            if hasattr(self._redis, "eval"):
                res = self._redis.eval(_RELEASE_LOCK_LUA, 1, key, token)
                if hasattr(res, "__await__"):
                    await cast(Any, res)
            else:
                cur = await self._redis.get(key)
                if cur == token:
                    await self._redis.delete(key)
        except _REDIS_ERR:
            logger.warning("Distributed lock release skipped for key %s", key)
