"""Sentiment pulse read service: 9 metrics, cycle regime, and benchmark divergence."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.core.database import async_session_factory
from app.repositories import index_repo, limit_up_repo
from app.services import sentiment_regime_service as regime_svc
from app.services._market_common import Cache, OptDate, OptFloat, Row, Rows, kv, window_meta
from app.services.limit_up_service import sentiment_series_row

PULSE_TTL, PULSE_CACHE_PREFIX = 900, "market:limit-up:pulse"
BENCHMARKS: dict[str, str] = {"399006.SZ": "创业板指", "000001.SH": "上证指数"}
DEFAULT_BENCHMARK, DIVERGENCE_GAP, DIVERGENCE_MIN_DAYS = "399006.SZ", 30.0, 3
_PULSE_K = (
    "benchmark comparison divergence current_divergence as_of as_of_quality window regime series"
)


def _index_5d_series(rows: list[Any]) -> list[OptFloat]:
    closes = [float(r.close) for r in rows]
    return [
        None if i < 5 or closes[i - 5] == 0 else round((closes[i] / closes[i - 5] - 1) * 100, 4)
        for i in range(len(rows))
    ]


def _divergence_runs(comp: Rows) -> Rows:
    runs: Rows = []
    start: int | None = None
    for i, pt in enumerate([*comp, None]):
        active = False
        if pt is not None:
            s, x = pt.get("sentiment_pct"), pt.get("index_pct")
            active = s is not None and x is not None and abs(s - x) >= DIVERGENCE_GAP
        if active and start is None:
            start = i
        if not active and start is not None:
            if (days := i - start) >= DIVERGENCE_MIN_DAYS:
                f, last = comp[start], comp[i - 1]
                kind = (
                    "sentiment_stronger"
                    if (f["sentiment_pct"] or 0) > (f["index_pct"] or 0)
                    else "index_stronger"
                )
                lbl = "情绪强于指数" if kind == "sentiment_stronger" else "指数强于情绪"
                runs.append(
                    kv(
                        "from to days kind label",
                        (f["trade_date"], last["trade_date"], days, kind, lbl),
                    )
                )
            start = None
    return runs


def build_pulse_payload(
    rows: list[Any],
    *,
    days: int,
    benchmark_code: str,
    benchmark_name: str,
    benchmark_rows: list[Any],
    as_of: OptDate,
    as_of_quality: str,
) -> Row:
    series_all = sorted((sentiment_series_row(r) for r in rows), key=lambda r: r["trade_date"])
    disp = series_all[-days:] if days > 0 else []
    idx_5d = _index_5d_series(benchmark_rows)
    i5_by = {r.trade_date: idx_5d[i] for i, r in enumerate(benchmark_rows)}
    ic_by = {r.trade_date: float(r.close) for r in benchmark_rows}
    bm_pts = [
        kv("trade_date close pct_5d", (d := r["trade_date"], ic_by.get(d), i5_by.get(d)))
        for r in disp
    ]
    zp = regime_svc.trailing_percentiles([float(r["zt_count"]) for r in series_all])
    z_by = {r["trade_date"]: zp[i] for i, r in enumerate(series_all)}
    ip = regime_svc.trailing_percentiles(idx_5d)
    ip_by = {r.trade_date: ip[i] for i, r in enumerate(benchmark_rows)}
    comp = [
        kv(
            "trade_date sentiment_pct index_pct index_pct_5d",
            (d := p["trade_date"], z_by.get(d), ip_by.get(d), p["pct_5d"]),
        )
        for p in bm_pts
    ]
    div = _divergence_runs(comp)
    cur_div = div[-1] if div and disp and div[-1]["to"] == disp[-1]["trade_date"] else None
    d0, d1 = (disp[0]["trade_date"], disp[-1]["trade_date"]) if disp else (None, None)
    win = window_meta(days, d0, d1, len(disp))
    bm = {"ts_code": benchmark_code, "name": benchmark_name, "points": bm_pts}
    v1 = (bm, comp, div, cur_div, as_of, as_of_quality, win)
    return kv(_PULSE_K, (*v1, regime_svc.build_regime(series_all), disp))


def cache_key(days: int, benchmark_code: str) -> str:
    return f"{PULSE_CACHE_PREFIX}:{benchmark_code}:{days}"


async def get_pulse(
    cache: Cache, *, days: int = 60, benchmark_code: str = DEFAULT_BENCHMARK
) -> Row:
    if benchmark_code not in BENCHMARKS:
        raise KeyError(benchmark_code)
    from app.services import market_day_service

    key = cache_key(days, benchmark_code)
    if cache is not None and (hit := await cache.get(key)):
        return dict(hit)
    async with async_session_factory() as db:
        rows = await limit_up_repo.list_sentiment_days(
            db, min(500, days + regime_svc.REGIME_WINDOW)
        )
        as_of = await limit_up_repo.latest_sentiment_day(db)
        mkt = await market_day_service.resolve_latest_complete_day(db)
        bm_rows = (
            await index_repo.get_kline(
                db,
                benchmark_code,
                start_date=rows[0].trade_date - timedelta(days=400),
                end_date=rows[-1].trade_date,
            )
            if rows
            else []
        )
    qual = mkt.quality if mkt else "partial"
    payload = build_pulse_payload(
        rows,
        days=days,
        benchmark_code=benchmark_code,
        benchmark_name=BENCHMARKS[benchmark_code],
        benchmark_rows=bm_rows,
        as_of=as_of,
        as_of_quality=qual,
    )
    if cache is not None and payload["window"]["samples"]:
        await cache.set(key, payload, ttl=PULSE_TTL)
    return payload
