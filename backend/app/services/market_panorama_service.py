"""A-share market panorama read service (breadth, industry structure, EOD flows)."""

from __future__ import annotations

from typing import Any

from app.core.database import async_session_factory
from app.repositories import panorama_repo
from app.services import market_day_service
from app.services._market_common import (
    Cache,
    OptDate,
    OptFloat,
    Row,
    Rows,
    kv,
    pick_attrs,
    window_meta,
)

PANORAMA_TTL, PANORAMA_CACHE_PREFIX = 120, "market:panorama"
STRUCTURE_LABEL = {
    "broad_rally": "普涨",
    "structured": "结构",
    "broad_decline": "普跌",
    "concentration": "抱团",
}
STRUCTURE_TONE = {
    "broad_rally": "hot",
    "structured": "neutral",
    "broad_decline": "cold",
    "concentration": "extreme",
}
_BREADTH_ATTRS = (
    "trade_date up_count down_count flat_count limit_up_count limit_down_count median_pct mean_pct"
).split()
_IND_ATTRS = (
    "industry_code industry_name pct_chg up_count down_count "
    "flat_count limit_up_count breadth attribution"
).split()
_STRUCT_KEYS = "trade_date up_ratio top3_share hhi dispersion state label tone"
_PAN_KEYS = (
    "as_of expected_as_of as_of_quality stale lag_days window "
    "breadth buckets industries structure flows freshness"
)


def structure_state(*, up_ratio: OptFloat, top3_share: OptFloat, median_pct: OptFloat) -> str:
    if up_ratio is None or top3_share is None:
        return "structured"
    if up_ratio >= 0.6 and top3_share < 0.35 and (median_pct or 0) > 0:
        return "broad_rally"
    if up_ratio <= 0.4 and top3_share < 0.35 and (median_pct or 0) < 0:
        return "broad_decline"
    return "concentration" if top3_share >= 0.45 else "structured"


def _flow_item(r: Any) -> Row:
    inf = float(r.main_net_inflow) if r.main_net_inflow is not None else None
    amt = float(r.amount) if r.amount is not None else None
    nr = None if inf is None or not amt else round(inf / amt, 6)
    v = (r.board_code, r.board_name, r.pct_change, inf, nr)
    return kv("board_code board_name pct_change main_net_inflow net_ratio", v)


