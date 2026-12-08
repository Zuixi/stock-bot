"""Shared helpers & type aliases for market, sentiment, activity, and derivatives services."""

from __future__ import annotations

import logging
import math
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Any, TypeVar
from zoneinfo import ZoneInfo

import pandas as pd
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.industry_research import IndustryMetric
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.repositories import industry_metric_repo as metric_repo

logger = logging.getLogger(__name__)
CN_TZ, UPSERT_BATCH_ROWS = ZoneInfo("Asia/Shanghai"), 500
MARKET_TO_EXCHANGE: dict[str, str] = {"SH": "Shanghai_Stocks", "SZ": "Shenzen_Stocks"}

Db = AsyncSession
Cache = Any
Row = dict[str, Any]
Rows = list[Row]
OptDate = date | None
OptStr = str | None
OptFloat = float | None
_T = TypeVar("_T")


def now_sh() -> datetime:
    return datetime.now(CN_TZ)


def today_sh() -> date:
    return datetime.now(CN_TZ).date()


def published_at_for(day: date, at: dtime = dtime(15, 0)) -> datetime:
    return datetime.combine(day, at, tzinfo=CN_TZ)


def iso_or_none(day: OptDate) -> OptStr:
    return day.isoformat() if day is not None else None


def round_opt(v: OptFloat, ndigits: int = 2) -> OptFloat:
    return round(v, ndigits) if v is not None else None


def nearest_rank(sv: Sequence[float], pct: int) -> float:
    return sv[max(1, math.ceil(pct / 100 * len(sv))) - 1]


def as_date(v: Any) -> date:
    if isinstance(v, date):
        return v.date() if isinstance(v, datetime) else v
    return date.fromisoformat(str(v))


def _ser(v: Any) -> Any:
    if isinstance(v, date) and not isinstance(v, datetime):
        return v.isoformat()
    return [_ser(x) for x in v] if isinstance(v, (list, tuple)) else v


def dc_dict(obj: Any, **extra: Any) -> Row:
    return {**{f.name: _ser(getattr(obj, f.name)) for f in fields(obj)}, **extra}


def kv(keys: str, vals: Sequence[Any], **extra: Any) -> Row:
    return {**dict(zip(keys.split(), vals, strict=True)), **extra}


def pick_attrs(obj: Any, names: Sequence[str], **extra: Any) -> Row:
    return {**{n: getattr(obj, n) for n in names}, **extra}


def pick_keys(
    rec: Mapping[str, Any], ks: Sequence[str] = (), *, floats: Sequence[str] = (), **kw: Any
) -> Row:
    return {**{k: rec.get(k) for k in ks}, **{k: to_float(rec.get(k)) for k in floats}, **kw}


def window_meta(days: int, start: Any, end: Any, samples: int, **extra: Any) -> Row:
    return {"days": days, **extra, "from": start, "to": end, "samples": samples}


def parse_day_opt(raw: Any) -> OptDate:
    if raw is None or raw == "":
        return None
    if isinstance(raw, date):
        return raw.date() if isinstance(raw, datetime) else raw
    s = str(raw).strip()
    try:
        if len(s) >= 10 and s[4] in "-/":
            return date.fromisoformat(s[:10].replace("/", "-"))
        if len(s) == 8 and s.isdigit():
            return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except ValueError:
        return None
    return None


def parse_day(raw: Any) -> date:
    if (d := parse_day_opt(raw)) is not None:
        return d
    parsed: date = pd.to_datetime(str(raw).strip()).date()
    return parsed


def to_float(raw: Any) -> OptFloat:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        v = (
            float(raw)
            if isinstance(raw, (int, float))
            else float(str(raw).replace(",", "").strip())
        )
    except ValueError:
        return None
    return None if v != v else v


def frame_col_by_day(df: Any, col: str, dcol: str = "trade_date") -> dict[date, float]:
    if df is None or not len(df):
        return {}
    return {
        parse_day(r[dcol]): float(v)
        for _, r in df.iterrows()
        if (v := r.get(col)) is not None and not pd.isna(v)
    }


def tushare_client(client: Any = None) -> Any:
    if client is not None:
        return client
    from app.core.providers.tushare_client import get_tushare_client

    return get_tushare_client()


def akshare_client(client: Any = None) -> Any:
    if client is not None:
        return client
    from app.core.providers.akshare_client import get_akshare_client

    return get_akshare_client()


async def scalars(db: Db, stmt: Any, params: Row | None = None) -> list[Any]:
    res = await db.execute(stmt, params) if params is not None else await db.execute(stmt)
    return list(res.scalars().all())


async def mappings(db: Db, stmt: Any, params: Row | None = None) -> Rows:
    res = await db.execute(stmt, params) if params is not None else await db.execute(stmt)
    return [dict(r) for r in res.mappings().all()]


