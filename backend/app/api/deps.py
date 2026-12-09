"""FastAPI dependencies: DB session, Redis cache, auth guards, and shared query aliases."""

import asyncio
from collections.abc import AsyncGenerator
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import Depends, HTTPException, Query, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.principal import Principal
from app.core.auth.verifier import verifier
from app.core.database import get_db, get_read_db
from app.core.redis import CacheClient, get_redis

DbDep = Annotated[AsyncSession, Depends(get_db)]
ReadDbDep = Annotated[AsyncSession, Depends(get_read_db)]
RedisDep = Annotated[Redis, Depends(get_redis)]


async def get_cache(redis: RedisDep) -> AsyncGenerator[CacheClient, None]:
    yield CacheClient(redis)


CacheDep = Annotated[CacheClient, Depends(get_cache)]


async def get_current_user(request: Request) -> Principal:
    return await verifier.authenticate_request(request, required=True)


async def get_optional_user(request: Request) -> Principal:
    return await verifier.authenticate_request(request, required=False)


CurrentUserDep = Annotated[Principal, Depends(get_current_user)]
OptionalUserDep = Annotated[Principal, Depends(get_optional_user)]

DateQ = Annotated[date | None, Query(alias="date")]
DateStrQ = Annotated[str | None, Query(alias="date")]
DimQ = Literal["industry", "concept", "region"]
ModeQ = Annotated[Literal["close", "intraday"], Query()]
Lim100 = Annotated[int, Query(ge=1, le=100)]
PageSz = Annotated[int, Query(ge=1, le=200)]


def _guard(check_attr: str, kind: str, items: tuple[str, ...]) -> Any:
    async def _dep(principal: CurrentUserDep) -> Principal:
        if not getattr(principal, check_attr)(*items):
            raise HTTPException(403, f"Permission denied: required {kind} in {list(items)}")
        return principal

    return Depends(_dep)


def require_roles(*roles: str) -> Any:
    return _guard("has_role", "role", roles)


def require_permissions(*permissions: str) -> Any:
    return _guard("has_permission", "permission", permissions)


_CONCURRENCY_SEMAPHORES: dict[str, asyncio.Semaphore] = {}


def limit_concurrency(name: str, max_concurrent: int = 2) -> Any:
    """Return a FastAPI Depends() that caps concurrent executions under `name`."""
    if max_concurrent < 1:
        raise ValueError("max_concurrent must be >= 1")
    sem = _CONCURRENCY_SEMAPHORES.get(name)
    if sem is None:
        sem = asyncio.Semaphore(max_concurrent)
        _CONCURRENCY_SEMAPHORES[name] = sem

    async def _acquire() -> AsyncGenerator[None, None]:
        async with sem:
            yield

    return Depends(_acquire)