def build_panorama_payload(
    *,
    breadth_rows: list[Any],
    bucket_rows: list[Any],
    structure_rows: list[Any],
    industry_rows: list[Any],
    flow_rows: list[Any],
    flow_as_of: OptDate,
    flow_available_from: OptDate,
    expected_as_of: OptDate,
    quality: str,
    days: int,
) -> Row:
    breadth: Rows = []
    for r in breadth_rows:
        tot = r.up_count + r.down_count + r.flat_count
        amt = float(r.amount) if r.amount is not None else None
        ur = round(r.up_count / tot, 6) if tot > 0 else None
        breadth.append(pick_attrs(r, _BREADTH_ATTRS, amount=amt, up_ratio=ur))
    s_by = {r.trade_date: r for r in structure_rows}
    struct_s: Rows = []
    for p in breadth:
        sr = s_by.get(p["trade_date"])
        top3 = None if sr is None or sr.top3_share is None else float(sr.top3_share)
        hhi = None if sr is None or sr.hhi is None else float(sr.hhi)
        disp = None if sr is None or sr.dispersion is None else float(sr.dispersion)
        st = structure_state(up_ratio=p["up_ratio"], top3_share=top3, median_pct=p["median_pct"])
        v = (
            p["trade_date"],
            p["up_ratio"],
            top3,
            hhi,
            disp,
            st,
            STRUCTURE_LABEL[st],
            STRUCTURE_TONE[st],
        )
        struct_s.append(kv(_STRUCT_KEYS, v))

    latest_inds: Rows = []
    if breadth:
        last_d, prev_d = (
            breadth[-1]["trade_date"],
            (breadth[-2]["trade_date"] if len(breadth) > 1 else None),
        )
        kf = lambda r: (-(r.pct_chg or 0), r.industry_code)  # noqa: E731
        prev_ord = sorted(
            (r for r in industry_rows if r.trade_date == prev_d and r.pct_chg is not None), key=kf
        )
        prev_r = {r.industry_code: i + 1 for i, r in enumerate(prev_ord)}
        ranked = sorted(
            (r for r in industry_rows if r.trade_date == last_d and r.pct_chg is not None), key=kf
        )
        for rank, r in enumerate(ranked, 1):
            amt = float(r.amount) if r.amount is not None else None
            rd = None if (pr := prev_r.get(r.industry_code)) is None else pr - rank
            latest_inds.append(pick_attrs(r, _IND_ATTRS, amount=amt, rank=rank, rank_delta=rd))

    ordered_f = [r for r in flow_rows if r.main_net_inflow is not None] if flow_as_of else []
    as_of = breadth[-1]["trade_date"] if breadth else None
    stale = None if as_of is None or expected_as_of is None else as_of < expected_as_of
    lag = None if as_of is None or expected_as_of is None else (expected_as_of - as_of).days
    win = window_meta(days, breadth[0]["trade_date"] if breadth else None, as_of, len(breadth))
    br_d = {
        "latest": breadth[-1] if breadth else None,
        "previous": breadth[-2] if len(breadth) > 1 else None,
        "series": breadth,
    }
    bkts = [{"bucket": r.bucket, "count": r.count} for r in bucket_rows]
    st_d = {"current": struct_s[-1] if struct_s else None, "series": struct_s}
    top_in = [_flow_item(r) for r in ordered_f[:3]]
    top_out = [_flow_item(r) for r in list(reversed(ordered_f))[:3]]
    fv = (flow_as_of, flow_available_from, top_in, top_out)
    flows = None if flow_as_of is None else kv("as_of available_from top_in top_out", fv)
    fr_v = (as_of, as_of if latest_inds else None, flow_as_of, flow_available_from)
    fresh = kv("breadth_as_of industry_as_of flow_as_of flow_available_from", fr_v)
    p1 = (as_of, expected_as_of, quality, stale, lag, win)
    p2 = (br_d, bkts, latest_inds, st_d, flows, fresh)
    return kv(_PAN_KEYS, (*p1, *p2))


async def get_panorama(cache: Cache, days: int = 60) -> Row:
    key = f"{PANORAMA_CACHE_PREFIX}:{days}"
    if cache is not None and (hit := await cache.get(key)):
        return dict(hit)
    async with async_session_factory() as db:
        b_rows = await panorama_repo.list_breadth_days(db, days)
        latest = b_rows[-1].trade_date if b_rows else None
        bkt_rows = await panorama_repo.list_buckets(db, latest) if latest else []
        s_rows = await panorama_repo.list_structure_days(db, days)
        i_rows = await panorama_repo.list_recent_industries(db, 2)
        f_day = await panorama_repo.latest_eod_flow_day(db, "industry")
        f_from = await panorama_repo.earliest_eod_flow_day(db, "industry")
        f_rows = await panorama_repo.list_eod_flow_rows(db, f_day, "industry") if f_day else []
        mkt = await market_day_service.resolve_latest_complete_day(db)
    kw: Row = dict(
        breadth_rows=b_rows,
        bucket_rows=bkt_rows,
        structure_rows=s_rows,
        industry_rows=i_rows,
        flow_rows=f_rows,
        flow_as_of=f_day,
        flow_available_from=f_from,
        expected_as_of=mkt.day if mkt else None,
        quality=mkt.quality if mkt else "partial",
        days=days,
    )
    payload = build_panorama_payload(**kw)
    if cache is not None and payload["window"]["samples"]:
        await cache.set(key, payload, ttl=PANORAMA_TTL)
    return payload