async def cached(
    cache: Cache, key: str, ttl: int, load: Callable[[], Awaitable[_T]], *, ok: Any = None
) -> _T:
    if cache is not None and (hit := await cache.get(key)) is not None:
        return hit  # type: ignore[no-any-return]
    val = await load()
    if cache is not None and (ok is None or ok(val)):
        await cache.set(key, val, ttl=ttl)
    return val


async def record_batch_safe(
    db: Db, domain: str, business_date: date, source: str, params: Row, f: int, a: int, status: str
) -> None:
    try:
        from app.services.ingest_pipeline import record_batch  # noqa: PLC0415

        k = "domain business_date source capture_kind params rows_fetched rows_accepted status"
        async with db.begin_nested():
            await record_batch(
                db, **kv(k, (domain, business_date, source, "eod_full", params, f, a, status))
            )
    except Exception:  # noqa: BLE001
        logger.warning("%s batch ledger write failed day=%s", domain, business_date, exc_info=True)


@dataclass(frozen=True)
class MetricValue:
    metric_key: str
    value: OptFloat
    missing_reason: OptStr = None
    extra: Row = field(default_factory=dict)


@dataclass(frozen=True)
class MetricCoverage:
    metric_key: str
    period_from: OptDate
    period_to: OptDate
    rows: int
    covered_days: int
    null_days: int
    missing_days: list[date]
    missing_reasons: dict[str, int]

    def as_dict(self) -> Row:
        return dc_dict(self)


class MetricTally:
    def __init__(self, keys: Iterable[str]) -> None:
        ks = tuple(keys)
        self.cov, self.nulls = dict.fromkeys(ks, 0), dict.fromkeys(ks, 0)
        self.reasons: dict[str, dict[str, int]] = {k: {} for k in ks}

    def add(self, m: MetricValue, *, key: OptStr = None) -> None:
        k = key or m.metric_key
        if m.value is None:
            self.nulls[k] += 1
            if m.missing_reason:
                self.reasons[k][m.missing_reason] = self.reasons[k].get(m.missing_reason, 0) + 1
        else:
            self.cov[k] += 1

    def sorted_reasons(self) -> dict[str, dict[str, int]]:
        return {k: dict(sorted(v.items())) for k, v in self.reasons.items()}


_ROW_K = (
    "industry_key stock_id metric_key source source_tier freq "
    "period value unit extra published_at caliber_version"
)


def build_metric_row(
    period: date,
    metric: MetricValue,
    source: str,
    tier: str,
    unit: OptStr,
    pub: datetime | None,
    caliber: str,
    freq: str = "daily",
    stock_id: int = 0,
) -> Row:
    ex = dict(metric.extra)
    if metric.missing_reason is not None:
        ex["missing_reason"] = metric.missing_reason
    v1 = ("market", stock_id, metric.metric_key, source, tier, freq, period)
    return kv(_ROW_K, (*v1, metric.value, unit, ex or None, pub, caliber))


metric_row = build_metric_row


def validate_pit_rows(rows: Sequence[Row]) -> None:
    def _ok(r: Row) -> bool:
        p, ex = r.get("published_at"), r.get("extra")
        return (isinstance(p, datetime) and p.tzinfo is not None) or (
            isinstance(ex, dict) and ex.get("disclosure_date_unavailable") is True
        )

    bp = [str(r.get("metric_key")) for r in rows if not _ok(r)]
    bc = [str(r.get("metric_key")) for r in rows if not r.get("caliber_version")]
    if bp or bc:
        raise RuntimeError(
            f"拒绝落库：缺 published_at {len(bp)} 条 ({sorted(set(bp))[:5]}) / "
            f"缺 caliber_version {len(bc)} 条 ({sorted(set(bc))[:5]})"
        )


async def upsert_metric_rows_batched(
    db: Db, rows: Rows, *, upsert_fn: Any = None, batch_size: int = UPSERT_BATCH_ROWS
) -> int:
    if not rows:
        return 0
    validate_pit_rows(rows)
    w = upsert_fn or metric_repo.upsert_metrics
    return sum([await w(db, rows[i : i + batch_size]) for i in range(0, len(rows), batch_size)])


def assert_key_sets_match(
    svc: str, actual: Iterable[str], expected: Iterable[str], *, label: str = "metric_key"
) -> None:
    a, e = set(actual), set(expected)
    if a != e:
        raise RuntimeError(
            f"{svc} 与 registry 的 {label} 集不一致："
            f"只在服务={sorted(a - e)} 只在 registry={sorted(e - a)}"
        )


