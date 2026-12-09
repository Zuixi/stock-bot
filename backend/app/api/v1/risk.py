"""Risk Management Workbench API endpoints (`/api/v1/risk`)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response

from app.api.deps import CacheDep, CurrentUserDep, DbDep, ReadDbDep
from app.schemas import risk as sr
from app.services import risk_service as svc

router = APIRouter()


def _set_cache_header(response: Response) -> None:
    hit = svc.consume_last_cache_hit()
    if hit is not None:
        response.headers["X-Cache"] = "HIT" if hit else "MISS"


@router.get("/portfolio", response_model=sr.RiskPortfolioOut)
async def get_portfolio(db: ReadDbDep, user: CurrentUserDep) -> sr.RiskPortfolioOut:
    assert user.user_id is not None
    return await svc.get_portfolio_readonly(db, user.user_id)


@router.put("/portfolio", response_model=sr.RiskPortfolioOut)
async def update_portfolio(
    payload: sr.RiskPortfolioUpdateIn, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> sr.RiskPortfolioOut:
    assert user.user_id is not None
    out = await svc.update_portfolio(db, user.user_id, payload)
    await db.commit()
    await svc.invalidate_user_risk_cache(cache, user.user_id)
    return out


@router.post("/positions", response_model=sr.RiskPositionRecordOut, status_code=201)
async def upsert_position(
    payload: sr.RiskPositionUpsertIn, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> sr.RiskPositionRecordOut:
    assert user.user_id is not None
    out = await svc.upsert_position(db, user.user_id, payload)
    await db.commit()
    await svc.invalidate_user_risk_cache(cache, user.user_id)
    return out


@router.patch("/positions/{symbol}", response_model=sr.RiskPositionRecordOut)
async def patch_position(
    symbol: str,
    payload: sr.RiskPositionPatchIn,
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
) -> sr.RiskPositionRecordOut:
    assert user.user_id is not None
    out = await svc.patch_position(db, user.user_id, symbol, payload)
    if out is None:
        raise HTTPException(404, f"Position {symbol} not found")
    await db.commit()
    await svc.invalidate_user_risk_cache(cache, user.user_id)
    return out


@router.delete("/positions/{symbol}", response_model=dict)
async def delete_position(
    symbol: str, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> dict[str, object]:
    assert user.user_id is not None
    deleted = await svc.delete_position(db, user.user_id, symbol)
    if not deleted:
        raise HTTPException(404, f"Position {symbol} not found")
    await db.commit()
    await svc.invalidate_user_risk_cache(cache, user.user_id)
    return {"deleted": True, "symbol": symbol}


@router.post("/positions/import", response_model=sr.RiskPortfolioOut)
async def import_positions(
    payload: sr.RiskPositionImportIn, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> sr.RiskPortfolioOut:
    assert user.user_id is not None
    out = await svc.import_positions(db, user.user_id, payload)
    await db.commit()
    await svc.invalidate_user_risk_cache(cache, user.user_id)
    return out


@router.get("/dashboard", response_model=sr.RiskDashboardOut)
async def get_dashboard(
    response: Response,
    db: ReadDbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    source: Literal["portfolio", "watchlist"] = "portfolio",
    window: int = Query(250, ge=60, le=500),
) -> sr.RiskDashboardOut:
    assert user.user_id is not None
    svc.consume_last_cache_hit()
    out = await svc.get_dashboard(db, cache, user.user_id, source=source, window_days=window)
    _set_cache_header(response)
    return out


@router.post("/what-if", response_model=sr.WhatIfOut)
async def post_what_if(
    payload: sr.WhatIfRequestIn, db: ReadDbDep, cache: CacheDep, user: CurrentUserDep
) -> sr.WhatIfOut:
    assert user.user_id is not None
    return await svc.evaluate_what_if(db, cache, user.user_id, payload)


@router.get("/stress-test", response_model=sr.StressTestOut)
async def get_stress_test(
    response: Response,
    db: ReadDbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    source: Literal["portfolio", "watchlist"] = "portfolio",
) -> sr.StressTestOut:
    assert user.user_id is not None
    svc.consume_last_cache_hit()
    out = await svc.run_stress_tests(db, cache, user.user_id, source=source)
    _set_cache_header(response)
    return out


@router.post("/stress-test", response_model=sr.StressScenarioOut)
async def post_custom_stress_test(
    payload: sr.CustomStressIn, db: ReadDbDep, cache: CacheDep, user: CurrentUserDep
) -> sr.StressScenarioOut:
    assert user.user_id is not None
    return await svc.run_custom_stress(db, cache, user.user_id, payload)


@router.get("/systemic", response_model=sr.SystemicRiskOut)
async def get_systemic(
    response: Response, db: ReadDbDep, cache: CacheDep, _user: CurrentUserDep
) -> sr.SystemicRiskOut:
    svc.consume_last_cache_hit()
    out = await svc.get_systemic_risk(db, cache=cache)
    _set_cache_header(response)
    return out


@router.get("/rules", response_model=sr.RiskRuleConfigOut)
async def get_rules(db: ReadDbDep, user: CurrentUserDep) -> sr.RiskRuleConfigOut:
    assert user.user_id is not None
    return await svc.get_rules_out(db, user.user_id)


@router.put("/rules", response_model=sr.RiskRuleConfigOut)
async def put_rules(
    payload: sr.RiskRuleConfigUpdateIn, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> sr.RiskRuleConfigOut:
    assert user.user_id is not None
    out = await svc.update_rules(db, user.user_id, payload)
    await db.commit()
    await svc.invalidate_user_risk_cache(cache, user.user_id)
    return out


@router.get("/audit", response_model=sr.RiskAuditSummaryOut)
async def get_audit(
    db: ReadDbDep,
    user: CurrentUserDep,
    limit: int = Query(50, ge=1, le=200),
) -> sr.RiskAuditSummaryOut:
    assert user.user_id is not None
    return await svc.list_audit_logs(db, user.user_id, limit=limit)


@router.post("/audit", response_model=sr.RiskAuditLogOut, status_code=201)
async def post_audit(
    payload: sr.RiskAuditCreateIn, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> sr.RiskAuditLogOut:
    assert user.user_id is not None
    out = await svc.create_audit_log(db, user.user_id, payload)
    await db.commit()
    await svc.invalidate_user_risk_cache(cache, user.user_id)
    return out
