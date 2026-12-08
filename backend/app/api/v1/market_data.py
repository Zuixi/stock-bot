"""Market-data face endpoints."""

import logging
from collections.abc import Awaitable
from datetime import datetime
from typing import Any, Literal, TypeVar, cast

from fastapi import APIRouter, HTTPException, Query

from app.api._routes import mount_gets
from app.api.deps import CacheDep, DateStrQ, DbDep, DimQ, Lim100, ModeQ
from app.repositories import market_data_repo
from app.schemas import limit_up as lu
from app.schemas import market_data as md
from app.services import limit_up_service as lus
from app.services import limit_up_stock_history_service as luh
from app.services import macro_market_service, northbound_holding_service
from app.services import market_data_service as mds
from app.services import market_sentiment_composite_service as msc
from app.services import sentiment_metric_service as sms
from app.services import sentiment_pulse_service as sps

logger = logging.getLogger(__name__)
ANNOUNCEMENT_CATEGORIES = frozenset({"report", "event", "equity_change"})
router, _NS = APIRouter(tags=["market-data"]), globals()
_LADDER_KEYS = (
    "as_of as_of_prev source limits_present is_partial sw_coverage degraded_reason echelons".split()
)
_CTX = {"m": mds, "l": lus, "c": msc, "d": md, "u": lu, "Cal": lu.SentimentCalendarPointOut}

mount_gets(
    router,
    _NS,
    _CTX,
    """
cache /global-indices get_global_indices m.get_global_index_cards d.GlobalIndexCardOut l
cache /market-moneyflow get_market_moneyflow m. d.MarketMoneyflowOut v
cache /sentiment/composite get_sentiment_composite c.get_composite_hero u.SentimentCompositeOut vk
days /northbound get_northbound m.get_northbound_series d.NorthboundSeriesOut 30:1:180 -
days /sentiment/calendar get_sentiment_calendar l.get_calendar Cal 30:5:120 l
days /sentiment/trends get_sentiment_trends l. u.SentimentTrendsOut 250:5:500 -
dlist /dragon-tiger get_dragon_tiger_endpoint m.get_dragon_tiger d.DragonTigerOut lim l
dlist /block-trades get_block_trades_endpoint m.get_block_trades d.BlockTradeOut sym l
dlist /share-floats get_share_floats_endpoint m.get_share_floats d.ShareFloatOut range l
dlist /repurchases get_repurchases_endpoint m.get_repurchases d.RepurchaseOut range l
""",
)


async def _snap(
    cache: CacheDep, date_: str | None, lb: int | None, mode: Literal["close", "intraday"]
) -> dict[str, Any]:
    try:
        d = datetime.fromisoformat(date_).date() if date_ else None
        args = (cache, d, lb) if lb is not None else (cache, d)
        return await lus.get_snapshot(*args, mode=mode)
    except ValueError as exc:
        raise HTTPException(400, str(exc) or "date must be ISO format, e.g. 2026-09-08") from None


_T = TypeVar("_T")


async def _val_or_404(coro: Awaitable[Any], cls: type[_T], msg: str) -> _T:
    try:
        return cast(_T, getattr(cls, "model_validate")(await coro))
    except KeyError:
        raise HTTPException(404, msg) from None


@router.get("/commodities", response_model=md.CommodityBoardOut)
async def get_commodities(cache: CacheDep) -> md.CommodityBoardOut:
    """大宗商品看板（6 大类 · 核心 12 + 投资者扩展品种）。"""
    payload = await macro_market_service.get_commodities_snapshot(cache)
    return md.CommodityBoardOut.model_validate(payload)


@router.get("/fx-rates", response_model=md.FxBoardOut)
async def get_fx_rates(cache: CacheDep) -> md.FxBoardOut:
    """外汇市场与美 10Y 国债收益率（5 大宏观锚）。"""
    payload = await macro_market_service.get_fx_rates_snapshot(cache)
    return md.FxBoardOut.model_validate(payload)


@router.get("/northbound-holdings", response_model=md.NorthboundHoldingsOut)
async def get_northbound_holdings(
    db: DbDep, limit: int = Query(default=10, ge=1, le=50)
) -> md.NorthboundHoldingsOut:
    """香港中央结算有限公司（陆股通）季度持仓概览。"""
    payload = await northbound_holding_service.get_northbound_holdings_snapshot(db, limit=limit)
    return md.NorthboundHoldingsOut.model_validate(payload)


@router.get("/sector-moneyflow", response_model=md.SectorMoneyflowListOut)
async def get_sector_moneyflow_endpoint(
    cache: CacheDep, dimension: DimQ = "industry", limit: Lim100 = 15
) -> md.SectorMoneyflowListOut:
    res = await mds.get_sector_moneyflow(cache, dimension, limit)
    return md.SectorMoneyflowListOut.model_validate(res)


@router.get("/announcements", response_model=list[md.AnnouncementOut])
async def get_announcements_endpoint(
    cache: CacheDep, symbol: str | None = None, limit: Lim100 = 30, category: str | None = None
) -> list[md.AnnouncementOut]:
    from app.services import announcement_service as anns

    if category is not None and category not in ANNOUNCEMENT_CATEGORIES:
        raise HTTPException(
            400, f"未知公告类目：{category}（可选 {sorted(ANNOUNCEMENT_CATEGORIES)}）"
        )
    return [
        md.AnnouncementOut(**r)
        for r in await anns.get_announcements(cache, symbol, limit, category)
    ]


