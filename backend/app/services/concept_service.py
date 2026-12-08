"""概念板块成分采集与只读聚合服务（东财概念板块 + 本地行情聚合）。"""

from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING, Any

from app.repositories import concept_repo, market_data_repo
from app.services import limit_up_service, market_day_service, market_service
from app.services.market_data_service import _today_sh
from app.services.universe_ingest import AnyDict, iso

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.core.redis import CacheClient

logger = logging.getLogger(__name__)
CONCEPT_LIST_CACHE_KEY = "market:concept:list:{sort}:{limit}:{offset}"
CONCEPT_BY_SYMBOL_CACHE_KEY = "market:concept:by-symbol:{symbol}"
CONCEPT_LIST_TTL = CONCEPT_BY_SYMBOL_TTL = 300
CONCEPT_FLOW_LIMIT, CONCEPT_AGG_LIMIT = 100, 1000
_FLOW_ATTRS = (
    "main_net_inflow main_net_ratio lead_stock_name lead_stock_code lead_stock_pct".split()
)


def _get_eastmoney() -> Any:
    from app.core.providers.eastmoney_client import get_eastmoney_client  # noqa: PLC0415

    return get_eastmoney_client()


async def ingest_concept_members(db: AsyncSession) -> dict[str, int]:
    em, today = _get_eastmoney(), _today_sh()
    boards = await em.fetch_concept_boards()
    if not boards:
        logger.warning("CONCEPT_INGEST board list empty; nothing ingested")
    active = await concept_repo.count_active_boards(db)
    await concept_repo.upsert_boards(db, boards, today)
    failed = partial = dropped_total = 0
    pending: list[tuple[str, list[AnyDict]]] = []
    for b in boards:
        code = str(b["board_code"])
        try:
            members = await em.fetch_concept_members(code)
        except Exception:
            failed += 1
            logger.warning(f"concept board {code} members fetch failed, skipped", exc_info=True)
            continue
        valid = [
            {"symbol": str(m["symbol"]), "stock_name": str(m["name"])}
            for m in members
            if m.get("symbol") and m.get("name")
        ]
        if dropped := len(members) - len(valid):
            dropped_total, partial = dropped_total + dropped, partial + 1
            logger.warning(f"concept board {code} has {dropped} dirty member row(s)")
            continue
        if (total := b.get("member_total")) is None:
            partial += 1
            logger.warning(f"concept board {code} member_total unknown (fetched={len(valid)})")
        elif len(valid) < total:
            partial += 1
            logger.warning(f"concept board {code} incomplete: {len(valid)} < {total}, skipped")
            continue
        pending.append((code, valid))
    symbols = [r["symbol"] for _, rows in pending for r in rows]
    stock_ids = await concept_repo.symbol_to_stock_ids(db, symbols)
    unresolved = sum(sym not in stock_ids for sym in symbols)
    added = updated = removed = 0
    for code, rows in pending:
        try:
            ba, bu, br = await concept_repo.upsert_members(db, code, rows, today)
            added, updated, removed = added + ba, updated + bu, removed + br
        except Exception:
            failed += 1
            logger.warning(f"concept board {code} members write failed, skipped", exc_info=True)
    if len(boards) < active:
        logger.warning(
            f"CONCEPT_INGEST shorter than active boards (fetched={len(boards)} < active={active})"
        )
    else:
        await concept_repo.deactivate_missing_boards(db, {str(b["board_code"]) for b in boards})
    up = added + updated
    r1 = {"boards": len(boards), "members_upserted": up, "added": added, "removed": removed}
    r2 = {"failed_boards": failed, "partial_boards": partial, "unresolved": unresolved}
    res = {**r1, **r2, "dropped_members": dropped_total}
    msg = (
        f"CONCEPT_INGEST boards={len(boards)} members={up} added={added} removed={removed} "
        f"failed={failed} partial={partial} unresolved={unresolved} dropped={dropped_total}"
    )
    logger.info(msg)
    if failed or partial or unresolved:
        logger.warning(msg)
    return res


async def _quote_day(db: AsyncSession, cache: CacheClient | None) -> date | None:
    md = await market_day_service.resolve_latest_complete_day(db, cache=cache)
    return md.day if md is not None else None


async def _enrich_board_rows(db: AsyncSession, as_of: date, items: list[AnyDict]) -> bool:
    flows = await market_data_repo.list_sector_moneyflow(db, as_of, "concept", CONCEPT_FLOW_LIMIT)
    fmap = {s.board_code: s for s in flows}
    leaders = await concept_repo.board_leaders(db, as_of, [i["board_code"] for i in items])
    for item in items:
        s = fmap.get(item["board_code"])
        fvals = {a: (getattr(s, a) if s else None) for a in _FLOW_ATTRS}
        item.update(fvals, leaders=leaders.get(item["board_code"], []))
    return bool(fmap)


