"""Cluster service: runs, distribution, members, explanations."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import CacheClient
from app.repositories import cluster_repo
from app.schemas.cluster import (
    ClusterDistributionItem,
    ClusterDistributionOut,
    ClusterExplanationOut,
    ClusteringRunOut,
    ClusterMemberOut,
)
from app.schemas.common import PageParams


async def list_runs(
    db: AsyncSession, cache: CacheClient, limit: int = 20
) -> list[ClusteringRunOut]:
    ck = f"cluster:runs:{limit}"
    if cached := await cache.get(ck):
        return [ClusteringRunOut(**r) for r in cached]
    res = [ClusteringRunOut.model_validate(r) for r in await cluster_repo.list_runs(db, limit)]
    await cache.set(ck, [r.model_dump(mode="json") for r in res], ttl=1800)
    return res


async def get_run(
    db: AsyncSession, cache: CacheClient, run_id: uuid.UUID
) -> ClusteringRunOut | None:
    ck = f"cluster:run:{run_id}"
    if cached := await cache.get(ck):
        return ClusteringRunOut(**cached)
    if (run := await cluster_repo.get_run(db, run_id)) is None:
        return None
    out = ClusteringRunOut.model_validate(run)
    await cache.set(ck, out.model_dump(mode="json"), ttl=3600)
    return out


async def get_distribution(
    db: AsyncSession, cache: CacheClient, run_id: uuid.UUID
) -> ClusterDistributionOut | None:
    if await cluster_repo.get_run(db, run_id) is None:
        return None
    ck = f"cluster:dist:{run_id}"
    if cached := await cache.get(ck):
        return ClusterDistributionOut(**cached)
    rows = await cluster_repo.get_cluster_distribution(db, run_id)
    total = sum(cnt for _, cnt in rows)
    dist = [
        ClusterDistributionItem(
            cluster_label=lb, count=cnt, percentage=round(cnt / total * 100, 2) if total else 0.0
        )
        for lb, cnt in rows
    ]
    out = ClusterDistributionOut(run_id=run_id, total=total, distribution=dist)
    await cache.set(ck, out.model_dump(mode="json"), ttl=1800)
    return out


async def get_members(
    db: AsyncSession, run_id: uuid.UUID, cluster_label: int, page_params: PageParams
) -> tuple[list[ClusterMemberOut], int]:
    rows, total = await cluster_repo.get_cluster_members(
        db, run_id, cluster_label, page_params.offset, page_params.page_size
    )
    return [ClusterMemberOut(**r) for r in rows], total


async def list_explanations(
    db: AsyncSession, cache: CacheClient, run_id: uuid.UUID
) -> list[ClusterExplanationOut]:
    ck = f"cluster:explanations:{run_id}"
    if cached := await cache.get(ck):
        return [ClusterExplanationOut(**e) for e in cached]
    res = [
        ClusterExplanationOut.model_validate(e)
        for e in await cluster_repo.list_explanations(db, run_id)
    ]
    await cache.set(ck, [e.model_dump(mode="json") for e in res], ttl=1800)
    return res
