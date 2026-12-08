"""Market dashboard service: indices, distribution, sectors, rankings, and SW tree."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any, Literal, TypeVar, cast

from sqlalchemy import TextClause, func, select, text, union

from app.core.database import async_session_factory
from app.core.providers.eastmoney_client import get_eastmoney_client
from app.models.stock import Stock
from app.models.sw_industry import StockCustomSwTag as Tag
from app.models.sw_industry import SwIndustryClass as Cls
from app.models.sw_industry import SwIndustryMember as Mem
from app.models.sw_industry import SwIndustryMemberPeriod
from app.schemas.ranking import RankingItemOut, RankingResponseOut, RankingType
from app.schemas.stock import StockEnrichedOut, StockOut
from app.schemas.sw_performance import SwPerformanceItemOut, SwPerformanceResponseOut
from app.services import market_data_service, market_day_service
from app.services._market_common import Cache, Db, OptDate, OptStr, Row, Rows, kv, mappings, scalars
from app.services.market_data_service import _today_sh
from app.services.market_snapshot_service import group_by, load_day_rows, summarize_group

logger = logging.getLogger(__name__)
HotBoardCategory = Literal["industry", "concept", "region"]
_M = TypeVar("_M")

_MARKET_CACHE_TTL, _REALTIME_CACHE_TTL, _HOT_BOARD_LIMIT = 300, 60, 10
_SW_OTHER_LEVEL1_CODE, _SW_OTHER_LEVEL1_NAME, _SW_OTHER_UNKNOWN_INDUSTRY = (
    "OTHER",
    "其他",
    "未知行业",
)
SW_TREE_CACHE_KEY = "market:sw-tree:v2"
_INDICES_CACHE_KEY, _INDICES_DAY_POINTER_KEY = "market:indices:{day}", "market:indices:latest-day"
_INDICES_DAY_POINTER_TTL = 60
_HOT_BOARD_SOURCE_EASTMONEY, _HOT_BOARD_SOURCE_LOCAL = "eastmoney_boards", "local_grouping"
_HOT_BOARD_DEGRADED_REASON = "eastmoney_unavailable"
_LOCAL_GROUPING_KEYS: dict[HotBoardCategory, str] = {"industry": "csrc_desc", "region": "province"}

_TARGET_INDICES: list[dict[str, str]] = [
    {"ts_code": c, "name": n, "exchange": ex}
    for c, n, ex in (
        ("000001.SH", "上证指数", "Shanghai_Stocks"),
        ("399001.SZ", "深证成指", "Shenzen_Stocks"),
        ("399006.SZ", "创业板指", "Shenzen_Stocks"),
        ("899050.BJ", "北证50", "Beijing_Stocks"),
        ("000016.SH", "上证50", "Shanghai_Stocks"),
        ("000300.SH", "沪深300", "Shanghai_Stocks"),
    )
]
INDEX_NAME_MAP: dict[str, str] = {i["ts_code"]: i["name"] for i in _TARGET_INDICES}
INDEX_EXCHANGE_MAP: dict[str, str] = {i["ts_code"]: i["exchange"] for i in _TARGET_INDICES}
_DISTRIBUTION_RANGES = tuple("跌停 >-7% -5~-7% -3~-5% -1~-3% 0~-1% 0~1% 1~3% 3~5% >5% 涨停".split())
_BUCKET_CUTS = tuple(
    zip((-7, -5, -3, -1, 0, 1, 3, 5, 9.5), _DISTRIBUTION_RANGES[1:-1], strict=True)
)
_IDX_KEYS = "code tsCode name value change changePercent exchange asof"
_HOT_LOC_KEYS = "id name code changePercent upCount flatCount downCount leaders"
_HOT_OUT_KEYS = f"{_HOT_LOC_KEYS} mainNetInflow mainNetRatio amount"


def last_weekday(d: date) -> date:
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _index_item(ts_code: str, name: str, ex: str, close: float, pre: float, asof: OptStr) -> Row:
    chg, pct = (round(close - pre, 2), round((close - pre) / pre * 100, 2)) if pre else (0, 0)
    return kv(
        _IDX_KEYS, (ts_code.split(".")[0], ts_code, name, round(close, 2), chg, pct, ex, asof)
    )


async def list_market_indices(cache: Cache = None) -> Rows:
    if cache and isinstance(cd := await cache.get(_INDICES_DAY_POINTER_KEY), str):
        if (hit := await cache.get(_INDICES_CACHE_KEY.format(day=cd))) is not None:
            return cast(Rows, hit)
    from app.repositories import index_repo

    ts_codes = [i["ts_code"] for i in _TARGET_INDICES]
    async with async_session_factory() as db:
        rows = await index_repo.get_latest(db, ts_codes)
    if rows:
        order, nm, ex = {c: i for i, c in enumerate(ts_codes)}, INDEX_NAME_MAP, INDEX_EXCHANGE_MAP
        items = [
            _index_item(
                c := r.ts_code,
                nm.get(c, c),
                ex.get(c, ""),
                float(r.close),
                float(r.pre_close) if r.pre_close else 0,
                f"{r.trade_date:%Y-%m-%d}T15:00:00Z",
            )
            for r in rows
        ]
        results = sorted(items, key=lambda r: order.get(r["tsCode"], 999))
    else:
        results = await _fetch_indices_from_tushare()
    if cache and results and (days := [a[:10] for r in results if (a := r.get("asof"))]):
        pday = max(days)
        await cache.set(_INDICES_CACHE_KEY.format(day=pday), results, _MARKET_CACHE_TTL)
        await cache.set(_INDICES_DAY_POINTER_KEY, pday, _INDICES_DAY_POINTER_TTL)
    return results


async def _fetch_indices_from_tushare() -> Rows:
    from app.core.providers.tushare_client import get_tushare_client

    try:
        client = get_tushare_client()
    except Exception:
        logger.warning("list_market_indices: TuShare client unavailable")
        return []
    out: Rows = []
    for idx in _TARGET_INDICES:
        try:
            df = await client.fetch_index_daily(ts_code=idx["ts_code"], start_date="", end_date="")
            if df.empty:
                continue
            r = df.sort_values("trade_date", ascending=False).iloc[0]
            td = str(r.get("trade_date", ""))
            asof = f"{td[:4]}-{td[4:6]}-{td[6:8]}T15:00:00Z" if len(td) == 8 else None
            cl, pre = float(r.get("close", 0)), float(r.get("pre_close", 0))
            out.append(_index_item(idx["ts_code"], idx["name"], idx["exchange"], cl, pre, asof))
        except Exception:
            logger.warning(
                "_fetch_indices_from_tushare: failed for %s", idx["ts_code"], exc_info=True
            )
    return out


def _distribution_bucket(pct_chg: float | None) -> str:
    if pct_chg is None:
        return "0~1%"
    return (
        "跌停" if pct_chg <= -9.5 else next((lbl for b, lbl in _BUCKET_CUTS if pct_chg < b), "涨停")
    )


def _distribution_items(rows: Rows) -> Rows:
    c = dict.fromkeys(_DISTRIBUTION_RANGES, 0)
    for row in rows:
        c[_distribution_bucket(row.get("pct_chg"))] += 1
    return [{"range": lbl, "count": c[lbl]} for lbl in _DISTRIBUTION_RANGES]


async def _cached_day_envelope(
    prefix: str,
    cache: Cache,
    build_items: Callable[[Any, Rows], Rows],
    *,
    extra: Row | None = None,
    req_src: OptStr = None,
) -> Row:
    async with async_session_factory() as db:
        md = await market_day_service.resolve_latest_complete_day(db, cache=cache)
        ck = f"{prefix}:{md.day.isoformat() if md is not None else 'none'}"
        if md is not None and cache and isinstance(c := await cache.get(ck), dict):
            if req_src is None or c.get("source") == req_src:
                return cast(Row, c)
        rows = await load_day_rows(db, md.day, cache=cache) if md is not None else []
    as_of, qual, rsn = (
        (md.day.isoformat(), md.quality, md.reason) if md else (None, "partial", None)
    )
    payload = kv(
        "as_of as_of_quality as_of_reason items",
        (as_of, qual, rsn, build_items(md, rows)),
        **(extra or {}),
    )
    if cache and md is not None:
        await cache.set(ck, payload, _MARKET_CACHE_TTL)
    return payload


async def get_distribution(cache: Cache = None) -> Row:
    return await _cached_day_envelope(
        "market:distribution", cache, lambda md, r: _distribution_items(r) if md else []
    )


def _sector_items(rows: Rows) -> Rows:
    items: Rows = []
    for n, g in group_by(rows, "csrc_desc").items():
        s, cap = summarize_group(g), float(sum(r.get("amount") or 0.0 for r in g)) * 1000
        v: tuple[Any, ...] = (n, round(s["avg_chg"], 2), cap, s["total"], [])
        items.append(kv("name changePercent totalMarketCap stockCount topStocks", v))
    return sorted(items, key=lambda i: i["changePercent"], reverse=True)[:30]


async def get_sectors(cache: Cache = None, *, day: OptDate = None) -> Row | None:
    async with async_session_factory() as db:
        md = await market_day_service.resolve_latest_complete_day(db, cache=cache)
        if day is not None and (md is None or day > md.day):
            return None
        target = day if day is not None else (md.day if md is not None else None)
        ck = f"market:sectors:{target.isoformat() if target else 'none'}"
        if target is not None and cache and isinstance(c := await cache.get(ck), dict):
            return cast(Row, c)
        rows = await load_day_rows(db, target, cache=cache) if target is not None else []
    if day is not None and not rows:
        return None
    same = md is not None and target == md.day
    qual = (md.quality if same and md else "complete") if target else "partial"
    v = (
        target.isoformat() if target else None,
        qual,
        md.reason if same and md else None,
        _sector_items(rows),
    )
    payload = kv("as_of as_of_quality as_of_reason items", v)
    if cache and target is not None:
        await cache.set(ck, payload, _MARKET_CACHE_TTL)
    return payload


def _capital_flow_items(rows: Rows) -> Rows:
    scored: list[tuple[float, Row]] = []
    for n, g in group_by(rows, "csrc_desc").items():
        inf = sum(
            (r.get("amount") or 0.0) for r in g if r.get("pct_chg") is None or r["pct_chg"] >= 0
        )
        out = sum(
            (r.get("amount") or 0.0) for r in g if r.get("pct_chg") is not None and r["pct_chg"] < 0
        )
        scored.append(
            (inf + out, {"name": n, "inflow": round(inf / 1e5, 2), "outflow": round(-out / 1e5, 2)})
        )
    return [it for _, it in sorted(scored, key=lambda e: e[0], reverse=True)[:10]]


async def get_capital_flow(cache: Cache = None) -> Row:
    return await _cached_day_envelope(
        "market:capital-flow", cache, lambda _md, r: _capital_flow_items(r)
    )


def _hot_board_item(category: HotBoardCategory, r: Row) -> Row:
    code, ln, lp, g = str(r["board_code"]), r.get("lead_stock_name"), r.get("lead_stock_pct"), r.get
    ldrs = (
        [{"symbol": g("lead_stock_code") or "", "name": ln, "changePercent": lp}]
        if ln and ln != "-" and lp is not None
        else []
    )
    v1 = (f"{category}-{code}", g("board_name"), code, g("pct_change"))
    v2 = (g("up_count"), g("flat_count"), g("down_count"), ldrs)
    v3 = (g("main_net_inflow"), g("main_net_ratio"), g("amount"))
    return kv(_HOT_OUT_KEYS, (*v1, *v2, *v3))


def _hot_board_items(rows: Rows, category: HotBoardCategory) -> Rows:
    if (key := _LOCAL_GROUPING_KEYS.get(category)) is None:
        return []
    items: Rows = []
    for n, g in group_by(rows, key).items():
        s = summarize_group(g)
        v1 = (f"{category}-{n}", n, "", round(s["avg_chg"], 2))
        v2: tuple[Any, ...] = (s["up_count"], s["flat_count"], s["down_count"], [])
        items.append(kv(_HOT_LOC_KEYS, (*v1, *v2)))
    return sorted(items, key=lambda i: i["changePercent"], reverse=True)[:_HOT_BOARD_LIMIT]


async def _hot_boards_snapshot_rows(
    category: HotBoardCategory, expected_day: date
) -> tuple[date, Rows] | None:
    try:
        async with async_session_factory() as db:
            return await market_data_service.load_hot_board_snapshot(db, category, expected_day)
    except Exception:
        logger.warning(
            "hot-boards: snapshot table read failed (%s, %s)", category, expected_day, exc_info=True
        )
        return None


async def get_hot_boards(category: HotBoardCategory, cache: Cache = None) -> Row:
    today = _today_sh()
    ck = f"market:hot-boards:em:{category}:{today.isoformat()}"
    if (
        cache
        and isinstance(c := await cache.get(ck), dict)
        and c.get("source") == _HOT_BOARD_SOURCE_EASTMONEY
    ):
        return cast(Row, c)
    if (snap := await _hot_boards_snapshot_rows(category, last_weekday(today))) is not None:
        as_of_day, rows = snap
    else:
        try:
            rows, as_of_day = await get_eastmoney_client().fetch_board_list(category), today
        except Exception:
            logger.warning("hot-boards: eastmoney failed, falling back to local", exc_info=True)
            ex = {"source": _HOT_BOARD_SOURCE_LOCAL, "degraded_reason": _HOT_BOARD_DEGRADED_REASON}
            return await _cached_day_envelope(
                f"market:hot-boards:{category}",
                cache,
                lambda _md, r: _hot_board_items(r, category),
                extra=ex,
                req_src=_HOT_BOARD_SOURCE_LOCAL,
            )
    items = sorted(
        (_hot_board_item(category, r) for r in rows),
        key=lambda i: i["changePercent"] if i["changePercent"] is not None else float("-inf"),
        reverse=True,
    )[:_HOT_BOARD_LIMIT]
    v = (as_of_day.isoformat(), "partial", None, _HOT_BOARD_SOURCE_EASTMONEY, None, items)
    payload = kv("as_of as_of_quality as_of_reason source degraded_reason items", v)
    if cache is not None:
        await cache.set(ck, payload, _REALTIME_CACHE_TTL)
    return payload


async def get_board_stocks(board_code: str, limit: int = 50, cache: Cache = None) -> Rows:
    ck = f"market:board-stocks:{board_code}:{limit}"
    if cache is not None and isinstance(c := await cache.get(ck), list):
        return cast(Rows, c)
    rows = await get_eastmoney_client().fetch_board_stocks(board_code, limit=limit)
    if cache is not None and rows:
        await cache.set(ck, rows, _REALTIME_CACHE_TTL)
    return rows


_RANKING_ORDER: dict[str, tuple[str, str]] = {
    "gainers": ("pct_chg", "DESC"),
    "losers": ("pct_chg", "ASC"),
    "amount": ("amount", "DESC"),
    "volume": ("volume", "DESC"),
    "turnover_rate": ("turnover_rate", "DESC"),
}
_QUOTE_RANK_SQL: dict[str, TextClause] = {
    k: text(
        f"WITH topn AS (SELECT q.stock_id, q.close, q.pct_chg, q.amount, q.volume "
        f"FROM daily_quotes q WHERE q.trade_date = :as_of AND q.pct_chg IS NOT NULL "
        f"ORDER BY q.{col} {d}, q.stock_id ASC LIMIT :limit) "
        "SELECT s.symbol, s.name, s.exchange, t.close, t.pct_chg, t.amount, t.volume, "
        "b.turnover_rate, b.total_mv FROM topn t JOIN stocks s ON s.id = t.stock_id "
        "LEFT JOIN daily_basic_indicators b ON b.stock_id = t.stock_id AND b.trade_date = :as_of "
        f"ORDER BY t.{col} {d}, t.stock_id ASC"
    )
    for k, (col, d) in _RANKING_ORDER.items()
    if k != "turnover_rate"
}
_TURNOVER_RANK_SQL = text(
    "WITH topn AS (SELECT b.stock_id, b.turnover_rate, b.total_mv FROM daily_basic_indicators b "
    "WHERE b.trade_date = :as_of AND b.turnover_rate IS NOT NULL "
    "ORDER BY b.turnover_rate DESC, b.stock_id ASC LIMIT :limit) "
    "SELECT s.symbol, s.name, s.exchange, q.close, q.pct_chg, q.amount, q.volume, "
    "t.turnover_rate, t.total_mv FROM topn t JOIN stocks s ON s.id = t.stock_id "
    "LEFT JOIN daily_quotes q ON q.stock_id = t.stock_id AND q.trade_date = :as_of "
    "ORDER BY t.turnover_rate DESC, t.stock_id ASC"
)


async def _ranking_rows(db: Db, rank_type: str, day: date, limit: int) -> Rows:
    stmt = _TURNOVER_RANK_SQL if rank_type == "turnover_rate" else _QUOTE_RANK_SQL[rank_type]
    return await mappings(db, stmt, {"as_of": day, "limit": limit})


async def _cached_md_model(
    db: Db, cache: Cache, cls: type[_M], key_pfx: str, build_fn: Any, empty_kw: Row
) -> _M:
    md = await market_day_service.resolve_latest_complete_day(db, cache=cache)
    if md is None:
        return cls(as_of=last_weekday(_today_sh()), as_of_quality="partial", items=[], **empty_kw)  # type: ignore[call-arg]
    ck = f"{key_pfx}:{md.day.isoformat()}"
    if cache and isinstance(c := await cache.get(ck), dict):
        return cast(
            _M,
            cast(Any, cls).model_validate(
                {**c, "as_of_quality": c.get("as_of_quality", "partial")}
            ),
        )
    out: _M = await build_fn(md)
    if cache:
        await cache.set(ck, out.model_dump(mode="json"), _MARKET_CACHE_TTL)  # type: ignore[attr-defined]
    return out


async def get_rankings(db: Db, cache: Cache, rank_type: str, limit: int) -> RankingResponseOut:
    if rank_type not in _RANKING_ORDER:
        raise ValueError(f"unknown ranking type: {rank_type}")
    rt = cast(RankingType, rank_type)

    async def _build(md: Any) -> RankingResponseOut:
        items = [RankingItemOut(**r) for r in await _ranking_rows(db, rank_type, md.day, limit)]
        kw = dict(
            as_of=md.day, as_of_quality=md.quality, as_of_reason=md.reason, type=rt, items=items
        )
        return RankingResponseOut(**kw, is_latest_trading_day=md.day == last_weekday(_today_sh()))

    pfx, ek = f"market:rankings:{rank_type}:{limit}", {"is_latest_trading_day": False, "type": rt}
    return await _cached_md_model(db, cache, RankingResponseOut, pfx, _build, ek)


_SW_PERF_SQL = text(
    "WITH l1_members AS (SELECT c1.industry_code AS code, c1.industry_name AS name, m.symbol "
    "FROM sw_industry_members m JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code "
    "AND c3.level = 3 JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code "
    "JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code) "
    "SELECT lm.code, lm.name, count(q.stock_id) AS member_count, avg(q.pct_chg) AS avg_pct_chg, "
    "sum(q.amount) AS total_amount, count(*) FILTER (WHERE q.pct_chg > 0) AS up_count, "
    "count(*) FILTER (WHERE q.pct_chg < 0) AS down_count FROM l1_members lm "
    "JOIN stocks s ON s.symbol = lm.symbol JOIN daily_quotes q ON q.stock_id = s.id "
    "AND q.trade_date = :as_of WHERE q.pct_chg IS NOT NULL "
    "GROUP BY lm.code, lm.name ORDER BY avg_pct_chg DESC"
)


async def _sw_performance_rows(db: Db, day: date) -> Rows:
    return await mappings(db, _SW_PERF_SQL, {"as_of": day})


async def get_sw_industry_performance(
    db: Db, cache: Cache, limit: int = 31
) -> SwPerformanceResponseOut:
    async def _build(md: Any) -> SwPerformanceResponseOut:
        items = [SwPerformanceItemOut(**r) for r in await _sw_performance_rows(db, md.day)]
        return SwPerformanceResponseOut(
            as_of=md.day, as_of_quality=md.quality, as_of_reason=md.reason, items=items
        )

    out = await _cached_md_model(
        db, cache, SwPerformanceResponseOut, "market:sw-performance", _build, {}
    )
    return out.model_copy(update={"items": out.items[:limit]})


async def get_index_kline(
    ts_code: str, start_date: OptDate = None, end_date: OptDate = None, cache: Cache = None
) -> Rows:
    ck = f"market:index-kline:{ts_code}:{start_date or 'all'}:{end_date or 'all'}"
    if cache and (c := await cache.get(ck)) is not None:
        return cast(Rows, c)
    from app.repositories import index_repo

    async with async_session_factory() as db:
        rows = await index_repo.get_kline(db, ts_code, start_date, end_date)
    cols = "open high low pre_close volume amount".split()
    data = [
        {
            "trade_date": str(r.trade_date),
            "close": float(r.close),
            **{k: float(v) if (v := getattr(r, k)) is not None else None for k in cols},
        }
        for r in rows
    ]
    if cache and data:
        await cache.set(ck, data, _MARKET_CACHE_TTL)
    return data


def _sw_node(code: str, name: str, off: int, cust: int = 0, **extra: Any) -> Row:
    return kv(
        "code name officialCount customCount stockCount",
        (code, name, off, cust, off + cust),
        **extra,
    )


def assemble_sw_industry_tree(
    *,
    classes: Rows,
    official_symbols: dict[str, set[str]],
    custom_l2_symbols: dict[str, set[str]],
    custom_l3_symbols: dict[str, set[str]],
    uncategorized_rows: list[tuple[str, OptStr]],
) -> Rows:
    l1: dict[str, Row] = {}
    l2: dict[str, Row] = {}
    l3: dict[str, Row] = {}
    c1: dict[str, set[str]] = {}
    c2: dict[str, set[str]] = {}
    for cls in classes:
        code, name, lvl = str(cls["industry_code"]), str(cls["industry_name"]), int(cls["level"])
        off = official_symbols.get(code, set())
        if lvl == 1:
            l1[code], c1[code] = _sw_node(code, name, len(off), children=[]), set()
        elif lvl == 2:
            l2[code] = _sw_node(code, name, len(off), parent_code=cls["parent_code"], children=[])
            c2[code] = set(custom_l2_symbols.get(code, set()))
        elif lvl == 3:
            cu, pc = custom_l3_symbols.get(code, set()), cls["parent_code"]
            l3[code] = _sw_node(
                code, name, len(off), len(cu - off), parent_code=pc, symbols=sorted(off | cu)
            )
    for code, n3 in l3.items():
        if (p := n3.pop("parent_code", None)) and p in l2:
            l2[p]["children"].append(n3)
            c2[p] |= custom_l3_symbols.get(code, set())
    for lmap, cmap, pmap, pcmap in ((l2, c2, l1, c1), (l1, c1, None, None)):
        for code, node in lmap.items():
            p, off = node.pop("parent_code", None), official_symbols.get(code, set())
            cu = cmap[code] - off
            node.update(officialCount=len(off), customCount=len(cu), stockCount=len(off) + len(cu))
            if pmap is not None and pcmap is not None and p and p in pmap:
                pmap[p]["children"].append(node)
                pcmap[p] |= cmap[code]
    tree = list(l1.values())
    if uncategorized_rows:
        grps: dict[str, list[str]] = {}
        for sym, eff in uncategorized_rows:
            grps.setdefault(eff or _SW_OTHER_UNKNOWN_INDUSTRY, []).append(sym)
        ch = [_sw_node(f"OTHER_{n}", n, 0, len(s), children=[]) for n, s in sorted(grps.items())]
        n_u = len(uncategorized_rows)
        tree.append(_sw_node(_SW_OTHER_LEVEL1_CODE, _SW_OTHER_LEVEL1_NAME, 0, n_u, children=ch))
    return tree


async def get_sw_industry_tree(cache: Cache = None) -> Rows:
    if cache and (c := await cache.get(SW_TREE_CACHE_KEY)) is not None:
        return cast(Rows, c)
    async with async_session_factory() as db:
        q_cls = select(Cls.industry_code, Cls.industry_name, Cls.level, Cls.parent_code).order_by(
            Cls.industry_code
        )
        class_rows = await mappings(db, q_cls)
        off_syms: dict[str, set[str]] = {}
        for r in await db.execute(
            select(SwIndustryMemberPeriod.industry_code, SwIndustryMemberPeriod.symbol).where(
                SwIndustryMemberPeriod.is_current.is_(True)
            )
        ):
            off_syms.setdefault(r.industry_code, set()).add(r.symbol)
        cust: dict[int, dict[str, set[str]]] = {2: {}, 3: {}}
        for lvl in (2, 3):
            q = (
                select(Tag.industry_code, Tag.symbol)
                .join(Cls, Cls.industry_code == Tag.industry_code)
                .join(Stock, Stock.symbol == Tag.symbol)
                .where(Cls.level == lvl)
            )
            for r in await db.execute(q):
                cust[lvl].setdefault(r.industry_code, set()).add(r.symbol)
        cat = union(
            select(SwIndustryMemberPeriod.symbol)
            .join(Cls, Cls.industry_code == SwIndustryMemberPeriod.industry_code)
            .where(SwIndustryMemberPeriod.is_current.is_(True)),
            select(Tag.symbol)
            .join(Cls, Cls.industry_code == Tag.industry_code)
            .where(Cls.level.in_([2, 3])),
        ).subquery()
        q_u = (
            select(Stock.symbol, func.coalesce(Stock.industry, Stock.csrc_desc).label("eff"))
            .outerjoin(cat, cat.c.symbol == Stock.symbol)
            .where(cat.c.symbol.is_(None))
            .order_by(Stock.exchange, Stock.symbol)
        )
        uncat = [(str(r.symbol), cast(OptStr, r.eff)) for r in (await db.execute(q_u)).all()]
    tree = assemble_sw_industry_tree(
        classes=class_rows,
        official_symbols=off_syms,
        custom_l2_symbols=cust[2],
        custom_l3_symbols=cust[3],
        uncategorized_rows=uncat,
    )
    if cache and tree:
        await cache.set(SW_TREE_CACHE_KEY, tree, _MARKET_CACHE_TTL)
    return tree


async def _get_sw_level(code: str, level: int, parent: OptStr = None) -> Row | None:
    stmt = select(Cls).where(Cls.industry_code == code, Cls.level == level)
    if parent is not None:
        stmt = stmt.where(Cls.parent_code == parent)
    async with async_session_factory() as db:
        row = (await db.execute(stmt)).scalar_one_or_none()
    return None if row is None else {"code": row.industry_code, "name": row.industry_name}


async def get_sw_level1(level1_code: str) -> Row | None:
    if level1_code == _SW_OTHER_LEVEL1_CODE:
        return {"code": _SW_OTHER_LEVEL1_CODE, "name": _SW_OTHER_LEVEL1_NAME}
    return await _get_sw_level(level1_code, 1)


async def get_sw_level2(level1_code: str, level2_code: str) -> Row | None:
    return await _get_sw_level(level2_code, 2, level1_code)


async def get_sw_level3(level1_code: str, level2_code: str, level3_code: str) -> Row | None:
    return await _get_sw_level(level3_code, 3, level2_code)


_SW_CHAIN_SQL = (
    "WITH RECURSIVE chain AS (SELECT * FROM (SELECT c.industry_code, c.level, c.industry_name, "
    "c.parent_code FROM sw_industry_members m JOIN sw_industry_classes c ON c.industry_code = "
    "m.industry_code WHERE m.symbol = :symbol AND c.level = 3 ORDER BY c.industry_code LIMIT 1) a "
    "UNION ALL SELECT c.industry_code, c.level, c.industry_name, c.parent_code "
    "FROM sw_industry_classes c JOIN chain ch ON c.industry_code = ch.parent_code) "
    "SELECT industry_code, level, industry_name FROM chain"
)


def assemble_sw_chain(rows: Rows) -> Rows:
    by_l = {r["level"]: r for r in rows}
    return [
        {"level": lvl, "code": by_l[lvl]["industry_code"], "name": by_l[lvl]["industry_name"]}
        for lvl in (1, 2, 3)
        if lvl in by_l
    ]


async def get_sw_chain_by_symbol(db: Db, symbol: str) -> Rows:
    return assemble_sw_chain(await mappings(db, text(_SW_CHAIN_SQL), {"symbol": symbol}))


async def _ordered_member_symbols(
    db: Db, l3: list[str], extra: list[str] | None = None
) -> list[str]:
    q1 = select(Mem.symbol).join(Stock, Stock.symbol == Mem.symbol).where(Mem.industry_code.in_(l3))
    q2 = (
        select(Tag.symbol)
        .join(Stock, Stock.symbol == Tag.symbol)
        .where(Tag.industry_code.in_(list(l3) + (extra or [])))
    )
    syms = set(await scalars(db, q1)) | set(await scalars(db, q2))
    if not syms:
        return []
    return await scalars(
        db,
        select(Stock.symbol).where(Stock.symbol.in_(syms)).order_by(Stock.exchange, Stock.symbol),
    )


async def list_symbols_by_level1(level1_code: str) -> list[str]:
    async with async_session_factory() as db:
        if level1_code == _SW_OTHER_LEVEL1_CODE:
            cat = (
                select(Mem.symbol)
                .join(Cls, Cls.industry_code == Mem.industry_code)
                .where(Cls.level == 3)
                .distinct()
                .subquery()
            )
            q = (
                select(Stock.symbol)
                .outerjoin(cat, cat.c.symbol == Stock.symbol)
                .where(cat.c.symbol.is_(None))
            )
            return await scalars(db, q.order_by(Stock.exchange, Stock.symbol))
        l2 = await scalars(
            db, select(Cls.industry_code).where(Cls.parent_code == level1_code, Cls.level == 2)
        )
        if not l2:
            return []
        l3 = await scalars(
            db, select(Cls.industry_code).where(Cls.parent_code.in_(l2), Cls.level == 3)
        )
        return await _ordered_member_symbols(db, l3, l2) if l3 else []


async def list_symbols_by_level2(level1_code: str, level2_code: str) -> list[str]:
    async with async_session_factory() as db:
        l3 = await scalars(
            db, select(Cls.industry_code).where(Cls.parent_code == level2_code, Cls.level == 3)
        )
        return await _ordered_member_symbols(db, l3, [level2_code]) if l3 else []


async def list_symbols_by_industry_codes(l3_codes: list[str]) -> list[str]:
    if not l3_codes:
        return []
    async with async_session_factory() as db:
        return await _ordered_member_symbols(db, l3_codes)


async def list_symbols_by_level3(level1_code: str, level2_code: str, level3_code: str) -> list[str]:
    return await list_symbols_by_industry_codes([level3_code])


def _other_level2_stmt(target_col: Any, industry_name: str) -> Any:
    cat = union(
        select(Mem.symbol).join(Cls, Cls.industry_code == Mem.industry_code).where(Cls.level == 3),
        select(Tag.symbol)
        .join(Cls, Cls.industry_code == Tag.industry_code)
        .where(Cls.level.in_([2, 3])),
    ).subquery()
    eff = func.coalesce(Stock.industry, Stock.csrc_desc)
    stmt = (
        select(target_col)
        .select_from(Stock)
        .outerjoin(cat, cat.c.symbol == Stock.symbol)
        .where(cat.c.symbol.is_(None))
    )
    return stmt.where(
        eff.is_(None) if industry_name == _SW_OTHER_UNKNOWN_INDUSTRY else eff == industry_name
    )


async def get_sw_other_level2(industry_name: str) -> Row | None:
    async with async_session_factory() as db:
        cnt = (await db.execute(_other_level2_stmt(func.count(), industry_name))).scalar_one()
    return None if cnt == 0 else {"code": f"OTHER_{industry_name}", "name": industry_name}


async def list_symbols_by_other_level2(industry_name: str) -> list[str]:
    async with async_session_factory() as db:
        return await scalars(
            db, _other_level2_stmt(Stock.symbol, industry_name).order_by(Stock.symbol)
        )


async def list_stocks_by_symbols(db: Db, symbols: list[str]) -> list[StockOut]:
    if not symbols:
        return []
    by_s: dict[str, StockOut] = {}
    for row in await scalars(db, select(Stock).where(Stock.symbol.in_(symbols))):
        by_s.setdefault(row.symbol, StockOut.model_validate(row))
    return [by_s[s] for s in symbols if s in by_s]


_GET_ENRICHED_SQL = (
    "SELECT s.id, s.exchange, s.symbol, s.name, s.area, s.industry, s.full_name, s.enname, "
    "s.cnspell, s.market, s.curr_type, s.list_status, s.list_date, s.delist_date, s.is_hs, "
    "s.act_name, s.act_ent_type, s.category, s.csrc_code, s.csrc_desc, s.province, s.status, "
    's.detail, s.asof, q.close AS latest_price, q.open AS "open", q.high AS high, q.low AS low, '
    "q.volume AS volume, q.amount AS amount, q.trade_date AS latest_quote_date, "
    "q2.close AS prev_close, d.pe_ttm AS pe_ttm, d.pb AS pb, d.total_mv AS total_mv, "
    "d.circ_mv AS circ_mv, d.turnover_rate AS turnover_rate FROM stocks s "
    "LEFT JOIN LATERAL (SELECT open, high, low, close, volume, amount, trade_date "
    "FROM daily_quotes WHERE stock_id = s.id ORDER BY trade_date DESC LIMIT 1) q ON true "
    "LEFT JOIN LATERAL (SELECT close FROM daily_quotes WHERE stock_id = s.id "
    "AND trade_date < q.trade_date ORDER BY trade_date DESC LIMIT 1) q2 ON true "
    "LEFT JOIN LATERAL (SELECT pe_ttm, pb, total_mv, circ_mv, turnover_rate "
    "FROM daily_basic_indicators WHERE stock_id = s.id ORDER BY trade_date DESC LIMIT 1) d ON true "
    "WHERE s.symbol = ANY(:symbols) ORDER BY s.symbol"
)


async def get_stocks_enriched_by_symbols(db: Db, symbols: list[str]) -> list[StockEnrichedOut]:
    if not symbols:
        return []
    by_s: dict[str, StockEnrichedOut] = {}
    for data in await mappings(db, text(_GET_ENRICHED_SQL), {"symbols": symbols}):
        lp, pc = data.get("latest_price"), data.get("prev_close")
        if lp is not None and pc is not None and pc != 0:
            data["change"] = round(float(lp) - float(pc), 4)
            data["change_percent"] = round((float(lp) - float(pc)) / float(pc) * 100, 2)
        st = StockEnrichedOut(**data)
        by_s.setdefault(st.symbol, st)
    return [by_s[s] for s in symbols if s in by_s]
