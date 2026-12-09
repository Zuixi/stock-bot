"""Risk Management Workbench API endpoints (`/api/v1/risk`)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CacheDep, CurrentUserDep, DbDep
from app.schemas import risk as sr
from app.services import risk_service as svc

router = APIRouter()


@router.get("/portfolio", response_model=sr.RiskPortfolioOut)
async def get_portfolio(db: DbDep, user: CurrentUserDep) -> sr.RiskPortfolioOut:
    assert user.user_id is not None
    return await svc.get_portfolio_readonly(db, user.user_id)


@router.put("/portfolio", response_model=sr.RiskPortfolioOut)
async def update_portfolio(
    payload: sr.RiskPortfolioUpdateIn, db: DbDep, user: CurrentUserDep
) -> sr.RiskPortfolioOut:
    assert user.user_id is not None
    out = await svc.update_portfolio(db, user.user_id, payload)
    await db.commit()
    return out


@router.post("/positions", response_model=sr.RiskPositionRecordOut, status_code=201)
async def upsert_position(
    payload: sr.RiskPositionUpsertIn, db: DbDep, user: CurrentUserDep
) -> sr.RiskPositionRecordOut:
    assert user.user_id is not None
    out = await svc.upsert_position(db, user.user_id, payload)
    await db.commit()
    return out


@router.patch("/positions/{symbol}", response_model=sr.RiskPositionRecordOut)
async def patch_position(
    symbol: str, payload: sr.RiskPositionPatchIn, db: DbDep, user: CurrentUserDep
) -> sr.RiskPositionRecordOut:
    assert user.user_id is not None
    out = await svc.patch_position(db, user.user_id, symbol, payload)
    if out is None:
        raise HTTPException(404, f"Position {symbol} not found")
    await db.commit()
    return out


@router.delete("/positions/{symbol}", response_model=dict)
async def delete_position(symbol: str, db: DbDep, user: CurrentUserDep) -> dict[str, object]:
    assert user.user_id is not None
    deleted = await svc.delete_position(db, user.user_id, symbol)
    if not deleted:
        raise HTTPException(404, f"Position {symbol} not found")
    await db.commit()
    return {"deleted": True, "symbol": symbol}


@router.post("/positions/import", response_model=sr.RiskPortfolioOut)
async def import_positions(
    payload: sr.RiskPositionImportIn, db: DbDep, user: CurrentUserDep
) -> sr.RiskPortfolioOut:
    assert user.user_id is not None
    out = await svc.import_positions(db, user.user_id, payload)
    await db.commit()
    return out


@router.get("/dashboard", response_model=sr.RiskDashboardOut)
async def get_dashboard(
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    source: Literal["portfolio", "watchlist"] = "portfolio",
    window: int = Query(250, ge=60, le=500),
) -> sr.RiskDashboardOut:
    assert user.user_id is not None
    return await svc.get_dashboard(db, cache, user.user_id, source=source, window_days=window)


@router.post("/what-if", response_model=sr.WhatIfOut)
async def post_what_if(
    payload: sr.WhatIfRequestIn, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> sr.WhatIfOut:
    assert user.user_id is not None
    return await svc.evaluate_what_if(db, cache, user.user_id, payload)


@router.get("/stress-test", response_model=sr.StressTestOut)
async def get_stress_test(
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    source: Literal["portfolio", "watchlist"] = "portfolio",
) -> sr.StressTestOut:
    assert user.user_id is not None
    return await svc.run_stress_tests(db, cache, user.user_id, source=source)


@router.post("/stress-test", response_model=sr.StressScenarioOut)
async def post_custom_stress_test(
    payload: sr.CustomStressIn, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> sr.StressScenarioOut:
    assert user.user_id is not None
    return await svc.run_custom_stress(db, cache, user.user_id, payload)


@router.get("/systemic", response_model=sr.SystemicRiskOut)
async def get_systemic(db: DbDep, _user: CurrentUserDep) -> sr.SystemicRiskOut:
    return await svc.get_systemic_risk(db)


@router.get("/rules", response_model=sr.RiskRuleConfigOut)
async def get_rules(db: DbDep, user: CurrentUserDep) -> sr.RiskRuleConfigOut:
    assert user.user_id is not None
    rules, updated_at = await svc.get_rules(db, user.user_id)
    return svc._rules_to_out(rules, updated_at)


@router.put("/rules", response_model=sr.RiskRuleConfigOut)
async def put_rules(
    payload: sr.RiskRuleConfigUpdateIn, db: DbDep, user: CurrentUserDep
) -> sr.RiskRuleConfigOut:
    assert user.user_id is not None
    out = await svc.update_rules(db, user.user_id, payload)
    await db.commit()
    return out


@router.get("/audit", response_model=sr.RiskAuditSummaryOut)
async def get_audit(
    db: DbDep,
    user: CurrentUserDep,
    limit: int = Query(50, ge=1, le=200),
) -> sr.RiskAuditSummaryOut:
    assert user.user_id is not None
    return await svc.list_audit_logs(db, user.user_id, limit=limit)


@router.post("/audit", response_model=sr.RiskAuditLogOut, status_code=201)
async def post_audit(
    payload: sr.RiskAuditCreateIn, db: DbDep, user: CurrentUserDep
) -> sr.RiskAuditLogOut:
    assert user.user_id is not None
    out = await svc.create_audit_log(db, user.user_id, payload)
    await db.commit()
    return out
