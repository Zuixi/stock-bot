"""Async Redis client management for Auth Service."""

from collections.abc import AsyncGenerator

from redis.asyncio import ConnectionPool, Redis

from app.config import settings

_pool: ConnectionPool | None = None
_client: Redis | None = None


def get_redis_client() -> Redis:
    global _pool, _client
    if _client is None:
        _pool = ConnectionPool.from_url(
            settings.redis_url, decode_responses=True, max_connections=50
        )
        _client = Redis(connection_pool=_pool)
    return _client


async def close_redis() -> None:
    global _pool, _client
    if _client is not None:
        await _client.close()
        _client = None
    if _pool is not None:
        await _pool.disconnect()
        _pool = None


async def get_redis() -> AsyncGenerator[Redis, None]:
    yield get_redis_client()
