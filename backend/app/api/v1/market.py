"""Market endpoints for dashboard data."""

import re
from collections.abc import Awaitable
from datetime import date, timedelta
from typing import Any, TypeVar, cast

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query

from app.api._routes import bind_get, mount_gets
from app.api.deps import CacheDep, DateQ, Lim100, PageSz, ReadDbDep, require_permissions
from app.core.exceptions import not_found_response
from app.repositories import sse_index_repo
from app.schemas import (
    heatmap,
    market,
    panorama,
    quote,
    ranking,
    ranking_board,
    sse_index,
    stock,
    sw_drilldown,
    sw_performance,
)
from app.services import heatmap_service as hs
from app.services import market_panorama_service as mps
from app.services import market_service as ms
from app.services import ranking_board_service as rbs
from app.services import stock_tag_service as sts
from app.services import sw_drilldown_service as swd

router, _NS = APIRouter(), globals()
_BOARD_CODE_RE, _SSE_TTL = re.compile(r"^BK\d+$"), 60
_T = TypeVar("_T")
_CTX = dict(m=ms, h=hs, p=mps, mk=market, hm=heatmap, pn=panorama, sp=sw_performance)

mount_gets(
    router,
    _NS,
    _CTX,
    """
cache /indices list_market_indices m. list[dict] k
cache /distribution get_distribution m. mk.MarketListOut vk
cache /capital-flow get_capital_flow m. mk.MarketListOut vk
cache /sw-industry/tree get_sw_industry_tree m. list[dict] k
cache /heatmap/concept-boards get_heatmap_concept_boards h.list_concept_boards hm.ConceptBoardRef ld
cache /heatmap/sw-l1 get_heatmap_sw_l1 h.list_sw_l1 list[dict] d
day404 /sectors get_sectors m. mk.MarketListOut -
day404 /heatmap/treemap get_heatmap_treemap h.get_treemap hm.HeatmapTreemapOut d
dim /hot-boards get_hot_boards m. mk.HotBoardsOut -
days /panorama get_market_panorama p.get_panorama pn.MarketPanoramaOut 60:5:250 -
limit /sw-industry/performance get_sw_industry_performance m. sp.SwPerformanceResponseOut 31:1:31 -
""",
)


async def _drill(coro: Awaitable[_T]) -> _T:
    try:
        return await coro
    except LookupError as exc:
        raise not_found_response("SW industry", str(exc)) from exc


@router.get("/rankings", response_model=ranking.RankingResponseOut)
async def get_rankings(
    cache: CacheDep, db: ReadDbDep, type: ranking.RankingType = "gainers", limit: Lim100 = 20
) -> ranking.RankingResponseOut:
    return await ms.get_rankings(db, cache, type, limit)


@router.get("/rankings/boards/{key}", response_model=ranking_board.RankingBoardResponseOut)
async def get_ranking_board(
    key: str, cache: CacheDep, db: ReadDbDep, limit: Lim100 = 100
) -> ranking_board.RankingBoardResponseOut:
    try:
        return await rbs.get_ranking_board(db, cache, key, limit)
    except ValueError as exc:
        raise HTTPException(422, f"unknown ranking board key: {key}") from exc


@router.get("/boards/{board_code}/stocks", response_model=list[market.BoardStockOut])
async def get_board_stocks(
    board_code: str, cache: CacheDep, limit: PageSz = 50
) -> list[market.BoardStockOut]:
    if _BOARD_CODE_RE.fullmatch(board_code) is None:
        raise HTTPException(400, "board_code must look like an East Money board code, e.g. BK1518")
    try:
        rows = await ms.get_board_stocks(board_code, limit=limit, cache=cache)
    except Exception as exc:
        raise HTTPException(502, "eastmoney board constituents unavailable") from exc
    return [market.BoardStockOut.model_validate(r) for r in cast(list[Any], rows)]


@router.get("/indices/{ts_code}/kline", response_model=quote.IndexKlineResponse)
async def get_index_kline(
    ts_code: str, cache: CacheDep, start: date | None = None, end: date | None = None
) -> quote.IndexKlineResponse:
    s = start or (date.today() - timedelta(days=365))
    data = await ms.get_index_kline(ts_code, start_date=s, end_date=end, cache=cache)
    pts = [quote.IndexDailyOut.model_validate(d) for d in cast(list[Any], data)]
    return quote.IndexKlineResponse(
        ts_code=ts_code, name=ms.INDEX_NAME_MAP.get(ts_code, ts_code), data=pts
    )


@router.get("/sw-industry/options", response_model=list[dict])
async def get_sw_industry_options(db: ReadDbDep, level: int = Query(ge=2, le=3)) -> list[dict]:
    return await sts.list_sw_options(db, level)


@router.get("/sw-industry/drill/levels/{level}", response_model=sw_drilldown.MarketIndustryLevelOut)
async def get_sw_drill_levels(
    level: int,
    db: ReadDbDep,
    cache: CacheDep,
    level1_code: str = "",
    level2_code: str = "",
    as_of: date | None = None,
) -> sw_drilldown.MarketIndustryLevelOut:
    if (
        level not in (1, 2, 3)
        or (level >= 2 and not level1_code)
        or (level == 3 and not level2_code)
    ):
        raise HTTPException(422, "invalid level / parent code for SW drilldown")
    return await _drill(
        swd.get_level_items(
            db, cache, level1_code=level1_code, level2_code=level2_code, as_of=as_of
        )
    )


