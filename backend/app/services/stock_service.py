"""Stock service: list, search, enriched sorting, and exchange metadata."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from app.core.redis import CacheClient
from app.repositories import stock_repo
from app.schemas import stock as ss
from app.schemas.common import PageParams
from app.services.universe_ingest import Sess, cached_model

logger = logging.getLogger(__name__)
_EXCHANGES = [
    ss.ExchangeOut(code="Shanghai_Stocks", name_cn="上海证券交易所"),
    ss.ExchangeOut(code="Shenzen_Stocks", name_cn="深圳证券交易所"),
    ss.ExchangeOut(code="Beijing_Stocks", name_cn="北京证券交易所"),
]
_SORT_KEYS: dict[str, Callable[[ss.StockEnrichedOut], Any]] = {
    "latestPrice": lambda s: (s.latest_price is None, s.latest_price or 0),
    "changePercent": lambda s: (s.change_percent is None, s.change_percent or 0),
    "turnover": lambda s: (s.amount is None, s.amount or 0),
    "marketCap": lambda s: (s.total_mv is None, s.total_mv or 0),
    "pe": lambda s: (s.pe_ttm is None, s.pe_ttm or 0),
    "symbol": lambda s: s.symbol or "",
    "name": lambda s: s.name or "",
}


async def list_stocks(
    db: Sess, cache: CacheClient, params: ss.StockListParams, page_params: PageParams
) -> tuple[list[ss.StockOut], int]:
    p, pp = params, page_params
    k0 = f"stock:list:{p.exchange or 'all'}:{p.category or 'all'}:{p.keyword or ''}"
    key = f"{k0}:{pp.page}:{pp.page_size}"
    if cached := await cache.get(key):
        return [ss.StockOut(**s) for s in cached["items"]], cached["total"]
    stocks, total = await stock_repo.list_stocks(db, p, offset=pp.offset, limit=pp.page_size)
    items = [ss.StockOut.model_validate(s) for s in stocks]
    payload = {"items": [s.model_dump(mode="json") for s in items], "total": total}
    await cache.set(key, payload, ttl=300)
    return items, total


async def get_stock(db: Sess, cache: CacheClient, exchange: str, symbol: str) -> ss.StockOut | None:
    async def _load() -> ss.StockOut | None:
        st = await stock_repo.get_stock_by_symbol(db, exchange, symbol)
        return None if st is None else ss.StockOut.model_validate(st)

    return await cached_model(cache, f"stock:detail:{exchange}:{symbol}", 3600, ss.StockOut, _load)


async def get_stock_enriched(
    db: Sess, cache: CacheClient, exchange: str, symbol: str
) -> ss.StockEnrichedOut | None:
    async def _load() -> ss.StockEnrichedOut | None:
        from app.services import market_service as ms  # noqa: PLC0415

        if not (enriched := await ms.get_stocks_enriched_by_symbols(db, [symbol])):
            return None
        out = enriched[0]
        out.sw_chain = [ss.SwChainNode(**n) for n in await ms.get_sw_chain_by_symbol(db, symbol)]
        return out

    key = f"stock:enriched:{exchange}:{symbol}"
    return await cached_model(cache, key, 300, ss.StockEnrichedOut, _load)


def list_exchanges() -> list[ss.ExchangeOut]:
    return _EXCHANGES


async def _merge_enriched(db: Sess, stocks: list[Any]) -> list[ss.StockEnrichedOut]:
    from app.services.market_service import get_stocks_enriched_by_symbols  # noqa: PLC0415

    enriched = await get_stocks_enriched_by_symbols(db, [s.symbol for s in stocks])
    emap = {e.symbol: e for e in enriched}
    return [
        emap.get(s.symbol) or ss.StockEnrichedOut(**ss.StockOut.model_validate(s).model_dump())
        for s in stocks
    ]


async def list_stocks_enriched(
    db: Sess, cache: CacheClient, params: ss.StockListParams, page_params: PageParams
) -> tuple[list[ss.StockEnrichedOut], int]:
    p, pp = params, page_params
    if p.sort_by:
        base = f"stocks:enriched:sort:{p.exchange or 'all'}:{p.category or 'all'}:{p.keyword or ''}"
        key = f"{base}:{p.sort_by}:{p.sort_order}:{pp.offset}:{pp.page_size}"
        if (cached := await cache.get(key)) is not None:
            return [ss.StockEnrichedOut(**s) for s in cached["items"]], cached["total"]
        all_stocks, total = await stock_repo.list_stocks(db, p, offset=0, limit=10_000)
        if not all_stocks:
            return [], 0
        items = await _merge_enriched(db, all_stocks)
        key_fn = _SORT_KEYS.get(p.sort_by, _SORT_KEYS["symbol"])
        items.sort(key=key_fn, reverse=p.sort_order == "desc")
        page = items[pp.offset : pp.offset + pp.page_size]
        payload = {"items": [i.model_dump(mode="json") for i in page], "total": total}
        await cache.set(key, payload, ttl=60)
        return page, total
    stocks, total = await stock_repo.list_stocks(db, p, offset=pp.offset, limit=pp.page_size)
    return (await _merge_enriched(db, stocks), total) if stocks else ([], 0)


async def list_categories(
    db: Sess, cache: CacheClient, exchange: str | None = None
) -> list[ss.CategoryOut]:
    key = f"stock:categories:{exchange or 'all'}"
    if cached := await cache.get(key):
        return [ss.CategoryOut(**c) for c in cached]
    rows = await stock_repo.list_categories(db, exchange)
    res = [ss.CategoryOut(exchange=r[0], category=r[1], count=r[2]) for r in rows]
    await cache.set(key, [c.model_dump() for c in res], ttl=600)
    return res
