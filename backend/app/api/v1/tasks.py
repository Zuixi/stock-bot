"""Task endpoints: list, trigger, get status, cancel."""

import uuid
from typing import Any, cast

from fastapi import APIRouter, Query

from app.api import deps as d
from app.core.exceptions import conflict_response, not_found_response
from app.schemas import task as st
from app.schemas.common import PagedResponse, PageParams
from app.services import task_service as ts

router, _TRIG = APIRouter(), [d.require_permissions("tasks:trigger")]


def _uid(user: d.CurrentUserDep) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(user.user_id)) if user.user_id else None
    except ValueError:
        return None


@router.get("", response_model=PagedResponse[st.TaskOut])
async def list_tasks(
    db: d.DbDep,
    cache: d.CacheDep,
    _user: d.OptionalUserDep,
    type: str | None = None,
    status_filter: str | None = Query(None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: d.PageSz = 20,
) -> PagedResponse[st.TaskOut]:
    pp = PageParams(page=page, page_size=page_size)
    items, total = await ts.list_tasks(db, cache, type=type, status=status_filter, page_params=pp)
    return PagedResponse.build(items=items, total=total, params=pp)


_TRIGGERS = """
/fetch-universe         FetchUniverseRequest
/fetch-quotes           FetchQuotesRequest
/fetch-daily-basic      FetchDailyBasicRequest
/fetch-financial        FetchFinancialRequest
/run-clustering         RunClusteringRequest           trigger_clustering
/fetch-industry-metrics FetchIndustryMetricsRequest
/fetch-securities       FetchIndustrySecuritiesRequest
/fetch-market-data      MarketDataFetchRequest
"""
for _line in _TRIGGERS.strip().splitlines():
    _path, _cls_n, *_ov = _line.split()
    _name = _path[1:].replace("-", "_")
    _fn_n = _ov[0] if _ov else f"trigger_{_name}"

    def _mk(fn_n: str = _fn_n, cls: Any = getattr(st, _cls_n), name: str = _name) -> Any:
        async def _ep(req: Any, db: d.DbDep, user: d.CurrentUserDep) -> st.TaskOut:
            return cast(st.TaskOut, await getattr(ts, fn_n)(db, req, requested_by=_uid(user)))

        _ep.__name__, _ep.__annotations__["req"] = name, cls
        return _ep

    kw: dict[str, Any] = dict(
        methods=["POST"], response_model=st.TaskOut, status_code=202, dependencies=_TRIG, name=_name
    )
    router.add_api_route(_path, _mk(), **kw)


@router.get("/{task_id}", response_model=st.TaskOut)
async def get_task(
    task_id: uuid.UUID, db: d.DbDep, cache: d.CacheDep, _user: d.OptionalUserDep
) -> st.TaskOut:
    if (task := await ts.get_task(db, cache, task_id)) is None:
        raise not_found_response("Task", str(task_id))
    return task


@router.delete(
    "/{task_id}",
    status_code=204,
    dependencies=[d.require_permissions("tasks:trigger", "tasks:cancel")],
)
async def cancel_task(task_id: uuid.UUID, db: d.DbDep, cache: d.CacheDep) -> None:
    if not await ts.cancel_task(db, cache, task_id):
        raise conflict_response("Task already completed, failed, or cancelled — cannot cancel")
