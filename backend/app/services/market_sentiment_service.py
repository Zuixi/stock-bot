"""§S1.8 market breadth & momentum metrics (8 keys) -> industry_metrics."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import industry_metric_repo as metric_repo
from app.services import _market_common as mc
from app.services import industry_registry as reg
from app.services._market_common import (
    MetricCoverage,
    MetricValue,
    OptDate,
    OptFloat,
    OptStr,
    Row,
    Rows,
    kv,
)
from app.services.market_service import _DISTRIBUTION_RANGES as DISTRIBUTION_RANGES
from app.services.market_service import _distribution_bucket as distribution_bucket
from app.services.market_snapshot_service import load_day_rows, summarize_group

logger = logging.getLogger(__name__)
_CN_TZ = mc.CN_TZ
SENTIMENT_DAILY_TABLE, METRIC_SOURCE = "market_sentiment_daily", reg.MARKET_SENTIMENT_SOURCE
MA20_WINDOW, MA20_SPAN_ALERT_DAYS, MARKET_CLOSE = 20, 40, dtime(15, 0)
S18_METRIC_KEYS: tuple[str, ...] = (
    "advance_decline_ratio",
    "limit_up_down_ratio",
    "above_ma20_ratio",
    "limit_up_break_ratio",
    "max_consecutive_limit_up",
    "first_board_promotion_ratio",
)
BREADTH_COUNT_KEYS: tuple[str, ...] = ("market_advance_count", "market_decline_count")
ALL_METRIC_KEYS: tuple[str, ...] = (*S18_METRIC_KEYS, *BREADTH_COUNT_KEYS)

MISSING_NO_SENTIMENT_DAY, MISSING_SOURCE_NULL = "no_sentiment_day", "source_null"
MISSING_NO_QUOTE_ROWS, MISSING_NO_MA20_WINDOW = "no_quote_rows", "no_ma20_window"
MISSING_PARTIAL_PCT_CHG, MIN_PCT_CHG_COVERAGE = "partial_pct_chg", 0.95
DISTRIBUTION_UP_LABELS: tuple[str, ...] = ("0~1%", "1~3%", "3~5%", ">5%", "涨停")
DISTRIBUTION_DOWN_LABELS: tuple[str, ...] = ("跌停", ">-7%", "-5~-7%", "-3~-5%", "-1~-3%", "0~-1%")
FLAT_IN_POSITIVE_BUCKET = "flat_in_positive_bucket"

_UNITS: dict[str, OptStr] = dict(
    zip(ALL_METRIC_KEYS, (None, None, "%", "%", "板", "%", "家", "家"), strict=True)
)
_quote_days = mc.query_quote_days


def published_at_for(day: date) -> datetime:
    return mc.published_at_for(day, MARKET_CLOSE)


def _ratio(num: OptFloat, den: OptFloat) -> OptFloat:
    return None if num is None or den is None or den == 0 else num / den


def _pct(frac: OptFloat) -> OptFloat:
    return None if frac is None else frac * 100.0


def _day_args(day_lo: date, day_hi: date) -> dict[str, date]:
    return {"day_lo": day_lo, "day_hi": day_hi}


@dataclass(frozen=True)
class Ma20Day:
    eligible: int
    above: int
    max_window_span_days: int
    max_gap_days: int
    span_over_alert_days: int


_MA20_SQL = text(
    "SELECT x.trade_date, count(*) AS eligible, "
    "count(*) FILTER (WHERE x.close > x.ma20) AS above, "
    "max(x.window_span_days) AS max_window_span_days, max(x.max_gap_days) AS max_gap_days, "
    f"count(*) FILTER (WHERE x.window_span_days > {MA20_SPAN_ALERT_DAYS}) "
    "AS span_over_alert_days "
    "FROM (SELECT b.trade_date, b.close, b.ma20, b.win, b.window_span_days, max(b.gap_days) OVER ("
    f"PARTITION BY b.stock_id ORDER BY b.trade_date ROWS BETWEEN {MA20_WINDOW - 2} PRECEDING "
    "AND CURRENT ROW) AS max_gap_days FROM (SELECT stock_id, trade_date, close, "
    "avg(close) OVER w AS ma20, count(*) OVER w AS win, "
    "trade_date - min(trade_date) OVER w AS window_span_days, "
    "trade_date - lag(trade_date) OVER p AS gap_days FROM daily_quotes "
    "WHERE trade_date BETWEEN CAST(:day_lo AS date) AND CAST(:day_hi AS date) "
    f"WINDOW w AS (PARTITION BY stock_id ORDER BY trade_date ROWS BETWEEN {MA20_WINDOW - 1} "
    "PRECEDING AND CURRENT ROW), p AS (PARTITION BY stock_id ORDER BY trade_date)) b) x "
    f"WHERE x.win = {MA20_WINDOW} AND x.ma20 IS NOT NULL AND x.close IS NOT NULL "
    "GROUP BY x.trade_date ORDER BY x.trade_date"
)


async def ratio_above_ma20(db: AsyncSession, day_lo: date, day_hi: date) -> dict[date, Ma20Day]:
    rows = (await db.execute(_MA20_SQL, _day_args(day_lo, day_hi))).all()
    out: dict[date, Ma20Day] = {}
    for r in rows:
        a, b = (
            (int(r.eligible), int(r.above)),
            (int(r.max_window_span_days), int(r.max_gap_days), int(r.span_over_alert_days)),
        )
        out[r.trade_date] = Ma20Day(*a, *b)
    return out


async def _sentiment_rows_by_day(db: AsyncSession, day_lo: date, day_hi: date) -> dict[date, Any]:
    sql = text(
        f"SELECT trade_date, zt_count, dt_count, zb_count, broken_rate, promo_1to2, promo_1to2_n, "
        f"max_streak, max_streak_symbol, source FROM {SENTIMENT_DAILY_TABLE} "
        "WHERE trade_date BETWEEN CAST(:day_lo AS date) AND CAST(:day_hi AS date) "
        "ORDER BY trade_date"
    )
    return {r.trade_date: r for r in (await db.execute(sql, _day_args(day_lo, day_hi))).all()}


def _sentiment_metrics(day: date, row: Any) -> list[MetricValue]:
    ks = (
        "limit_up_down_ratio",
        "limit_up_break_ratio",
        "max_consecutive_limit_up",
        "first_board_promotion_ratio",
    )
    if row is None:
        return [MetricValue(k, None, MISSING_NO_SENTIMENT_DAY) for k in ks]
    zt_dt, brk, src = _ratio(row.zt_count, row.dt_count), _pct(row.broken_rate), row.source
    pr = _pct(row.promo_1to2) if row.promo_1to2_n else None
    specs: tuple[tuple[str, OptFloat, Row], ...] = (
        (ks[0], zt_dt, {"numerator": row.zt_count, "denominator": row.dt_count}),
        (ks[1], brk, {}),
        (ks[2], float(row.max_streak), {"max_streak_symbol": row.max_streak_symbol}),
        (ks[3], pr, {"numerator": row.promo_1to2, "denominator": row.promo_1to2_n}),
    )
    return [
        MetricValue(
            k, v, None if v is not None else MISSING_SOURCE_NULL, {**ex, "base_source": src}
        )
        for k, v, ex in specs
    ]


def _assert_bucket_labels() -> None:
    d, a = set(DISTRIBUTION_UP_LABELS) | set(DISTRIBUTION_DOWN_LABELS), set(DISTRIBUTION_RANGES)
    if d != a:
        raise RuntimeError(
            f"market distribution bucket labels changed; "
            f"only_in_s1_8={sorted(d - a)} only_in_market={sorted(a - d)}"
        )


def distribution_counts(rows: Rows) -> dict[str, int]:
    _assert_bucket_labels()
    c = dict.fromkeys(DISTRIBUTION_RANGES, 0)
    for row in rows:
        c[distribution_bucket(row.get("pct_chg"))] += 1
    return c


_BR_KEYS = (
    "total total_rows unavailable_pct_chg coverage up_count down_count "
    f"up_sign_count down_sign_count {FLAT_IN_POSITIVE_BUCKET}"
)


def breadth_counts_from_rows(rows: Rows) -> dict[str, int | float]:
    n_rows = len(rows)
    usable = [r for r in rows if r.get("pct_chg") is not None]
    dist, st = distribution_counts(usable), summarize_group(usable)
    tot, up = int(st["total"]), sum(dist[k] for k in DISTRIBUTION_UP_LABELS)
    dn, up_s, dn_s = (
        sum(dist[k] for k in DISTRIBUTION_DOWN_LABELS),
        int(st["up_count"]),
        int(st["down_count"]),
    )
    v1 = (tot, n_rows, n_rows - tot, (tot / n_rows) if n_rows else 0.0, up)
    return kv(_BR_KEYS, (*v1, dn, up_s, dn_s, up - up_s))


def _breadth_metrics(counts: dict[str, int | float] | None) -> list[MetricValue]:
    keys = ("market_advance_count", "market_decline_count", "advance_decline_ratio")
    if counts is None or not counts["total_rows"]:
        return [MetricValue(k, None, MISSING_NO_QUOTE_ROWS) for k in keys]
    up, dn, cov = int(counts["up_count"]), int(counts["down_count"]), float(counts["coverage"])
    ex = {
        **counts,
        "coverage": round(cov, 6),
        "min_coverage": MIN_PCT_CHG_COVERAGE,
        "sign_basis": "market_distribution_buckets",
    }
    if cov < MIN_PCT_CHG_COVERAGE:
        return [MetricValue(k, None, MISSING_PARTIAL_PCT_CHG, dict(ex)) for k in keys]
    adr = _ratio(up, dn)
    return [
        MetricValue(keys[0], float(up), None, dict(ex)),
        MetricValue(keys[1], float(dn), None, dict(ex)),
        MetricValue(keys[2], adr, None if adr is not None else MISSING_SOURCE_NULL, dict(ex)),
    ]


def _ma20_metric(day: date, ma20: dict[date, Ma20Day]) -> MetricValue:
    d = ma20.get(day)
    if d is None or d.eligible == 0:
        return MetricValue(
            "above_ma20_ratio", None, MISSING_NO_MA20_WINDOW, {"window": MA20_WINDOW}
        )
    ex = mc.dc_dict(d, window=MA20_WINDOW, span_alert_days=MA20_SPAN_ALERT_DAYS)
    return MetricValue("above_ma20_ratio", d.above / d.eligible * 100.0, None, ex)


async def compute_day_metrics(
    db: AsyncSession,
    day: date,
    *,
    quote_rows: Rows | None = None,
    ma20: dict[date, Ma20Day] | None = None,
    sentiment_row: Any = None,
    sentiment_loaded: bool = False,
) -> dict[str, MetricValue]:
    srow = (
        sentiment_row if sentiment_loaded else (await _sentiment_rows_by_day(db, day, day)).get(day)
    )
    sent = _sentiment_metrics(day, srow)
    q_rows = await load_day_rows(db, day) if quote_rows is None else quote_rows
    br = _breadth_metrics(breadth_counts_from_rows(q_rows) if q_rows else None)
    m20 = await ratio_above_ma20(db, day, day) if ma20 is None else ma20
    return {m.metric_key: m for m in (*br, _ma20_metric(day, m20), *sent)}


def _row(day: date, metric: MetricValue) -> Row:
    u, pub = _UNITS[metric.metric_key], published_at_for(day)
    return mc.metric_row(day, metric, METRIC_SOURCE, "derived", u, pub, reg.MARKET_CALIBER_VERSION)


@dataclass(frozen=True)
class BackfillStats:
    day_lo: date
    day_hi: date
    quote_days: int
    rows_upserted: int
    days_written: int
    no_quote_row_days: list[date]
    no_ma20_window_days: list[date]
    per_metric_null: dict[str, int]

    def as_dict(self) -> Row:
        return mc.dc_dict(self)


async def upsert_metric_range(
    db: AsyncSession, day_lo: date, day_hi: date, *, warmup_days: int = 60
) -> BackfillStats:
    days = await _quote_days(db, day_lo, day_hi)
    ma20 = await ratio_above_ma20(db, day_lo - timedelta(days=warmup_days), day_hi)
    sent = await _sentiment_rows_by_day(db, day_lo, day_hi)
    rows: Rows = []
    per_null = dict.fromkeys(ALL_METRIC_KEYS, 0)
    no_q: list[date] = []
    no_m: list[date] = []
    for day in days:
        qr = await load_day_rows(db, day)
        if not qr:
            no_q.append(day)
        br = _breadth_metrics(breadth_counts_from_rows(qr) if qr else None)
        vals = {
            m.metric_key: m
            for m in (*br, _ma20_metric(day, ma20), *_sentiment_metrics(day, sent.get(day)))
        }
        if vals["above_ma20_ratio"].missing_reason is not None:
            no_m.append(day)
        for k in ALL_METRIC_KEYS:
            if vals[k].value is None:
                per_null[k] += 1
            rows.append(_row(day, vals[k]))
    up = await metric_repo.upsert_metrics(db, rows)
    return BackfillStats(day_lo, day_hi, len(days), up, len(days), no_q, no_m, per_null)


async def backfill_sentiment_metrics(
    db: AsyncSession, *, day_hi: OptDate = None, lookback_days: int = 400, warmup_days: int = 60
) -> BackfillStats:
    day_hi = day_hi or await mc.max_quote_date(db)
    stats = await upsert_metric_range(
        db, day_hi - timedelta(days=lookback_days), day_hi, warmup_days=warmup_days
    )
    await db.commit()
    return stats


async def metric_coverage(
    db: AsyncSession, *, day_lo: OptDate = None, day_hi: OptDate = None
) -> list[MetricCoverage]:
    return await mc.quote_day_metric_coverage(
        db,
        ALL_METRIC_KEYS,
        filter_keys=None,
        day_lo=day_lo,
        day_hi=day_hi,
        quote_days_fn=_quote_days,
    )
