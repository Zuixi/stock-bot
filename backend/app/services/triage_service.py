"""自选体检：批量取数（固定查询数）+ 组合（单股合并 / 排序 / ≤8）。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from typing import Literal, get_args
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.daily_basic import DailyBasicIndicator
from app.models.market_data import Announcement, DragonTigerEntry, StockPriceLimit
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.models.watchlist import UserWatchlist, UserWatchlistItem
from app.repositories import regulatory_repo
from app.services import regulatory_anomaly as ra
from app.services import triage_detectors as td
from app.services.market_day_service import resolve_latest_complete_day

MAX_SYMBOLS, WINDOW_DAYS, WINDOW_NATURAL_DAYS = 50, 65, 120
ANNOUNCEMENT_DAYS, DRAGON_TIGER_TRADING_DAYS, DRAGON_TIGER_NATURAL_DAYS = 3, 3, 7
UNLOCK_DAYS, LIMIT = 30, 8

TriageState = Literal["ok", "no_data", "no_watchlist"]
STATES: tuple[str, ...] = tuple(get_args(TriageState))
_SH = ZoneInfo("Asia/Shanghai")

_SECTOR_SQL = text("""
WITH l1_members AS (
  SELECT c1.industry_code AS l1_code, c1.industry_name AS l1_name, m.symbol
  FROM sw_industry_members m
  JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
  JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code
  JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code
), day_pct AS (
  SELECT lm.l1_code, lm.l1_name, lm.symbol, (q.close / NULLIF(q.pre_close, 0) - 1) * 100 AS pct
  FROM l1_members lm JOIN stocks s ON s.symbol = lm.symbol
  JOIN daily_quotes q ON q.stock_id = s.id AND q.trade_date = :as_of
  WHERE q.pre_close IS NOT NULL AND q.pre_close > 0
), ranked AS (
  SELECT l1_code, l1_name, avg(pct) AS pct, percent_rank() OVER (ORDER BY abs(avg(pct))) AS pr
  FROM day_pct GROUP BY l1_code, l1_name
)
SELECT d.symbol, r.l1_code, r.l1_name, r.pct, r.pr FROM ranked r
JOIN (SELECT DISTINCT l1_code, symbol FROM day_pct WHERE symbol = ANY(:symbols)) d USING (l1_code)
""")

_UNLOCK_SQL = text("""
WITH latest AS (
  SELECT DISTINCT ON (ts_code, float_date, holder_name, share_type)
    ts_code, float_date, float_share, float_ratio FROM share_floats
  WHERE float_date > :as_of AND float_date <= :window_end
    AND split_part(ts_code, '.', 1) = ANY(:symbols)
  ORDER BY ts_code, float_date, holder_name, share_type, ann_date DESC NULLS LAST
), win AS (
  SELECT split_part(ts_code, '.', 1) AS symbol, float_date,
    sum(float_share) AS float_share, sum(float_ratio) AS float_ratio FROM latest GROUP BY 1, 2
)
SELECT w.symbol, w.float_date, w.float_share, w.float_ratio, x.has_any
FROM (SELECT EXISTS (SELECT 1 FROM share_floats) AS has_any) x LEFT JOIN win w ON true
""")


@dataclass
class TriageResult:
    as_of: date
    items: list[td.TriageItem] = field(default_factory=list)
    quiet_count: int = 0
    folded: int = 0
    state: TriageState = "ok"
    unavailable: list[str] = field(default_factory=list)
    unavailable_keys: list[str] = field(default_factory=list)


def _today_sh() -> date:
    return datetime.now(_SH).date()


async def load_context(db: AsyncSession, symbols: list[str], as_of: date) -> td.TriageContext:
    """批量装载探测器输入（固定 9 条查询，与自选数无关）。"""
    codes = list(dict.fromkeys(symbols))
    ctx = td.TriageContext(as_of=as_of, names={}, symbols_order=list(codes))
    if not codes:
        return ctx
    # ① stocks
    s_q = select(Stock.id, Stock.symbol, Stock.name, Stock.market, Stock.exchange)
    id_of: dict[str, int] = {}
    for sid, sym, name, mkt, exch in (await db.execute(s_q.where(Stock.symbol.in_(codes)))).all():
        s = str(sym)
        id_of.setdefault(s, int(sid))
        ctx.names[s], ctx.boards[s], ctx.exchanges[s] = str(name), str(mkt or ""), str(exch or "")
    if not (ids := list(id_of.values())):
        ctx.unavailable.update(s.key for s in td.TRIAGE_DETECTORS)
        return ctx
    sym_of = {sid: s for s, sid in id_of.items()}
    win_start = as_of - timedelta(days=WINDOW_NATURAL_DAYS)

    # ② daily_quotes
    q = DailyQuote
    qs = select(q.stock_id, q.trade_date, q.close, q.pre_close, q.amount).where(
        q.stock_id.in_(ids), q.trade_date <= as_of, q.trade_date >= win_start
    )
    last_c: dict[int, float] = {}
    for sid, td_d, cl, pc, amt in (await db.execute(qs.order_by(q.stock_id, q.trade_date))).all():
        if cl is None or (sym := sym_of.get(int(sid))) is None:
            continue
        cf = float(cl)
        base = float(pc) if pc is not None else last_c.get(int(sid), cf)
        ctx.quotes.setdefault(sym, []).append(td.QuoteRow(td_d, cf, base, float(amt or 0)))
        last_c[int(sid)] = cf
    for sym, rs in ctx.quotes.items():
        ctx.quotes[sym] = rs[-WINDOW_DAYS:]

    # ③ stock_price_limits
    sp = StockPriceLimit
    ls = (
        select(sp.stock_id, sp.up_limit, q.high, q.close, q.pre_close)
        .join(q, (q.stock_id == sp.stock_id) & (q.trade_date == sp.trade_date))
        .where(sp.stock_id.in_(ids), sp.trade_date == as_of)
    )
    for sid, ul, hi, cl, pc in (await db.execute(ls)).all():
        if ul is not None and (sym := sym_of.get(int(sid))) is not None:
            ctx.limits[sym] = td.LimitRow(float(ul), float(hi or 0), float(cl or 0), float(pc or 0))

    # ④ announcements
    ann, cut = Announcement, datetime.combine(as_of - timedelta(days=ANNOUNCEMENT_DAYS), time.min)
    aq = select(ann.sec_code, ann.announcement_id, ann.title, ann.category, ann.announce_time)
    aq = aq.where(ann.sec_code.in_(codes), ann.announce_time >= cut).order_by(
        ann.announce_time.desc()
    )
    for sc_c, aid, title, cat, at in (await db.execute(aq)).all():
        ctx.announcements.setdefault(str(sc_c), []).append(
            td.AnnRow(str(aid), str(title or ""), str(cat or ""), at)
        )

    # ⑤ dragon_tiger_entries
    dt = DragonTigerEntry
    rec = sorted({r.trade_date for rs in ctx.quotes.values() for r in rs})[
        -DRAGON_TIGER_TRADING_DAYS:
    ]
    dcond = (
        dt.trade_date.in_(rec)
        if rec
        else dt.trade_date >= as_of - timedelta(days=DRAGON_TIGER_NATURAL_DAYS)
    )
    ds = select(dt.ts_code, dt.trade_date, dt.net_amount).where(
        or_(*(dt.ts_code.startswith(f"{c}.") for c in codes)), dcond
    )
    for tc, td_d, net in (await db.execute(ds)).all():
        if (sym := str(tc).split(".", 1)[0]) in ctx.names:
            ctx.dragon_tiger.setdefault(sym, []).append(td.DtRow(td_d, float(net or 0)))

    # ⑥ sector
    for r in (await db.execute(_SECTOR_SQL, {"as_of": as_of, "symbols": codes})).mappings().all():
        sym, code = str(r["symbol"]), str(r["l1_code"])
        ctx.sector_of[sym], ctx.sector_name[code] = code, str(r["l1_name"] or code)
        ctx.sector_pct[code], ctx.sector_rank[code] = float(r["pct"]), float(r["pr"])
    if not ctx.sector_of:
        ctx.unavailable.add("sector_move")

    # ⑦ share_floats
    up = {"as_of": as_of, "window_end": as_of + timedelta(days=UNLOCK_DAYS), "symbols": codes}
    has_any_unlock = False
    for sym, fd, fsh, frt, has_any in (await db.execute(_UNLOCK_SQL, up)).all():
        has_any_unlock = has_any_unlock or bool(has_any)
        if sym is not None:
            fs = None if fsh is None else float(fsh)
            fr = None if frt is None else float(frt)
            ctx.unlocks.setdefault(str(sym), []).append(td.UnlockRow(fd, fs, fr))
    if not has_any_unlock:
        ctx.unavailable.add("unlock_soon")

    # ⑧ index_dailies
    idx_codes = sorted({c for c, _ in ra.BENCHMARKS.values()})
    ctx.index_pct = await regulatory_repo.load_index_pct(db, idx_codes, win_start, as_of)
    if not ctx.index_pct:
        ctx.unavailable.add("regulatory_anomaly")

    # ⑨ daily_basic_indicators (turnover)
    dbi = DailyBasicIndicator
    ts = select(dbi.stock_id, dbi.trade_date, dbi.turnover_rate).where(
        dbi.stock_id.in_(ids),
        dbi.trade_date <= as_of,
        dbi.trade_date >= win_start,
        dbi.turnover_rate.is_not(None),
    )
    for sid, td_d, tr in (await db.execute(ts.order_by(dbi.stock_id, dbi.trade_date))).all():
        if tr is not None and (sym := sym_of.get(int(sid))) is not None:
            ctx.turnover.setdefault(sym, []).append(td.TurnoverRow(td_d, float(tr)))
    for sym, vals in ctx.turnover.items():
        ctx.turnover[sym] = vals[-12:]
    return ctx


def _sort_key(item: td.TriageItem) -> tuple[int, float, str]:
    return (td.SEVERITY_RANK[item.severity], -abs(item.day_pct or 0.0), item.symbol)


def compose(items: list[td.TriageItem], limit: int = LIMIT) -> tuple[list[td.TriageItem], int]:
    """单股合并 + 排序 + 折叠；返回 `(展示条目, 被折叠数)`。"""
    groups: dict[str, list[td.TriageItem]] = {}
    for item in items:
        groups.setdefault(item.symbol, []).append(item)
    merged: list[td.TriageItem] = []
    for grp in groups.values():
        grp.sort(key=_sort_key)
        pri, others = grp[0], grp[1:]
        if others:
            hl = f"{pri.headline}（另有 {len(others)} 项）"
            pri = replace(
                pri, headline=hl, facts=pri.facts + tuple(f for it in others for f in it.facts)
            )
        merged.append(pri)
    merged.sort(key=_sort_key)
    cap = max(0, limit)
    return merged[:cap], max(0, len(merged) - cap)


async def user_symbols(
    db: AsyncSession, user_id: uuid.UUID | str, watchlist_id: uuid.UUID | None = None
) -> list[str]:
    uid = user_id if isinstance(user_id, uuid.UUID) else uuid.UUID(str(user_id))
    wl, wi = UserWatchlist, UserWatchlistItem
    stmt = (
        select(wi.symbol)
        .join(wl, wl.id == wi.watchlist_id)
        .where(wl.user_id == uid)
        .order_by(wl.is_default.desc(), wi.sort_order, wi.created_at)
    )
    if watchlist_id is not None:
        stmt = stmt.where(wl.id == watchlist_id)
    return list(dict.fromkeys(str(s) for s in (await db.execute(stmt)).scalars().all()))


async def get_triage(db: AsyncSession, symbols: list[str], limit: int = LIMIT) -> TriageResult:
    codes = list(dict.fromkeys(symbols))
    if not codes:
        return TriageResult(as_of=_today_sh(), state="no_watchlist")
    if (day := await resolve_latest_complete_day(db)) is None:
        keys = sorted(s.key for s in td.TRIAGE_DETECTORS)
        return TriageResult(
            _today_sh(),
            state="no_data",
            unavailable=td.unavailable_labels(keys),
            unavailable_keys=keys,
        )
    ctx = await load_context(db, codes, day.day)
    found = [td.with_provenance(it) for it in td.run_detectors(ctx)]
    items, folded = compose(found, limit=limit)
    hit, judgeable, keys = {it.symbol for it in found}, set(ctx.quotes), sorted(ctx.unavailable)
    quiet = len({c for c in codes if c in judgeable and c not in hit})
    return TriageResult(day.day, items, quiet, folded, "ok", td.unavailable_labels(keys), keys)
