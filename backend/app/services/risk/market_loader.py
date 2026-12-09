"""Market data, quotes, watchlist, systemic raw data, and red-flag loader for /api/v1/risk."""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.redis import CacheClient
from app.models.content import ContentItem
from app.models.index_daily import IndexDaily
from app.models.market_data import MarketBreadthDaily, MarketSentimentDaily
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.models.sw_industry import SwIndustryClass, SwIndustryMember
from app.models.watchlist import UserWatchlist
from app.schemas import risk as sr
from app.services import market_regime_service, red_flag_service
from app.services import risk_analytics as ra

logger = logging.getLogger(__name__)
SH_TZ = ZoneInfo("Asia/Shanghai")


def _to_uuid(uid: uuid.UUID | str) -> uuid.UUID:
    return uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))


def today_sh() -> date:
    return datetime.now(SH_TZ).date()


def _norm_symbol(symbol: str) -> str:
    s = symbol.strip().upper()
    if "." in s:
        s = s.split(".", 1)[0]
    return s


async def _load_stock_names(db: AsyncSession, symbols: list[str]) -> dict[str, str]:
    if not symbols:
        return {}
    rows = (
        await db.execute(select(Stock.symbol, Stock.name).where(Stock.symbol.in_(symbols)))
    ).all()
    return {sym: name for sym, name in rows if name}


async def _load_watchlist_symbols(db: AsyncSession, user_id: uuid.UUID | str) -> list[str]:
    uid = _to_uuid(user_id)
    stmt = (
        select(UserWatchlist)
        .options(selectinload(UserWatchlist.items))
        .where(UserWatchlist.user_id == uid)
        .order_by(UserWatchlist.is_default.desc(), UserWatchlist.created_at.asc())
        .limit(1)
    )
    wl = (await db.execute(stmt)).scalar_one_or_none()
    if wl is None:
        return []
    return [_norm_symbol(item.symbol) for item in wl.items]


async def _load_latest_prices_for_symbols(db: AsyncSession, symbols: list[str]) -> dict[str, float]:
    if not symbols:
        return {}
    stocks = (await db.execute(select(Stock).where(Stock.symbol.in_(symbols)))).scalars().all()
    if not stocks:
        return {}
    id_to_sym = {s.id: s.symbol for s in stocks}
    subq = (
        select(
            DailyQuote.stock_id,
            func.max(DailyQuote.trade_date).label("max_dt"),
        )
        .where(DailyQuote.stock_id.in_(list(id_to_sym)))
        .group_by(DailyQuote.stock_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(DailyQuote.stock_id, DailyQuote.close).join(
                subq,
                (DailyQuote.stock_id == subq.c.stock_id) & (DailyQuote.trade_date == subq.c.max_dt),
            )
        )
    ).all()
    return {id_to_sym[sid]: float(close) for sid, close in rows if sid in id_to_sym}


async def _load_bench_quotes(db: AsyncSession, window_days: int) -> tuple[ra.QuoteBar, ...]:
    max_dt = (
        await db.execute(
            select(func.max(IndexDaily.trade_date)).where(IndexDaily.ts_code == "000300.SH")
        )
    ).scalar_one_or_none()
    if max_dt is None:
        return ()
    min_dt = max_dt - timedelta(days=int(window_days * 1.7) + 15)
    rows = (
        await db.execute(
            select(
                IndexDaily.trade_date,
                IndexDaily.close,
                IndexDaily.high,
                IndexDaily.low,
                IndexDaily.amount,
            )
            .where(IndexDaily.ts_code == "000300.SH", IndexDaily.trade_date >= min_dt)
            .order_by(IndexDaily.trade_date.asc())
        )
    ).all()
    bars = [
        ra.QuoteBar(
            trade_date=td,
            close=float(c),
            high=float(h) if h is not None else None,
            low=float(lo) if lo is not None else None,
            amount=float(amt) if amt is not None else None,
        )
        for td, c, h, lo, amt in rows
    ]
    return tuple(bars[-window_days:])