async def fetch_chunked_frames(
    fetch_fn: Any,
    lo: date,
    hi: date,
    chunk_days: int,
    *,
    row_cap: int | None = None,
    label: str = "",
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    cur = lo
    while cur <= hi:
        end = min(cur + timedelta(days=chunk_days), hi)
        df = await fetch_fn(cur.strftime("%Y%m%d"), end.strftime("%Y%m%d"))
        if df is not None and len(df):
            if row_cap is not None and len(df) >= row_cap:
                raise RuntimeError(f"{label}({cur}..{end}) 返回 {len(df)} 行 = 单次上限 {row_cap}")
            frames.append(df)
        cur = end + timedelta(days=1)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def market_metric_stmt(
    *cols: Any, keys: Sequence[str] | None = None, day_lo: OptDate = None, day_hi: OptDate = None
) -> Any:
    m = IndustryMetric
    stmt = select(*cols).where(m.industry_key == "market", m.stock_id == 0)
    if keys is not None:
        stmt = stmt.where(m.metric_key.in_(list(keys)))
    if day_lo is not None:
        stmt = stmt.where(m.period >= day_lo)
    if day_hi is not None:
        stmt = stmt.where(m.period <= day_hi)
    return stmt


async def query_quote_days(db: Db, day_lo: date, day_hi: date) -> list[date]:
    q = DailyQuote.trade_date
    stmt = select(q).where(q >= day_lo, q <= day_hi).group_by(q).order_by(q)
    return [r[0] for r in (await db.execute(stmt)).all()]


async def max_quote_date(db: Db) -> date:
    res: date = (await db.execute(text("SELECT max(trade_date) FROM daily_quotes"))).scalar_one()
    return res


async def count_market_metrics(db: Db, keys: Sequence[str]) -> int:
    stmt = market_metric_stmt(func.count(), keys=keys).select_from(IndustryMetric)
    return int((await db.execute(stmt)).scalar_one())


async def coverage_buckets(
    db: Db,
    keys: Sequence[str],
    *,
    filter_keys: Sequence[str] | None = None,
    day_lo: OptDate = None,
    day_hi: OptDate = None,
    with_expected_from: bool = False,
) -> tuple[list[Any], dict[str, list[Any]]]:
    m = IndustryMetric
    cols: list[Any] = [
        m.metric_key,
        m.period,
        m.value,
        m.extra["missing_reason"].astext.label("reason"),
    ]
    if with_expected_from:
        cols.append(m.extra["expected_from"].astext.label("expected_from"))
    fk = keys if filter_keys is None else (filter_keys or None)
    stmt = market_metric_stmt(*cols, keys=fk, day_lo=day_lo, day_hi=day_hi).order_by(
        m.metric_key, m.period
    )
    rows = list((await db.execute(stmt)).all())
    by_m: dict[str, list[Any]] = {k: [] for k in keys}
    for r in rows:
        by_m.setdefault(r.metric_key, []).append(r)
    return rows, by_m


def summarize_coverage_bucket(
    m_rows: list[Any],
) -> tuple[OptDate, OptDate, int, int, int, dict[str, int], set[date]]:
    periods, cov = {r.period for r in m_rows}, sum(1 for r in m_rows if r.value is not None)
    rsn: dict[str, int] = {}
    for r in m_rows:
        if r.value is None and r.reason:
            rsn[r.reason] = rsn.get(r.reason, 0) + 1
    lo, hi = (min(periods), max(periods)) if periods else (None, None)
    return lo, hi, len(m_rows), cov, len(m_rows) - cov, dict(sorted(rsn.items())), periods


async def quote_day_metric_coverage(
    db: Db,
    keys: Sequence[str],
    *,
    filter_keys: Sequence[str] | None,
    day_lo: OptDate = None,
    day_hi: OptDate = None,
    quote_days_fn: Any = query_quote_days,
) -> list[MetricCoverage]:
    fk = filter_keys if filter_keys is not None else ()
    _, by_m = await coverage_buckets(db, keys, filter_keys=fk, day_lo=day_lo, day_hi=day_hi)
    q_days = set(await quote_days_fn(db, day_lo or date(1900, 1, 1), day_hi or date(2999, 12, 31)))
    return [
        MetricCoverage(k, pf, pt, cnt, cov, nul, sorted(q_days - per), rsn)
        for k in keys
        for pf, pt, cnt, cov, nul, rsn, per in (summarize_coverage_bucket(by_m.get(k, [])),)
    ]


async def resolve_stock_ids_by_exchange(
    db: Db, symbols: Iterable[str]
) -> dict[tuple[str, str], int]:
    uniq = sorted(set(symbols))
    if not uniq:
        return {}
    stmt = select(Stock.symbol, Stock.exchange, Stock.id).where(Stock.symbol.in_(uniq))
    return {(str(ex), str(sym)): int(sid) for sym, ex, sid in (await db.execute(stmt)).all()}
