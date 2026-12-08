"""Exchange and stock endpoints (nested under /exchanges/{exchange}/stocks)."""

from collections.abc import Awaitable
from datetime import date
from typing import Annotated, Any, Literal, TypeVar, cast

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException

from app.api._routes import bind_get, mount_gets
from app.api.deps import CacheDep, CurrentUserDep, DbDep, PageSz
from app.core.exceptions import not_found_response
from app.schemas.common import PagedResponse, PageParams
from app.schemas.daily_basic import DailyBasicLatestOut, DailyBasicListResponse
from app.schemas.feature import RadarChartData, StockFeatureOut
from app.schemas.quote import KlineResponse, LatestQuoteOut
from app.schemas.stock import StockEnrichedOut, StockListParams, StockOut
from app.services import daily_basic_service as dbs
from app.services import feature_service as fs
from app.services import market_service
from app.services import quote_service as qs
from app.services import stock_service as ss
from app.services import stock_tag_service as sts
from app.services import user_tag_service as uts

router, stocks_router, _NS = APIRouter(), APIRouter(), globals()
_T = TypeVar("_T")


async def _paged(db: DbDep, cache: CacheDep, fn: str, p: StockListParams, pg: int, ps: int) -> Any:
    pp = PageParams(page=pg, page_size=ps)
    items, total = await getattr(ss, fn)(db, cache, p, pp)
    return PagedResponse.build(items=items, total=total, params=pp)


async def _mutate(coro: Awaitable[_T], db: DbDep, cache: CacheDep, key: str) -> _T:
    try:
        res = await coro
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await db.commit()
    await cache.delete(key)
    return res


def _reg_all(path: str, name: str, fn: str, resp: Any) -> None:
    async def _ep(
        db: DbDep,
        cache: CacheDep,
        exchange: str | None = None,
        category: str | None = None,
        keyword: str | None = None,
        page: int = 1,
        page_size: PageSz = 20,
        sort_by: str | None = None,
        sort_order: str | None = None,
    ) -> Any:
        p = StockListParams(
            exchange=exchange,
            category=category,
            keyword=keyword,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        return await _paged(db, cache, fn, p, page, page_size)

    bind_get(router, _NS, path, name, _ep, resp)


_reg_all("/stocks", "list_stocks_all_exchanges", "list_stocks", PagedResponse[StockOut])
_reg_all(
    "/stocks/enriched",
    "list_stocks_all_exchanges_enriched",
    "list_stocks_enriched",
    PagedResponse[StockEnrichedOut],
)
_CTX = dict(
    s=ss,
    q=qs,
    d=dbs,
    f=fs,
    SO=StockOut,
    SEO=StockEnrichedOut,
    LQO=LatestQuoteOut,
    DBO=DailyBasicLatestOut,
    DBL=DailyBasicListResponse,
    SFO=StockFeatureOut,
    RC=RadarChartData,
)
mount_gets(
    stocks_router,
    _NS,
    _CTX,
    """
sym /{symbol} get_stock s. SO Stock -
sym /{symbol}/enriched get_stock_enriched s. SEO Stock -
sym /{symbol}/quotes/latest get_latest_quote q. LQO Quote -
sym /{symbol}/daily-basic/latest get_latest_daily_basic d. DBO DailyBasic -
sym_d /{symbol}/daily-basic get_daily_basic_history d. DBL Stock -
sym_f /{symbol}/features get_feature_history f. SFO Stock l
sym_w /{symbol}/features/radar get_radar f.get_radar_data RC Feature -
""",
)


@router.get("", response_model=list[dict])
def list_exchanges() -> list[dict]:
    return [e.model_dump() for e in ss.list_exchanges()]


@router.get("/categories", response_model=list[dict])
async def list_categories(db: DbDep, cache: CacheDep, exchange: str | None = None) -> list[dict]:
    return [r.model_dump() for r in await ss.list_categories(db, cache, exchange)]


@stocks_router.get("", response_model=PagedResponse[StockOut])
async def list_stocks(
    exchange: str,
    db: DbDep,
    cache: CacheDep,
    category: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: PageSz = 20,
) -> PagedResponse[StockOut]:
    p = StockListParams(exchange=exchange, category=category, keyword=keyword)
    return cast(PagedResponse[StockOut], await _paged(db, cache, "list_stocks", p, page, page_size))


@stocks_router.get("/{symbol}/quotes/daily", response_model=KlineResponse)
async def get_kline(
    exchange: str,
    symbol: str,
    db: DbDep,
    cache: CacheDep,
    background_tasks: BackgroundTasks,
    start: date | None = None,
    end: date | None = None,
    adjust: Literal["raw", "qfq"] = "raw",
) -> KlineResponse:
    if (res := await qs.get_kline(db, cache, exchange, symbol, start, end, adjust=adjust)) is None:
        raise not_found_response("Stock", f"{exchange}/{symbol}")
    cd = qs.ADJ_FACTOR_BACKFILL_CD_KEY.format(exchange=exchange, symbol=symbol)
    if not res.adjust_available and not await cache.exists(cd):
        background_tasks.add_task(qs.backfill_adj_factor, exchange, symbol)
    return res


@stocks_router.get("/{symbol}/sw-tags", response_model=list[dict])
async def get_sw_tags(exchange: str, symbol: str, db: DbDep) -> list[dict]:
    return await sts.get_custom_sw_tags(db, symbol)


@stocks_router.put("/{symbol}/sw-tags", response_model=list[dict])
async def set_sw_tags(
    exchange: str,
    symbol: str,
    db: DbDep,
    cache: CacheDep,
    industry_codes: Annotated[list[str], Body(embed=True)],
) -> list[dict]:
    c = sts.set_custom_sw_tags(db, symbol, industry_codes)
    return await _mutate(c, db, cache, market_service.SW_TREE_CACHE_KEY)


@stocks_router.get("/{symbol}/user-tags", response_model=list[dict])
async def get_user_tags(exchange: str, symbol: str, db: DbDep, user: CurrentUserDep) -> list[dict]:
    assert user.user_id is not None
    return [t.model_dump(mode="json") for t in await uts.get_stock_tags(db, user.user_id, symbol)]


@stocks_router.post("/{symbol}/user-tags", response_model=dict)
async def add_user_tag(
    exchange: str,
    symbol: str,
    db: DbDep,
    cache: CacheDep,
    user: CurrentUserDep,
    tag_name: Annotated[str, Body(embed=True)],
) -> dict:
    assert user.user_id is not None
    c = uts.add_stock_tag(db, user.user_id, symbol, tag_name)
    tag = await _mutate(c, db, cache, f"user:{user.user_id}:tags:all")
    return cast(dict[str, Any], tag.model_dump(mode="json"))


@stocks_router.delete("/{symbol}/user-tags/{tag_name}")
async def remove_user_tag(
    exchange: str, symbol: str, tag_name: str, db: DbDep, cache: CacheDep, user: CurrentUserDep
) -> dict:
    assert user.user_id is not None
    if not await uts.remove_stock_tag(db, user.user_id, symbol, tag_name):
        raise HTTPException(404, "Tag not found")
    await db.commit()
    await cache.delete(f"user:{user.user_id}:tags:all")
    return {"deleted": True}