async def list_boards(
    db: AsyncSession, cache: CacheClient | None, sort: str = "pct", limit: int = 50, offset: int = 0
) -> AnyDict:
    key = CONCEPT_LIST_CACHE_KEY.format(sort=sort, limit=limit, offset=offset)
    if cache is not None and (cached := await cache.get(key)):
        return cached  # type: ignore[no-any-return]
    as_of, mem_as_of = await _quote_day(db, cache), await concept_repo.latest_membership_date(db)
    total = await concept_repo.count_active_boards(db)
    degraded = "no_quotes" if as_of is None else ("no_members" if mem_as_of is None else None)
    items: list[AnyDict] = []
    flow_src: str | None = None
    if degraded is None:
        assert as_of is not None
        items = await concept_repo.aggregate_boards(db, as_of, limit, offset)
        flow_src = "em_clist" if await _enrich_board_rows(db, as_of, items) else None
        if sort == "inflow":
            items.sort(
                key=lambda x: (
                    x["main_net_inflow"] is None,
                    -(x["main_net_inflow"] or 0.0),
                    x["board_code"],
                )
            )
    b1: AnyDict = {
        "as_of": iso(as_of),
        "membership_as_of": iso(mem_as_of),
        "price_source": "local_agg",
    }
    body: AnyDict = {
        **b1,
        "flow_source": flow_src,
        "total": total,
        "degraded_reason": degraded,
        "items": items,
    }
    if cache is not None and items:
        await cache.set(key, body, ttl=CONCEPT_LIST_TTL)
    return body


def _stock_streak(stock: AnyDict) -> int | None:
    return int(v) if (v := stock.get("streak")) is not None else None


def _filter_echelons(echelons: list[AnyDict], member_symbols: set[str]) -> list[AnyDict]:
    return [
        {**e, "stocks": sts}
        for e in echelons
        if (sts := [s for s in e.get("stocks", []) if str(s.get("symbol")) in member_symbols])
    ]


def _ladder_kpis(echelons: list[AnyDict]) -> AnyDict:
    rows = [s for e in echelons for s in e.get("stocks", [])]
    if not rows:
        return {"zt_count": 0, "max_streak": 0, "leader_symbol": None, "leader_name": None}
    leader, max_st = rows[0], 0
    for s in rows:
        if (st := _stock_streak(s)) is not None and st > max_st:
            max_st, leader = st, s
    k1 = {"zt_count": len(rows), "max_streak": max_st}
    return {**k1, "leader_symbol": str(leader.get("symbol")), "leader_name": leader.get("name")}


async def get_board_detail(
    db: AsyncSession, board_code: str, cache: CacheClient | None
) -> AnyDict | None:
    if (board_meta := await concept_repo.find_board(db, board_code)) is None:
        return None
    members = await concept_repo.list_member_symbols(db, board_code)
    mem_syms = {s for s, _ in members}
    mem_as_of = await concept_repo.board_membership_date(db, board_code)
    as_of = await _quote_day(db, cache)
    row: AnyDict | None = None
    if as_of is not None and members:
        agg = await concept_repo.aggregate_boards(db, as_of, CONCEPT_AGG_LIMIT, 0)
        row = next((r for r in agg if r["board_code"] == board_code), None)
    if row is None:
        res_ids = await concept_repo.symbol_to_stock_ids(db, sorted(mem_syms))
        zeros = dict.fromkeys(("priced_count", "up_count", "flat_count", "down_count"), 0)
        r1 = {
            "board_code": board_code,
            "board_name": board_meta["board_name"],
            "member_count": len(members),
        }
        row = {**r1, "unresolved_count": len(members) - len(res_ids), **zeros, "avg_pct": None}
    if as_of is not None:
        await _enrich_board_rows(db, as_of, [row])
    snap: AnyDict = await limit_up_service.get_snapshot(cache)
    echelons = _filter_echelons(snap.get("echelons") or [], mem_syms)
    sr = snap.get("degraded_reason")
    degraded = (
        "no_members" if not members else (str(sr) if sr and sr != "no_limit_up_rows" else None)
    )
    unres = int(row["unresolved_count"])
    b1: AnyDict = {"as_of": iso(as_of), "membership_as_of": iso(mem_as_of), "source": "em_clist"}
    b2: AnyDict = {"degraded_reason": degraded, "board": row, "kpis": _ladder_kpis(echelons)}
    return {
        **b1,
        **b2,
        "echelons": echelons,
        "unresolved_count": unres,
        "stock_count": int(row["member_count"]) - unres,
    }


async def get_board_stocks(db: AsyncSession, board_code: str) -> list[AnyDict]:
    members = await concept_repo.list_member_symbols(db, board_code)
    rows = await market_service.get_stocks_enriched_by_symbols(db, [s for s, _ in members])
    items = [r.model_dump() for r in rows]
    items.sort(
        key=lambda r: (
            r.get("change_percent") is None,
            -float(r.get("change_percent") or 0.0),
            str(r["symbol"]),
        )
    )
    return items


async def get_concepts_by_symbol(
    db: AsyncSession, symbol: str, cache: CacheClient | None
) -> AnyDict:
    key = CONCEPT_BY_SYMBOL_CACHE_KEY.format(symbol=symbol)
    if cache is not None and (cached := await cache.get(key)):
        return cached  # type: ignore[no-any-return]
    as_of, mem_as_of = await _quote_day(db, cache), await concept_repo.latest_membership_date(db)
    codes = await concept_repo.list_symbol_board_codes(db, symbol)
    items: list[AnyDict] = []
    if codes and as_of is not None:
        rows = await concept_repo.aggregate_boards_for_codes(db, as_of, codes)
        items = [
            {
                "board_code": r["board_code"],
                "board_name": r["board_name"],
                "pct_change": r["avg_pct"],
            }
            for r in rows
        ]
        items.sort(
            key=lambda i: (i["pct_change"] is None, -float(i["pct_change"] or 0.0), i["board_code"])
        )
    body: AnyDict = {"as_of": iso(as_of), "membership_as_of": iso(mem_as_of), "items": items}
    if cache is not None and items:
        await cache.set(key, body, ttl=CONCEPT_BY_SYMBOL_TTL)
    return body
