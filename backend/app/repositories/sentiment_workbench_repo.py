"""Sentiment workbench repository: sector daily materialization, SQL queries, and stock lookups."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.daily_basic import DailyBasicIndicator
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.models.sw_industry import SwL1SentimentDaily
from app.repositories._pg import DB
from app.services import _market_common as mc

# Single-pass sector daily SQL: computes market share via window SUM(), no 2nd table scan.
_SECTOR_DAILY_SQL = text(
    """
    WITH l1_map AS (
        SELECT DISTINCT ON (m.symbol)
            m.symbol,
            c1.industry_code AS l1_code,
            c1.industry_name AS l1_name
        FROM sw_industry_members m
        JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
        JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2
        JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code AND c1.level = 1
        WHERE (:l1_filter = '' OR c1.industry_code = :l1_filter)
        ORDER BY m.symbol, c1.industry_code
    ),
    mapped_stocks AS (
        SELECT s.id AS stock_id, lm.l1_code, lm.l1_name
        FROM l1_map lm
        JOIN stocks s ON s.symbol = lm.symbol
    ),
    q_win AS (
        SELECT
            ms.stock_id,
            ms.l1_code,
            ms.l1_name,
            q.trade_date,
            q.close,
            q.pct_chg,
            q.amount,
            AVG(q.close) OVER (
                PARTITION BY q.stock_id ORDER BY q.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            ) AS ma20,
            COUNT(q.close) OVER (
                PARTITION BY q.stock_id ORDER BY q.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            ) AS ma20_cnt
        FROM mapped_stocks ms
        JOIN daily_quotes q ON q.stock_id = ms.stock_id
        WHERE q.trade_date >= :start_date
    ),
    agg AS (
        SELECT
            qw.l1_code,
            qw.l1_name,
            qw.trade_date,
            COUNT(*) AS member_count,
            COALESCE(SUM(qw.amount), 0) AS total_amount,
            AVG(CASE WHEN qw.pct_chg > 0 THEN 1.0
                     WHEN qw.pct_chg IS NOT NULL THEN 0.0 END) * 100.0 AS advance_ratio,
            AVG(CASE WHEN qw.ma20_cnt >= 20 AND qw.close > qw.ma20 THEN 1.0
                     WHEN qw.ma20_cnt >= 20 THEN 0.0 END) * 100.0 AS above_ma20_ratio,
            AVG(b.turnover_rate_f) AS avg_turnover_rate,
            AVG(qw.pct_chg) AS pct_chg_avg
        FROM q_win qw
        LEFT JOIN daily_basic_indicators b
            ON b.stock_id = qw.stock_id
            AND b.trade_date = qw.trade_date
            AND b.trade_date >= :display_start
        WHERE qw.trade_date >= :display_start
        GROUP BY qw.l1_code, qw.l1_name, qw.trade_date
    )
    SELECT
        a.*,
        CASE
            WHEN :l1_filter = '' THEN
                a.total_amount
                / NULLIF(SUM(a.total_amount) OVER (PARTITION BY a.trade_date), 0) * 100.0
            ELSE NULL
        END AS amount_share_pct
    FROM agg a
    ORDER BY a.l1_code, a.trade_date
    """
)

_SECTOR_LATEST_PE_SQL = text(
    """
    WITH l1_map AS (
        SELECT DISTINCT ON (m.symbol)
            m.symbol,
            c1.industry_code AS l1_code
        FROM sw_industry_members m
        JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
        JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2
        JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code AND c1.level = 1
        WHERE (:l1_filter = '' OR c1.industry_code = :l1_filter)
        ORDER BY m.symbol, c1.industry_code
    )
    SELECT
        lm.l1_code,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY b.pe_ttm)
            FILTER (WHERE b.pe_ttm > 0 AND b.pe_ttm < 500) AS pe_ttm_median
    FROM l1_map lm
    JOIN stocks s ON s.symbol = lm.symbol
    JOIN daily_basic_indicators b ON b.stock_id = s.id AND b.trade_date = :as_of
    GROUP BY lm.l1_code
    """
)

_MARKET_DAY_TOTAL_SQL = text(
    """
    SELECT trade_date, COALESCE(SUM(amount), 0) AS mkt_amount
    FROM daily_quotes
    WHERE trade_date >= :display_start
    GROUP BY trade_date
    """
)

_SECTOR_TOP_STOCKS_SQL = text(
    """
    WITH members AS (
        SELECT DISTINCT m.symbol
        FROM sw_industry_members m
        JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
        JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2
        WHERE c2.parent_code = :l1_code
    )
    SELECT
        s.symbol,
        s.name,
        q.pct_chg,
        q.amount,
        b.turnover_rate_f,
        b.volume_ratio
    FROM members mem
    JOIN stocks s ON s.symbol = mem.symbol
    JOIN daily_quotes q ON q.stock_id = s.id AND q.trade_date = :as_of
    LEFT JOIN daily_basic_indicators b
        ON b.stock_id = s.id AND b.trade_date = :as_of
    ORDER BY q.amount DESC NULLS LAST
    LIMIT 15
    """
)

_STOCK_L1_SQL = text(
    """
    SELECT c1.industry_code AS l1_code, c1.industry_name AS l1_name
    FROM sw_industry_members m
    JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
    JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2
    JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code AND c1.level = 1
    WHERE m.symbol = :symbol
    LIMIT 1
    """
)


async def try_load_materialized_sectors(
    db: DB, *, display_start: date, latest: date, l1_filter: str = ""
) -> dict[str, list[dict[str, Any]]] | None:
    """Fast path (<3ms): read pre-aggregated `sw_l1_sentiment_daily` when up to date."""
    tbl = SwL1SentimentDaily
    try:
        max_mat = (await db.execute(select(func.max(tbl.trade_date)))).scalar_one_or_none()
        if max_mat is None or max_mat < latest:
            return None
        q = select(tbl).where(tbl.trade_date >= display_start)
        if l1_filter:
            q = q.where(tbl.l1_code == l1_filter)
        q = q.order_by(tbl.l1_code.asc(), tbl.trade_date.asc())
        rows = (await db.execute(q)).scalars().all()
    except Exception:  # noqa: BLE001
        return None
    if not rows:
        return None
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        grouped[r.l1_code].append(
            {
                "l1_code": r.l1_code,
                "l1_name": r.l1_name,
                "trade_date": r.trade_date,
                "member_count": r.member_count,
                "total_amount": mc.to_float(r.total_amount),
                "amount_share_pct": mc.to_float(r.amount_share_pct),
                "advance_ratio": mc.to_float(r.advance_ratio),
                "above_ma20_ratio": mc.to_float(r.above_ma20_ratio),
                "avg_turnover_rate": mc.to_float(r.avg_turnover_rate),
                "pct_chg_avg": mc.to_float(r.pct_chg_avg),
                "pe_ttm_median": mc.to_float(r.pe_ttm_median),
            }
        )
    return grouped


async def load_sector_daily(
    db: DB, *, days: int, l1_filter: str = ""
) -> tuple[dict[str, list[dict[str, Any]]], dict[date, float] | None, date | None]:
    latest = (await db.execute(select(func.max(DailyQuote.trade_date)))).scalar_one_or_none()
    if latest is None:
        return {}, None, None
    cal_days = max(days * 2, 180)
    display_start = latest - timedelta(days=cal_days)

    # Fast path: pre-aggregated sw_l1_sentiment_daily (~3,700 rows vs 800,000 daily_quotes rows).
    if (
        mat := await try_load_materialized_sectors(
            db, display_start=display_start, latest=latest, l1_filter=l1_filter
        )
    ) is not None:
        return mat, None, latest

    # Fallback path: single-pass window SQL when pre-aggregated table has not been populated yet.
    start_date = display_start - timedelta(days=40)
    sec_rows = (
        (
            await db.execute(
                _SECTOR_DAILY_SQL,
                {"start_date": start_date, "display_start": display_start, "l1_filter": l1_filter},
            )
        )
        .mappings()
        .all()
    )
    pe_rows = (
        (
            await db.execute(
                _SECTOR_LATEST_PE_SQL,
                {"as_of": latest, "l1_filter": l1_filter},
            )
        )
        .mappings()
        .all()
    )
    pe_by_l1 = {str(r["l1_code"]): mc.to_float(r.get("pe_ttm_median")) for r in pe_rows}
    mkt_amount: dict[date, float] | None = None
    if l1_filter:
        mkt_rows = (await db.execute(_MARKET_DAY_TOTAL_SQL, {"display_start": display_start})).all()
        mkt_amount = {r.trade_date: float(r.mkt_amount) for r in mkt_rows}

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in sec_rows:
        item = dict(row)
        if item["trade_date"] == latest:
            item["pe_ttm_median"] = pe_by_l1.get(str(item["l1_code"]))
        grouped[str(item["l1_code"])].append(item)
    return grouped, mkt_amount, latest


async def refresh_sw_l1_sentiment_daily(db: DB, *, days: int = 120) -> int:
    """Materialize SW L1 daily sector sentiment rows idempotently (called post-close)."""
    latest = (await db.execute(select(func.max(DailyQuote.trade_date)))).scalar_one_or_none()
    if latest is None:
        return 0
    display_start = latest - timedelta(days=max(days * 2, 180))
    start_date = display_start - timedelta(days=40)
    sec_rows = (
        (
            await db.execute(
                _SECTOR_DAILY_SQL,
                {"start_date": start_date, "display_start": display_start, "l1_filter": ""},
            )
        )
        .mappings()
        .all()
    )
    if not sec_rows:
        return 0
    pe_rows = (
        (await db.execute(_SECTOR_LATEST_PE_SQL, {"as_of": latest, "l1_filter": ""}))
        .mappings()
        .all()
    )
    pe_by_l1 = {str(r["l1_code"]): mc.to_float(r.get("pe_ttm_median")) for r in pe_rows}

    payload = [
        {
            "trade_date": r["trade_date"],
            "l1_code": str(r["l1_code"]),
            "l1_name": str(r["l1_name"]),
            "member_count": int(r["member_count"]),
            "total_amount": mc.to_float(r.get("total_amount")),
            "amount_share_pct": mc.to_float(r.get("amount_share_pct")),
            "advance_ratio": mc.to_float(r.get("advance_ratio")),
            "above_ma20_ratio": mc.to_float(r.get("above_ma20_ratio")),
            "avg_turnover_rate": mc.to_float(r.get("avg_turnover_rate")),
            "pct_chg_avg": mc.to_float(r.get("pct_chg_avg")),
            "pe_ttm_median": pe_by_l1.get(str(r["l1_code"])) if r["trade_date"] == latest else None,
        }
        for r in sec_rows
    ]
    tbl = SwL1SentimentDaily
    for i in range(0, len(payload), 500):
        batch = payload[i : i + 500]
        stmt = pg_insert(tbl).values(batch)
        upd = {
            c: getattr(stmt.excluded, c)
            for c in (
                "l1_name",
                "member_count",
                "total_amount",
                "amount_share_pct",
                "advance_ratio",
                "above_ma20_ratio",
                "avg_turnover_rate",
                "pct_chg_avg",
                "pe_ttm_median",
            )
        }
        await db.execute(
            stmt.on_conflict_do_update(constraint="uq_sw_l1_sentiment_date_code", set_=upd)
        )
    await db.commit()
    return len(payload)


async def fetch_sector_top_stocks(
    db: DB, *, industry_code: str, as_of: date
) -> list[dict[str, Any]]:
    rows = (
        (await db.execute(_SECTOR_TOP_STOCKS_SQL, {"l1_code": industry_code, "as_of": as_of}))
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


async def fetch_stock_by_symbol(db: DB, symbol: str) -> Stock | None:
    return (await db.execute(select(Stock).where(Stock.symbol == symbol))).scalar_one_or_none()


async def fetch_stock_sentiment_rows(
    db: DB, *, stock_id: int, start_date: date
) -> list[dict[str, Any]]:
    q = (
        select(
            DailyQuote.trade_date,
            DailyQuote.close,
            DailyQuote.pct_chg,
            DailyQuote.amount,
            DailyBasicIndicator.turnover_rate_f,
            DailyBasicIndicator.volume_ratio,
            DailyBasicIndicator.pe_ttm,
        )
        .outerjoin(
            DailyBasicIndicator,
            (DailyBasicIndicator.stock_id == DailyQuote.stock_id)
            & (DailyBasicIndicator.trade_date == DailyQuote.trade_date),
        )
        .where(DailyQuote.stock_id == stock_id, DailyQuote.trade_date >= start_date)
        .order_by(DailyQuote.trade_date.asc())
    )
    return [dict(r) for r in (await db.execute(q)).mappings().all()]


async def fetch_stock_l1_sector(db: DB, symbol: str) -> tuple[str, str] | None:
    row = (await db.execute(_STOCK_L1_SQL, {"symbol": symbol})).mappings().first()
    if not row:
        return None
    return str(row["l1_code"]), str(row["l1_name"])
