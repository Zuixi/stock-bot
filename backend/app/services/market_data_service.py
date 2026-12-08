"""Market-data face: global indices, sector/market moneyflow, trends, northbound, and events."""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import Awaitable, Callable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import func, select

from app.repositories import index_repo, market_data_repo
from app.services import _market_common as mc
from app.services._market_common import Cache, Db, OptDate, OptStr, Row, Rows, kv
from app.services.northbound_caliber import NORTHBOUND_AMOUNT_KINDS, northbound_amount_kind

logger = logging.getLogger(__name__)
_SH = mc.CN_TZ
_MARKET_DEFAULTS: dict[str, tuple[str, str, str]] = {
    "CN": ("09:30-11:30 / 13:00-15:00", "Asia/Shanghai", "CNY"),
    "HK": ("09:30-12:00 / 13:00-16:00", "Asia/Hong_Kong", "HKD"),
    "JP": ("09:00-11:30 / 12:30-15:00", "Asia/Tokyo", "JPY"),
    "KR": ("09:00-15:30", "Asia/Seoul", "KRW"),
    "US": ("09:30-16:00", "America/New_York", "USD"),
    "SG": ("T 09:00-16:30 / T+1 17:00-05:15", "Asia/Singapore", "CNY"),
}
_A50_SESSION = "T 09:00-16:30 / T+1 17:00-05:15（新加坡夜盘，非 A 股时段）"
_INST_KEYS = "ts_code name market region session timezone currency source quote_provider"


def _instrument(
    ts_code: str,
    name: str,
    market: str,
    region: str,
    source: str,
    em_secid: OptStr = None,
    sina_code: OptStr = None,
    session: OptStr = None,
) -> dict[str, str]:
    sess, tz, cur = _MARKET_DEFAULTS.get(market, ("", "", ""))
    v1 = (ts_code, name, market, region, session or sess, tz, cur, source)
    row: dict[str, str] = kv(_INST_KEYS, (*v1, "sina" if sina_code else "eastmoney"))
    if em_secid:
        row["em_secid"] = em_secid
    if sina_code:
        row["sina_code"] = sina_code
    return row


_GLOBAL_SPECS: tuple[tuple[Any, ...], ...] = (
    ("000001.SH", "上证指数", "CN", "asia", "index_daily", "1.000001"),
    ("399001.SZ", "深证成指", "CN", "asia", "index_daily", "0.399001"),
    ("399006.SZ", "创业板指", "CN", "asia", "index_daily", "0.399006"),
    ("000300.SH", "沪深300", "CN", "asia", "index_daily", "1.000300"),
    ("000905.SH", "中证500", "CN", "asia", "index_daily", "1.000905"),
    ("000688.SH", "科创50", "CN", "asia", "index_daily", "1.000688"),
    ("000016.SH", "上证50", "CN", "asia", "index_daily", "1.000016"),
    ("899050.BJ", "北证50", "CN", "asia", "index_daily", "0.899050"),
    ("000680.SH", "科创综指", "CN", "asia", "index_daily", "1.000680"),
    ("000852.SH", "中证1000", "CN", "asia", "index_daily", "1.000852"),
    ("HSI", "恒生指数", "HK", "asia", "index_global", "100.HSI"),
    ("HKTECH", "恒生科技指数", "HK", "asia", "index_global", None),
    ("N225", "日经225", "JP", "asia", "index_global", "100.N225"),
    ("KS11", "韩国KOSPI", "KR", "asia", "index_global", "100.KS11"),
    ("DJI", "道琼斯", "US", "americas", "index_global", "100.DJIA"),
    ("SPX", "标普500", "US", "americas", "index_global", "100.SPX"),
    ("IXIC", "纳斯达克综合指数", "US", "americas", "index_global", "100.IXIC"),
    ("NDX", "纳斯达克100指数", "US", "americas", "sina_index", None, "gb_$ndx"),
    ("SOX", "费城半导体指数", "US", "americas", "sina_index", None, "gb_$sox"),
    ("HXC", "纳斯达克中国金龙指数", "US", "americas", "sina_index", None, "gb_$hxc"),
    ("XIN9", "富时中国A50指数期货", "SG", "asia", "index_global", None, None, _A50_SESSION),
)
GLOBAL_INDICES: list[dict[str, str]] = [_instrument(*spec) for spec in _GLOBAL_SPECS]

