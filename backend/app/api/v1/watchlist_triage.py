"""Watchlist triage endpoints (`/api/v1/watchlists/triage`)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CurrentUserDep, DbDep
from app.schemas.triage import FactOut, TriageItemOut, TriageOut, TriageRulesOut
from app.services import triage_rules, triage_service
from app.services.triage_detectors import TriageItem

router = APIRouter()
DISCLAIMER = "本产品只展示已发生的数据事实，不构成投资建议；历史数据不代表未来表现。"
_ITEM_FIELDS = (
    "symbol name detector severity headline as_of source verify rule_text rule_version source_table"
).split()


def _item_out(item: TriageItem) -> TriageItemOut:
    facts = [FactOut(label=f.label, value=f.value, unit=f.unit) for f in item.facts]
    return TriageItemOut(**{k: getattr(item, k) for k in _ITEM_FIELDS}, facts=facts)


@router.get("/triage/rules", response_model=TriageRulesOut)
async def get_triage_rules(_user: CurrentUserDep) -> TriageRulesOut:
    return TriageRulesOut(rules=triage_rules.list_rules())


@router.get("/triage", response_model=TriageOut)
async def get_triage(
    db: DbDep,
    user: CurrentUserDep,
    symbols: str | None = None,
    watchlist_id: uuid.UUID | None = None,
    limit: int = Query(triage_service.LIMIT, ge=1, le=triage_service.LIMIT),
) -> TriageOut:
    assert user.user_id is not None
    codes = [c.strip() for c in (symbols or "").split(",") if c.strip()]
    codes = codes or await triage_service.user_symbols(db, user.user_id, watchlist_id)
    if len(codes) > triage_service.MAX_SYMBOLS:
        raise HTTPException(422, f"自选最多 {triage_service.MAX_SYMBOLS} 只，请分组后再试")
    res = await triage_service.get_triage(db, list(dict.fromkeys(codes)), limit=limit)
    return TriageOut(
        as_of=res.as_of,
        state=res.state,
        quiet_count=res.quiet_count,
        folded=res.folded,
        unavailable=res.unavailable,
        unavailable_keys=res.unavailable_keys,
        disclaimer=DISCLAIMER,
        items=[_item_out(i) for i in res.items],
    )
