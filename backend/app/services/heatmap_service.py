"""Market heatmap (S1.5) batch treemap & group metadata read service."""

from __future__ import annotations

from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import CacheClient
from app.schemas.heatmap import HeatmapGroup, HeatmapTreemapOut
from app.services import market_day_service
from app.services._market_common import OptDate, Row, Rows, mappings

_CACHE_TTL = 300
_CACHE_KEY = "market:heatmap:treemap:{day}"
_CONCEPT_BOARDS_CACHE_KEY = "market:heatmap:concept-boards"
ROW_KEYS = tuple("symbol name pct_chg amount total_mv sw_l1_code concept_code".split())

_TREEMAP_SQL = text(
    "WITH day_stocks AS (SELECT q.stock_id, s.symbol, s.name, q.pct_chg, q.amount "
    "FROM daily_quotes q JOIN stocks s ON s.id = q.stock_id "
    "WHERE q.trade_date = :day AND q.pct_chg IS NOT NULL) "
    "SELECT d.stock_id, d.symbol, d.name, d.pct_chg, d.amount, "
    "COALESCE(b.total_mv, lb.total_mv) AS total_mv, l1.l1_code AS sw_l1_code, "
    "cb.board_code AS concept_code FROM day_stocks d "
    "LEFT JOIN daily_basic_indicators b ON b.stock_id = d.stock_id AND b.trade_date = :day "
    "LEFT JOIN LATERAL (SELECT bb.total_mv FROM daily_basic_indicators bb "
    "WHERE bb.stock_id = d.stock_id AND bb.trade_date < :day "
    "ORDER BY bb.trade_date DESC LIMIT 1) lb ON true "
    "LEFT JOIN LATERAL (SELECT c1.industry_code AS l1_code FROM sw_industry_members m "
    "JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3 "
    "JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2 "
    "JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code AND c1.level = 1 "
    "WHERE m.symbol = d.symbol ORDER BY c1.industry_code LIMIT 1) l1 ON true "
    "LEFT JOIN (SELECT symbol, min(board_code) AS board_code "
    "FROM concept_members GROUP BY symbol) cb ON cb.symbol = d.symbol ORDER BY d.stock_id"
)
_CONCEPT_BOARDS_SQL = text(
    "SELECT board_code, board_name FROM concept_boards WHERE is_active ORDER BY board_code"
)
_SW_L1_NAMES_SQL = text(
    "SELECT industry_code, industry_name FROM sw_industry_classes "
    "WHERE level = 1 ORDER BY industry_code"
)


async def _fetch_rows(db: AsyncSession, day: date) -> Rows:
    return await mappings(db, _TREEMAP_SQL, {"day": day})


def row_to_item(row: Row) -> Row:
    flts = {
        k: None if (v := row.get(k)) is None else float(v)
        for k in ("pct_chg", "amount", "total_mv")
    }
    return {
        "symbol": str(row["symbol"]),
        "name": row.get("name"),
        **flts,
        "sw_l1_code": row.get("sw_l1_code"),
        "concept_code": row.get("concept_code"),
    }


def rows_to_items(rows: Rows) -> Rows:
    return [row_to_item(r) for r in rows]


async def get_treemap(
    db: AsyncSession, cache: CacheClient | None, day: OptDate = None
) -> HeatmapTreemapOut | None:
    md = await market_day_service.resolve_latest_complete_day(db, cache=cache)
    if md is None:
        if day is not None:
            return None
        return HeatmapTreemapOut(
            as_of=None,
            as_of_quality="partial",
            count=0,
            amount_unit="千元",
            mv_unit="万元",
            items=[],
        )
    if day is not None and day > md.day:
        return None
    target = day if day is not None else md.day
    ck = _CACHE_KEY.format(day=target.isoformat())
    if cache and isinstance(c := await cache.get(ck), dict) and isinstance(c.get("items"), list):
        c.setdefault("as_of_quality", "partial")
        return HeatmapTreemapOut.model_validate(c)
    rows = await _fetch_rows(db, target)
    if day is not None and not rows:
        return None
    items, qual = rows_to_items(rows), (md.quality if target == md.day else "complete")
    out = HeatmapTreemapOut(
        as_of=target,
        as_of_quality=qual,
        count=len(items),
        amount_unit="千元",
        mv_unit="万元",
        items=items,
    )
    if cache and items:
        await cache.set(ck, out.model_dump(mode="json"), _CACHE_TTL)
    return out


async def _fetch_concept_boards(db: AsyncSession) -> Rows:
    return await mappings(db, _CONCEPT_BOARDS_SQL)


async def _cached_pair_list(
    cache: CacheClient | None, ck: str, out_k: str, rows: Rows | None, src_k: str, src_n: str
) -> list[dict[str, str]] | None:
    if rows is None:
        if cache and isinstance(c := await cache.get(ck), list):
            return [
                {out_k: str(v[out_k]), "name": str(v["name"])}
                for v in c
                if isinstance(v, dict) and out_k in v and "name" in v
            ]
        return None
    out = [{out_k: str(r[src_k]), "name": str(r[src_n])} for r in rows if r.get(src_k) is not None]
    if cache and out:
        await cache.set(ck, out, _CACHE_TTL)
    return out


async def list_concept_boards(db: AsyncSession, cache: CacheClient | None) -> list[dict[str, str]]:
    if (
        hit := await _cached_pair_list(cache, _CONCEPT_BOARDS_CACHE_KEY, "boardCode", None, "", "")
    ) is not None:
        return hit
    res = await _cached_pair_list(
        cache,
        _CONCEPT_BOARDS_CACHE_KEY,
        "boardCode",
        await _fetch_concept_boards(db),
        "board_code",
        "board_name",
    )
    return res or []


async def list_sw_l1(db: AsyncSession, cache: CacheClient | None) -> list[dict[str, str]]:
    ck = "market:heatmap:sw-l1"
    if (hit := await _cached_pair_list(cache, ck, "code", None, "", "")) is not None:
        return hit
    res = await _cached_pair_list(
        cache, ck, "code", await mappings(db, _SW_L1_NAMES_SQL), "industry_code", "industry_name"
    )
    return res or []


def build_heatmap_groups(
    items: Rows, *, group: str, code_to_name: dict[str, str] | None = None
) -> list[HeatmapGroup]:
    kf = {"sw_l1": "sw_l1_code", "concept": "concept_code"}.get(group)
    if kf is None:
        lbl = "自选" if group == "watchlist" else "全市场"
        return [HeatmapGroup(code="", name=lbl, count=len(items))] if items else []
    names = code_to_name or {}
    g: dict[str, int] = {}
    for it in items:
        code = str(it.get(kf) or "")
        g[code] = g.get(code, 0) + 1
    return [HeatmapGroup(code=c, name=names.get(c, ""), count=n) for c, n in g.items()]
