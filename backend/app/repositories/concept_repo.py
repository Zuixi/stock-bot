"""Concept board and member repository: membership diff, local agg, new-stock stats."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, cast

from sqlalchemy import Boolean, Integer, String, bindparam, delete, func, select, text, update

from app.models.concept import ConceptBoard, ConceptMember, ConceptMemberChange
from app.repositories import _pg

DB = _pg.DB
CB, CM, CMC = ConceptBoard, ConceptMember, ConceptMemberChange
_AGG_INT_COLS = "member_count unresolved_count priced_count up_count flat_count down_count".split()
latest_membership_date = _pg.agg_date_fn(func.max, CM.last_seen_on)


@dataclass(frozen=True)
class MemberDiff:
    added: list[dict[str, str]]
    removed: list[str]
    kept: list[str]
    degraded: bool = False


def diff_members(existing: dict[str, str], seen: dict[str, str], today: date) -> MemberDiff:
    added = [{"symbol": s, "stock_name": n} for s, n in sorted(seen.items()) if s not in existing]
    return MemberDiff(
        added=added,
        removed=sorted(s for s in existing if s not in seen),
        kept=sorted(s for s in seen if s in existing),
        degraded=not seen,
    )


async def upsert_boards(db: DB, rows: list[dict[str, Any]], today: date) -> int:
    vals = [
        {
            "board_code": r["board_code"],
            "board_name": r["board_name"],
            "source": r.get("source") or "em_clist",
            "member_count": r.get("member_total"),
        }
        for r in {r["board_code"]: r for r in rows}.values()
    ]
    ex = {"last_seen_at": func.now(), "is_active": True}
    uq, uc = "uq_concept_boards_code", "board_name member_count"
    return await _pg.pg_upsert(db, CB, vals, constraint=uq, update_cols=uc, extra_set=ex)


async def deactivate_missing_boards(db: DB, codes: set[str]) -> int:
    if not codes:
        return 0
    q = (
        update(CB)
        .where(CB.is_active.is_(True), CB.board_code.not_in(codes))
        .values(is_active=False)
    )
    return await _pg.exec_rowcount(db, q)


async def list_member_symbols(db: DB, board_code: str) -> list[tuple[str, str]]:
    q = select(CM.symbol, CM.stock_name).where(CM.board_code == board_code).order_by(CM.symbol)
    return [(s, n) for s, n in (await db.execute(q)).all()]


async def symbol_to_stock_ids(db: DB, symbols: list[str]) -> dict[str, int]:
    if not symbols:
        return {}
    sql = text("SELECT symbol, id FROM stocks WHERE symbol = ANY(:symbols) ORDER BY id")
    ids: dict[str, int] = {}
    for sym, sid in (await db.execute(sql, {"symbols": sorted(set(symbols))})).all():
        ids.setdefault(sym, int(sid))
    return ids


async def record_changes(db: DB, observed_on: date, changes: list[dict[str, Any]]) -> int:
    dedup = {(c["board_code"], c["symbol"], c["change_type"]): c for c in changes}.values()
    vals = [
        {
            "observed_on": observed_on,
            "stock_name": c.get("stock_name"),
            **{k: c[k] for k in ("board_code", "symbol", "change_type")},
        }
        for c in dedup
    ]
    return await _pg.pg_upsert(db, CMC, vals, constraint="uq_concept_change_row")


def _kept_update_sql(count: int) -> str:
    tpl = "(CAST(:s{i} AS varchar), CAST(:n{i} AS varchar), CAST(:d{i} AS integer))"
    vals = ", ".join(tpl.format(i=i) for i in range(count))
    return (
        "UPDATE concept_members cm SET last_seen_on = :today, stock_name = v.stock_name, "
        f"stock_id = v.stock_id FROM (VALUES {vals}) AS v(symbol, stock_name, stock_id) "
        "WHERE cm.board_code = :board_code AND cm.symbol = v.symbol"
    )


async def upsert_members(
    db: DB, board_code: str, rows: list[dict[str, Any]], today: date
) -> tuple[int, int, int]:
    seen = {
        str(r["symbol"]): str(n)
        for r in rows
        if r.get("symbol") and (n := r.get("stock_name") or r.get("name"))
    }
    existing = dict(await list_member_symbols(db, board_code))
    plan = diff_members(existing, seen, today)
    if plan.degraded:
        return (0, 0, 0)
    ids = await symbol_to_stock_ids(db, list(seen))
    add_vals = [
        {
            "board_code": board_code,
            "symbol": it["symbol"],
            "stock_name": it["stock_name"],
            "stock_id": ids.get(it["symbol"]),
            "first_seen_on": today,
            "last_seen_on": today,
        }
        for it in plan.added
    ]
    uq = "uq_concept_member_board_symbol"
    added = await _pg.pg_upsert(db, CM, add_vals, constraint=uq, flush=False)
    dq = delete(CM).where(CM.board_code == board_code, CM.symbol.in_(plan.removed))
    removed = await _pg.exec_rowcount(db, dq, flush=False) if plan.removed else 0
    updated = 0
    if plan.kept:
        p: dict[str, Any] = {"today": today, "board_code": board_code}
        for i, s in enumerate(plan.kept):
            p[f"s{i}"], p[f"n{i}"], p[f"d{i}"] = s, seen[s], ids.get(s)
        updated = await _pg.exec_rowcount(
            db, text(_kept_update_sql(len(plan.kept))), p, flush=False
        )
    ch = [{"board_code": board_code, **it, "change_type": "add"} for it in plan.added] + [
        {"board_code": board_code, "symbol": s, "stock_name": existing[s], "change_type": "remove"}
        for s in plan.removed
    ]
    await record_changes(db, today, ch)
    await db.flush()
    return (added, updated, removed)


_AGG_BOARD_FILTER = "AND (:all_boards OR b.board_code IN :board_codes)"
_AGG_SQL = (
    "WITH px AS (SELECT stock_id, pct_chg FROM daily_quotes WHERE trade_date = :as_of) "
    "SELECT b.board_code, b.board_name, count(*) AS member_count, "
    "count(*) FILTER (WHERE cm.stock_id IS NULL) AS unresolved_count, "
    "count(px.pct_chg) AS priced_count, "
    "count(*) FILTER (WHERE px.pct_chg > 0) AS up_count, "
    "count(*) FILTER (WHERE px.pct_chg = 0) AS flat_count, "
    "count(*) FILTER (WHERE px.pct_chg < 0) AS down_count, avg(px.pct_chg) AS avg_pct "
    "FROM concept_boards b JOIN concept_members cm ON cm.board_code = b.board_code "
    "LEFT JOIN px ON px.stock_id = cm.stock_id WHERE b.is_active\n"
    f"  {_AGG_BOARD_FILTER}\n"
    "GROUP BY b.board_code, b.board_name "
    "ORDER BY avg_pct DESC NULLS LAST, b.board_code ASC LIMIT :limit OFFSET :offset"
)
_AGG_STMT = text(_AGG_SQL).bindparams(
    bindparam("board_codes", expanding=True, type_=String), bindparam("all_boards", type_=Boolean)
)


def aggregate_params(
    as_of: date, limit: int, offset: int, board_codes: list[str] | None
) -> dict[str, Any]:
    return dict(
        as_of=as_of,
        limit=limit,
        offset=offset,
        board_codes=list(board_codes) if board_codes is not None else [],
        all_boards=board_codes is None,
    )


build_aggregate_sql_for_explain = lambda: _AGG_SQL.replace(f"\n  {_AGG_BOARD_FILTER}\n", "\n")  # noqa: E731


def _agg_row_dict(r: Any) -> dict[str, Any]:
    return {
        "board_code": r["board_code"],
        "board_name": r["board_name"],
        **{k: int(r[k]) for k in _AGG_INT_COLS},
        "avg_pct": float(r["avg_pct"]) if r["avg_pct"] is not None else None,
    }


async def aggregate_boards(db: DB, as_of: date, limit: int, offset: int) -> list[dict[str, Any]]:
    rows = await _pg.mappings_all(db, _AGG_STMT, aggregate_params(as_of, limit, offset, None))
    return [_agg_row_dict(r) for r in rows]


async def aggregate_boards_for_codes(
    db: DB, as_of: date, board_codes: list[str]
) -> list[dict[str, Any]]:
    if not board_codes:
        return []
    rows = await _pg.mappings_all(
        db, _AGG_STMT, aggregate_params(as_of, len(board_codes), 0, board_codes)
    )
    return [_agg_row_dict(r) for r in rows]


async def count_active_boards(db: DB) -> int:
    q = text("SELECT count(*) FROM concept_boards WHERE is_active")
    return int((await db.execute(q)).scalar_one())


_LEADERS_SQL = (
    "WITH ranked AS (SELECT cm.board_code, cm.symbol, cm.stock_name, q.pct_chg, "
    "row_number() OVER (PARTITION BY cm.board_code "
    "ORDER BY q.pct_chg DESC NULLS LAST, cm.symbol ASC) AS rn FROM concept_members cm "
    "LEFT JOIN daily_quotes q ON q.stock_id = cm.stock_id AND q.trade_date = :as_of "
    "WHERE cm.board_code = ANY(:codes)) SELECT board_code, symbol, stock_name, pct_chg "
    "FROM ranked WHERE rn <= 2 ORDER BY board_code, rn"
)


async def board_leaders(
    db: DB, as_of: date, board_codes: list[str]
) -> dict[str, list[dict[str, Any]]]:
    if not board_codes:
        return {}
    out: dict[str, list[dict[str, Any]]] = {}
    p = {"as_of": as_of, "codes": list(board_codes)}
    for r in await _pg.mappings_all(db, text(_LEADERS_SQL), p):
        pct = float(r["pct_chg"]) if r["pct_chg"] is not None else None
        row = {"symbol": str(r["symbol"]), "name": str(r["stock_name"]), "change_percent": pct}
        out.setdefault(str(r["board_code"]), []).append(row)
    return out


_HISTORY_SQL = (
    "WITH h AS (SELECT cm.stock_id, cm.symbol, q.trade_date, q.open, "
    "(l.up_limit IS NOT NULL AND q.close >= l.up_limit - 0.005) AS is_lu, "
    "(l.up_limit IS NULL) AS limits_missing, "
    "(l.up_limit IS NOT NULL AND l.up_limit < q.close * 10) AS has_real_limit "
    "FROM concept_members cm JOIN daily_quotes q ON q.stock_id = cm.stock_id "
    "LEFT JOIN stock_price_limits l ON l.stock_id = q.stock_id AND l.trade_date = q.trade_date "
    "WHERE cm.board_code = :board_code AND cm.stock_id IS NOT NULL) "
    "SELECT symbol, stock_id, count(*) AS listed_trade_days, "
    "CASE WHEN bool_or(limits_missing) THEN NULL "
    "WHEN count(*) FILTER (WHERE has_real_limit) = 0 THEN NULL "
    "ELSE bool_and(is_lu) FILTER (WHERE has_real_limit) END AS never_broken, "
    "(array_agg(open ORDER BY trade_date))[1] AS first_open FROM h GROUP BY symbol, stock_id"
)


async def member_history_stats(db: DB, board_code: str) -> dict[str, dict[str, Any]]:
    rows = await _pg.mappings_all(db, text(_HISTORY_SQL), {"board_code": board_code})
    return {
        str(r["symbol"]): {
            "listed_trade_days": int(r["listed_trade_days"]),
            "never_broken": None if r["never_broken"] is None else bool(r["never_broken"]),
            "first_open": float(r["first_open"]) if r["first_open"] is not None else None,
        }
        for r in rows
    }


_DAILY_PCT_CHG_STMT = text(
    "SELECT stock_id, pct_chg FROM daily_quotes "
    "WHERE trade_date = :as_of AND stock_id IN :stock_ids"
).bindparams(bindparam("stock_ids", expanding=True, type_=Integer))


async def daily_pct_chg_by_stock_ids(
    db: DB, as_of: date, stock_ids: list[int]
) -> dict[int, float | None]:
    if not stock_ids:
        return {}
    p = {"as_of": as_of, "stock_ids": [int(s) for s in stock_ids]}
    rows = await _pg.mappings_all(db, _DAILY_PCT_CHG_STMT, p)
    return {int(r["stock_id"]): None if r["pct_chg"] is None else float(r["pct_chg"]) for r in rows}


async def board_membership_date(db: DB, board_code: str) -> date | None:
    sql = text("SELECT max(last_seen_on) FROM concept_members WHERE board_code = :board_code")
    return cast(date | None, await _pg.scalar_opt(db, sql, {"board_code": board_code}))


async def find_board(db: DB, board_code: str) -> dict[str, Any] | None:
    sql = text("SELECT board_code, board_name FROM concept_boards WHERE board_code = :board_code")
    r = (await db.execute(sql, {"board_code": board_code})).mappings().first()
    return {"board_code": str(r["board_code"]), "board_name": str(r["board_name"])} if r else None


async def list_symbol_board_codes(db: DB, symbol: str) -> list[str]:
    sql = text("SELECT board_code FROM concept_members WHERE symbol = :symbol ORDER BY board_code")
    return [str(c) for c in await _pg.scalars_all(db, sql, {"symbol": symbol})]
