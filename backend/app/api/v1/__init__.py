"""API v1 router assembly."""

from importlib import import_module
from typing import Any

from fastapi import APIRouter


def _m(name: str) -> Any:
    return import_module(f"app.api.v1.{name}")


router = APIRouter(prefix="/api/v1")

router.include_router(_m("stocks").router, prefix="/exchanges", tags=["exchanges"])
router.include_router(
    _m("stocks").stocks_router, prefix="/exchanges/{exchange}/stocks", tags=["stocks"]
)
router.include_router(
    _m("financials").router, prefix="/exchanges/{exchange}/stocks", tags=["stocks", "financials"]
)
router.include_router(_m("companies").router, prefix="/companies", tags=["companies"])
router.include_router(_m("clusters").router, prefix="/clusters", tags=["clusters"])
router.include_router(_m("market").router, prefix="/market", tags=["market"])
router.include_router(_m("market_data").router, prefix="/market", tags=["market-data"])
router.include_router(
    _m("sentiment_workbench").router, prefix="/market", tags=["sentiment-workbench"]
)
router.include_router(_m("lifecycle").router, tags=["market-data"])
router.include_router(_m("market_regime").router, prefix="/market", tags=["market"])
router.include_router(_m("regulatory").router, prefix="/market", tags=["market"])
router.include_router(_m("tasks").router, prefix="/tasks", tags=["tasks"])
router.include_router(_m("tags").router, prefix="/tags", tags=["tags"])
router.include_router(_m("watchlists").router, prefix="/watchlists", tags=["watchlists"])
router.include_router(_m("watchlist_triage").router, prefix="/watchlists", tags=["watchlists"])
router.include_router(_m("industries").router, prefix="/industries", tags=["industry-research"])
router.include_router(_m("concepts").router, prefix="/concepts", tags=["concepts"])
router.include_router(_m("metrics").router, prefix="/metrics", tags=["metrics"])
router.include_router(_m("new_stocks").router, prefix="/new-stocks", tags=["new-stocks"])
router.include_router(_m("journal").router, prefix="/journal", tags=["journal"])
router.include_router(_m("ops").router, prefix="/ops", tags=["ops"])
router.include_router(_m("content").router, prefix="/content", tags=["content"])
router.include_router(_m("provenance").router, prefix="/provenance", tags=["provenance"])
router.include_router(_m("backtests").router, prefix="/backtests", tags=["backtests"])
router.include_router(_m("strategies").router, prefix="/strategies", tags=["strategies"])
router.include_router(_m("risk").router, prefix="/risk", tags=["risk"])
