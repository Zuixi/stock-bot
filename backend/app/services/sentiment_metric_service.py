"""Sentiment metric detail read service (9 metrics from market_sentiment_daily)."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import Any, Literal, cast

from app.core.database import async_session_factory
from app.repositories import limit_up_repo
from app.schemas.limit_up import MIN_PERCENTILE_SAMPLES, SENTIMENT_METRIC_KEYS
from app.services._market_common import (
    Cache,
    OptDate,
    OptFloat,
    OptStr,
    Row,
    Rows,
    cached,
    kv,
    nearest_rank,
    pick_attrs,
    window_meta,
)

METRIC_TTL, _METRIC_CACHE_PREFIX = 900, "market:limit-up:metric"
STATS_MIN_SAMPLES, DISTRIBUTION_MIN_SAMPLES, DISTRIBUTION_BINS = 5, 10, 10
MIN_SAMPLE_N, WILSON_Z = 5, 1.96
RATIO_METRICS = frozenset({"broken_rate", "promo_1to2", "promo_2to3"})


@dataclass(frozen=True)
class MetricDef:
    key: str
    label: str
    unit: Literal["count", "board", "ratio", "pct"]
    group: Literal["breadth", "money", "promotion", "space"]
    hotter_when: Literal["high", "low"]
    caliber: str
    sample_field: OptStr = None


_RAW_SPECS: tuple[tuple[str, str], ...] = (
    (
        "zt_count|涨停家数|count|breadth|high|",
        "收盘价 ≥ 交易所涨停价（stock_price_limits.up_limit，容差 0.005）的个股数。"
        "判定恒来自交易所限价。",
    ),
    (
        "zb_count|炸板家数|count|breadth|low|",
        "盘中最高价触及涨停价、但收盘未封板的个股数（touched AND NOT is_lu）。",
    ),
    ("dt_count|跌停家数|count|breadth|low|", "收盘价 ≤ 交易所跌停价的个股数（同一套限价口径）。"),
    (
        "broken_rate|炸板率|ratio|promotion|low|",
        "炸板家数 /（涨停家数 + 炸板家数）。分母为 0 落 NULL（缺失 ≠ 0），不进分位与统计样本。",
    ),
    (
        "yzt_avg_pct|昨日涨停均值|pct|money|high|yzt_n",
        "前一交易日涨停股在当日的收盘涨跌幅均值（按交易所 pre_close 计）；"
        "停牌或 pre_close 缺失不计入。",
    ),
    (
        "yzt_avg_open_premium|今开溢价均值|pct|money|high|yzt_n",
        "前一交易日涨停股在当日的开盘溢价均值 = mean((open − pre_close) / pre_close)，"
        "单位 %；样本数见 yzt_n。",
    ),
    (
        "promo_1to2|1进2晋级率|ratio|promotion|high|promo_1to2_n",
        "昨日首板股今日收盘仍涨停的比例（分母 = 昨日涨停且今日有行情）；"
        "分母为 0 落 NULL，样本 < 5 标「样本小」。",
    ),
    (
        "promo_2to3|2进3晋级率|ratio|promotion|high|promo_2to3_n",
        "昨日 2 板股今日收盘晋级到 3 板及以上的比例；分母为 0 落 NULL，样本 < 5 标「样本小」。",
    ),
    (
        "max_streak|最高板|board|space|high|",
        "当日连板梯队的最高连板数（截至当日）。连板由窗口内 is_lu 的 gaps-and-islands 计算。",
    ),
)
_METRIC_SPECS: tuple[MetricDef, ...] = tuple(
    MetricDef(k, lbl, cast(Any, u), cast(Any, g), cast(Any, h), cal, sf or None)
    for spec, cal in _RAW_SPECS
    for k, lbl, u, g, h, sf in (spec.split("|"),)
)
METRIC_DEFS: dict[str, MetricDef] = {m.key: m for m in _METRIC_SPECS}
assert tuple(METRIC_DEFS) == SENTIMENT_METRIC_KEYS


def _sample_n(defn: MetricDef, row: Row) -> int | None:
    if defn.key == "broken_rate":
        zt, zb = row.get("zt_count"), row.get("zb_count")
        return int(zt) + int(zb) if zt is not None and zb is not None else None
    if defn.sample_field is not None:
        return int(n) if (n := row.get(defn.sample_field)) is not None else None
    return None


def _low_sample(defn: MetricDef, row: Row) -> bool:
    return (n := _sample_n(defn, row)) is not None and n < MIN_SAMPLE_N


def _wilson(successes: int, n: int, z: float = WILSON_Z) -> Row:
    p, denom = successes / n, 1 + z * z / n
    c = (p + z * z / (2 * n)) / denom
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return kv(
        "low high level n method",
        (round(max(0.0, c - m), 6), round(min(1.0, c + m), 6), 0.95, n, "wilson"),
    )


def _stats(values: list[float]) -> Row | None:
    if len(values) < STATS_MIN_SAMPLES:
        return None
    o = sorted(values)
    pcts = {f"p{p}": nearest_rank(o, p) for p in (10, 25, 75, 90)}
    v = (len(o), o[0], o[-1], round(statistics.fmean(o), 6), round(statistics.median(o), 6))
    return kv("sample_count min max mean median std", (*v, round(statistics.pstdev(o), 6)), **pcts)


def _distribution(values: list[float]) -> Rows:
    if len(values) < DISTRIBUTION_MIN_SAMPLES:
        return []
    lo, hi = min(values), max(values)
    if hi == lo:
        return [{"from": lo, "to": lo, "count": len(values)}]
    w, counts = (hi - lo) / DISTRIBUTION_BINS, [0] * DISTRIBUTION_BINS
    for v in values:
        counts[min(int((v - lo) / w), DISTRIBUTION_BINS - 1)] += 1
    return [
        {"from": lo + i * w, "to": lo + (i + 1) * w, "count": counts[i]}
        for i in range(DISTRIBUTION_BINS)
    ]


def _streak(points: Rows, median: OptFloat) -> Row:
    if median is None:
        return {"side": None, "days": 0, "median": None}
    side: OptStr = None
    days = 0
    for pt in reversed(points):
        val = pt.get("value")
        if val is None or pt.get("low_sample") or val == median:
            break
        cur = "above" if val > median else "below"
        if side is None:
            side = cur
        elif cur != side:
            break
        days += 1
    return {"side": side, "days": days, "median": median}


_PAYLOAD_KEYS = (
    "metric as_of as_of_quality window latest previous delta percentile_rank "
    "stats distribution streak series peers insufficient_history "
    "latest_interval sample_gate regime"
)


def metric_payload(
    rows: list[Any],
    metric_key: str,
    *,
    as_of: OptDate,
    as_of_quality: str,
    days: int,
    display_days: int | None = None,
) -> Row:
    from app.services import sentiment_regime_service as regime_svc
    from app.services.limit_up_service import sentiment_series_row

    defn = METRIC_DEFS[metric_key]
    series_all = sorted((sentiment_series_row(r) for r in rows), key=lambda r: r["trade_date"])
    display = series_all[-(display_days or len(series_all)) :] if series_all else []

    points: Rows = []
    values: list[float] = []
    excluded = 0
    for row in display:
        n, raw = _sample_n(defn, row), row.get(defn.key)
        val, low = (None if raw is None else float(raw)), (n is not None and n < MIN_SAMPLE_N)
        if val is not None and low:
            excluded += 1
        points.append({"trade_date": row["trade_date"], "value": val, "n": n, "low_sample": low})
        if val is not None and not low:
            values.append(val)

    latest = points[-1] if points else None
    prev = next(
        (p for p in reversed(points[:-1]) if p["value"] is not None and not p["low_sample"]), None
    )
    ok_lat = latest is not None and latest["value"] is not None and not latest["low_sample"]
    delta = round(latest["value"] - prev["value"], 6) if (ok_lat and latest and prev) else None
    median, insuff = (
        (statistics.median(values) if values else None),
        len(values) < MIN_PERCENTILE_SAMPLES,
    )
    lat_ci = (
        _wilson(int(round(latest["value"] * latest["n"])), latest["n"])
        if ok_lat
        and latest
        and latest["n"] is not None
        and defn.key in RATIO_METRICS
        and latest["n"] >= MIN_SAMPLE_N
        else None
    )
    gate = (
        {
            "field": "zt_count+zb_count" if defn.key == "broken_rate" else defn.sample_field,
            "min_n": MIN_SAMPLE_N,
            "excluded_days": excluded,
        }
        if defn.sample_field is not None or defn.key == "broken_rate"
        else None
    )
    peers: Rows = []
    for d in METRIC_DEFS.values():
        pt = next((p for p in reversed(series_all) if p.get(d.key) is not None), None)
        lv = float(pt[d.key]) if pt else None
        v = (
            d.key,
            d.label,
            d.unit,
            lv,
            pt["trade_date"] if pt else None,
            _low_sample(d, pt) if pt else False,
        )
        peers.append(kv("key label unit latest_value latest_date low_sample", v))
    ok = not insuff and ok_lat and latest is not None
    prank = (
        round(100 * sum(1 for v in values if v <= latest["value"]) / len(values), 2)
        if ok and latest
        else None
    )
    meta = pick_attrs(defn, ("key", "label", "unit", "group", "hotter_when", "caliber"))
    p0, p1 = (points[0]["trade_date"], points[-1]["trade_date"]) if points else (None, None)
    win = window_meta(days, p0, p1, len(points))
    v1 = (meta, as_of, as_of_quality, win, latest, prev, delta, prank, _stats(values))
    v2 = (_distribution(values), _streak(points, median), points, peers, insuff, lat_ci, gate)
    return kv(_PAYLOAD_KEYS, (*v1, *v2, regime_svc.build_regime(series_all)))


def metric_cache_key(metric_key: str, days: int) -> str:
    return f"{_METRIC_CACHE_PREFIX}:{metric_key}:{days}"


async def get_metric_detail(cache: Cache, metric_key: str, days: int = 250) -> Row:
    if metric_key not in METRIC_DEFS:
        raise KeyError(metric_key)
    from app.services import market_day_service
    from app.services import sentiment_regime_service as regime_svc

    async def _load() -> Row:
        async with async_session_factory() as db:
            as_of = await limit_up_repo.latest_sentiment_day(db)
            rows = await limit_up_repo.list_sentiment_days(
                db, min(500, days + regime_svc.REGIME_WINDOW)
            )
            mkt = await market_day_service.resolve_latest_complete_day(db)
        qual = mkt.quality if mkt else "partial"
        return metric_payload(
            rows, metric_key, as_of=as_of, as_of_quality=qual, days=days, display_days=days
        )

    hit = await cached(
        cache,
        metric_cache_key(metric_key, days),
        METRIC_TTL,
        _load,
        ok=lambda p: bool(p["window"]["samples"]),
    )
    return dict(hit)
