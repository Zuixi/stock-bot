"""Sentiment workbench endpoints: 1-RTT bootstrap, analytics, sector crowding, and stock sentiment.

All endpoints return zero-copy raw JSON strings directly from Redis on cache hit (<2ms warm path),
with weak ETag 304 conditional caching and observability headers.
"""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.api.deps import CacheDep, DbDep, require_permissions
from app.services import sentiment_workbench_service as svc

router = APIRouter(
    tags=["sentiment-workbench"],
    dependencies=[require_permissions("research:read")],
)

_JSON_MEDIA = "application/json"
_CACHE_CONTROL = "private, max-age=60, stale-while-revalidate=300"


def _json_or_304(
    request: Request, response: Response, raw: str, cache_hit: bool, elapsed_ms: float
) -> Response:
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    etag = f'W/"{digest}"'
    headers = {
        "ETag": etag,
        "Cache-Control": _CACHE_CONTROL,
        "X-Cache": "HIT" if cache_hit else "MISS",
        "Server-Timing": f"total;dur={elapsed_ms:.2f}",
    }
    response.headers.update(headers)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=raw, media_type=_JSON_MEDIA, headers=headers)


@router.get("/sentiment/bootstrap")
async def get_sentiment_bootstrap(
    request: Request, response: Response, db: DbDep, cache: CacheDep
) -> Response:
    raw, hit, ms = await svc.get_sentiment_bootstrap_raw_with_meta(db, cache)
    return _json_or_304(request, response, raw, hit, ms)


@router.get("/sentiment/analytics")
async def get_sentiment_analytics(
    request: Request,
    response: Response,
    db: DbDep,
    cache: CacheDep,
    days: int = Query(default=250, ge=30, le=1260),
    benchmark: str = Query(default=svc.DEFAULT_BENCHMARK),
) -> Response:
    try:
        raw, hit, ms = await svc.get_sentiment_analytics_raw_with_meta(
            db, cache, days=days, benchmark_code=benchmark
        )
        return _json_or_304(request, response, raw, hit, ms)
    except KeyError:
        raise HTTPException(404, f"unknown benchmark: {benchmark}") from None


@router.get("/sentiment/sectors")
async def get_sector_sentiments(
    request: Request,
    response: Response,
    db: DbDep,
    cache: CacheDep,
    days: int = Query(default=120, ge=30, le=500),
) -> Response:
    raw, hit, ms = await svc.get_sector_sentiments_raw_with_meta(db, cache, days=days)
    return _json_or_304(request, response, raw, hit, ms)


@router.get("/sentiment/sectors/{industry_code}")
async def get_sector_sentiment_detail(
    industry_code: str,
    request: Request,
    response: Response,
    db: DbDep,
    cache: CacheDep,
    days: int = Query(default=120, ge=30, le=500),
) -> Response:
    try:
        raw, hit, ms = await svc.get_sector_sentiment_detail_raw_with_meta(
            db, cache, industry_code=industry_code, days=days
        )
        return _json_or_304(request, response, raw, hit, ms)
    except KeyError:
        raise HTTPException(404, f"sector sentiment not found: {industry_code}") from None


@router.get("/sentiment/stocks/{symbol}")
async def get_stock_sentiment_detail(
    symbol: str,
    request: Request,
    response: Response,
    db: DbDep,
    cache: CacheDep,
    days: int = Query(default=120, ge=30, le=500),
) -> Response:
    try:
        raw, hit, ms = await svc.get_stock_sentiment_detail_raw_with_meta(
            db, cache, symbol=symbol, days=days
        )
        return _json_or_304(request, response, raw, hit, ms)
    except KeyError:
        raise HTTPException(404, f"stock sentiment not found: {symbol}") from None