async def _load_stock_meta_and_quotes(
    db: AsyncSession,
    symbols: list[str],
    window_days: int,
) -> tuple[
    dict[str, tuple[int, str, str | None, str | None]],
    dict[str, tuple[ra.QuoteBar, ...]],
    tuple[ra.QuoteBar, ...],
]:
    if not symbols:
        bench = await _load_bench_quotes(db, window_days)
        return {}, {}, bench

    stocks = (await db.execute(select(Stock).where(Stock.symbol.in_(symbols)))).scalars().all()
    stock_by_sym: dict[str, Stock] = {s.symbol: s for s in stocks}
    stock_ids = [s.id for s in stocks]

    sw_rows = (
        await db.execute(
            select(
                SwIndustryMember.symbol,
                SwIndustryClass.industry_name,
                SwIndustryClass.level,
            )
            .join(
                SwIndustryClass,
                SwIndustryMember.industry_code == SwIndustryClass.industry_code,
            )
            .where(SwIndustryMember.symbol.in_(symbols))
            .order_by(SwIndustryClass.level.asc())
        )
    ).all()
    sector_by_sym: dict[str, str] = {}
    for sym, ind_name, _lvl in sw_rows:
        if sym not in sector_by_sym and ind_name:
            sector_by_sym[sym] = ind_name

    meta: dict[str, tuple[int, str, str | None, str | None]] = {}
    for sym in symbols:
        st = stock_by_sym.get(sym)
        if st is not None:
            sec = sector_by_sym.get(sym) or st.industry
            meta[sym] = (st.id, st.name, sec, st.exchange)

    quotes_by_sym: dict[str, tuple[ra.QuoteBar, ...]] = {s: () for s in symbols}
    if stock_ids:
        max_dt_row = (
            await db.execute(
                select(func.max(DailyQuote.trade_date)).where(DailyQuote.stock_id.in_(stock_ids))
            )
        ).scalar_one_or_none()
        if max_dt_row is not None:
            min_dt = max_dt_row - timedelta(days=int(window_days * 1.7) + 15)
            q_rows = (
                await db.execute(
                    select(
                        DailyQuote.stock_id,
                        DailyQuote.trade_date,
                        DailyQuote.close,
                        DailyQuote.high,
                        DailyQuote.low,
                        DailyQuote.amount,
                        DailyQuote.adj_factor,
                    )
                    .where(
                        DailyQuote.stock_id.in_(stock_ids),
                        DailyQuote.trade_date >= min_dt,
                    )
                    .order_by(DailyQuote.stock_id.asc(), DailyQuote.trade_date.asc())
                )
            ).all()
            id_to_sym = {st.id: st.symbol for st in stocks}
            grouped: dict[str, list[ra.QuoteBar]] = {s: [] for s in symbols}
            for sid, td, close, high, low, amt, adj in q_rows:
                sym = id_to_sym.get(sid)
                if sym is not None:
                    grouped[sym].append(
                        ra.QuoteBar(
                            trade_date=td,
                            close=float(close),
                            high=float(high) if high is not None else None,
                            low=float(low) if low is not None else None,
                            amount=float(amt) if amt is not None else None,
                            adj_factor=float(adj) if adj is not None else None,
                        )
                    )
            for sym, bars in grouped.items():
                quotes_by_sym[sym] = tuple(bars[-window_days:])

    bench = await _load_bench_quotes(db, window_days)
    return meta, quotes_by_sym, bench


async def _load_red_flags(
    db: AsyncSession,
    cache: CacheClient | None,
    meta: dict[str, tuple[int, str, str | None, str | None]],
    as_of: date | None,
    rules: ra.RiskRules,
    quotes_by_sym: dict[str, tuple[ra.QuoteBar, ...]] | None = None,
) -> tuple[dict[str, list[ra.RedFlagItem]], list[str]]:
    return await red_flag_service.load_stock_red_flags(
        db,
        cache,
        meta,
        as_of,
        enable_unlock=rules.enable_unlock_alert,
        enable_regulatory=rules.enable_regulatory_alert,
        quotes_by_sym=quotes_by_sym,
    )


def _read_market_regime_out(as_of: date | None) -> sr.RiskMarketRegimeOut:
    try:
        view = market_regime_service.read_regime(latest_trade_date=as_of)
        state = view.state or "中性"
        return sr.RiskMarketRegimeOut(
            state=state,
            since=view.since,
            streak_days=view.duration_days,
            sentiment_pctile=None,
            available=view.state is not None,
        )
    except Exception:
        return sr.RiskMarketRegimeOut(
            state=None,
            since=None,
            streak_days=None,
            sentiment_pctile=None,
            available=False,
        )


async def load_systemic_raw(
    db: AsyncSession,
) -> tuple[
    MarketSentimentDaily | None,
    MarketBreadthDaily | None,
    IndexDaily | None,
    list[sr.BlackSwanEventOut],
]:
    sent_row = None
    try:
        async with db.begin_nested():
            sent_row = (
                await db.execute(
                    select(MarketSentimentDaily)
                    .order_by(MarketSentimentDaily.trade_date.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
    except Exception as exc:
        logger.debug("market_sentiment_daily skipped: %s", exc)

    breadth_row = None
    try:
        async with db.begin_nested():
            breadth_row = (
                await db.execute(
                    select(MarketBreadthDaily)
                    .order_by(MarketBreadthDaily.trade_date.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
    except Exception as exc:
        logger.debug("market_breadth_daily skipped: %s", exc)

    hs_row = None
    try:
        async with db.begin_nested():
            hs_row = (
                await db.execute(
                    select(IndexDaily)
                    .where(IndexDaily.ts_code == "000300.SH")
                    .order_by(IndexDaily.trade_date.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
    except Exception as exc:
        logger.debug("index_dailies skipped: %s", exc)

    events: list[sr.BlackSwanEventOut] = []
    try:
        async with db.begin_nested():
            c_rows = (
                (
                    await db.execute(
                        select(ContentItem).order_by(ContentItem.published_at.desc()).limit(6)
                    )
                )
                .scalars()
                .all()
            )
            for ci in c_rows:
                title = str(getattr(ci, "title", "") or "")
                sev: Literal["crit", "warn", "info"] = (
                    "crit"
                    if any(k in title for k in ("退市", "暴跌", "立案", "违约", "停牌", "风险警示"))
                    else "warn"
                )
                pub_at = getattr(ci, "published_at", None)
                events.append(
                    sr.BlackSwanEventOut(
                        id=str(ci.id),
                        date=pub_at.date().isoformat() if pub_at else today_sh().isoformat(),
                        severity=sev,
                        title=title,
                        symbol=None,
                        name=None,
                        detail=str(getattr(ci, "summary", None) or title),
                        category=str(getattr(ci, "source_type", None) or "资讯"),
                    )
                )
    except Exception as exc:
        logger.debug("content_items skipped: %s", exc)
        events = []

    return sent_row, breadth_row, hs_row, events
