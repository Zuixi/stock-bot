"""对账收敛器：level-triggered 数据面补漏（DOMAINS）与只读覆盖率巡检（INSPECT_DOMAINS）。"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Any, NamedTuple

from sqlalchemy import func, select
from sqlalchemy.exc import ProgrammingError

from app.models import market_data as md
from app.models.daily_basic import DailyBasicIndicator
from app.models.data_quality import IngestBatch
from app.models.index_daily import IndexDaily
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.services import market_data_service, market_day_service
from app.services.ingest_pipeline import record_batch, should_skip
from app.services.market_data_service import _d, _get_tushare
from app.services.universe_ingest import AnyDict, OptDate, iso

logger = logging.getLogger(__name__)
COMPLETENESS_RATIO, BATCH_MAX_REFETCH_PER_RUN = 0.8, 5
DEFAULT_WINDOW_DAYS = DEFAULT_COVERAGE_WINDOW_DAYS = 30
_TD, _MM = "trade_date", md.MarketMoneyflowDaily
_ADJ_KEYS = ("rows", "failed", "unfilled", "remaining")
# (domain, kind, fn, arg, model, date_col, batch_limit)
_SPECS: tuple[tuple[str, str, str, str, Any, str, int | None], ...] = (
    ("daily_quotes", "ts", "ingest_daily_quotes", "", DailyQuote, _TD, None),
    ("daily_basic", "ts", "ingest_daily_basic", "", DailyBasicIndicator, _TD, None),
    ("price_limits", "md", "ingest_stock_price_limits", _TD, md.StockPriceLimit, _TD, None),
    ("sentiment", "lu", "persist_snapshot", "", md.MarketSentimentDaily, _TD, None),
    ("limit_up_stock_daily", "lu", "persist_stock_facts", "", md.MarketLimitUpStockDaily, _TD, 30),
    ("dragon_tiger", "seal", "ingest_dragon_tiger", _TD, md.DragonTigerEntry, _TD, None),
    ("block_trade", "seal", "ingest_block_trades", _TD, md.BlockTrade, _TD, None),
    ("share_float", "seal", "ingest_share_floats", "days", md.ShareFloat, "float_date", 1),
    ("repurchase", "seal", "ingest_repurchases", "days", md.StockRepurchase, "ann_date", 1),
    ("northbound", "seal", "ingest_northbound", "days", md.NorthboundDaily, _TD, 1),
    ("market_moneyflow", "seal", "ingest_market_moneyflow_daily", "days", _MM, _TD, 1),
    ("global_index", "seal", "ingest_global_index_daily", "lookback_days", IndexDaily, _TD, 1),
)
DOMAINS: tuple[str, ...] = tuple(s[0] for s in _SPECS)
_ROW_MODEL: dict[str, type[Any]] = {s[0]: s[4] for s in _SPECS[:4]}
DOMAIN_COMPLETENESS = {s[0]: ("rows" if s[0] in _ROW_MODEL else "batch") for s in _SPECS}
BATCH_REFETCH_LIMIT = {s[0]: s[6] for s in _SPECS if s[6] is not None}
_BATCH_ROW_MODELS: dict[str, tuple[type[Any], str]] = {s[0]: (s[4], s[5]) for s in _SPECS[4:]}


class _CoverageSource(NamedTuple):
    table: str
    date_column: str
    complete_kind: tuple[str, str] | None = None


TRADING_DAY_SOURCES, TRADING_DAY_PRIMARY = ("daily_quotes", "stock_price_limits"), "daily_quotes"
_COV_BATCH = ("limit_up_stock_daily", "dragon_tiger", "block_trade", "share_float", "repurchase")
_CS = _CoverageSource
_COVERAGE_SOURCES: dict[str, _CoverageSource] = {
    "sector_moneyflow": _CS("sector_moneyflow_snapshots", _TD, ("capture_kind", "eod_full")),
    "sentiment_daily": _CS("market_sentiment_daily", _TD),
    "sentiment_intraday": _CS("market_sentiment_intraday", _TD),
    **{d: _CS(_BATCH_ROW_MODELS[d][0].__tablename__, _BATCH_ROW_MODELS[d][1]) for d in _COV_BATCH},
}
COVERAGE_DOMAINS: tuple[str, ...] = tuple(_COVERAGE_SOURCES)
INSPECT_DOMAINS: tuple[str, ...] = ("sector_moneyflow", "sentiment_daily", "sentiment_intraday")
assert not set(INSPECT_DOMAINS) & set(DOMAINS), "巡检域与可自愈域不得重名（边界守卫）"
_TABLE_MODELS: AnyDict = {
    m.__tablename__: m
    for m in (*(s[4] for s in _SPECS), md.SectorMoneyflowSnapshot, md.MarketSentimentIntraday)
}


def _as_date(v: Any) -> Any:
    return v.date() if hasattr(v, "date") and not isinstance(v, date) else v


def _date_set(xs: Iterable[Any]) -> set[date]:
    return {d for v in xs if isinstance(d := _as_date(v), date)}


_RefetchFn = Callable[[Any, date], Awaitable[AnyDict]]


async def expected_trade_dates(
    client: Any, *, window_days: int = 30, now: datetime | None = None, cache: Any = None
) -> tuple[list[date], bool]:
    now_dt = market_day_service.now_sh(now)
    today, start = now_dt.date(), now_dt.date() - timedelta(days=window_days * 2 + 5)
    try:
        s_str, e_str = f"{start:%Y%m%d}", f"{today:%Y%m%d}"
        df = await client.fetch_trade_cal(start_date=s_str, end_date=e_str, is_open="1")
        cal = sorted({_d(r["cal_date"]) for r in df.to_dict("records") if r.get("cal_date")})
        deg = False
        await market_day_service.write_calendar_cache(cache, days=cal, covered_through=today)
    except Exception:
        logger.warning("trade_cal unavailable — degrading to weekday heuristic", exc_info=True)
        span = (today - start).days + 1
        cal, deg = [d for i in range(span) if (d := start + timedelta(days=i)).weekday() < 5], True
    end = market_day_service.calendar_expected_latest_day(cal, covered_through=today, now=now_dt)
    return ([d for d in cal if d <= end][-window_days:] if end else []), deg


async def _stock_universe_count(db: Any) -> int:
    return int((await db.execute(select(func.count()).select_from(Stock))).scalar() or 0)


async def _row_counts(db: Any, domain: str, dates: list[date]) -> dict[date, int]:
    m = _ROW_MODEL[domain]
    q = select(m.trade_date, func.count()).where(m.trade_date.in_(dates)).group_by(m.trade_date)
    return {d: int(c) for d, c in (await db.execute(q)).all()}  # type: ignore[call-overload]


def _make_refetch(domain: str, kind: str, fn: str, arg: str) -> _RefetchFn:
    async def _run(db: Any, day: date) -> AnyDict:
        if kind == "ts":
            from app.services.tushare_ingest import TuShareIngestService  # noqa: PLC0415

            return dict(await getattr(TuShareIngestService(), fn)(db, f"{day:%Y%m%d}"))
        if kind == "lu":
            from app.repositories import limit_up_repo  # noqa: PLC0415
            from app.services import limit_up_service  # noqa: PLC0415

            if fn == "persist_snapshot":
                return await limit_up_service.persist_snapshot(db, None, as_of=day)
            return await limit_up_service.persist_stock_facts(
                db, day, fact_source=limit_up_repo.BACKFILL_SOURCE
            )
        days = max(7, (market_day_service.now_sh(None).date() - day).days + 3)
        kw_arg: AnyDict = {arg: day} if arg == _TD else {arg: days}
        out: AnyDict = await getattr(market_data_service, fn)(db, **kw_arg)
        if kind == "seal":
            n = int(out.get("upserted", 0))
            b: AnyDict = {"domain": domain, "business_date": day, "source": "reconcile"}
            kw: AnyDict = {"capture_kind": "eod_full", "params": {"trade_date": day.isoformat()}}
            await record_batch(db, **b, **kw, rows_fetched=n, rows_accepted=n)
        return out

    _run.__name__ = f"_refetch_{domain}"
    return _run


for _s in _SPECS:
    globals()[f"_refetch_{_s[0]}"] = _make_refetch(*_s[:4])


async def _safe_days(db: Any, stmt: Any, label: str, domain: str) -> set[date]:
    try:
        return {_as_date(d) for d in (await db.execute(stmt)).scalars()}
    except Exception:  # noqa: BLE001
        logger.warning(f"{label} lookup unavailable (domain={domain})", exc_info=True)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001,S110
            pass
        return set()


async def _sealed_days(db: Any, domain: str, days: list[date]) -> set[date]:
    if not days:
        return set()
    b = IngestBatch
    q = select(b.business_date).where(
        b.domain == domain, b.business_date.in_(days), b.status.in_(("accepted", "replayed"))
    )
    return await _safe_days(db, q, "sealed-day", domain)


async def _present_days(db: Any, domain: str, days: list[date]) -> set[date]:
    if not days or (entry := _BATCH_ROW_MODELS.get(domain)) is None:
        return set()
    col = getattr(entry[0], entry[1])
    return await _safe_days(db, select(col).where(col.in_(days)).distinct(), "present-day", domain)


async def _commit(db: Any) -> None:
    await db.commit()


def _contiguous_runs(days: list[date]) -> list[tuple[date, date]]:
    runs: list[tuple[date, date]] = []
    for d in days:
        if runs and d == runs[-1][1] + timedelta(days=1):
            runs[-1] = (runs[-1][0], d)
        else:
            runs.append((d, d))
    return runs


async def reconcile_market_data(
    db: Any,
    *,
    window_days: int = 30,
    apply: bool = True,
    only: set[str] | None = None,
    client: Any = None,
    now: datetime | None = None,
    cache: Any = None,
) -> AnyDict:
    scope = set(DOMAINS) if only is None else set(only)
    if unknown := scope - set(DOMAINS):
        raise ValueError(f"unknown reconcile domains: {sorted(unknown)}")
    now_dt = market_day_service.now_sh(now)
    expected, degraded = await expected_trade_dates(
        client or _get_tushare(), window_days=window_days, now=now_dt, cache=cache
    )
    universe = await _stock_universe_count(db)
    thr = int(universe * COMPLETENESS_RATIO)

    def _entry(
        lat: OptDate, mis: Iterable[date], par: Iterable[date], ref: list[date], gaps: bool
    ) -> AnyDict:
        st = "refetched" if ref else ("stale" if gaps and not apply else "ok")
        d1 = {"latest_in_db": iso(lat), "missing_days": [d.isoformat() for d in mis]}
        p_l, r_l = [d.isoformat() for d in par], [d.isoformat() for d in ref]
        return {**d1, "partial_days": p_l, "refetched": r_l, "status": st}

    domains_out: AnyDict = {}
    refetched_any, quotes_ref = False, []
    for dom in ("daily_quotes", "daily_basic", "price_limits"):
        counts = await _row_counts(db, dom, expected)
        mis = [d for d in expected if counts.get(d, 0) == 0]
        par = [d for d in expected if 0 < counts.get(d, 0) < thr]
        lat = max((d for d in expected if counts.get(d, 0) > 0), default=None)
        todo = sorted(mis + par)
        if dom == "daily_quotes":
            for d in expected:
                if d not in todo:
                    rn, rat = await market_day_service.quote_day_stats(db, d)
                    if not market_day_service.quotes_day_complete(rn, universe, rat):
                        todo.append(d)
            todo = sorted(set(todo))
        ref: list[date] = []
        if apply and todo and dom in scope:
            qmin = int(universe * market_day_service.MIN_ROW_RATIO)
            min_r = qmin if dom == "daily_quotes" else thr
            for d in todo:
                if not await should_skip(
                    db, domain=dom, business_date=d, db_rows=counts.get(d, 0), min_rows=min_r
                ):
                    await globals()[f"_refetch_{dom}"](db, d)
                    ref.append(d)
            refetched_any = True
            lat = max((d for d in expected if d in ref or counts.get(d, 0) > 0), default=None)
        if dom == "daily_quotes":
            quotes_ref = list(ref)
        domains_out[dom] = _entry(lat, mis, par, ref, bool(todo))
    if apply and (refetched_any or "sentiment" in scope):
        await _commit(db)
    adj: AnyDict | None = None
    if apply and quotes_ref:
        qdays = [d.isoformat() for d in quotes_ref]
        adj = {"days": qdays, **dict.fromkeys(_ADJ_KEYS, 0), "error": None}
        try:
            from app.services.quote_service import backfill_missing_adj_factors  # noqa: PLC0415

            for s_d, e_d in _contiguous_runs(quotes_ref):
                st = await backfill_missing_adj_factors(db, start=s_d, end=e_d)
                for k in _ADJ_KEYS:
                    adj[k] += int(st.get(k, 0))
            if any(adj[k] for k in _ADJ_KEYS[1:]):
                logger.warning(f"RECONCILE adj_factor repair partial: {adj}")
        except Exception as exc:  # noqa: BLE001
            adj["error"] = f"{type(exc).__name__}: {exc}"
            logger.warning("RECONCILE adj_factor repair failed (kept best-effort)", exc_info=True)
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001,S110
                pass
    qcnts = await _row_counts(db, "daily_quotes", expected) if expected else {}
    quotes_sym = qcnts.get(expected[-1], 0) if expected else None
    base_ok = {
        d for d in expected if await market_day_service.day_is_complete(db, d, universe=universe)
    }
    sc = await _row_counts(db, "sentiment", expected)
    s_mis, s_ref = [d for d in expected if sc.get(d, 0) == 0], []
    if apply and "sentiment" in scope:
        for d in (d for d in s_mis if d in base_ok):
            if not await should_skip(db, domain="sentiment", business_date=d, db_rows=sc.get(d, 0)):
                await globals()["_refetch_sentiment"](db, d)
                s_ref.append(d)
        if s_ref:
            await _commit(db)
    s_lat = max((d for d in expected if sc.get(d, 0) > 0), default=None)
    domains_out["sentiment"] = _entry(s_lat, s_mis, (), s_ref, bool(s_mis))
    for dom in (d for d in DOMAINS if DOMAIN_COMPLETENESS[d] == "batch"):
        cov = (await _sealed_days(db, dom, expected)) | (await _present_days(db, dom, expected))
        mis, b_ref = [d for d in expected if d not in cov], []
        if apply and mis and dom in scope:
            for d in mis[: BATCH_REFETCH_LIMIT.get(dom, BATCH_MAX_REFETCH_PER_RUN)]:
                try:
                    await globals()[f"_refetch_{dom}"](db, d)
                    await _commit(db)
                    b_ref.append(d)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        f"RECONCILE refetch failed {dom} {d}: {type(exc).__name__}: {exc}"
                    )
                    await db.rollback()
        cov |= set(b_ref)
        domains_out[dom] = _entry(max(cov) if cov else None, mis, (), b_ref, bool(mis))
    gated = next((d for d in reversed(expected) if d in base_ok), None)
    src = "none" if gated is None else ("gated" if gated == expected[-1] else "fallback")
    exp_last = iso(expected[-1] if expected else None)
    r1: AnyDict = {"as_of": now_dt.date().isoformat(), "calendar_expected_latest": exp_last}
    r2: AnyDict = {"expected_latest": iso(gated), "expected_latest_source": src}
    r3: AnyDict = {"expected_days": len(expected), "universe": universe, "apply": apply}
    r4: AnyDict = {"quotes_symbols_latest": quotes_sym, "degraded_calendar": degraded}
    res: AnyDict = {**r1, **r2, **r3, **r4, "adj_factor_repaired": adj, "domains": domains_out}
    gaps = {
        dom: rem
        for dom, v in domains_out.items()
        if (
            rem := [
                d for d in v["missing_days"] + v["partial_days"] if d not in set(v["refetched"])
            ]
        )
    }
    if gaps:
        logger.warning(f"RECONCILE gaps={gaps} apply={apply} degraded_calendar={degraded}")
    else:
        logger.info(f"RECONCILE all domains ok (expected_latest={res['expected_latest']})")
    return res


def compute_coverage(
    trading_days: list[date],
    have_days: set[date],
    complete_days: set[date] | None = None,
    *,
    window: tuple[date, date] | None = None,
) -> AnyDict:
    td, ha = sorted(_date_set(trading_days)), _date_set(have_days)
    ca = set(ha) if complete_days is None else ha & _date_set(complete_days)
    if window is None and (span := ha | ca):
        window = (min(span), max(span))
    if window is not None:
        lo, hi = _as_date(window[0]), _as_date(window[1])
        td = [d for d in td if lo <= d <= hi]
    tset = set(td)
    have, comp = ha & tset, ca & ha & tset
    pct = round(100.0 * len(comp) / len(td), 2) if td else None
    mis = [d.isoformat() for d in td if d not in have]
    ext = [d.isoformat() for d in sorted(ha - have)]
    d1 = {"have_days": len(have), "trading_days": len(td), "complete_days": len(comp)}
    return {**d1, "cover_pct": pct, "missing_days": mis, "extra_days": ext}


def _coverage_row_days_stmt(src: _CoverageSource, *, complete_only: bool = False) -> Any:
    m = _TABLE_MODELS[src.table]
    col = getattr(m, src.date_column)
    stmt = select(col, func.count()).group_by(col)
    if complete_only:
        if src.complete_kind is None:  # pragma: no cover
            raise ValueError(f"{src.table} has no complete_kind")
        stmt = stmt.where(getattr(m, src.complete_kind[0]) == src.complete_kind[1])
    return stmt


async def _trading_calendar(
    db: Any, *, window_days: int, since: OptDate
) -> tuple[list[date], bool]:
    all_days, primary_days, broken = set(), set(), False
    for name in TRADING_DAY_SOURCES:
        col = select(_TABLE_MODELS[name].trade_date).distinct().subquery().c.trade_date
        stmt = select(col).where(col >= select(func.max(col)).scalar_subquery() - window_days)
        try:
            days = {_as_date(d) for (d,) in (await db.execute(stmt)).all()}
        except ProgrammingError:
            if name != TRADING_DAY_PRIMARY:
                raise
            broken = True
            logger.warning(f"COVERAGE trading calendar: {name} unavailable", exc_info=True)
            continue
        all_days |= days
        if name == TRADING_DAY_PRIMARY:
            primary_days = days
    if since is not None:
        all_days = {d for d in all_days if d >= since}
    return sorted(all_days), broken or all_days != primary_days


def _coverage_window(
    range_row: Any, *, since: OptDate, cal_end: OptDate
) -> tuple[OptDate, OptDate, OptDate, OptDate]:
    last, first = _as_date((range_row or (None, None))[0]), _as_date((range_row or (None, None))[1])
    win_from = max(first, since) if (first is not None and since is not None) else first
    return first, last, win_from, cal_end if cal_end is not None else last


def _normalize_coverage_row(
    domain: str,
    src: _CoverageSource,
    counts: dict[date, int],
    window: tuple[OptDate, OptDate] | None,
    quotes: list[date],
    *,
    complete_days: set[date] | None = None,
) -> AnyDict:
    lo, hi = window or (None, None)
    have_raw = {d for d in counts if isinstance(d, date)}
    td = [d for d in quotes if (lo is None or d >= lo) and (hi is None or d <= hi)]
    cd = None if complete_days is None else (complete_days & have_raw)
    out = compute_coverage(td, have_raw, cd, window=(lo, hi) if lo and hi else None)
    tset, (first, last) = set(td), (min(have_raw), max(have_raw)) if have_raw else (None, None)
    rc = int(sum(counts.get(d, 0) for d in have_raw if d in tset))
    m1 = {"domain": domain, "table": src.table, "date_column": src.date_column, "row_count": rc}
    return {**out, **m1, "first_day": iso(first), "last_day": iso(last), "status": "ok"}


async def coverage_report(db: Any, *, window_days: int = 30) -> list[AnyDict]:
    if window_days <= 0:
        raise ValueError("window_days must be positive")
    rough, _ = await _trading_calendar(db, window_days=window_days, since=None)
    last_q = rough[-1] if rough else None
    since = last_q - timedelta(days=window_days) if last_q else None
    cal, cal_deg = await _trading_calendar(db, window_days=window_days, since=since)
    out: list[AnyDict] = []
    for dom in COVERAGE_DOMAINS:
        src = _COVERAGE_SOURCES[dom]
        try:
            async with db.begin_nested():
                days_rows = (await db.execute(_coverage_row_days_stmt(src))).all()
                comp_days: set[date] | None = None
                if src.complete_kind is not None:
                    cr = (await db.execute(_coverage_row_days_stmt(src, complete_only=True))).all()
                    comp_days = {d for d in (_as_date(v) for v, _ in cr) if d is not None}
                col = getattr(_TABLE_MODELS[src.table], src.date_column)
                rng = (await db.execute(select(func.max(col), func.min(col)))).all()
        except ProgrammingError as exc:
            ss, txt = getattr(exc, "sqlstate", None), str(getattr(exc, "orig", exc)).lower()
            if ss == "42703" or "undefinedcolumn" in txt or "undefined_column" in txt:
                kind = "missing_column"
            elif ss == "42P01" or "undefinedtable" in txt or "undefined_table" in txt:
                kind = "missing_table"
            elif "does not exist" in txt or "no such table" in txt:
                kind = "missing_column" if "column" in txt else "missing_table"
            else:
                raise
            logger.warning(
                f"COVERAGE {dom} degraded ({kind}) — migration not applied?", exc_info=True
            )
            base = _normalize_coverage_row(dom, src, {}, None, [])
            out.append({**base, "status": kind, "degraded_trading_calendar": cal_deg})
            continue
        first_day, last_day, lo, hi = _coverage_window(
            rng[0] if rng else None, since=since, cal_end=last_q
        )
        if first_day is None:
            lo, hi = (cal[0], cal[-1]) if (since is None and cal) else (since, last_q)
        quotes = [d for d in cal if (lo is None or d >= lo) and (hi is None or d <= hi)]
        counts = {_as_date(d): int(n or 0) for d, n in days_rows}
        row = _normalize_coverage_row(dom, src, counts, (lo, hi), quotes, complete_days=comp_days)
        row["degraded_trading_calendar"] = cal_deg
        if row["cover_pct"] != 100.0:
            h, c, t, p = (
                row[k] for k in ("have_days", "complete_days", "trading_days", "cover_pct")
            )
            logger.info(
                f"COVERAGE {dom} have={h} comp={c} td={t} pct={p} mis={len(row['missing_days'])}"
            )
        if last_day is not None and row["have_days"] == 0:
            logger.warning(
                f"COVERAGE {dom} invariant violated: rows up to {last_day} but have_days=0"
            )
        out.append(row)
    return out


for _domain in DOMAINS:
    assert f"_refetch_{_domain}" in globals(), f"DOMAINS 里的 {_domain!r} 没有 _refetch_{_domain}"
