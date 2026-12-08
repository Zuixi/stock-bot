"""监管异动雷达：流式读时计算（零新表）+ Redis 短缓存 + 单飞/信号量限流。"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, timedelta
from typing import Any

from app.core.database import async_session_factory
from app.repositories import regulatory_repo
from app.services import market_day_service
from app.services import regulatory_anomaly as calc
from app.services._market_common import Cache, Db, OptDate, OptStr, Row, Rows, kv
from app.services._market_common import round_opt as _round_or_none

logger = logging.getLogger(__name__)
LOOKBACK_DAYS, RECENT_DAYS, HISTORY_DAYS, HISTORY_CAP = 35, 13, 10, 80
CACHE_TTL, TOUCH_TOLERANCE, DATE_WINDOW_TRADING_DAYS = 120, 0.005, 250
_CACHE_PREFIX = "market:regulatory:radar:v2"
_DATE_WINDOW_CACHE_KEY, _DATE_WINDOW_CACHE_TTL = "market:regulatory:min-date:v1", 3600

CAVEATS: tuple[str, ...] = (
    "偏离值 = 个股日涨跌幅 − 基准指数日涨跌幅；累计 = 窗口内逐日偏离值求和，不是复利收益率。",
    "ST 判定取当前证券名称快照，历史回放可能与当日风险警示状态不一致（名称会摘帽/戴帽）。",
    "价格口径为主；换手率口径只做「仅换手率达标」旁路：连续 3 日日均换手率 ≥ 前 5 日的 "
    "30 倍且 3 日累计 ≥ 20%。换手率数据未更新到 as_of 时该旁路为空"
    "（turnover_available=false），不代表没有换手率异动。",
    "明日触发价假设基准指数明日不涨不跌；基准实际涨跌会等额移动触发价。",
    "停牌日不参与窗口；3 日窗口内缺任何一天行情则不判定 3 日偏离（不拿停牌前旧价格硬算），"
    "但「明日触发价」仍可用最近 2 个有行情的交易日计算。",
    "北交所按「连续 3 个有成交交易日」口径；沪深按连续 3 个交易日口径。",
    "连板数与「N 天 M 板」来自 market_limit_up_stock_daily（按日更新）；历史日期缺行时显示 --，"
    "梯队补位也只在该表有行时生效。",
    "历史触发日按**今日**板块/ST 阈值筛选（没有历史名称表）；"
    "摘帽/戴帽前后，历史触发日的成员可能有偏差。",
)
_STATUS_RANK = {"triggered": 0, "near": 1, "watch": 2}
_SUMMARY_KEYS = "up_triggered up_near down_triggered down_near severe limit_up limit_down"
_RULE_KEYS = (
    "board exchange threshold_pct st_threshold_pct price_limit_pct "
    "st_price_limit_pct benchmark_code benchmark_name"
)
_BUILD_KEYS = (
    "as_of as_of_quality degraded_reason summary items history "
    "turnover_only turnover_available turnover_as_of thresholds caveats"
)
_ITEM_KEYS = (
    "symbol name board is_st direction status close day_pct threshold_pct dev3_pct "
    "dev10_pct dev30_pct events_10d severe_flags streak days_span boards_in_window "
    "limit_up limit_down benchmark_code benchmark_name next_trigger"
)
_TURN_KEYS = (
    "symbol name board is_st close day_pct turnover_3d_pct "
    "turnover_3d_avg_pct turnover_prev5_avg_pct turnover_ratio"
)


def _rule_payload() -> Rows:
    out: Rows = []
    for b, r in calc.RULES.items():
        for (ex, brd), (c, lbl) in calc.BENCHMARKS.items():
            if brd == b:
                v = (b, ex, r.threshold_pct, r.st_threshold_pct, r.price_limit_pct)
                out.append(kv(_RULE_KEYS, (*v, r.st_price_limit_pct, c, lbl)))
    return out


def _stale_days(as_of: OptDate) -> int | None:
    return None if as_of is None else (market_day_service.now_sh().date() - as_of).days


def _empty(as_of: OptDate, quality: str, reason: OptStr) -> Row:
    v1: tuple[Any, ...] = (as_of, quality, reason, dict.fromkeys(_SUMMARY_KEYS.split(), 0), [], [])
    v2: tuple[Any, ...] = ([], False, None, _rule_payload(), list(CAVEATS))
    return kv(_BUILD_KEYS, (*v1, *v2), stale_days=_stale_days(as_of))


def _limit_flags(lim: dict[str, float] | None, close: float) -> tuple[bool, bool]:
    if not lim:
        return False, False
    lu = bool(lim["up_limit"] > 0 and close >= lim["up_limit"] - TOUCH_TOLERANCE)
    ld = bool(lim["down_limit"] > 0 and close <= lim["down_limit"] + TOUCH_TOLERANCE)
    return lu, ld


def _is_ladder(fact: Row | None) -> bool:
    return (
        bool(fact.get("prev_is_lu") or (fact.get("boards_in_window") or 0) >= 2) if fact else False
    )


async def _build(db: Db, as_of: date, history_days: int) -> Row:
    days = await regulatory_repo.list_market_days(db, as_of, LOOKBACK_DAYS)
    if not days or days[-1] != as_of:
        return _empty(as_of, "partial", "no_quotes" if not days else "not_a_trade_day")

    day_pos, n_days = {d: i for i, d in enumerate(days)}, len(days)
    as_of_pos, recent_start = n_days - 1, days[max(0, n_days - RECENT_DAYS)]
    codes = sorted({c for c, _ in calc.BENCHMARKS.values()})
    idx_all = await regulatory_repo.load_index_pct(db, codes, days[0] - timedelta(days=15), as_of)
    limits, facts = (
        await regulatory_repo.load_price_limits(db, as_of),
        await regulatory_repo.load_limit_up_facts(db, as_of),
    )

    bench_missing: set[str] = set()
    last3, hist_floor = range(n_days - calc.WINDOW_DAYS, n_days), n_days - history_days
    history: dict[date, Rows] = {d: [] for d in days[-history_days:]}
    candidates: set[int] = set()

    def consume(
        sid: int,
        head: Row,
        rule: calc.ResolvedRule,
        devs: list[float | None],
        filled: set[int],
        cl: float,
    ) -> None:
        dev3 = calc.window_sum(devs, calc.WINDOW_DAYS)
        if dev3 is None and all(p in filled for p in last3):
            bench_missing.add(rule.benchmark_code)
        d0 = "up" if (dev3 is None or dev3 >= 0) else "down"
        st, (is_lu, is_ld) = (
            calc.status_of(dev3, rule.threshold_pct, direction=d0),
            _limit_flags(limits.get(sid), cl),
        )
        if as_of_pos in filled and (st != "watch" or is_lu or is_ld or _is_ladder(facts.get(sid))):
            candidates.add(sid)
        for pos in range(max(2, hist_floor), n_days):
            if (bkt := history.get(days[pos])) is None or len(bkt) >= HISTORY_CAP:
                continue
            val = calc.window_sum(devs[pos - 2 : pos + 1], calc.WINDOW_DAYS)
            if val is None or abs(val) < rule.threshold_pct:
                continue
            dh = "up" if val >= 0 else "down"
            prev = calc.window_sum(devs[pos - 3 : pos], calc.WINDOW_DAYS) if pos >= 3 else None
            if prev is not None and (
                prev >= rule.threshold_pct if dh == "up" else prev <= -rule.threshold_pct
            ):
                continue
            sym, nm = str(head.get("symbol") or ""), str(head.get("name") or "")
            bkt.append(
                kv("symbol name board direction dev3_pct", (sym, nm, rule.board, dh, round(val, 2)))
            )

    seen, cur_id, last_close = 0, None, 0.0
    head: Row = {}
    rule = calc.resolve_rule(None, None, "")
    devs: list[float | None] = [None] * n_days
    filled: set[int] = set()
    async for row in regulatory_repo.stream_quotes(db, recent_start, as_of):
        seen += 1
        sid = int(row["stock_id"])
        if sid != cur_id:
            if cur_id is not None:
                consume(cur_id, head, rule, devs, filled, last_close)
            cur_id, head = sid, dict(row)
            rule = calc.resolve_rule(head.get("exchange"), head.get("market"), head.get("name"))
            devs, filled = [None] * n_days, set()
        last_close = float(row["close"])
        if (pos := day_pos.get(row["trade_date"])) is not None:
            filled.add(pos)
            pct = calc.pct_change(last_close, float(row["pre_close"] or 0.0))
            devs[pos] = calc.daily_deviation(
                pct, idx_all.get(rule.benchmark_code, {}).get(row["trade_date"])
            )
    if cur_id is not None:
        consume(cur_id, head, rule, devs, filled, last_close)
    if seen == 0:
        return _empty(as_of, "partial", "no_quotes")

    ids = sorted(candidates)
    ls_map: dict[int, Rows] = {}
    if ids:
        for qrow in await regulatory_repo.load_quotes(db, days[0], as_of, ids):
            ls_map.setdefault(int(qrow["stock_id"]), []).append(dict(qrow))

    items: Rows = []
    for sid in ids:
        if not (rows := ls_map.get(sid) or []):
            continue
        h0, name = rows[0], str(rows[0].get("name") or "")
        rule = calc.resolve_rule(h0.get("exchange"), h0.get("market"), name)
        idx_map, devs = idx_all.get(rule.benchmark_code, {}), [None] * n_days
        for r in rows:
            if (p := day_pos.get(r["trade_date"])) is not None:
                pct = calc.pct_change(float(r["close"]), float(r["pre_close"] or 0.0))
                devs[p] = calc.daily_deviation(pct, idx_map.get(r["trade_date"]))
        dev3, fact, lim = calc.window_sum(devs, calc.WINDOW_DAYS), facts.get(sid), limits.get(sid)
        cl = float(rows[-1]["close"])
        is_lu, is_ld = _limit_flags(lim, cl)
        d = ("up" if dev3 >= 0 else "down") if dev3 is not None else ("down" if is_ld else "up")
        st = calc.status_of(dev3, rule.threshold_pct, direction=d)
        if st == "watch" and not (is_lu or is_ld or _is_ladder(fact)):
            continue
        evs = calc.find_events(devs, rule.threshold_pct, direction=d)
        pre, lv = (
            (lim or {}).get("pre_close") or 0.0,
            ((lim or {}).get("up_limit" if d == "up" else "down_limit")) or 0.0,
        )
        lp = (
            ((lv / pre - 1.0) * 100.0 if d == "up" else (1.0 - lv / pre) * 100.0)
            if (lim and pre > 0 and lv > 0)
            else rule.price_limit_pct
        )
        tr = (
            None
            if st == "triggered"
            else calc.next_day_trigger(cl, devs, rule.threshold_pct, lp, direction=d)
        )
        tk = "price needed_pct partial_pct limit_pct feasible"
        tv = (
            (tr.price, tr.needed_pct, tr.partial_pct, round(tr.limit_pct, 2), tr.feasible)
            if tr
            else None
        )
        tr_d = kv(tk, tv) if tv else None
        fd = fact or {}
        dp = _round_or_none(calc.pct_change(cl, float(rows[-1]["pre_close"] or 0.0)))
        d10, d30 = (
            _round_or_none(calc.window_sum(devs, 10)),
            _round_or_none(calc.window_sum(devs, 30)),
        )
        e10 = calc.count_events(evs, len(devs), calc.SEVERE_COUNT_DAYS)
        sf = list(calc.severe_flags(devs, evs, direction=d))
        v1 = (str(h0.get("symbol") or ""), name, rule.board, rule.is_st, d, st, round(cl, 2), dp)
        v2 = (rule.threshold_pct, _round_or_none(dev3), d10, d30, e10, sf, fd.get("streak"))
        v3 = (fd.get("days_span"), fd.get("boards_in_window"), is_lu, is_ld)
        items.append(
            kv(_ITEM_KEYS, (*v1, *v2, *v3, rule.benchmark_code, rule.benchmark_name, tr_d))
        )
    items.sort(
        key=lambda i: (
            0 if i["direction"] == "up" else 1,
            _STATUS_RANK.get(i["status"], 3),
            -(abs(i["dev3_pct"]) if i["dev3_pct"] is not None else -1.0),
            -(i["streak"] if i["streak"] is not None else -1),
            i["symbol"],
        )
    )

    t_as_of = await regulatory_repo.turnover_data_as_of(db, as_of)
    t_avail, t_only = (t_as_of == as_of), []
    if t_avail:
        seen_s = {i["symbol"] for i in items}
        for h in await regulatory_repo.load_turnover_only_hits(db, as_of):
            if (sym := str(h["symbol"])) in seen_s:
                continue
            nm, cl = str(h["name"] or ""), float(h["close"])
            dp = _round_or_none(calc.pct_change(cl, float(h["pre_close"] or 0.0)))
            a = (sym, nm, str(h["market"] or "主板"), calc.is_st_name(nm), round(cl, 2), dp)
            b = tuple(
                round(float(h[k]), d)
                for k, d in (("sum3", 2), ("avg3", 2), ("avg5", 2), ("ratio", 1))
            )
            t_only.append(kv(_TURN_KEYS, (*a, *b)))
        t_only = t_only[:50]

    def _c(d: str, s: str) -> int:
        return sum(1 for i in items if i["direction"] == d and i["status"] == s)

    s1 = (_c("up", "triggered"), _c("up", "near"), _c("down", "triggered"), _c("down", "near"))
    s2 = (
        sum(1 for i in items if i["severe_flags"]),
        sum(1 for i in items if i["limit_up"]),
        sum(1 for i in items if i["limit_down"]),
    )
    summary = kv(_SUMMARY_KEYS, (*s1, *s2))
    hist = [
        {"trade_date": d, "items": sorted(h, key=lambda x: (-abs(x["dev3_pct"]), x["symbol"]))}
        for d, h in sorted(history.items(), reverse=True)
        if h
    ]
    deg = "benchmark_missing" if bench_missing else (None if limits else "price_limits_missing")
    b1, b2 = (
        (as_of, "complete", deg, summary, items, hist),
        (t_only, t_avail, t_as_of, _rule_payload(), list(CAVEATS)),
    )
    return kv(_BUILD_KEYS, (*b1, *b2))


class _BuildLock:
    __slots__ = ("lock", "refs")

    def __init__(self) -> None:
        self.lock, self.refs = asyncio.Lock(), 0


_BUILD_LOCKS: dict[str, _BuildLock] = {}
_MAX_CONCURRENT_BUILDS = 2
_BUILD_SEMAPHORE = asyncio.Semaphore(_MAX_CONCURRENT_BUILDS)


async def ensure_within_window(cache: Cache, as_of: OptDate) -> None:
    if as_of is None:
        return
    boundary: OptDate = None
    if cache is not None and (c := await cache.get(_DATE_WINDOW_CACHE_KEY)):
        if isinstance(c, date):
            boundary = c
        elif isinstance(c, str):
            try:
                boundary = date.fromisoformat(c)
            except ValueError:
                boundary = None
    if boundary is None:
        async with async_session_factory() as db:
            boundary = await regulatory_repo.oldest_recent_trade_day(db, DATE_WINDOW_TRADING_DAYS)
        if cache is not None and boundary is not None:
            await cache.set(
                _DATE_WINDOW_CACHE_KEY, boundary.isoformat(), ttl=_DATE_WINDOW_CACHE_TTL
            )
    if boundary is not None and as_of < boundary:
        raise ValueError(
            f"date 超出窗口：仅允许最近 {DATE_WINDOW_TRADING_DAYS} 个交易日"
            f"（最早 {boundary.isoformat()}）"
        )


async def get_radar(cache: Cache, as_of: OptDate = None, history_days: int = HISTORY_DAYS) -> Row:
    if as_of is not None and as_of > market_day_service.now_sh().date():
        return _empty(as_of, "requested", "not_a_trade_day")
    if as_of is not None:
        day, quality = as_of, "requested"
    else:
        async with async_session_factory() as db:
            resolved = await market_day_service.resolve_latest_complete_day(db, cache=cache)
        if resolved is None:
            return _empty(None, "partial", "no_quotes")
        day, quality = resolved.day, resolved.quality

    sem = lambda p: {**p, "as_of_quality": quality, "stale_days": _stale_days(day)}  # noqa: E731
    key = f"{_CACHE_PREFIX}:{day.isoformat()}:{history_days}"
    if cache is not None and (hit := await cache.get(key)):
        return sem(hit)

    entry = _BUILD_LOCKS.setdefault(key, _BuildLock())
    entry.refs += 1
    try:
        async with entry.lock:
            if cache is not None and (hit := await cache.get(key)):
                return sem(hit)
            t0 = time.perf_counter()
            async with _BUILD_SEMAPHORE:
                async with async_session_factory() as db:
                    payload = await _build(db, day, history_days)
            if cache is not None:
                await cache.set(key, payload, ttl=CACHE_TTL)
            ni, nh = len(payload.get("items") or []), len(payload.get("history") or [])
            ms = (time.perf_counter() - t0) * 1000.0
            logger.info(
                "regulatory radar built as_of=%s history_days=%d items=%d history=%d "
                "degraded=%s elapsed_ms=%.0f",
                day.isoformat(),
                history_days,
                ni,
                nh,
                payload.get("degraded_reason"),
                ms,
            )
            return sem(payload)
    finally:
        entry.refs -= 1
        if entry.refs == 0:
            _BUILD_LOCKS.pop(key, None)