GLOBAL_INDICES_CACHE_KEY, GLOBAL_INDICES_TTL = "market:global-indices:v2", 60
SECTOR_MONEYFLOW_CACHE_KEY, SECTOR_MONEYFLOW_TTL = "market:sector-moneyflow:{dimension}:{as_of}", 60
SECTOR_MONEYFLOW_CACHE_LIMIT = HOT_BOARD_SNAPSHOT_LIMIT = 100
MARKET_MONEYFLOW_CACHE_KEY, MARKET_MONEYFLOW_TTL = "market:market-moneyflow:{history_as_of}", 60
SECTOR_TRENDS_CACHE_KEY, SECTOR_TRENDS_TTL = "market:sector-trends:{dimension}:{days}:{top_n}", 300
SECTOR_TRENDS_SCAN_DAYS, SECTOR_TRENDS_SCAN_PAD_DAYS = 2, 14
ATTRIBUTION_CURRENT_SW, ATTRIBUTION_POINT_IN_TIME = "current_sw_snapshot", "point_in_time"
NORTHBOUND_CACHE_KEY, NORTHBOUND_TTL = "market:northbound:{days}:{as_of}", 300
NORTHBOUND_DISCONTINUED_AFTER_DAYS = 5
DRAGON_TIGER_CACHE_KEY = "market:dragon-tiger:v2:{scope}:{symbol}:{date}"
BLOCK_TRADES_CACHE_KEY = "market:block-trades:{date}:{symbol}"
SHARE_FLOATS_CACHE_KEY = "market:share-floats:{start}:{end}:{symbol}"
REPURCHASES_CACHE_KEY = "market:repurchases:{start}:{end}:{symbol}"
DRAGON_TIGER_TTL = BLOCK_TRADES_TTL = SHARE_FLOATS_TTL = REPURCHASES_TTL = 300
DRAGON_TIGER_CACHE_LIMIT = BLOCK_TRADES_CACHE_LIMIT = 100
SHARE_FLOATS_CACHE_LIMIT = REPURCHASES_CACHE_LIMIT = 100
SH_CLOSE, _UPSERT_CHUNK, _CATCHUP_LOOKBACK_DAYS = time(15, 0), 2000, 10
_DIMS = ("industry", "concept", "region")
_CARD_META_KEYS = "ts_code name market region session timezone currency".split()
_SMF_FIELDS = (
    "board_code board_name pct_change main_net_inflow super_large_net large_net "
    "main_net_ratio up_count down_count lead_stock_name lead_stock_code lead_stock_pct"
).split()
_HOT_FIELDS = (
    "board_code board_name pct_change up_count flat_count down_count "
    "main_net_inflow main_net_ratio lead_stock_name lead_stock_code lead_stock_pct"
).split()
_MMF_FIELDS = (
    "main_net super_large_net large_net mid_net small_net main_ratio close pct_change amount"
).split()
_TOP_LIST_FLOATS = (
    "close pct_change turnover_rate amount l_buy l_sell l_amount "
    "net_amount net_rate amount_rate float_values"
).split()
_DT_OUT_ATTRS = (
    "ts_code name close pct_change turnover_rate amount l_buy l_sell l_amount net_amount reason"
).split()
_ATTRIBUTION_NOTES = {
    ATTRIBUTION_CURRENT_SW: "按当前分类回溯，非当时成分",
    ATTRIBUTION_POINT_IN_TIME: "成分按 concept_member_changes 反推的时点口径",
}

_today_sh, _now_sh, _get_tushare = mc.today_sh, mc.now_sh, mc.tushare_client


def _session() -> Any:
    from app.core import database

    return database.async_session_factory()


def _stale_days(as_of: OptDate) -> int | None:
    return None if as_of is None else (_today_sh() - as_of).days


def _d(v: str) -> date:
    return datetime.strptime(str(v), "%Y%m%d").date()


def _d_opt(v: Any) -> OptDate:
    return None if (v is None or pd.isna(v)) else _d(str(v))


def _iso_date(v: OptStr) -> OptDate:
    return date.fromisoformat(v) if v else None


def _get_eastmoney() -> Any:
    from app.core.providers.eastmoney_client import get_eastmoney_client

    return get_eastmoney_client()


def _get_sina_quotes() -> Any:
    from app.core.providers.sina_index_client import fetch_index_quotes

    return fetch_index_quotes


async def _latest_snapshot_day(db: Db, col: Any, *filters: Any) -> OptDate:
    stmt = select(func.max(col)).where(*filters) if filters else select(func.max(col))
    val = (await db.execute(stmt)).scalar()
    return val if isinstance(val, date) else None


def _map_index_global_row(row: Row) -> Row:
    ohlc = ("open", "high", "low", "close")
    td, vol = _d(row["trade_date"]), mc.to_float(row.get("vol"))
    return mc.pick_keys(row, ("ts_code",), floats=ohlc, trade_date=td, volume=vol)


async def _ingest_index_range(db: Db, days: int, label: str) -> dict[str, int]:
    from app.models.index_daily import IndexDaily

    c, td = _get_tushare(), _today_sh()
    s, e = (td - timedelta(days=days)).strftime("%Y%m%d"), td.strftime("%Y%m%d")
    rows: list[IndexDaily] = []
    for g in GLOBAL_INDICES:
        if (src := g["source"]) not in ("index_global", "index_daily"):
            continue
        code = g["ts_code"]
        try:
            df = (
                await c.fetch_index_global(code, s, e)
                if src == "index_global"
                else await c.fetch_index_daily(ts_code=code, start_date=s, end_date=e)
            )
        except Exception:
            logger.warning("global index %s fetch failed", code, exc_info=True)
            continue
        rows.extend(
            IndexDaily(**_map_index_global_row(r), amount=None) for r in df.to_dict("records")
        )
    chunks = [rows[i : i + _UPSERT_CHUNK] for i in range(0, len(rows), _UPSERT_CHUNK)]
    up = sum([await index_repo.upsert_index_dailies(db, ch) for ch in chunks])
    logger.info("%s days=%s upserted=%s", label, days, up)
    return {"upserted": up}


async def ingest_global_index_daily(db: Db, lookback_days: int = 14) -> dict[str, int]:
    return await _ingest_index_range(db, lookback_days, "ingest_global_index_daily")


async def backfill_global_index_history(db: Db, years: int = 2) -> dict[str, int]:
    return await _ingest_index_range(db, 365 * years, "backfill_global_index_history")


async def _fetch_live_quotes() -> Row:
    quotes: Row = {}
    if em_codes := [g["em_secid"] for g in GLOBAL_INDICES if g.get("em_secid")]:
        try:
            snaps = await _get_eastmoney().fetch_index_snapshot(em_codes)
            quotes.update({q["secid"]: q for q in snaps if q.get("secid")})
        except Exception:
            logger.warning("global index snapshot fetch failed, falling back to EOD", exc_info=True)
    if sina_codes := [g["sina_code"] for g in GLOBAL_INDICES if g.get("sina_code")]:
        try:
            quotes.update(await _get_sina_quotes()(sina_codes))
        except Exception:
            logger.warning("sina index quote fetch failed, falling back to EOD", exc_info=True)
    return quotes


