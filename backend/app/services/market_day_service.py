"""Daily completeness gate and T+0 expected-day resolver."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.repositories import limit_up_repo
from app.services._market_common import CN_TZ, OptDate, OptStr, Row, dc_dict

logger = logging.getLogger(__name__)
MarketQuality = Literal["complete", "partial", "fallback"]
MIN_ROW_RATIO, MIN_PCT_CHG_RATIO, FALLBACK_LOOKBACK_DAYS = 0.9, 0.99, 5
CACHE_KEY, CACHE_TTL, _INCOMPLETE_REASON = "market:day:latest_complete", 60, "latest_day_incomplete"
T0_CUTOFF, CALENDAR_CACHE_KEY = time(17, 30), "market:day:trade_calendar"
CALENDAR_CACHE_TTL, SH_TZ = 7 * 24 * 60 * 60, CN_TZ


@dataclass(frozen=True)
class MarketDay:
    day: date
    quality: MarketQuality
    reason: OptStr
    rows: int
    universe: int
    pct_chg_ratio: float
    limits_present: bool


def quotes_day_complete(rows: int, universe: int, pct_chg_ratio: float) -> bool:
    return universe > 0 and rows >= MIN_ROW_RATIO * universe and pct_chg_ratio >= MIN_PCT_CHG_RATIO


def is_day_complete(rows: int, universe: int, pct_chg_ratio: float, limits_present: bool) -> bool:
    return quotes_day_complete(rows, universe, pct_chg_ratio) and bool(limits_present)


async def _universe_count(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count()).select_from(Stock))).scalar_one())


async def quote_day_stats(db: AsyncSession, day: date) -> tuple[int, float]:
    stmt = select(func.count().label("rows"), func.count(DailyQuote.pct_chg).label("pct")).where(
        DailyQuote.trade_date == day
    )
    r = (await db.execute(stmt)).one()
    rows = int(r.rows)
    return rows, (float(r.pct) / rows if rows else 0.0)


async def _day_stats(db: AsyncSession, day: date) -> tuple[int, float, bool]:
    rows, ratio = await quote_day_stats(db, day)
    return rows, ratio, await limit_up_repo.has_price_limits(db, day)


async def day_is_complete(db: AsyncSession, day: date, *, universe: int | None = None) -> bool:
    u = await _universe_count(db) if universe is None else universe
    rows, ratio, lim = await _day_stats(db, day)
    return is_day_complete(rows, u, ratio, lim)


def _from_cache(payload: Any) -> MarketDay | None:
    if not isinstance(payload, dict):
        return None
    try:
        return MarketDay(**{**payload, "day": date.fromisoformat(str(payload["day"]))})
    except (KeyError, TypeError, ValueError):
        logger.warning("resolve_latest_complete_day: unusable cache payload %r", payload)
        return None


async def resolve_latest_complete_day(db: AsyncSession, *, cache: Any = None) -> MarketDay | None:
    if cache is not None and (hit := _from_cache(await cache.get(CACHE_KEY))) is not None:
        return hit
    if (cand := await limit_up_repo.latest_quote_date(db)) is None:
        return None
    u = await _universe_count(db)
    days = await limit_up_repo.list_recent_trade_dates(db, as_of=cand, limit=FALLBACK_LOOKBACK_DAYS)
    resolved: MarketDay | None = None
    seen: dict[date, tuple[int, float, bool]] = {}
    for d in reversed(days):
        rows, ratio, lim = seen[d] = await _day_stats(db, d)
        if is_day_complete(rows, u, ratio, lim):
            q: MarketQuality = "complete" if d == cand else "fallback"
            rsn = None if d == cand else _INCOMPLETE_REASON
            resolved = MarketDay(d, q, rsn, rows, u, ratio, lim)
            break
    if resolved is None:
        fb = cand if cand in days else max(days, default=cand)
        rows, ratio, lim = seen[fb] if fb in seen else await _day_stats(db, fb)
        resolved = MarketDay(fb, "partial", _INCOMPLETE_REASON, rows, u, ratio, lim)
    if cache is not None:
        await cache.set(CACHE_KEY, dc_dict(resolved), CACHE_TTL)
    return resolved


def now_sh(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(SH_TZ)
    return now.replace(tzinfo=SH_TZ) if now.tzinfo is None else now.astimezone(SH_TZ)


def calendar_expected_latest_day(
    calendar: Sequence[date], *, covered_through: OptDate, now: datetime
) -> OptDate:
    dt = now_sh(now)
    today = dt.date()
    if covered_through is None or covered_through < today:
        return None
    if not (days_le := [d for d in calendar if d <= today]):
        return None
    latest = max(days_le)
    if latest != today or dt.time() >= T0_CUTOFF:
        return latest
    prior = [d for d in days_le if d < today]
    return max(prior) if prior else None


def calendar_cache_payload(days: Sequence[date], covered_through: date) -> Row:
    return {
        "days": [d.isoformat() for d in sorted(set(days))],
        "covered_through": covered_through.isoformat(),
    }


def parse_calendar_payload(payload: Any) -> tuple[list[date], OptDate] | None:
    if not isinstance(payload, dict) or not isinstance(payload.get("days"), list):
        return None
    try:
        rc = payload.get("covered_through")
        return [date.fromisoformat(str(i)) for i in payload["days"]], (
            None if rc is None else date.fromisoformat(str(rc))
        )
    except (TypeError, ValueError):
        logger.warning("trade calendar cache: unusable payload %r", payload)
        return None


async def write_calendar_cache(cache: Any, *, days: Sequence[date], covered_through: date) -> None:
    if cache is not None and days:
        await cache.set(
            CALENDAR_CACHE_KEY,
            calendar_cache_payload(days, covered_through),
            ttl=CALENDAR_CACHE_TTL,
        )


def count_trading_days_between(calendar: Sequence[date], *, after: date, upto: date) -> int:
    return sum(1 for d in calendar if after < d <= upto)


async def resolve_expected_day(
    cache: Any, *, now: datetime | None = None
) -> tuple[OptDate, OptStr]:
    exp, _, rsn = await resolve_expected_day_details(cache, as_of=None, now=now)
    return exp, rsn


async def resolve_expected_day_details(
    cache: Any, *, as_of: OptDate, now: datetime | None = None
) -> tuple[OptDate, int | None, OptStr]:
    if not settings.t0_after_close_enabled:
        return None, None, "t0_after_close_disabled"
    if cache is None:
        return None, None, "no_cache"
    if (parsed := parse_calendar_payload(await cache.get(CALENDAR_CACHE_KEY))) is None:
        return None, None, "calendar_cache_miss"
    days, cov = parsed
    if (exp := calendar_expected_latest_day(days, covered_through=cov, now=now_sh(now))) is None:
        return None, None, "calendar_not_covering_today"
    lag = None if as_of is None else count_trading_days_between(days, after=as_of, upto=exp)
    return exp, lag, None
