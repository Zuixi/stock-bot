"""每日基本面指标（daily_basic）历史与最新快照查询服务。"""

from __future__ import annotations

from app.core.redis import CacheClient
from app.repositories import daily_basic_repo, stock_repo
from app.schemas import daily_basic as dbs
from app.services.universe_ingest import AnyDict, OptDate, Sess, cached_model

_FLOAT_FIELDS = (
    "pe pe_ttm pb ps ps_ttm total_mv circ_mv turnover_rate volume_ratio "
    "dv_ratio dv_ttm total_share float_share"
).split()


async def get_daily_basic_history(
    db: Sess,
    cache: CacheClient,
    exchange: str,
    symbol: str,
    start_date: OptDate = None,
    end_date: OptDate = None,
) -> dbs.DailyBasicListResponse | None:
    if (stock := await stock_repo.get_stock_by_symbol(db, exchange, symbol)) is None:
        return None
    s, e = (
        (start_date.isoformat() if start_date else "all"),
        (end_date.isoformat() if end_date else "all"),
    )

    async def _load() -> dbs.DailyBasicListResponse:
        rows = await daily_basic_repo.get_daily_basic(db, stock.id, start_date, end_date)
        data = [dbs.DailyBasicOut.model_validate(r) for r in rows]
        return dbs.DailyBasicListResponse(
            symbol=symbol, name=stock.name, exchange=exchange, data=data
        )

    key = f"daily_basic:history:{exchange}:{symbol}:{s}:{e}"
    return await cached_model(cache, key, 600, dbs.DailyBasicListResponse, _load)


async def get_latest_daily_basic(
    db: Sess, cache: CacheClient, exchange: str, symbol: str
) -> dbs.DailyBasicLatestOut | None:
    if (stock := await stock_repo.get_stock_by_symbol(db, exchange, symbol)) is None:
        return None

    async def _load() -> dbs.DailyBasicLatestOut | None:
        if (r := await daily_basic_repo.get_latest_daily_basic(db, stock.id)) is None:
            return None
        vals = {f: (float(v) if (v := getattr(r, f)) else None) for f in _FLOAT_FIELDS}
        hdr: AnyDict = {"symbol": symbol, "name": stock.name, "exchange": exchange}
        return dbs.DailyBasicLatestOut(
            **hdr, trade_date=r.trade_date, updated_at=r.created_at, **vals
        )

    return await cached_model(
        cache, f"daily_basic:latest:{exchange}:{symbol}", 600, dbs.DailyBasicLatestOut, _load
    )