async def get_global_index_cards(cache: Cache = None) -> Rows:
    if cache is not None and (hit := await cache.get(GLOBAL_INDICES_CACHE_KEY)):
        return list(hit)
    quotes, cards, now_iso = (
        await _fetch_live_quotes(),
        [],
        datetime.now(_SH).isoformat(timespec="seconds"),
    )
    async with _session() as db:
        for g in GLOBAL_INDICES:
            spark: list[float] = []
            try:
                kl = await index_repo.get_kline(db, g["ts_code"])
                spark = [float(r.close) for r in kl[-30:] if r.close is not None]
            except Exception:
                logger.warning("spark fetch failed for %s", g["ts_code"], exc_info=True)
            last_c = spark[-1] if spark else None
            q = quotes.get(g.get("em_secid") or g.get("sina_code") or "")
            if q and q.get("price") is not None:
                p, chg, pc = q["price"], q.get("change"), q.get("pct_change")
                ps = "realtime_sina" if g.get("sina_code") else "realtime"
            else:
                prev = spark[-2] if len(spark) >= 2 else None
                chg = round(last_c - prev, 2) if (last_c is not None and prev is not None) else None
                p, pc = last_c, (round(chg / prev * 100, 2) if (chg is not None and prev) else None)
                ps = "eod" if last_c is not None else "none"
            ex = kv(
                "data_source spark updated_at price change pct_change price_source",
                (g["source"], spark, now_iso, p, chg, pc, ps),
            )
            cards.append(mc.pick_keys(g, _CARD_META_KEYS, **ex))
    if cache is not None and any(c["price"] is not None for c in cards):
        await cache.set(GLOBAL_INDICES_CACHE_KEY, cards, ttl=GLOBAL_INDICES_TTL)
    return cards


def is_after_close(now: datetime, *, close: time = SH_CLOSE) -> bool:
    return (now.astimezone(_SH) if now.tzinfo is not None else now).time() >= close


async def ingest_sector_moneyflow(db: Db) -> dict[str, int]:
    em, today, repo = _get_eastmoney(), _today_sh(), market_data_repo
    up = lambda d, r: repo.upsert_sector_moneyflow(db, today, d, r, capture_kind=repo.POLL_CAPTURE)  # noqa: E731
    res = {d: await up(d, await em.fetch_sector_moneyflow(d)) for d in _DIMS}
    logger.info("ingest_sector_moneyflow %s", res)
    return res


async def ingest_sector_moneyflow_eod_full(db: Db, *, now: datetime | None = None) -> Row:
    now, today, repo = now if now is not None else _now_sh(), _today_sh(), market_data_repo
    if not is_after_close(now):
        logger.warning("board snapshot EOD skipped before close: now=%s (< %s SH)", now, SH_CLOSE)
        return kv(
            "skipped reason trade_date now",
            (True, "before_close", today.isoformat(), now.isoformat()),
        )
    em, result = _get_eastmoney(), {}
    for d in _DIMS:
        rows, total = await em.fetch_sector_moneyflow_full(d)
        up = await repo.upsert_sector_moneyflow(
            db, today, d, rows, capture_kind=repo.EOD_FULL_CAPTURE
        )
        result[d] = {"fetched": len(rows), "total": total, "upserted": up}
    logger.info("ingest_sector_moneyflow_eod_full %s", result)
    return result


