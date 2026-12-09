"""Strategy Engine endpoints (`/api/v1/strategies`)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.deps import CacheDep, CurrentUserDep, DbDep, OptionalUserDep, ReadDbDep
from app.schemas.strategy import (
    StrategyBacktestIn,
    StrategyBacktestOut,
    StrategyCreateIn,
    StrategyEvaluateIn,
    StrategyEvaluateOut,
    StrategyItemOut,
    StrategyListOut,
    StrategyUpdateIn,
)
from app.services import strategy_service as svc

router = APIRouter()


@router.get("", response_model=StrategyListOut)
async def list_strategies(db: ReadDbDep, user: OptionalUserDep) -> StrategyListOut:
    uid = user.user_id if user.is_authenticated and user.user_id else None
    return await svc.list_strategies(db, uid)


@router.post("", response_model=StrategyItemOut, status_code=201)
async def create_strategy(
    payload: StrategyCreateIn, db: DbDep, user: CurrentUserDep
) -> StrategyItemOut:
    assert user.user_id is not None
    return await svc.create_strategy(db, user.user_id, payload)


@router.patch("/{strategy_id}", response_model=StrategyItemOut)
async def update_strategy(
    strategy_id: str, payload: StrategyUpdateIn, db: DbDep, user: CurrentUserDep
) -> StrategyItemOut:
    assert user.user_id is not None
    try:
        return await svc.update_strategy(db, user.user_id, strategy_id, payload)
    except svc.StrategyNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (svc.StrategyForbiddenError, svc.TemplateImmutableError) as exc:
        raise HTTPException(403, str(exc)) from exc


@router.delete("/{strategy_id}", response_model=dict)
async def delete_strategy(strategy_id: str, db: DbDep, user: CurrentUserDep) -> dict[str, object]:
    assert user.user_id is not None
    try:
        return await svc.delete_strategy(db, user.user_id, strategy_id)
    except svc.StrategyNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (svc.StrategyForbiddenError, svc.TemplateImmutableError) as exc:
        raise HTTPException(403, str(exc)) from exc


@router.post("/evaluate", response_model=StrategyEvaluateOut)
async def evaluate_strategy(
    payload: StrategyEvaluateIn, db: ReadDbDep, cache: CacheDep, user: OptionalUserDep
) -> StrategyEvaluateOut:
    uid = user.user_id if user.is_authenticated and user.user_id else None
    return await svc.evaluate_strategy(db, cache, payload, user_id=uid)


@router.post("/backtest", response_model=StrategyBacktestOut)
async def backtest_strategy(
    payload: StrategyBacktestIn, db: ReadDbDep, cache: CacheDep, _user: OptionalUserDep
) -> StrategyBacktestOut:
    return await svc.backtest_strategy(db, cache, payload)
