"""User-defined tags global endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.api.deps import CacheDep, CurrentUserDep, DbDep
from app.schemas.stock import StockOut, TagSummary
from app.services import user_tag_service as uts

router = APIRouter()


async def _cached_list(
    cache: CacheDep, key: str, cls: type[Any], fetch: Any, **dump: Any
) -> list[Any]:
    if cached := await cache.get(key):
        return [cls(**r) for r in cached]
    res = await fetch()
    await cache.set(key, [r.model_dump(**dump) for r in res], ttl=300)
    return list(res)


@router.get("", response_model=list[TagSummary])
async def list_all_tags(db: DbDep, cache: CacheDep, user: CurrentUserDep) -> list[TagSummary]:
    assert user.user_id is not None
    return await _cached_list(
        cache,
        f"user:{user.user_id}:tags:all",
        TagSummary,
        lambda: uts.list_all_tags(db, user.user_id),
    )


@router.get("/{tag_name}/stocks", response_model=list[StockOut])
async def get_stocks_by_tag(
    tag_name: str, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> list[StockOut]:
    assert user.user_id is not None
    k = f"user:{user.user_id}:tags:stocks:{tag_name}"
    return await _cached_list(
        cache, k, StockOut, lambda: uts.get_stocks_by_tag(db, user.user_id, tag_name), mode="json"
    )
