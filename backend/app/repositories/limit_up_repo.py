"""Limit-up and sentiment repository: price limits, candidate window, breadth, daily facts."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select, text

from app.models.daily_basic import DailyBasicIndicator
from app.models.market_data import MarketLimitUpStockDaily, MarketSentimentDaily, StockPriceLimit
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.repositories import _pg

DB = _pg.DB
MLU = MarketLimitUpStockDaily
MSD = MarketSentimentDaily
SPL = StockPriceLimit
DQ = DailyQuote
_UPSERT_CHUNK, _FACT_UPSERT_CHUNK, BACKFILL_SOURCE = 4000, 1000, "backfill"
_FACT_UPDATE_COLUMNS = tuple(
    "symbol is_lu touched is_zb prev_is_lu streak "
    "days_span boards_in_window missing_days fact_source".split()
)
_CALENDAR_COLS = (
    "trade_date zt_count dt_count zb_count broken_rate yzt_avg_pct "
    "yzt_avg_open_premium yzt_n promo_1to2 promo_2to3 max_streak"
).split()

_WINDOW_SQL = (
    "WITH limits AS (SELECT l.stock_id, l.trade_date, l.pre_close, l.up_limit, l.down_limit "
    "FROM stock_price_limits l WHERE l.trade_date BETWEEN :window_start AND :as_of), "
    "cand AS (SELECT DISTINCT q.stock_id FROM daily_quotes q "
    "JOIN limits l ON l.stock_id = q.stock_id AND l.trade_date = q.trade_date "
    "WHERE q.trade_date IN (:as_of, :as_of_prev) AND q.close >= l.up_limit - 0.005), "
    "win AS (SELECT q.stock_id, q.trade_date, q.close, q.open, q.high, q.amount, "
    "l.pre_close, l.up_limit, l.down_limit, "
    "COALESCE(q.close >= l.up_limit - 0.005, false) AS is_lu, "
    "COALESCE(q.high >= l.up_limit - 0.005, false) AS touched "
    "FROM daily_quotes q JOIN cand c ON c.stock_id = q.stock_id "
    "LEFT JOIN limits l ON l.stock_id = q.stock_id AND l.trade_date = q.trade_date "
    "WHERE q.trade_date BETWEEN :window_start AND :as_of), "
    "island AS (SELECT w.*, row_number() OVER (PARTITION BY w.stock_id ORDER BY w.trade_date) "
    "- row_number() OVER (PARTITION BY w.stock_id, w.is_lu ORDER BY w.trade_date) "
    "AS grp FROM win w), "
    "streaked AS (SELECT i.*, row_number() OVER "
    "(PARTITION BY i.stock_id, i.is_lu, i.grp ORDER BY i.trade_date) AS streak_upto FROM island i) "
    "SELECT s.stock_id, st.symbol, st.name, s.trade_date, s.close, s.open, s.high, s.amount, "
    "s.pre_close, s.up_limit, s.down_limit, s.is_lu, s.touched, s.streak_upto, "
    "c1.industry_code AS sw_l1_code, c1.industry_name AS sw_l1_name, "
    "c3.industry_code AS sw_l3_code, c3.industry_name AS sw_l3_name "
    "FROM streaked s JOIN stocks st ON st.id = s.stock_id "
    "LEFT JOIN sw_industry_members m ON m.symbol = st.symbol "
    "LEFT JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3 "
    "LEFT JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code "
    "LEFT JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code "
    "ORDER BY s.stock_id, s.trade_date"
)
_BREADTH_SQL = (
    "SELECT count(*) FILTER (WHERE q.close >= l.up_limit - 0.005) AS zt_count, "
    "count(*) FILTER (WHERE q.close <= l.down_limit + 0.005) AS dt_count, "
    "count(*) FILTER (WHERE q.high >= l.up_limit - 0.005 "
    "AND q.close < l.up_limit - 0.005) AS zb_count, "
    "count(*) AS quoted FROM daily_quotes q "
    "JOIN stock_price_limits l ON l.stock_id = q.stock_id AND l.trade_date = q.trade_date "
    "WHERE q.trade_date = :as_of"
)
_DAY_BROKEN_SQL = (
    "SELECT q.stock_id, st.symbol, st.name FROM daily_quotes q "
    "JOIN stock_price_limits l ON l.stock_id = q.stock_id AND l.trade_date = q.trade_date "
    "JOIN stocks st ON st.id = q.stock_id "
    "WHERE q.trade_date = :as_of AND q.high >= l.up_limit - 0.005 AND q.close < l.up_limit - 0.005 "
    "ORDER BY q.stock_id"
)

build_window_sql_for_explain = lambda: _WINDOW_SQL  # noqa: E731
build_day_broken_sql_for_audit = lambda: _DAY_BROKEN_SQL  # noqa: E731
latest_quote_date = _pg.agg_date_fn(func.max, DQ.trade_date)
latest_limit_up_stock_date = _pg.agg_date_fn(func.max, MLU.trade_date)
latest_sentiment_day = _pg.agg_date_fn(func.max, MSD.trade_date)
missing_price_limit_dates = _pg.missing_dates_fn(SPL.trade_date)
limit_up_stock_daily_missing_dates = _pg.missing_dates_fn(MLU.trade_date)
list_sentiment_days = _pg.recent_fn(MSD, MSD.trade_date)
has_price_limits = _pg.date_exists_fn(SPL.trade_date)


async def list_recent_trade_dates(db: DB, as_of: date, limit: int) -> list[date]:
    return await _pg.recent_dates_upto(db, DQ.trade_date, as_of, limit)


async def upsert_price_limits(db: DB, rows: list[dict[str, Any]]) -> int:
    dedup = list({(r["trade_date"], r["stock_id"]): r for r in rows}.values())
    uq, uc = "uq_price_limit_date_stock", "pre_close up_limit down_limit"
    return await _pg.pg_upsert(
        db, SPL, dedup, constraint=uq, update_cols=uc, chunk_size=_UPSERT_CHUNK
    )


async def fetch_day_broken_board_stocks(db: DB, as_of: date) -> list[dict[str, Any]]:
    return await _pg.mappings_all(db, text(_DAY_BROKEN_SQL), {"as_of": as_of})


async def fetch_limit_up_window(
    db: DB, as_of: date, as_of_prev: date, window_start: date
) -> list[dict[str, Any]]:
    p = {"as_of": as_of, "as_of_prev": as_of_prev, "window_start": window_start}
    return await _pg.mappings_all(db, text(_WINDOW_SQL), p)


async def fetch_day_breadth(db: DB, as_of: date) -> dict[str, int]:
    row = (await db.execute(text(_BREADTH_SQL), {"as_of": as_of})).mappings().one()
    return {k: int(v or 0) for k, v in dict(row).items()}


async def upsert_limit_up_stock_daily(
    db: DB, rows: list[dict[str, Any]], *, backfill_only: bool = False
) -> int:
    if not rows:
        return 0
    if backfill_only and (
        bad := sorted({str(r.get("fact_source")) for r in rows} - {BACKFILL_SOURCE})
    ):
        raise ValueError(
            f"upsert_limit_up_stock_daily(backfill_only=True) 拒绝非回补来源: fact_source={bad}"
        )
    dedup = list({(r["trade_date"], r["stock_id"]): r for r in rows}.values())
    w = MLU.fact_source == BACKFILL_SOURCE if backfill_only else None
    uq = "uq_limit_up_stock_daily_date_stock"
    return await _pg.pg_upsert(
        db,
        MLU,
        dedup,
        constraint=uq,
        update_cols=_FACT_UPDATE_COLUMNS,
        extra_set={"observed_at": func.now()},
        where=w,
        chunk_size=_FACT_UPSERT_CHUNK,
    )


async def list_limit_up_stock_daily(db: DB, as_of: date) -> list[MLU]:
    q = select(MLU).where(MLU.trade_date == as_of)
    return await _pg.scalars_all(db, q.order_by(MLU.is_lu.desc(), MLU.streak.desc(), MLU.symbol))


async def list_limit_up_stock_facts_in_range(
    db: DB, start: date, end: date
) -> list[dict[str, Any]]:
    if start > end:
        return []
    nm = func.coalesce(Stock.name, MLU.symbol).label("name")
    q = (
        select(
            MLU.trade_date,
            MLU.symbol,
            nm,
            MLU.is_lu,
            MLU.is_zb,
            MLU.prev_is_lu,
            MLU.streak,
            MLU.seal_time,
            MLU.seal_fund,
            MLU.break_count,
            DailyBasicIndicator.circ_mv,
        )
        .outerjoin(Stock, Stock.id == MLU.stock_id)
        .outerjoin(
            DailyBasicIndicator,
            (DailyBasicIndicator.stock_id == MLU.stock_id)
            & (DailyBasicIndicator.trade_date == MLU.trade_date),
        )
        .where(MLU.trade_date >= start, MLU.trade_date <= end)
        .order_by(MLU.trade_date, MLU.symbol)
    )
    return await _pg.mappings_all(db, q)


_OUTCOMES_SQL = (
    "WITH nd AS (SELECT * FROM unnest(CAST(:pairs_from AS date[]), CAST(:pairs_to AS date[])) "
    "AS t(trade_date, next_date)) "
    "SELECT f.trade_date, f.symbol, f.streak, f.seal_time, nd.next_date, "
    "q0.close * coalesce(q0.adj_factor, 1) AS close_d, "
    "q1.open * coalesce(q1.adj_factor, 1) AS next_open, "
    "q1.close * coalesce(q1.adj_factor, 1) AS next_close, nf.is_lu AS next_is_lu "
    "FROM nd JOIN market_limit_up_stock_daily f ON f.trade_date = nd.trade_date AND f.is_lu "
    "JOIN daily_quotes q0 ON q0.stock_id = f.stock_id AND q0.trade_date = f.trade_date "
    "JOIN daily_quotes q1 ON q1.stock_id = f.stock_id AND q1.trade_date = nd.next_date "
    "LEFT JOIN market_limit_up_stock_daily nf ON nf.stock_id = f.stock_id "
    "AND nf.trade_date = nd.next_date ORDER BY f.trade_date, f.symbol"
)


async def list_limit_up_fact_outcomes(db: DB, dates: list[date]) -> list[dict[str, Any]]:
    pairs = [(dates[i], dates[i + 1]) for i in range(len(dates) - 1)]
    if not pairs:
        return []
    params = {"pairs_from": [p[0] for p in pairs], "pairs_to": [p[1] for p in pairs]}
    return await _pg.mappings_all(db, text(_OUTCOMES_SQL), params)


async def upsert_sentiment_daily(
    db: DB, row: dict[str, Any], *, backfill_only: bool = False
) -> int:
    if backfill_only and row.get("source") != BACKFILL_SOURCE:
        src = row.get("source")
        raise ValueError(f"upsert_sentiment_daily(backfill_only=True) 拒绝非回补来源: {src!r}")
    ex = {k: v for k, v in row.items() if k not in ("trade_date", "source")}
    w = MSD.source == BACKFILL_SOURCE if backfill_only else None
    return await _pg.pg_upsert(
        db, MSD, [row], constraint="uq_sentiment_daily_date", extra_set=ex, where=w
    )


async def list_sentiment_calendar(db: DB, days: int) -> list[dict[str, Any]]:
    return [{c: getattr(r, c) for c in _CALENDAR_COLS} for r in await list_sentiment_days(db, days)]


async def sentiment_days_in_range(db: DB, start: date, end: date) -> list[date]:
    q = select(MSD.trade_date).where(MSD.trade_date.between(start, end))
    return await _pg.scalars_all(db, q.order_by(MSD.trade_date).group_by(MSD.trade_date))
