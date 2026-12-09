"""Single-rule event-study backtest API."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.deps import DbDep, ReadDbDep, limit_concurrency, require_permissions
from app.schemas.backtest import BacktestIn, BacktestOut
from app.services import backtest_service as bs

router = APIRouter(dependencies=[require_permissions("research:read")])


@router.post(
    "",
    response_model=BacktestOut,
    status_code=201,
    dependencies=[limit_concurrency("event_backtest", 2)],
)
async def create_backtest(payload: BacktestIn, db: DbDep) -> BacktestOut:
    try:
        sp = payload.split.model_dump(by_alias=True)
        run = await bs.run_backtest(db, **payload.model_dump(exclude={"split"}), split=sp)
    except bs.BacktestError as exc:
        raise HTTPException(422, str(exc)) from exc
    return BacktestOut.model_validate(run)


@router.get("/{run_id}", response_model=BacktestOut)
async def get_backtest(run_id: int, db: ReadDbDep) -> BacktestOut:
    if (run := await db.get(bs.BacktestRun, run_id)) is None:
        raise HTTPException(404, "backtest not found")
    return BacktestOut.model_validate(run)
