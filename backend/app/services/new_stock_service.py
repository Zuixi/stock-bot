"""次新股板块读路径：东财概念 BK0501 成分 × 本地行情 × 涨停梯队快照。"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any

from app.repositories import concept_repo
from app.services import limit_up_service, market_service
from app.services.universe_ingest import AnyDict, iso, pick_keys

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.core.redis import CacheClient

NEW_STOCK_BOARD_CODE, NEW_STOCK_BOARD_NAME = "BK0501", "次新股"
NEW_STOCK_CACHE_KEY, NEW_STOCK_TTL = "market:concept:new-stocks", 300
_COPY_KEYS = "name exchange list_date turnover_rate circ_mv amount"


def _streak_map(echelons: list[AnyDict]) -> dict[str, int]:
    return {
        str(s["symbol"]): int(st)
        for e in echelons
        for s in e.get("stocks", [])
        if (st := s.get("streak"))
    }


def _build_items(
    rows: list[AnyDict], streaks: dict[str, int], daily_pct_chg: dict[int, float | None]
) -> list[AnyDict]:
    out: list[AnyDict] = []
    for row in rows:
        sym, sid = str(row["symbol"]), row.get("id")
        st, pct = streaks.get(sym), daily_pct_chg.get(int(sid)) if sid is not None else None
        extra = {"symbol": sym, "pct_chg": pct, "close": row.get("latest_price"), "streak": st}
        out.append({**pick_keys(row, _COPY_KEYS), **extra, "is_lu": st is not None and st >= 1})
    return out


def build_kpis(items: list[AnyDict], stats: dict[str, AnyDict]) -> AnyDict:
    up = flat = down = unpriced = limit_up = unbroken = above = 0
    pcts: list[float] = []
    for item in items:
        stat = stats.get(str(item["symbol"]), {})
        fo, cl = stat.get("first_open"), item.get("close")
        item["listed_trade_days"] = int(stat.get("listed_trade_days") or 0)
        item["never_broken"] = stat.get("never_broken")
        item["first_open"] = fo
        item["above_first_open"] = cl >= fo if (cl is not None and fo is not None) else None
        if (pct := item.get("pct_chg")) is None:
            unpriced += 1
        else:
            pcts.append(float(pct))
            up, down, flat = up + (pct > 0), down + (pct < 0), flat + (pct == 0)
        limit_up += int(bool(item.get("is_lu")))
        unbroken += int(item["never_broken"] is True)
        above += int(item["above_first_open"] is True)
    k1 = {"up_count": up, "flat_count": flat, "down_count": down, "unpriced_count": unpriced}
    k2 = {"limit_up_count": limit_up, "unbroken_count": unbroken, "above_first_open_count": above}
    return {**k1, **k2, "avg_pct": (sum(pcts) / len(pcts)) if pcts else None}


def _degraded_reason(has_members: bool, snapshot_reason: Any) -> str | None:
    if not has_members:
        return "no_members"
    sr = snapshot_reason
    return str(sr) if sr and sr != "no_limit_up_rows" else None


async def get_new_stock_board(db: AsyncSession, cache: CacheClient | None) -> AnyDict:
    if cache is not None and (cached := await cache.get(NEW_STOCK_CACHE_KEY)):
        return cached  # type: ignore[no-any-return]
    code = NEW_STOCK_BOARD_CODE
    members = await concept_repo.list_member_symbols(db, code)
    stats = await concept_repo.member_history_stats(db, code)
    meta = await concept_repo.find_board(db, code)
    mem_as_of = await concept_repo.board_membership_date(db, code)
    symbols = [s for s, _ in members]
    enriched = await market_service.get_stocks_enriched_by_symbols(db, symbols)
    snap = await limit_up_service.get_snapshot(cache)
    raw = snap.get("as_of")
    as_of = raw if (raw is None or isinstance(raw, date)) else date.fromisoformat(str(raw))
    agg = await concept_repo.aggregate_boards_for_codes(db, as_of, [code]) if as_of else []
    if agg:
        unres = int(agg[0]["unresolved_count"])
    else:
        unres = len(members) - len(await concept_repo.symbol_to_stock_ids(db, symbols))
    ids = [r.id for r in enriched]
    daily_pct = await concept_repo.daily_pct_chg_by_stock_ids(db, as_of, ids) if as_of else {}
    streaks = _streak_map(snap.get("echelons") or [])
    items = _build_items([r.model_dump() for r in enriched], streaks, daily_pct)
    kpis = build_kpis(items, stats)
    items.sort(
        key=lambda i: (i.get("pct_chg") is None, -float(i.get("pct_chg") or 0.0), str(i["symbol"]))
    )
    deg = _degraded_reason(bool(members), snap.get("degraded_reason"))
    bname = meta["board_name"] if meta else NEW_STOCK_BOARD_NAME
    b1: AnyDict = {"as_of": iso(as_of), "membership_as_of": iso(mem_as_of), "board_code": code}
    b2: AnyDict = {"board_name": bname, "source": "em_clist", "degraded_reason": deg}
    body: AnyDict = {**b1, **b2, "unresolved_count": unres, "kpis": kpis, "items": items}
    if cache is not None and items and not deg:
        await cache.set(NEW_STOCK_CACHE_KEY, body, ttl=NEW_STOCK_TTL)
    return body
