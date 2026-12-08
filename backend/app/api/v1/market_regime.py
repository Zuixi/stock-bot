"""Market regime endpoint (`GET /api/v1/market/regime`)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CurrentUserDep, DbDep
from app.repositories import limit_up_repo
from app.schemas.market_regime import MarketRegimeOut, RegimeForwardOut
from app.services import market_regime_service as svc

router = APIRouter()
_FIELDS = "state since duration_days transition notes as_of version".split()


@router.get("/regime", response_model=MarketRegimeOut)
async def get_market_regime(db: DbDep, _user: CurrentUserDep) -> MarketRegimeOut:
    view = svc.read_regime(latest_trade_date=await limit_up_repo.latest_quote_date(db))
    fwd = {k: (RegimeForwardOut(**b) if b is not None else None) for k, b in view.forward.items()}
    return MarketRegimeOut(**{k: getattr(view, k) for k in _FIELDS}, forward=fwd)
