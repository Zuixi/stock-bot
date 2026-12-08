"""Unified metric read surface (`/api/v1/metrics`)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CacheDep, DbDep, require_permissions
from app.core.exceptions import not_found_response
from app.schemas.industry import MetricLatestOut, MetricSeriesOut
from app.services import industry_metric_service as service

router = APIRouter(dependencies=[require_permissions("research:read")])
SERIES_CACHE_KEY = "metrics:series:{scope}:{metric}:{range}"


def _series_cache_key(scope: str, metric: str, rng: str, as_of: date | None = None) -> str:
    key = SERIES_CACHE_KEY.format(scope=scope, metric=metric, range=rng)
    return f"{key}:asof={as_of.isoformat()}" if as_of is not None else key


def _clean_keys(keys: list[str] | None) -> list[str] | None:
    return None if keys is None else list(dict.fromkeys(k.strip() for k in keys if k.strip()))


@router.get("/latest", response_model=list[MetricLatestOut])
async def get_latest_metrics(
    db: DbDep,
    scope_keys: list[str] | None = Query(None),
    metric_keys: list[str] | None = Query(None),
    as_of: date | None = None,
) -> list[MetricLatestOut]:
    scope_keys, metric_keys = _clean_keys(scope_keys), _clean_keys(metric_keys)
    if metric_keys is not None and not metric_keys:
        raise HTTPException(422, "metric_keys 不得为空列表：省略该参数才表示'全部已登记指标'")
    if scope_keys is not None and not scope_keys:
        raise HTTPException(422, "scope_keys 不得为空列表：省略该参数才表示'全部 scope'")
    try:
        return await service.get_latest_metrics_across_scopes(
            db, scope_keys=scope_keys, metric_keys=metric_keys
        )
    except service.UnknownIndustryError as exc:
        raise not_found_response("Scope", ", ".join(scope_keys or [])) from exc
    except service.UnknownMetricError as exc:
        raise not_found_response("Metric", ", ".join(metric_keys or [])) from exc


@router.get("/series", response_model=MetricSeriesOut)
async def get_series(
    db: DbDep,
    cache: CacheDep,
    scope_key: str = Query(...),
    metric_key: str = Query(...),
    range: str = service.SERIES_DEFAULT_RANGE,
    as_of: date | None = None,
) -> MetricSeriesOut:
    parsed = service.parse_series_range(range)
    if parsed is None:
        raise HTTPException(422, f"非法 range: {range!r}；应形如 30d / 6w / 3m / 1y 或 all")
    key = _series_cache_key(scope_key, metric_key, parsed.text, as_of)
    try:
        if (cached := await cache.get(key)) is not None:
            return MetricSeriesOut(**cached)
        out = await service.get_series(db, scope_key, metric_key, parsed.text, as_of=as_of)
    except service.UnknownIndustryError as exc:
        raise not_found_response("Scope", scope_key) from exc
    except service.UnknownMetricError as exc:
        raise not_found_response("Metric", metric_key) from exc
    await cache.set(key, out.model_dump(mode="json"), ttl=service.SERIES_CACHE_TTL)
    return out
