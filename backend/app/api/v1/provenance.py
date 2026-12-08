"""Metric provenance endpoints (`/api/v1/provenance`)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.deps import CacheDep, DateQ, DbDep
from app.services import lineage_registry, market_day_service, provenance_service
from app.services.industry_registry import find_metric

router = APIRouter()
_CACHE_TTL = 60


@router.get("")
async def list_metrics() -> dict[str, list[dict[str, str]]]:
    items = [
        {"key": i.key, "label": i.label, "unit": i.unit, "caliber_version": i.caliber_version}
        for i in lineage_registry.METRICS.values()
    ]
    return {"items": items}


@router.get("/{metric_key}")
async def get_provenance(
    metric_key: str, db: DbDep, cache: CacheDep, date_: DateQ = None, scope_key: str | None = None
) -> dict:
    lineage = lineage_registry.get(metric_key)
    if lineage is None and find_metric(metric_key) is None:
        raise HTTPException(404, f"unknown metric_key: {metric_key}")
    if lineage is not None and lineage.scope_required and not scope_key:
        raise HTTPException(404, f"metric {metric_key} requires scope_key")
    day = date_
    if day is None:
        if (latest := await market_day_service.resolve_latest_complete_day(db)) is None:
            raise HTTPException(503, "NO_COMPLETE_TRADING_DAY")
        day = latest.day
    key = f"market:provenance:{metric_key}:{day.isoformat()}:{scope_key or '-'}"
    if isinstance(cached := await cache.get(key), dict):
        return cached
    if (
        payload := await provenance_service.build(
            db, metric_key=metric_key, day=day, scope_key=scope_key
        )
    ) is None:
        raise HTTPException(404, f"unsupported scope for {metric_key}")
    await cache.set(key, payload, ttl=_CACHE_TTL)
    return payload
