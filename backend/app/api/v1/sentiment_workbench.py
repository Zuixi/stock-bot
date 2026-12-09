"""Sentiment workbench endpoints: 1-RTT bootstrap, analytics, sector crowding, and stock sentiment.

All endpoints return zero-copy raw JSON strings directly from Redis on cache hit (<2ms warm path).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Response

from app.api.deps import CacheDep, DbDep, require_permissions
from app.services import sentiment_workbench_service as svc

router = APIRouter(
    tags=["sentiment-workbench"],
    dependencies=[require_permissions("research:read")],
)

_JSON_MEDIA = "application/json"


@router.get("/sentiment/bootstrap")
async def get_sentiment_bootstrap(db: DbDep, cache: CacheDep) -> Response:
    raw = await svc.get_sentiment_bootstrap_raw(db, cache)
    return Response(content=raw, media_type=_JSON_MEDIA)


@router.get("/sentiment/analytics")
async def get_sentiment_analytics(
    db: DbDep,
    cache: CacheDep,
    days: int = Query(default=250, ge=30, le=1260),
    benchmark: str = Query(default=svc.DEFAULT_BENCHMARK),
) -> Response:
    try:
        raw = await svc.get_sentiment_analytics_raw(db, cache, days=days, benchmark_code=benchmark)
        return Response(content=raw, media_type=_JSON_MEDIA)
    except KeyError:
        raise HTTPException(404, f"unknown benchmark: {benchmark}") from None


@router.get("/sentiment/sectors")
async def get_sector_sentiments(
    db: DbDep,
    cache: CacheDep,
    days: int = Query(default=120, ge=30, le=500),
) -> Response:
    raw = await svc.get_sector_sentiments_raw(db, cache, days=days)
    return Response(content=raw, media_type=_JSON_MEDIA)


@router.get("/sentiment/sectors/{industry_code}")
async def get_sector_sentiment_detail(
    industry_code: str,
    db: DbDep,
    cache: CacheDep,
    days: int = Query(default=120, ge=30, le=500),
) -> Response:
    try:
        raw = await svc.get_sector_sentiment_detail_raw(
            db, cache, industry_code=industry_code, days=days
        )
        return Response(content=raw, media_type=_JSON_MEDIA)
    except KeyError:
        raise HTTPException(404, f"sector sentiment not found: {industry_code}") from None


@router.get("/sentiment/stocks/{symbol}")
async def get_stock_sentiment_detail(
    symbol: str,
    db: DbDep,
    cache: CacheDep,
    days: int = Query(default=120, ge=30, le=500),
) -> Response:
    try:
        raw = await svc.get_stock_sentiment_detail_raw(db, cache, symbol=symbol, days=days)
        return Response(content=raw, media_type=_JSON_MEDIA)
    except KeyError:
        raise HTTPException(404, f"stock sentiment not found: {symbol}") from None
