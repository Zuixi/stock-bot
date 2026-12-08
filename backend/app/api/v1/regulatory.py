"""Regulatory anomaly radar endpoint (`GET /api/v1/market/regulatory-anomalies`)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CacheDep, DateStrQ
from app.schemas.regulatory import RegulatoryRadarOut
from app.services import regulatory_anomaly_service as ras

router = APIRouter(tags=["market"])


@router.get("/regulatory-anomalies", response_model=RegulatoryRadarOut)
async def get_regulatory_anomalies(
    cache: CacheDep, date_: DateStrQ = None, history_days: int = Query(default=10, ge=1, le=30)
) -> RegulatoryRadarOut:
    try:
        target = datetime.fromisoformat(date_).date() if date_ else None
        await ras.ensure_within_window(cache, target)
    except ValueError as exc:
        raise HTTPException(400, str(exc) or "date must be ISO format, e.g. 2026-10-19") from None
    return RegulatoryRadarOut(**await ras.get_radar(cache, target, history_days))