@router.get("/limit-up-ladder", response_model=lu.LimitUpLadderOut)
async def get_limit_up_ladder(
    cache: CacheDep,
    date_: DateStrQ = None,
    lookback: int = Query(default=10, ge=5, le=30),
    mode: ModeQ = "close",
) -> lu.LimitUpLadderOut:
    snap = await _snap(cache, date_, lookback, mode)
    return lu.LimitUpLadderOut(
        **{k: snap[k] for k in _LADDER_KEYS},
        as_of_quality=snap.get("as_of_quality", "partial"),
        lookback=lookback,
        kpis=snap["kpis"] or None,
        as_of_label=snap.get("as_of_label"),
        intraday_fallback=bool(snap.get("intraday_fallback", False)),
    )


@router.get("/sector-limit-up", response_model=lu.SectorLimitUpOut)
async def get_sector_limit_up(
    cache: CacheDep, date_: DateStrQ = None, sw_l1: str | None = None, mode: ModeQ = "close"
) -> lu.SectorLimitUpOut:
    return lu.SectorLimitUpOut(**lus.sector_payload(await _snap(cache, date_, None, mode), sw_l1))


@router.get("/yesterday-limit-up", response_model=lu.YesterdayLimitUpOut)
async def get_yesterday_limit_up(
    cache: CacheDep, date_: DateStrQ = None, mode: ModeQ = "close"
) -> lu.YesterdayLimitUpOut:
    return lu.YesterdayLimitUpOut(**lus.yesterday_payload(await _snap(cache, date_, None, mode)))


@router.get("/limit-up/stock-history", response_model=lu.HeatStockHistoryOut)
async def get_limit_up_stock_history(
    db: DbDep,
    days: int = Query(default=20, ge=5, le=60),
    min_streak: int = Query(default=2, ge=0, le=10),
    limit: int = Query(default=300, ge=1, le=1000),
) -> lu.HeatStockHistoryOut:
    res = await luh.get_stock_history(db, days=days, min_streak=min_streak, limit=limit)
    return lu.HeatStockHistoryOut.model_validate(res)


@router.get("/sentiment/pulse", response_model=lu.SentimentPulseOut)
async def get_sentiment_pulse(
    cache: CacheDep,
    days: int = Query(default=60, ge=5, le=250),
    benchmark: str = sps.DEFAULT_BENCHMARK,
) -> lu.SentimentPulseOut:
    c = sps.get_pulse(cache, days=days, benchmark_code=benchmark)
    return await _val_or_404(c, lu.SentimentPulseOut, f"unknown benchmark: {benchmark}")


@router.get("/sentiment/metrics/{metric_key}", response_model=lu.SentimentMetricDetailOut)
async def get_sentiment_metric_detail(
    cache: CacheDep, metric_key: str, days: int = Query(default=250, ge=5, le=500)
) -> lu.SentimentMetricDetailOut:
    c = sms.get_metric_detail(cache, metric_key, days)
    return await _val_or_404(
        c, lu.SentimentMetricDetailOut, f"unknown sentiment metric: {metric_key}"
    )


@router.get("/sector-trends", response_model=md.SectorTrendsOut)
async def get_sector_trends(
    cache: CacheDep,
    dimension: DimQ = "industry",
    days: int = Query(default=60, ge=5, le=120),
    top_n: Lim100 = 20,
) -> md.SectorTrendsOut:
    res = await mds.get_sector_trends(cache, dimension=dimension, days=days, top_n=top_n)
    return md.SectorTrendsOut.model_validate(res)


@router.get("/sentiment/intraday", response_model=list[lu.SentimentIntradayPointOut])
async def get_sentiment_intraday(
    cache: CacheDep, date: str | None = None
) -> list[lu.SentimentIntradayPointOut]:
    from app.core.database import async_session_factory

    today = mds._today_sh()
    try:
        target = datetime.fromisoformat(date).date() if date is not None else today
    except ValueError:
        raise HTTPException(400, "date must be ISO format, e.g. 2026-09-17") from None
    if target > today:
        raise HTTPException(400, f"date must not be in the future (today_sh={today.isoformat()})")
    key = f"market:limit-up:intra-points:{target.isoformat()}"
    if cache is not None and (cached := await cache.get(key)):
        return [lu.SentimentIntradayPointOut(**p) for p in cached]
    async with async_session_factory() as db:
        rows = await market_data_repo.list_intraday_snapshot(db, target)
    out = [lu.SentimentIntradayPointOut.model_validate(r, from_attributes=True) for r in rows]
    if cache is not None and out:
        await cache.set(key, [p.model_dump(mode="json") for p in out], ttl=60)
    return out


@router.get("/data-freshness", response_model=md.DataFreshnessOut)
async def get_data_freshness(cache: CacheDep) -> md.DataFreshnessOut:
    from app.core import database
    from app.services import derived_metrics_service, job_alert_service, reconciliation_service

    async with database.async_session_factory() as db:
        res = await reconciliation_service.reconcile_market_data(db, apply=False, cache=cache)
        for field, fn, fb in (
            ("coverage", reconciliation_service.coverage_report, []),
            ("market_metrics", derived_metrics_service.leg_lag_report, None),
        ):
            try:
                res[field] = await fn(db)
            except Exception:
                logger.warning("%s unavailable", field, exc_info=True)
                res[field] = fb
    res["failed_jobs"] = await job_alert_service.list_job_failures()
    return md.DataFreshnessOut(**res)
