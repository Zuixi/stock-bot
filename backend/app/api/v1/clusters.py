"""Cluster endpoints: runs, distribution, members, explanations."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from app.api._routes import mount_gets
from app.api.deps import DbDep, PageSz
from app.schemas import cluster as sc
from app.schemas.common import PagedResponse, PageParams
from app.services import cluster_service as cs

router, _NS = APIRouter(), globals()
mount_gets(
    router,
    _NS,
    {"c": cs, "s": sc},
    """
limit /runs list_runs c. s.ClusteringRunOut 20:1:100 l
id404 /{run_id} get_run c. s.ClusteringRunOut ClusteringRun -
id404 /{run_id}/distribution get_distribution c. s.ClusterDistributionOut ClusteringRun -
id404 /{run_id}/explanations list_explanations c. s.ClusterExplanationOut - l
""",
)


@router.get("/{run_id}/members/{label}", response_model=PagedResponse[sc.ClusterMemberOut])
async def get_members(
    run_id: uuid.UUID,
    label: int,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: PageSz = 20,
) -> PagedResponse[sc.ClusterMemberOut]:
    pp = PageParams(page=page, page_size=page_size)
    items, total = await cs.get_members(db, run_id, label, pp)
    return PagedResponse.build(items=items, total=total, params=pp)
