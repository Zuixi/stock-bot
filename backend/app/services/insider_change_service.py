"""Official SSE/SZSE insider (executive/director) share change ingestion -> industry_metrics."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from datetime import time as dtime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import _market_common as mc
from app.services import industry_registry as reg
from app.services import market_activity_service
from app.services._market_common import OptDate, OptFloat, OptStr, Row, Rows, kv

logger = logging.getLogger(__name__)
_CN_TZ, INSIDER_CALIBER_VERSION = mc.CN_TZ, reg.INSIDER_CALIBER_VERSION
METRIC_KEYS: tuple[str, ...] = reg.INSIDER_METRIC_KEYS
mc.assert_key_sets_match("insider_change_service", METRIC_KEYS, reg.INSIDER_METRIC_KEYS)

PUBLISH_AT = dtime(21, 0)
SSE_URL = "https://query.sse.com.cn/commonQuery.do"
SSE_SQL_ID, SSE_REFERER = "COMMON_SSE_XXPL_CXJL_SSGSGFBDQK_S", "https://www.sse.com.cn/"
SZSE_URL, SZSE_CATALOG_ID = "https://www.szse.cn/api/report/ShowReport/data", "1801_cxda"
SZSE_REFERER = "https://www.szse.cn/disclosure/supervision/change/index.html"
SSE_PAGE_SIZE, SSE_MAX_PAGES, SZSE_PAGE_SIZE, SZSE_MAX_PAGES = 100, 80, 20, 500
SSE_SHARES_TO_WAN, SZSE_SHARES_TO_WAN, INSIDER_LOOKBACK_DAYS = 1e-4, 1.0, 30
_EXCHANGE_OF_MARKET = mc.MARKET_TO_EXCHANGE
_as_day, _as_float = mc.parse_day_opt, mc.to_float


@dataclass(frozen=True)
class InsiderEvent:
    symbol: str
    market: str
    period: date
    delta_wan: float
    price: OptFloat
    published_at: datetime | None
    member: OptStr
    duty: OptStr
    reason: OptStr
    change_date: OptDate


@dataclass
class InsiderDay:
    symbol: str
    market: str
    period: date
    published_at: datetime | None
    delta_wan: float = 0.0
    buy_wan: float = 0.0
    sell_wan: float = 0.0
    amount_wan: float = 0.0
    n_events: int = 0
    events_without_price: int = 0
    members: Rows = field(default_factory=list)
    change_dates: list[str] = field(default_factory=list)


_SSE_BASE = {
    "isPagination": "true",
    "pageHelp.pageSize": str(SSE_PAGE_SIZE),
    "pageHelp.cacheSize": "1",
    "sqlId": SSE_SQL_ID,
    "COMPANY_CODE": "",
    "NAME": "",
    "BOARDTYPE": "",
}


async def fetch_sse_events(
    client: httpx.AsyncClient, day_lo: date, day_hi: date
) -> list[InsiderEvent]:
    base = {**_SSE_BASE, "BEGIN_DATE": day_lo.isoformat(), "END_DATE": day_hi.isoformat()}
    out: list[InsiderEvent] = []
    page_count = 1
    for p in range(1, SSE_MAX_PAGES + 1):
        ps = str(p)
        params = {**base, "pageHelp.pageNo": ps, "pageHelp.beginPage": ps, "pageHelp.endPage": ps}
        resp = await client.get(SSE_URL, params=params, headers={"Referer": SSE_REFERER})
        resp.raise_for_status()
        payload = resp.json()
        if p == 1:
            page_count = int(payload.get("pageHelp", {}).get("pageCount") or 1)
        for r in payload.get("result") or []:
            delta, fd, cd = (
                _as_float(r.get("CHANGE_NUM")),
                _as_day(r.get("FORM_DATE")),
                _as_day(r.get("CHANGE_DATE")),
            )
            if delta is None or (period := fd or cd) is None:
                continue
            pub = datetime.combine(fd, PUBLISH_AT, tzinfo=_CN_TZ) if fd is not None else None
            sym = str(r.get("COMPANY_CODE") or "").zfill(6)
            px, d_w = _as_float(r.get("CURRENT_AVG_PRICE")), delta * SSE_SHARES_TO_WAN
            nm, du, rsn = r.get("NAME"), r.get("DUTY"), r.get("CHANGE_REASON")
            out.append(InsiderEvent(sym, "SH", period, d_w, px, pub, nm, du, rsn, cd))
        if p >= page_count:
            return out
    raise RuntimeError(f"沪市董监高持股变动在 {day_lo}~{day_hi} 的页数超过上限 {SSE_MAX_PAGES}")


async def fetch_szse_events(
    client: httpx.AsyncClient, day_lo: date, day_hi: date
) -> list[InsiderEvent]:
    base = {
        "SHOWTYPE": "JSON",
        "CATALOGID": SZSE_CATALOG_ID,
        "TABKEY": "tab1",
        "random": "0.5",
        "txtStart": day_lo.isoformat(),
        "txtEnd": day_hi.isoformat(),
    }
    out: list[InsiderEvent] = []
    for p in range(1, SZSE_MAX_PAGES + 1):
        resp = await client.get(
            SZSE_URL, params={**base, "PAGENO": str(p)}, headers={"Referer": SZSE_REFERER}
        )
        resp.raise_for_status()
        payload = resp.json()
        rows = (payload[0] if payload else {}).get("data") or []
        for r in rows:
            delta, period = _as_float(r.get("bdgs")), _as_day(r.get("jyrq"))
            if delta is None or period is None:
                continue
            sym, px = str(r.get("zqdm") or "").zfill(6), _as_float(r.get("bdjj"))
            d_w, mem = delta * SZSE_SHARES_TO_WAN, r.get("ggxm") or r.get("gdxm")
            out.append(
                InsiderEvent(
                    sym, "SZ", period, d_w, px, None, mem, r.get("zw"), r.get("bdyy"), period
                )
            )
        if len(rows) < SZSE_PAGE_SIZE:
            return out
    raise RuntimeError(f"深市董监高持股变动在 {day_lo}~{day_hi} 的页数超过上限 {SZSE_MAX_PAGES}")


def aggregate_events(events: list[InsiderEvent]) -> list[InsiderDay]:
    buckets: dict[tuple[str, str, date], InsiderDay] = {}
    for ev in events:
        k = (ev.symbol, ev.market, ev.period)
        d = buckets.setdefault(k, InsiderDay(ev.symbol, ev.market, ev.period, ev.published_at))
        d.delta_wan += ev.delta_wan
        if ev.delta_wan >= 0:
            d.buy_wan += ev.delta_wan
        else:
            d.sell_wan += ev.delta_wan
        if ev.price is None:
            d.events_without_price += 1
        else:
            d.amount_wan += ev.delta_wan * ev.price
        d.n_events += 1
        v = (ev.member, ev.duty, ev.reason, round(ev.delta_wan, 4), ev.price)
        d.members.append(kv("member duty reason delta_wan price", v))
        if ev.change_date is not None:
            d.change_dates.append(ev.change_date.isoformat())
    return [buckets[k] for k in sorted(buckets)]


_EX_KEYS = "market n_events buy_wan sell_wan amount_wan events_without_price members change_dates"


def insider_row(day: InsiderDay, stock_id: int) -> Row:
    v1 = (day.market, day.n_events, round(day.buy_wan, 4), round(day.sell_wan, 4))
    v2 = (
        round(day.amount_wan, 4),
        day.events_without_price,
        day.members,
        sorted(set(day.change_dates)),
    )
    flag = {"disclosure_date_unavailable": True} if day.published_at is None else {}
    mv = mc.MetricValue(
        "insider_net_change_daily", round(day.delta_wan, 4), None, kv(_EX_KEYS, (*v1, *v2), **flag)
    )
    pub, cal = day.published_at, INSIDER_CALIBER_VERSION
    return mc.metric_row(
        day.period, mv, reg.INSIDER_SOURCE, "official", "万股", pub, cal, stock_id=stock_id
    )


async def ingest_insider_range(
    db: AsyncSession, day_lo: date, day_hi: date, *, client: httpx.AsyncClient | None = None
) -> dict[str, int]:
    owns, hc = client is None, client or httpx.AsyncClient(timeout=40.0, follow_redirects=True)
    try:
        events = [
            *await fetch_sse_events(hc, day_lo, day_hi),
            *await fetch_szse_events(hc, day_lo, day_hi),
        ]
    finally:
        if owns:
            await hc.aclose()
    by_ex = await mc.resolve_stock_ids_by_exchange(db, (e.symbol for e in events))
    rev = {ex: mkt for mkt, ex in _EXCHANGE_OF_MARKET.items()}
    mapping = {(rev[ex], sym): sid for (ex, sym), sid in by_ex.items() if ex in rev}
    rows, unresolved = [], 0
    for day in aggregate_events(events):
        if (sid := mapping.get((day.market, day.symbol))) is None:
            unresolved += 1
            logger.info("insider: 证券 %s(%s) 在 stocks 里解析不到 —— 跳过", day.symbol, day.market)
        else:
            rows.append(insider_row(day, sid))
    written = await market_activity_service.upsert_metric_rows(db, rows) if rows else 0
    no_pit = sum(1 for r in rows if r["published_at"] is None)
    return {
        "events": len(events),
        "rows": written,
        "unresolved_symbols": unresolved,
        "rows_without_pit": no_pit,
    }
