"""Industry research workbench endpoints (`/api/v1/industries`)."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any, Literal, TypeVar

from fastapi import APIRouter, Query

from app.api._routes import bind_get
from app.api.deps import CacheDep, DbDep, require_permissions
from app.core.exceptions import not_found_response
from app.schemas import industry as si
from app.services import industry_knowledge_service as ks
from app.services import industry_metric_service as svc
from app.services import securities_service as ss

router, _NS = APIRouter(dependencies=[require_permissions("research:read")]), globals()
_T = TypeVar("_T")


async def _call(coro: Awaitable[_T], industry_key: str, metric_key: str | None = None) -> _T:
    try:
        return await coro
    except svc.UnknownIndustryError as exc:
        raise not_found_response("Industry", industry_key) from exc
    except svc.UnknownMetricError as exc:
        raise not_found_response("Metric", metric_key or "") from exc


for _p, _n, _m, _r in (
    ("/{industry_key}/companies", "get_industry_companies", svc, si.IndustryCompaniesOut),
    ("/{industry_key}/knowledge", "get_industry_knowledge", ks, si.IndustryKnowledgeOut),
):

    def _mk(mod: Any = _m, fn: str = _n) -> Any:
        async def _ep(industry_key: str, db: DbDep) -> Any:
            return await _call(getattr(mod, fn)(db, industry_key), industry_key)

        return _ep

    bind_get(router, _NS, _p, _n, _mk(), _r)


@router.get("", response_model=list[si.IndustrySummaryOut])
async def list_industries(db: DbDep) -> list[si.IndustrySummaryOut]:
    return await svc.list_industries(db)


@router.get("/{industry_key}/dashboard", response_model=si.DashboardOut)
async def get_dashboard(industry_key: str, db: DbDep, cache: CacheDep) -> si.DashboardOut:
    return await _call(svc.get_dashboard(db, cache, industry_key), industry_key)


@router.get("/{industry_key}/metrics/latest", response_model=list[si.MetricLatestOut])
async def get_latest_metrics(
    industry_key: str, db: DbDep, group: str | None = None
) -> list[si.MetricLatestOut]:
    return await _call(svc.get_latest_metrics(db, industry_key, group=group), industry_key)


@router.get("/{industry_key}/metrics/{metric_key}/history", response_model=si.MetricHistoryOut)
async def get_metric_history(
    industry_key: str,
    metric_key: str,
    db: DbDep,
    limit: int = Query(default=500, ge=1, le=5000),
    freq: str | None = None,
    source: str | None = None,
) -> si.MetricHistoryOut:
    c = svc.get_metric_history(db, industry_key, metric_key, limit=limit, freq=freq, source=source)
    return await _call(c, industry_key, metric_key)


@router.get("/{industry_key}/securities", response_model=si.IndustrySecuritiesOut)
async def get_industry_securities(
    industry_key: str,
    db: DbDep,
    type: Literal["etf", "cb"] = Query(...),
    limit: int = Query(default=90, ge=1, le=1000),
) -> si.IndustrySecuritiesOut:
    c = ss.get_industry_securities(db, industry_key, sec_type=type, limit=limit)
    return await _call(c, industry_key)


@router.post(
    "/{industry_key}/metrics/batch",
    response_model=si.MetricBatchResponse,
    status_code=200,
    dependencies=[require_permissions("research:manage")],
)
async def batch_upsert_metrics(
    industry_key: str, req: si.MetricBatchRequest, db: DbDep
) -> si.MetricBatchResponse:
    items = [it.model_dump() for it in req.items]
    c = svc.batch_upsert_metrics(db, industry_key, items, recompute_derived=req.recompute_derived)
    return si.MetricBatchResponse(**await _call(c, industry_key))