@router.get("/sw-industry/drill/metrics", response_model=sw_drilldown.MarketIndustryQuoteOut)
async def get_sw_drill_metrics(
    db: ReadDbDep,
    cache: CacheDep,
    level1_code: str = Query(...),
    level2_code: str = "",
    level3_code: str = "",
    as_of: date | None = None,
) -> sw_drilldown.MarketIndustryQuoteOut:
    return await _drill(
        swd.get_level_metrics(
            db,
            cache,
            level1_code=level1_code,
            level2_code=level2_code,
            level3_code=level3_code,
            as_of=as_of,
        )
    )


@router.get("/sw-industry/drill/members", response_model=sw_drilldown.MarketIndustryMembersOut)
async def get_sw_drill_members(
    db: ReadDbDep,
    cache: CacheDep,
    level1_code: str = Query(...),
    level2_code: str = Query(...),
    level3_code: str = Query(...),
    as_of: date | None = None,
) -> sw_drilldown.MarketIndustryMembersOut:
    return await _drill(
        swd.get_members(
            db,
            cache,
            level1_code=level1_code,
            level2_code=level2_code,
            level3_code=level3_code,
            as_of=as_of,
        )
    )


async def _sw_symbols(l1: str, l2: str | None = None, l3: str | None = None) -> list[str]:
    args: tuple[str, ...]
    if l2 is None:
        tag, fn, args = f"level1:{l1}", "level1", (l1,)
    elif l3 is None and l1 == "OTHER" and l2.startswith("OTHER_"):
        tag, fn, args = f"OTHER level2:{l2}", "other_level2", (l2[6:],)
    elif l3 is None:
        tag, fn, args = f"level2:{l1}/{l2}", "level2", (l1, l2)
    else:
        tag, fn, args = f"level3:{l1}/{l2}/{l3}", "level3", (l1, l2, l3)
    kind, ident = tag.split(":", 1)
    if await getattr(ms, f"get_sw_{fn}")(*args) is None:
        raise not_found_response(f"SW {kind}", ident)
    return cast(list[str], await getattr(ms, f"list_symbols_by_{fn}")(*args))


def _reg_sw(enr: bool) -> None:
    sfx, nsfx = ("/enriched", "_enriched") if enr else ("", "")
    mdl: Any = list[stock.StockEnrichedOut] if enr else list[stock.StockOut]
    fn = "get_stocks_enriched_by_symbols" if enr else "list_stocks_by_symbols"

    async def _l1(level1_code: str, db: ReadDbDep) -> Any:
        return await getattr(ms, fn)(db, await _sw_symbols(level1_code))

    async def _l2(level1_code: str, level2_code: str, db: ReadDbDep) -> Any:
        return await getattr(ms, fn)(db, await _sw_symbols(level1_code, level2_code))

    async def _l3(level1_code: str, level2_code: str, level3_code: str, db: ReadDbDep) -> Any:
        return await getattr(ms, fn)(db, await _sw_symbols(level1_code, level2_code, level3_code))

    p = "/sw-industry/{level1_code}"
    specs = (
        (1, "", _l1),
        (2, "/{level2_code}", _l2),
        (3, "/{level2_code}/{level3_code}", _l3),
    )
    for n, mid, ep in specs:
        bind_get(router, _NS, f"{p}{mid}/stocks{sfx}", f"get_sw_level{n}_stocks{nsfx}", ep, mdl)


_reg_sw(False)
_reg_sw(True)


@router.get("/sse-snapshots/latest", response_model=list[sse_index.SseSnapshotOut])
async def get_sse_latest_snapshots(
    db: ReadDbDep, cache: CacheDep
) -> list[sse_index.SseSnapshotOut]:
    key = "market:sse-snapshots:latest"
    if (cached := await cache.get(key)) is not None:
        return cast(list[sse_index.SseSnapshotOut], cached)
    rows = await sse_index_repo.get_latest_snapshots(db)
    res = [sse_index.SseSnapshotOut.model_validate(r) for r in rows]
    if res:
        await cache.set(key, [r.model_dump(mode="json") for r in res], _SSE_TTL)
    return res


@router.get("/sse-snapshots/{code}/intraday", response_model=sse_index.SseIntradayResponse)
async def get_sse_intraday(
    code: str, db: ReadDbDep, cache: CacheDep, trade_date: DateQ = None
) -> sse_index.SseIntradayResponse:
    day = trade_date or date.today()
    key = f"market:sse-intraday:{code}:{day}"
    if (cached := await cache.get(key)) is not None:
        return sse_index.SseIntradayResponse(**cached)
    if not (rows := await sse_index_repo.get_intraday_by_date(db, code, day)):
        return sse_index.SseIntradayResponse(code=code, name=code, trade_date=day, data=[])
    pt = sse_index.SseIntradayPoint
    pts = [
        pt(
            time=r.collect_time.strftime("%H:%M"),
            last=float(r.last),
            chg_rate=None if r.chg_rate is None else float(r.chg_rate),
        )
        for r in rows
    ]
    resp = sse_index.SseIntradayResponse(code=code, name=rows[0].name, trade_date=day, data=pts)
    await cache.set(key, resp.model_dump(mode="json"), _SSE_TTL)
    return resp


@router.post(
    "/sse-snapshots/backfill",
    response_model=sse_index.BackfillResponse,
    status_code=202,
    dependencies=[require_permissions("tasks:trigger")],
)
async def trigger_sse_backfill(
    req: sse_index.BackfillRequest, background_tasks: BackgroundTasks
) -> sse_index.BackfillResponse:
    from app.services import sse_scraper_service

    background_tasks.add_task(sse_scraper_service.batch_backfill, req.start_date, req.end_date)
    return sse_index.BackfillResponse(
        message="Backfill task started", start_date=req.start_date, end_date=req.end_date
    )