def eod_shortfalls(result: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for dim, stats in result.items():
        if not isinstance(stats, Mapping) or "fetched" not in stats:
            continue
        f, t = int(stats["fetched"]), stats.get("total")
        if t is None:
            out.append(f"{dim}: upstream total unknown (fetched={f})")
        elif f < int(t):
            out.append(f"{dim}: fetched={f} < total={int(t)}")
    return out


def eod_alert_reasons(result: Mapping[str, Any]) -> list[str]:
    reasons = eod_shortfalls(result)
    if result.get("skipped") and result.get("reason") == "before_close":
        reasons.append(f"skipped: before_close (now={result.get('now')}, close=15:00 SH)")
    return reasons


async def ingest_sector_moneyflow_if_missing(db: Db, *, now: datetime | None = None) -> Row:
    today, repo = _today_sh(), market_data_repo
    if await repo.sector_moneyflow_day_has_capture(db, today, repo.EOD_FULL_CAPTURE):
        return kv(
            "skipped reason trade_date", (True, "today_already_fully_captured", today.isoformat())
        )
    c = await ingest_sector_moneyflow_eod_full(db, now=now)
    return c if c.get("skipped") else {"skipped": False, "trade_date": today.isoformat(), **c}


def _map_sector_moneyflow_row(snap: Any) -> Row:
    return mc.pick_attrs(snap, _SMF_FIELDS)


def _hot_board_snapshot_row(snap: Any) -> Row:
    return mc.pick_attrs(
        snap, _HOT_FIELDS, amount=None if snap.amount is None else float(snap.amount)
    )


async def load_hot_board_snapshot(
    db: Db, dimension: str, expected_day: date
) -> tuple[date, Rows] | None:
    from app.models.market_data import SectorMoneyflowSnapshot as Smf

    repo = market_data_repo
    day = await _latest_snapshot_day(db, Smf.trade_date, Smf.dimension == dimension)
    if day != expected_day or not await repo.sector_moneyflow_day_has_capture(
        db, day, repo.EOD_FULL_CAPTURE
    ):
        return None
    snaps = await repo.list_sector_moneyflow_ranked(
        db, day, dimension, HOT_BOARD_SNAPSHOT_LIMIT, capture_kind=repo.EOD_FULL_CAPTURE
    )
    rows = [_hot_board_snapshot_row(s) for s in snaps]
    return (day, rows) if rows else None


async def get_sector_moneyflow(cache: Cache, dimension: str = "industry", limit: int = 15) -> Row:
    from app.models.market_data import SectorMoneyflowSnapshot as Smf

    repo = market_data_repo
    empty: Row = {"as_of": None, "stale_days": None, "items": []}
    async with _session() as db:
        as_of = await _latest_snapshot_day(
            db,
            Smf.trade_date,
            Smf.dimension == dimension,
            Smf.capture_kind == repo.EOD_FULL_CAPTURE,
        )
        key = SECTOR_MONEYFLOW_CACHE_KEY.format(
            dimension=dimension, as_of=as_of.isoformat() if as_of else "none"
        )
        if cache is not None and (c := await cache.get(key)):
            if not c["items"]:
                return empty
            return {
                "as_of": c["as_of"],
                "stale_days": _stale_days(_iso_date(c["as_of"])),
                "items": c["items"][:limit],
            }
        snaps = (
            await repo.list_sector_moneyflow(db, as_of, dimension, SECTOR_MONEYFLOW_CACHE_LIMIT)
            if as_of
            else []
        )
        items = [_map_sector_moneyflow_row(s) for s in snaps]
    payload = (
        {"as_of": mc.iso_or_none(as_of), "stale_days": _stale_days(as_of), "items": items}
        if items
        else empty
    )
    if cache is not None and items:
        await cache.set(key, payload, ttl=SECTOR_MONEYFLOW_TTL)
    return {**payload, "items": items[:limit]}


def eod_full_days_from_rows(rows: list[Any]) -> set[date]:
    return {
        mc.as_date(r.trade_date)
        for r in rows
        if r.capture_kind == market_data_repo.EOD_FULL_CAPTURE
    }


def missing_eod_days(trading_days: list[date], complete_days: set[date]) -> list[str]:
    return [d.isoformat() for d in trading_days if d not in complete_days]


def intersect_complete(trading_days: list[date], complete_days: set[date]) -> list[date]:
    return [d for d in trading_days if d in complete_days]


def resolve_available_from(complete_days: list[date], _trading_days: list[date]) -> OptDate:
    return min(complete_days) if complete_days else None


def trailing_window_days(trading_days: list[date], days: int) -> list[date]:
    return list(trading_days[-days:]) if days > 0 else []


def concept_membership_snapshots(
    current: dict[str, set[str]], changes: Rows, *, on_days: list[date]
) -> dict[date, dict[str, set[str]]]:
    by_b: dict[str, list[tuple[date, str, str]]] = {}
    for ch in changes:
        ev = (mc.as_date(ch["observed_on"]), str(ch["change_type"]), str(ch["symbol"]))
        by_b.setdefault(str(ch["board_code"]), []).append(ev)
    ordered = {b: sorted(evs, key=lambda e: e[0], reverse=True) for b, evs in by_b.items()}
    boards, res = set(current) | set(by_b), {}
    for day in on_days:
        snap: dict[str, set[str]] = {}
        for b in boards:
            syms = set(current.get(b, set()))
            for obs, kind, sym in ordered.get(b, []):
                if obs <= day:
                    break
                if kind == "add":
                    syms.discard(sym)
                elif kind == "remove":
                    syms.add(sym)
            snap[b] = syms
        res[day] = snap
    return res


def limit_up_counts_by_board(
    facts: Rows, membership: dict[date, dict[str, set[str]]]
) -> dict[tuple[date, str], int]:
    counts: dict[tuple[date, str], int] = {}
    for f in facts:
        if not (day_sets := membership.get(day := mc.as_date(f["trade_date"]))):
            continue
        sym = str(f["symbol"])
        for b, syms in day_sets.items():
            if sym in syms:
                counts[(day, b)] = counts.get((day, b), 0) + 1
    return counts


def rank_boards(rows: list[Any], day: date, *, top_n: int) -> list[Any]:
    return sorted(
        (r for r in rows if mc.as_date(r.trade_date) == day),
        key=lambda r: (r.main_net_inflow is None, -(r.main_net_inflow or 0.0), r.board_code),
    )[:top_n]


def _streaks(values: list[Any], pred: Any) -> tuple[int, int]:
    best = cur = 0
    for v in values:
        cur = cur + 1 if (v is not None and pred(v)) else 0
        best = max(best, cur)
    return cur, best


_BOARD_STAT_KEYS = (
    "board_code board_name streak_on_top_n max_streak_on_top_n "
    "streak_inflow max_streak_inflow streak_outflow max_streak_outflow series"
)


def compute_board_stats(
    rows: list[Any],
    *,
    complete_days: list[date],
    top_n: int,
    lu_counts: dict[tuple[date, str], int] | None = None,
) -> Rows:
    lu = lu_counts or {}
    by_day: dict[date, Row] = {d: {} for d in complete_days}
    for r in rows:
        if (day := mc.as_date(r.trade_date)) in by_day:
            by_day[day][r.board_code] = r
    names = {c: r.board_name for d in complete_days for c, r in by_day[d].items()}
    ranked_d = {d: [r.board_code for r in rank_boards(rows, d, top_n=top_n)] for d in complete_days}
    stats: Rows = []
    p_cols = "main_net_inflow pct_change up_count down_count".split()
    for c in sorted(names):
        series = [
            {
                "trade_date": d,
                **{k: getattr(r, k) if r is not None else None for k in p_cols},
                "lu_count": lu.get((d, c)),
            }
            for d in complete_days
            for r in (by_day[d].get(c),)
        ]
        flows, last = [p["main_net_inflow"] for p in series], (series[-1] if series else {})
        s_top, m_top = _streaks([c in ranked_d[d] for d in complete_days], bool)
        s_in, m_in = _streaks(flows, lambda v: v > 0)
        s_out, m_out = _streaks(flows, lambda v: v < 0)
        vals = (c, names[c], s_top, m_top, s_in, m_in, s_out, m_out, series)
        stats.append(kv(_BOARD_STAT_KEYS, vals, **{k: last.get(k) for k in p_cols}))
    order = {c: i for i, c in enumerate(ranked_d[complete_days[-1]] if complete_days else [])}
    stats.sort(key=lambda s: (order.get(s["board_code"], len(order)), s["board_code"]))
    return stats


def leader_changes(rows: list[Any], complete_days: list[date], *, top_n: int) -> Rows:
    out: Rows = []
    prev: OptStr = None
    for d in complete_days:
        if not (ranked := rank_boards(rows, d, top_n=top_n)):
            continue
        cur = ranked[0].board_code
        if prev is not None and cur != prev:
            out.append({"trade_date": d, "board_code": cur, "board_name": ranked[0].board_name})
        prev = cur
    return out


_TRENDS_KEYS = (
    "dimension as_of available_from attribution attribution_note lu_count_source "
    "top_n window boards missing_days leader_change_count leader_changes"
)


def _empty_sector_trends(dimension: str, days: int, top_n: int) -> Row:
    is_c = dimension == "concept"
    attr = ATTRIBUTION_POINT_IN_TIME if is_c else ATTRIBUTION_CURRENT_SW
    lu_src = "point_in_time_membership" if is_c else "unavailable"
    win = mc.window_meta(days, None, None, 0, observed_days=0)
    v1: tuple[Any, ...] = (dimension, None, None, attr, _ATTRIBUTION_NOTES[attr], lu_src)
    return kv(_TRENDS_KEYS, (*v1, top_n, win, [], [], 0, []))


def sector_trends_payload(
    *,
    rows: list[Any],
    complete_days: list[date],
    all_complete_days: list[date],
    trading_days: list[date],
    dimension: str,
    days: int,
    top_n: int,
    lu_counts: dict[tuple[date, str], int] | None = None,
) -> Row:
    in_w = intersect_complete(trading_days, set(complete_days))
    boards = (
        compute_board_stats(rows, complete_days=in_w, top_n=top_n, lu_counts=lu_counts)
        if in_w
        else []
    )
    changes = leader_changes(rows, in_w, top_n=top_n) if in_w else []
    w_s, w_e = (in_w[0], in_w[-1]) if in_w else (None, None)
    win = mc.window_meta(days, w_s, w_e, len(in_w), observed_days=len(trading_days))
    av, miss = (
        resolve_available_from(all_complete_days, trading_days),
        missing_eod_days(trading_days, set(complete_days)),
    )
    k = "as_of available_from window boards missing_days leader_change_count leader_changes"
    return {
        **_empty_sector_trends(dimension, days, top_n),
        **kv(k, (w_e, av, win, boards, miss, len(changes), changes)),
    }


async def get_sector_trends(
    cache: Cache, dimension: str = "industry", days: int = 60, top_n: int = 20
) -> Row:
    key, repo = (
        SECTOR_TRENDS_CACHE_KEY.format(dimension=dimension, days=days, top_n=top_n),
        market_data_repo,
    )
    if cache is not None and (hit := await cache.get(key)):
        return dict(hit)
    async with _session() as db:
        if (anchor := await repo.latest_sector_moneyflow_day(db, dimension)) is None:
            return _empty_sector_trends(dimension, days, top_n)
        start = await repo.earliest_sector_moneyflow_day(db, dimension)
        scan = anchor - timedelta(days=days * SECTOR_TRENDS_SCAN_DAYS + SECTOR_TRENDS_SCAN_PAD_DAYS)
        scan = max(scan, start) if start is not None else scan
        raw_t = await repo.list_trading_days(db, scan, anchor)
        raw_t = raw_t or await repo.list_sector_moneyflow_trading_days(db, dimension, limit=days)
        tdays, all_c = (
            trailing_window_days(raw_t, days),
            await repo.earliest_sector_moneyflow_complete_day(db, dimension),
        )
        rows = (
            await repo.list_sector_moneyflow_complete_days(db, dimension, tdays[0], tdays[-1])
            if tdays
            else []
        )
        lu: dict[tuple[date, str], int] = {}
        if dimension == "concept" and tdays:
            ch = await repo.list_concept_membership_changes(db, tdays[0], tdays[-1])
            cur = await repo.list_concept_members_current(db, tdays[0], tdays[-1])
            comp = [d for d in sorted(eod_full_days_from_rows(rows)) if tdays[0] <= d <= tdays[-1]]
            if comp and cur:
                mem = concept_membership_snapshots(cur, ch, on_days=comp)
                lu = limit_up_counts_by_board(
                    await repo.list_limit_up_facts_in_range(db, tdays[0], tdays[-1]), mem
                )
    comp_d, all_cd = sorted(eod_full_days_from_rows(rows)), ([all_c] if all_c is not None else [])
    kw: Row = dict(rows=rows, complete_days=comp_d, all_complete_days=all_cd, trading_days=tdays)
    payload = sector_trends_payload(**kw, dimension=dimension, days=days, top_n=top_n, lu_counts=lu)
    if cache is not None and payload["boards"]:
        await cache.set(key, payload, ttl=SECTOR_TRENDS_TTL)
    return payload


async def ingest_market_moneyflow_daily(db: Db, days: int = 10) -> dict[str, int]:
    up = await market_data_repo.upsert_market_moneyflow_daily(
        db, await _get_eastmoney().fetch_market_moneyflow_daily(days)
    )
    logger.info("ingest_market_moneyflow_daily days=%s upserted=%s", days, up)
    return {"upserted": up}


async def get_market_moneyflow(cache: Cache) -> Row:
    from app.models.market_data import MarketMoneyflowDaily

    async with _session() as db:
        h_as_of = await _latest_snapshot_day(db, MarketMoneyflowDaily.trade_date)
    key = MARKET_MONEYFLOW_CACHE_KEY.format(
        history_as_of=h_as_of.isoformat() if h_as_of else "none"
    )
    if cache is not None and (c := await cache.get(key)):
        d = _iso_date(c["history"][-1]["date"]) if c["history"] else None
        return {**c, "history_as_of": mc.iso_or_none(d), "history_stale_days": _stale_days(d)}
    try:
        today = await _get_eastmoney().fetch_market_moneyflow_today()
    except Exception:
        logger.warning("market moneyflow today fetch failed", exc_info=True)
        today = None
    history: Rows = []
    if h_as_of is not None:
        async with _session() as db:
            raw = await market_data_repo.list_market_moneyflow_daily(db, 30)
            history = [mc.pick_attrs(r, _MMF_FIELDS, date=r.trade_date.isoformat()) for r in raw]
    ld = _iso_date(history[-1]["date"]) if history else None
    k = "today history history_as_of history_stale_days"
    payload = kv(k, (today, history, mc.iso_or_none(ld), _stale_days(ld)))
    if cache is not None and (history or today):
        await cache.set(key, payload, ttl=MARKET_MONEYFLOW_TTL)
    return payload


def _map_df(df: pd.DataFrame, ks: tuple[str, ...], flts: Any, extra: Callable[[Row], Row]) -> Rows:
    return [
        mc.pick_keys(r, ks, floats=flts, symbol=r["ts_code"].split(".")[0], **extra(r))
        for r in df.to_dict("records")
    ]


def _map_top_list_rows(df: pd.DataFrame) -> Rows:
    ex = lambda r: {"trade_date": _d(r["trade_date"]), "reason": str(r.get("reason") or "")[:160]}  # noqa: E731
    return _map_df(df, ("ts_code", "name"), _TOP_LIST_FLOATS, ex)


def _map_block_trade_rows(df: pd.DataFrame) -> Rows:
    ex = lambda r: {"trade_date": _d(r["trade_date"]), "volume": mc.to_float(r.get("vol"))}  # noqa: E731
    return _map_df(df, ("ts_code", "buyer", "seller"), ("price", "amount"), ex)


def _dedupe_block_trade_rows(rows: Rows) -> Rows:
    ks = ("trade_date", "ts_code", "buyer", "seller", "price", "volume")
    return list({tuple(r[k] for k in ks): r for r in rows}.values())


def _map_hsgt_rows(df: pd.DataFrame) -> Rows:
    f = mc.to_float
    return [
        kv(
            "trade_date amount amount_kind",
            (td := _d(r["trade_date"]), f(r.get("north_money")), northbound_amount_kind(td)),
        )
        for r in df.to_dict("records")
    ]


def _map_share_float_rows(df: pd.DataFrame) -> Rows:
    ex = lambda r: {"ann_date": _d_opt(r.get("ann_date")), "float_date": _d(r["float_date"])}  # noqa: E731
    return _map_df(df, ("ts_code", "holder_name", "share_type"), ("float_share", "float_ratio"), ex)


def _map_repurchase_rows(df: pd.DataFrame) -> Rows:
    def _ex(r: Row) -> Row:
        a, e = _d(r["ann_date"]), _d_opt(r.get("end_date"))
        return kv(
            "ann_date end_date proc exp_date",
            (a, e, str(r.get("proc") or "")[:16], _d_opt(r.get("exp_date"))),
        )

    return _map_df(df, ("ts_code",), ("vol", "amount", "high_limit", "low_limit"), _ex)


def _dedupe_repurchase_rows(rows: Rows) -> Rows:
    return list({(r["ann_date"], r["ts_code"], r["proc"]): r for r in rows}.values())


async def _ingest_window(
    db: Db, days: int, method: str, map_fn: Any, upsert_fn: Any, name: str
) -> dict[str, int]:
    today = _today_sh()
    s, e = (today - timedelta(days=days)).strftime("%Y%m%d"), today.strftime("%Y%m%d")
    up = await upsert_fn(
        db, map_fn(await getattr(_get_tushare(), method)(start_date=s, end_date=e))
    )
    logger.info("%s days=%s upserted=%s", name, days, up)
    return {"upserted": up}


async def ingest_northbound(db: Db, days: int = 30) -> dict[str, int]:
    u = market_data_repo.upsert_northbound
    return await _ingest_window(
        db, days, "fetch_moneyflow_hsgt", _map_hsgt_rows, u, "ingest_northbound"
    )


async def ingest_share_floats(db: Db, days: int = 7) -> dict[str, int]:
    u = market_data_repo.upsert_share_floats
    return await _ingest_window(
        db, days, "fetch_share_float", _map_share_float_rows, u, "ingest_share_floats"
    )


async def ingest_repurchases(db: Db, days: int = 7) -> dict[str, int]:
    m, u = (
        lambda df: _dedupe_repurchase_rows(_map_repurchase_rows(df)),
        market_data_repo.upsert_repurchases,
    )  # noqa: E731
    return await _ingest_window(db, days, "fetch_repurchase", m, u, "ingest_repurchases")


def _normalize_northbound_items(items: Rows) -> Rows:
    out: Rows = []
    for it in items:
        rk, td = it.get("amount_kind"), _iso_date(it.get("date"))
        if rk in NORTHBOUND_AMOUNT_KINDS:
            kind = str(rk)
        elif td is not None:
            kind = northbound_amount_kind(td)
        else:
            raise ValueError(f"northbound item has no parseable date: {it!r}")
        amt = it["amount"] if "amount" in it else it.get("net_amount")
        out.append({"date": it.get("date"), "amount": amt, "amount_kind": kind})
    return out


def _northbound_payload(as_of: OptDate, items: Rows) -> Row:
    stale, norm = _stale_days(as_of), _normalize_northbound_items(items)
    kinds = {str(i["amount_kind"]) for i in norm}
    wk = None if not kinds else (next(iter(kinds)) if len(kinds) == 1 else "mixed")
    st = (
        "live"
        if stale is not None and stale <= NORTHBOUND_DISCONTINUED_AFTER_DAYS
        else "discontinued"
    )
    return kv(
        "as_of stale_days source_status amount_kind items",
        (mc.iso_or_none(as_of), stale, st, wk, norm),
    )


async def get_northbound_series(cache: Cache, days: int = 30) -> Row:
    from app.models.market_data import NorthboundDaily

    async with _session() as db:
        as_of = await _latest_snapshot_day(db, NorthboundDaily.trade_date)
        key = NORTHBOUND_CACHE_KEY.format(days=days, as_of=as_of.isoformat() if as_of else "none")
        if cache is not None and (c := await cache.get(key)):
            ic = c.get("items") or []
            return _northbound_payload(_iso_date(ic[-1]["date"]) if ic else None, ic)
        raw = await market_data_repo.list_northbound(db, days) if as_of is not None else []
        items: Rows = [
            {"date": n.trade_date.isoformat(), "amount": n.amount, "amount_kind": n.amount_kind}
            for n in raw
        ]
    payload = _northbound_payload(_iso_date(items[-1]["date"]) if items else None, items)
    if cache is not None and items:
        await cache.set(key, payload, ttl=NORTHBOUND_TTL)
    return payload


async def _open_trading_days_since(client: Any, last_collected: OptDate, today: date) -> list[date]:
    start = (
        last_collected + timedelta(days=1)
        if last_collected
        else today - timedelta(days=_CATCHUP_LOOKBACK_DAYS)
    )
    if start > today:
        return []
    df = await client.fetch_trade_cal(
        start_date=start.strftime("%Y%m%d"), end_date=today.strftime("%Y%m%d"), is_open="1"
    )
    return [_d(r["cal_date"]) for r in df.to_dict("records") if r.get("cal_date")][
        -_CATCHUP_LOOKBACK_DAYS:
    ]


async def _ingest_daily_catchup(
    db: Db, trade_date: OptDate, max_fn: Any, method: str, map_fn: Any, upsert_fn: Any, name: str
) -> dict[str, int]:
    client = _get_tushare()
    fetch = getattr(client, method)
    if trade_date is not None:
        up = await upsert_fn(db, map_fn(await fetch(trade_date.strftime("%Y%m%d"))))
        logger.info("%s trade_date=%s upserted=%s", name, trade_date, up)
        return {"upserted": up, "days": 1}
    days, up = await _open_trading_days_since(client, await max_fn(db), _today_sh()), 0
    for d in days:
        try:
            df = await fetch(d.strftime("%Y%m%d"))
        except Exception:
            logger.warning("%s fetch failed for %s", name, d, exc_info=True)
            continue
        up += await upsert_fn(db, map_fn(df))
    logger.info("%s catchup days=%s upserted=%s", name, [d.isoformat() for d in days], up)
    return {"upserted": up, "days": len(days)}


async def ingest_dragon_tiger(db: Db, trade_date: OptDate = None) -> dict[str, int]:
    r, f, m = market_data_repo, "fetch_top_list", _map_top_list_rows
    return await _ingest_daily_catchup(
        db, trade_date, r.max_dragon_tiger_date, f, m, r.upsert_dragon_tiger, "ingest_dragon_tiger"
    )


async def ingest_block_trades(db: Db, trade_date: OptDate = None) -> dict[str, int]:
    r, f = market_data_repo, "fetch_block_trade"
    m = lambda df: _dedupe_block_trade_rows(_map_block_trade_rows(df))  # noqa: E731
    return await _ingest_daily_catchup(
        db, trade_date, r.max_block_trade_date, f, m, r.upsert_block_trades, "ingest_block_trades"
    )


async def get_dragon_tiger(
    cache: Cache, date_iso: OptStr = None, limit: int = 15, symbol: OptStr = None
) -> Rows:
    day, repo = (mc.parse_day_opt(date_iso) if date_iso else None), market_data_repo
    scope = "range" if symbol and day is None else "day"
    async with _session() as db:
        if (eff := day or await repo.max_dragon_tiger_date(db)) is None:
            return []
        key = DRAGON_TIGER_CACHE_KEY.format(
            scope=scope, symbol=symbol or "all", date=eff.isoformat()
        )
        if cache is not None and (c := await cache.get(key)):
            return list(c)[:limit]
        entries = (
            await repo.list_dragon_tiger_by_symbol(db, symbol, DRAGON_TIGER_CACHE_LIMIT)
            if scope == "range" and symbol is not None
            else await repo.list_dragon_tiger(db, eff, DRAGON_TIGER_CACHE_LIMIT, symbol)
        )
        rows = [
            mc.pick_attrs(
                t,
                _DT_OUT_ATTRS,
                trade_date=t.trade_date.isoformat(),
                symbol=t.ts_code.split(".")[0],
            )
            for t in entries
        ]
    if cache is not None and rows:
        await cache.set(key, rows, ttl=DRAGON_TIGER_TTL)
    return rows[:limit]


async def get_block_trades(
    cache: Cache, date_iso: OptStr = None, symbol: OptStr = None, limit: int = 15
) -> Rows:
    day, repo = (datetime.fromisoformat(date_iso).date() if date_iso else None), market_data_repo
    async with _session() as db:
        if (eff := day or await repo.max_block_trade_date(db)) is None:
            return []
        key = BLOCK_TRADES_CACHE_KEY.format(date=eff.isoformat(), symbol=symbol or "all")
        if cache is not None and (c := await cache.get(key)):
            return list(c)[:limit]
        rows = await repo.list_block_trades(db, eff, symbol, BLOCK_TRADES_CACHE_LIMIT)
    if cache is not None and rows:
        await cache.set(key, rows, ttl=BLOCK_TRADES_TTL)
    return rows[:limit]


async def _cached_range(
    cache: Cache,
    cfg: tuple[str, int, int, int],
    s_iso: OptStr,
    e_iso: OptStr,
    sym: OptStr,
    lim: int,
    qfn: Any,
) -> Rows:
    key_t, ttl, clim, end_off = cfg
    td = _today_sh()
    s = datetime.fromisoformat(s_iso).date() if s_iso else td - timedelta(days=30)
    e = datetime.fromisoformat(e_iso).date() if e_iso else td + timedelta(days=end_off)
    key = key_t.format(start=s.isoformat(), end=e.isoformat(), symbol=sym or "all")
    if cache is not None and (c := await cache.get(key)):
        return list(c)[:lim]
    async with _session() as db:
        rows: Rows = await qfn(db, s, e, sym, clim)
    if cache is not None and rows:
        await cache.set(key, rows, ttl=ttl)
    return rows[:lim]


async def get_share_floats(
    cache: Cache,
    start_iso: OptStr = None,
    end_iso: OptStr = None,
    symbol: OptStr = None,
    limit: int = 30,
) -> Rows:
    cfg = (SHARE_FLOATS_CACHE_KEY, SHARE_FLOATS_TTL, SHARE_FLOATS_CACHE_LIMIT, 90)
    return await _cached_range(
        cache, cfg, start_iso, end_iso, symbol, limit, market_data_repo.list_share_floats
    )


async def get_repurchases(
    cache: Cache,
    start_iso: OptStr = None,
    end_iso: OptStr = None,
    symbol: OptStr = None,
    limit: int = 30,
) -> Rows:
    cfg = (REPURCHASES_CACHE_KEY, REPURCHASES_TTL, REPURCHASES_CACHE_LIMIT, 0)
    return await _cached_range(
        cache, cfg, start_iso, end_iso, symbol, limit, market_data_repo.list_repurchases
    )


def _map_stk_limit_rows(df: pd.DataFrame, trade_date: date, stock_id_map: dict[str, int]) -> Rows:
    rows: Rows = []
    for row in df.to_dict("records"):
        ts = str(row.get("ts_code", "")).strip()
        sid, up = stock_id_map.get(ts), row.get("up_limit")
        if sid is None or up is None or pd.isna(up):
            continue
        pc, dn = mc.to_float(row.get("pre_close")), mc.to_float(row.get("down_limit"))
        v = (trade_date, sid, ts, pc, float(up), dn)
        rows.append(kv("trade_date stock_id ts_code pre_close up_limit down_limit", v))
    return rows


async def ingest_stock_price_limits(
    db: Db, trade_date: OptDate = None, window_days: int = 20
) -> Row:
    from app.repositories import limit_up_repo, stock_repo

    client = _get_tushare()
    if (as_of := trade_date or await limit_up_repo.latest_quote_date(db)) is None:
        return {"status": "skipped", "reason": "daily_quotes empty"}
    dates = await limit_up_repo.list_recent_trade_dates(db, as_of, window_days)
    todo = (
        [trade_date]
        if trade_date is not None
        else await limit_up_repo.missing_price_limit_dates(db, dates)
    )
    if not todo:
        return {"status": "ok", "as_of": as_of.isoformat(), "fetched": 0, "upserted": 0}
    sid_map, fetched, upserted = await stock_repo.build_ts_code_to_stock_id(db), 0, 0
    for d in todo:
        ds = d.strftime("%Y%m%d")
        rows = _map_stk_limit_rows(await client.fetch_stk_limit(trade_date=ds), d, sid_map)
        day_up = await limit_up_repo.upsert_price_limits(db, rows)
        fetched, upserted = fetched + len(rows), upserted + day_up
        st = "accepted" if day_up else "partial"
        await mc.record_batch_safe(
            db, "price_limits", d, "tushare", {"trade_date": ds}, len(rows), day_up, st
        )
    v = ("ok", as_of.isoformat(), [d.isoformat() for d in todo], fetched, upserted)
    return kv("status as_of dates fetched upserted", v)


async def _main() -> None:
    args = sys.argv[1:]
    job, a1 = (args[0] if args else ""), (args[1] if len(args) > 1 else None)
    n, td = (int(a1) if a1 else 0), _today_sh()
    async with _session() as db:
        if job == "announcements":
            from app.services import announcement_service

            res: Any = await announcement_service.ingest_announcements(db, days=n or 3)
        elif job == "research_reports":
            from app.services.content_ingest.research_report import ingest_research_reports

            res = await ingest_research_reports(db, td - timedelta(days=n or 3), td)
        elif job == "insider_change":
            from app.services import insider_change_service as ics

            res = await ics.ingest_insider_range(
                db, td - timedelta(days=n or ics.INSIDER_LOOKBACK_DAYS), td
            )
        else:
            jobs: dict[str, Callable[[], Awaitable[Any]]] = {
                "global_index_daily": lambda: ingest_global_index_daily(db),
                "backfill_global_index": lambda: backfill_global_index_history(db, years=n or 2),
                "sector_moneyflow": lambda: ingest_sector_moneyflow(db),
                "northbound": lambda: ingest_northbound(db),
                "market_moneyflow": lambda: ingest_market_moneyflow_daily(db, days=n or 10),
                "dragon_tiger": lambda: ingest_dragon_tiger(db, _d(a1) if a1 else None),
                "block_trades": lambda: ingest_block_trades(db, _d(a1) if a1 else None),
                "share_floats": lambda: ingest_share_floats(db, days=n or 7),
                "repurchases": lambda: ingest_repurchases(db, days=n or 7),
            }
            if job not in jobs:
                raise SystemExit(f"unknown job: {job}")
            res = await jobs[job]()
        await db.commit()
    print(job, "->", res)


if __name__ == "__main__":
    asyncio.run(_main())
