"""Repositories for market_data face tables."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import case, desc, func, literal, nullslast, select, text

from app.models import concept as mc
from app.models import market_data as md
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.repositories import _pg
from app.repositories._pg import DB, UPSERT_CHUNK, chunk_rows

__all__ = ["UPSERT_CHUNK", "chunk_rows", "POLL_CAPTURE", "EOD_FULL_CAPTURE", "TS_CODE_EXCHANGES"]
POLL_CAPTURE, EOD_FULL_CAPTURE = "poll", "eod_full"
_CAPTURE_KINDS = frozenset({POLL_CAPTURE, EOD_FULL_CAPTURE})
TS_CODE_EXCHANGES = ("SZ", "SH", "BJ")

SM = md.SectorMoneyflowSnapshot
NB = md.NorthboundDaily
DT = md.DragonTigerEntry
DQ = DailyQuote
BT = md.BlockTrade
SF = md.ShareFloat
SR = md.StockRepurchase
ANN = md.Announcement
MM = md.MarketMoneyflowDaily
MSI = md.MarketSentimentIntraday
_SM_COLS = (
    "board_name pct_change main_net_inflow super_large_net large_net main_net_ratio "
    "up_count down_count lead_stock_name lead_stock_code lead_stock_pct amount flat_count"
).split()
_MM_COLS = (
    "main_net super_large_net large_net mid_net small_net main_ratio close pct_change amount"
).split()
_DT_OPT = (
    "name close pct_change turnover_rate amount l_buy l_sell l_amount "
    "net_amount net_rate amount_rate float_values"
)
_BT_OPT = "price volume amount buyer seller"
_SF_OPT = "ann_date float_share float_ratio holder_name share_type"
_RP_OPT = "end_date exp_date vol amount high_limit low_limit"


def _dec(v: Any) -> Decimal | None:
    return v if v is None or isinstance(v, Decimal) else Decimal(str(v))


def _safe_int(v: Any) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def ts_code_candidates(symbol: str) -> list[str]:
    sym = symbol.strip().upper()
    return [sym] if "." in sym else [f"{sym}.{ex}" for ex in TS_CODE_EXCHANGES]


async def upsert_sector_moneyflow(
    db: DB,
    trade_date: date,
    dim: str,
    rows: list[dict[str, Any]],
    *,
    capture_kind: str = POLL_CAPTURE,
) -> int:
    if capture_kind not in _CAPTURE_KINDS:
        raise ValueError(f"invalid capture_kind: {capture_kind!r}")
    vals = [
        {
            "trade_date": trade_date,
            "dimension": dim,
            "board_code": r["board_code"],
            **{c: r.get(c) for c in _SM_COLS if c != "amount"},
            "amount": _dec(r.get("amount")),
            "capture_kind": capture_kind,
        }
        for r in rows
    ]
    ck = lambda ex: {  # noqa: E731
        "capture_kind": case(
            (SM.capture_kind == EOD_FULL_CAPTURE, literal(EOD_FULL_CAPTURE)), else_=ex.capture_kind
        ),
        "updated_at": func.now(),
    }
    uq = "uq_sector_moneyflow_dim_code_date"
    return await _pg.pg_upsert(db, SM, vals, constraint=uq, update_cols=_SM_COLS, extra_set=ck)


async def list_sector_moneyflow(db: DB, trade_date: date, dim: str, limit: int = 15) -> list[SM]:
    q = select(SM).where(SM.trade_date == trade_date, SM.dimension == dim)
    return await _pg.scalars_all(db, q.order_by(nullslast(desc(SM.main_net_inflow))).limit(limit))


async def list_sector_moneyflow_ranked(
    db: DB, trade_date: date, dimension: str, limit: int, *, capture_kind: str
) -> list[SM]:
    q = select(SM).where(
        SM.trade_date == trade_date, SM.dimension == dimension, SM.capture_kind == capture_kind
    )
    q = q.order_by(nullslast(desc(SM.pct_change)), SM.board_code.asc()).limit(limit)
    return await _pg.scalars_all(db, q)


async def list_sector_moneyflow_range(
    db: DB, dimension: str, start: date, end: date, capture_kind: str | None = None
) -> list[SM]:
    q = select(SM).where(SM.dimension == dimension, SM.trade_date >= start, SM.trade_date <= end)
    if capture_kind is not None:
        q = q.where(SM.capture_kind == capture_kind)
    return await _pg.scalars_all(db, q.order_by(SM.trade_date.asc(), SM.board_code.asc()))


async def sector_moneyflow_day_has_capture(
    db: DB, trade_date: date, capture_kind: str = EOD_FULL_CAPTURE
) -> bool:
    q = select(SM.id).where(SM.trade_date == trade_date, SM.capture_kind == capture_kind).limit(1)
    return (await db.execute(q)).first() is not None


async def _sm_day(db: DB, fn: Any, dim: str, cap: str | None = None) -> date | None:
    cs = (SM.dimension == dim,) + ((SM.capture_kind == cap,) if cap else ())
    return await _pg.agg_date(db, fn, SM.trade_date, *cs)


def _sm_day_fn(fn: Any, cap: str | None = None) -> Callable[..., Awaitable[date | None]]:
    async def _f(db: DB, dimension: str, *, capture_kind: str | None = cap) -> date | None:
        return await _sm_day(db, fn, dimension, capture_kind)

    return _f


list_sector_moneyflow_complete_days = partial(
    list_sector_moneyflow_range, capture_kind=EOD_FULL_CAPTURE
)
latest_sector_moneyflow_day = _sm_day_fn(func.max)
earliest_sector_moneyflow_day = _sm_day_fn(func.min)
earliest_sector_moneyflow_complete_day = _sm_day_fn(func.min, EOD_FULL_CAPTURE)


async def list_trading_days(
    db: DB, start: date, end: date, *, limit: int | None = None
) -> list[date]:
    q = select(DQ.trade_date).where(DQ.trade_date.between(start, end)).group_by(DQ.trade_date)
    q = q.order_by(DQ.trade_date)
    return await _pg.scalars_all(db, q.limit(limit) if limit is not None else q)


async def list_sector_moneyflow_trading_days(db: DB, dimension: str, *, limit: int) -> list[date]:
    q = select(SM.trade_date).where(SM.dimension == dimension).group_by(SM.trade_date)
    q = q.order_by(SM.trade_date.desc()).limit(max(limit, 0))
    return list(reversed(await _pg.scalars_all(db, q)))


async def list_concept_members_current(db: DB, start: date, end: date) -> dict[str, set[str]]:
    cm = mc.ConceptMember
    q = select(cm.board_code, cm.symbol).where(cm.last_seen_on.between(start, end))
    out: dict[str, set[str]] = {}
    for code, sym in (await db.execute(q.order_by(cm.board_code, cm.symbol))).all():
        out.setdefault(code, set()).add(sym)
    return out


async def list_concept_membership_changes(db: DB, start: date, end: date) -> list[dict[str, Any]]:
    c = mc.ConceptMemberChange
    q = select(c.observed_on, c.board_code, c.symbol, c.change_type)
    q = q.where(c.observed_on.between(start, end)).order_by(
        c.observed_on.asc(), c.board_code, c.symbol
    )
    return await _pg.mappings_all(db, q)


async def list_limit_up_facts_in_range(db: DB, start: date, end: date) -> list[dict[str, Any]]:
    f = md.MarketLimitUpStockDaily
    q = select(f.trade_date, f.symbol).where(f.trade_date.between(start, end), f.is_lu.is_(True))
    return await _pg.mappings_all(db, q.order_by(f.trade_date, f.symbol))


async def upsert_northbound(db: DB, rows: list[dict[str, Any]]) -> int:
    vs = [{**r, "source": "tushare:moneyflow_hsgt"} for r in rows]
    uq = "uq_northbound_date"
    return await _pg.pg_upsert(db, NB, vs, constraint=uq, update_cols="amount amount_kind")


async def list_northbound(db: DB, days: int) -> list[NB]:
    cut = datetime.now(ZoneInfo("Asia/Shanghai")).date() - timedelta(days=days)
    return await _pg.scalars_all(db, select(NB).where(NB.trade_date >= cut).order_by(NB.trade_date))


def _ts_up(
    m: type[Any], req: str, opt: str, ds: str, uq: str, fl: str = "", chunk: int = 0
) -> Callable[[DB, list[dict[str, Any]]], Awaitable[int]]:
    rk, ok, dd, upd = req.split(), opt.split(), "d" in fl, "u" in fl

    async def _up(db: DB, rows: list[dict[str, Any]]) -> int:
        rs = list({tuple(r[k] for k in rk): r for r in rows}.values()) if dd else rows
        s = f"tushare:{ds}"
        vs = [{**{k: r[k] for k in rk}, **{k: r.get(k) for k in ok}, "source": s} for r in rs]
        u = ok if upd else None
        return await _pg.pg_upsert(db, m, vs, constraint=uq, update_cols=u, chunk_size=chunk)

    return _up


upsert_dragon_tiger = _ts_up(
    DT, "trade_date ts_code reason", _DT_OPT, "top_list", "uq_dragon_tiger_date_code_reason", "du"
)
upsert_block_trades = _ts_up(
    BT, "trade_date ts_code", _BT_OPT, "block_trade", "uq_block_trades_dedupe"
)
upsert_share_floats = _ts_up(
    SF, "float_date ts_code", _SF_OPT, "share_float", "uq_share_floats_dedupe", "", UPSERT_CHUNK
)
upsert_repurchases = _ts_up(
    SR, "ann_date ts_code proc", _RP_OPT, "repurchase", "uq_stock_repurchases_dedupe", "du"
)
max_dragon_tiger_date = _pg.agg_date_fn(func.max, DT.trade_date)
max_block_trade_date = _pg.agg_date_fn(func.max, BT.trade_date)
list_market_moneyflow_daily = _pg.recent_fn(MM, MM.trade_date)


async def list_dragon_tiger(
    db: DB, trade_date: date, limit: int = 15, symbol: str | None = None
) -> list[DT]:
    q = select(DT).where(DT.trade_date == trade_date)
    if symbol:
        q = q.where(DT.ts_code.in_(ts_code_candidates(symbol)))
    return await _pg.scalars_all(db, q.order_by(nullslast(desc(DT.net_amount))).limit(limit))


async def list_dragon_tiger_by_symbol(db: DB, symbol: str, limit: int = 15) -> list[DT]:
    q = select(DT).where(DT.ts_code.in_(ts_code_candidates(symbol)))
    q = q.order_by(DT.trade_date.desc(), nullslast(desc(DT.net_amount))).limit(limit)
    return await _pg.scalars_all(db, q)


async def _joined(
    db: DB, m: Any, cond: Any, ocol: Any, sym: str | None, lim: int, cols: str, dc: str
) -> list[dict[str, Any]]:
    sc = func.split_part(m.ts_code, ".", 1)
    q = select(m, Stock.name).outerjoin(Stock, sc == Stock.symbol).where(cond)
    if sym:
        q = q.where(sc == sym)
    dset = frozenset(dc.split())
    rows = (await db.execute(q.order_by(nullslast(desc(ocol))).limit(lim))).all()
    return [
        {
            "ts_code": o.ts_code,
            "symbol": o.ts_code.split(".")[0],
            "name": name,
            **{
                c: (v.isoformat() if (v := getattr(o, c)) and c in dset else v)
                for c in cols.split()
            },
        }
        for o, name in rows
    ]


def _range_joined(
    m: Any, dcol: Any, cols: str, dc: str
) -> Callable[[DB, date, date, str | None, int], Awaitable[list[dict[str, Any]]]]:
    async def _fn(
        db: DB, start: date, end: date, sym: str | None, limit: int = 30
    ) -> list[dict[str, Any]]:
        return await _joined(db, m, dcol.between(start, end), dcol, sym, limit, cols, dc)

    return _fn


async def list_block_trades(
    db: DB, trade_date: date, symbol: str | None, limit: int = 15
) -> list[dict[str, Any]]:
    c = f"trade_date {_BT_OPT}"
    return await _joined(
        db, BT, BT.trade_date == trade_date, BT.amount, symbol, limit, c, "trade_date"
    )


list_share_floats = _range_joined(SF, SF.float_date, f"float_date {_SF_OPT}", "ann_date float_date")
list_repurchases = _range_joined(
    SR, SR.ann_date, "ann_date proc end_date exp_date vol amount", "ann_date end_date exp_date"
)


async def list_announcements(
    db: DB, symbol: str | None, limit: int, category: str | None = None
) -> list[ANN]:
    q = select(ANN)
    if symbol:
        q = q.where(ANN.sec_code == symbol)
    if category:
        q = q.where(ANN.category == category)
    return await _pg.scalars_all(db, q.order_by(desc(ANN.announce_time)).limit(limit))


async def upsert_market_moneyflow_daily(db: DB, rows: list[dict[str, Any]]) -> int:
    vs = [
        {
            "trade_date": r["trade_date"],
            **{c: r.get(c) for c in _MM_COLS},
            "source": r.get("source") or "em:fflow_daykline",
        }
        for r in rows
    ]
    return await _pg.pg_upsert(
        db, MM, vs, constraint="uq_market_moneyflow_date", update_cols=_MM_COLS
    )


async def upsert_intraday_snapshot(
    db: DB, trade_date: date, captured_at: datetime, rows: list[dict[str, Any]]
) -> int:
    if not rows:
        return 0
    val = dict(
        trade_date=trade_date,
        captured_at=captured_at,
        zt_count=len(rows),
        dt_count=0,
        zb_count=0,
        max_streak=max((_safe_int(r.get("streak")) for r in rows), default=0),
    )
    uq = "uq_market_sentiment_intraday_date_captured"
    return await _pg.pg_upsert(db, MSI, [val], constraint=uq)


async def list_intraday_snapshot(db: DB, trade_date: date) -> list[MSI]:
    q = select(MSI).where(MSI.trade_date == trade_date).order_by(MSI.captured_at)
    return await _pg.scalars_all(db, q)


_ENRICH_SOURCE = "eastmoney_eod"
_ENRICH_SQL = (
    "UPDATE market_limit_up_stock_daily AS f "
    "SET seal_time = v.seal_time, seal_fund = v.seal_fund, "
    "break_count = v.break_count, enrich_source = :enrich_source "
    "FROM unnest(CAST(:symbols AS varchar[]), CAST(:seal_times AS varchar[]), "
    "CAST(:seal_funds AS numeric[]), CAST(:break_counts AS integer[])) "
    "AS v(symbol, seal_time, seal_fund, break_count) "
    "WHERE f.trade_date = :trade_date AND f.symbol = v.symbol"
)
build_enrich_sql_for_audit = lambda: _ENRICH_SQL  # noqa: E731


async def enrich_limit_up_stock_daily_from_pool(
    db: DB, as_of: date, rows: list[dict[str, Any]]
) -> int:
    ps = [r for r in rows if r.get("symbol")]
    if not ps:
        return 0
    args = {
        "trade_date": as_of,
        "enrich_source": _ENRICH_SOURCE,
        "symbols": [r["symbol"] for r in ps],
        "seal_times": [r.get("seal_time") for r in ps],
        "seal_funds": [r.get("seal_fund") for r in ps],
        "break_counts": [r.get("break_count") for r in ps],
    }
    return await _pg.exec_rowcount(db, text(_ENRICH_SQL), args)
