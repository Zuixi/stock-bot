"""Shared single-day market snapshot loader and pure grouping/summary helpers."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Select, bindparam, select, true

from app.models.daily_basic import DailyBasicIndicator as Dbi
from app.models.quote import DailyQuote as Dq
from app.models.stock import Stock
from app.services._market_common import Cache, Db, Row, Rows

logger = logging.getLogger(__name__)
SNAPSHOT_CACHE_KEY, SNAPSHOT_TTL = "market:day:rows:{day}", 300
ROW_KEYS = ("csrc_desc", "province", "pct_chg", "amount", "basic_date")
_FLOAT_KEYS, _STRING_KEYS, _DATE_KEYS = (
    ("pct_chg", "amount"),
    ("csrc_desc", "province"),
    ("basic_date",),
)


def _snapshot_stmt(day: date) -> Select[Any]:
    dp = bindparam("day", value=day, type_=Date)
    lb = (
        select(Dbi.trade_date.label("basic_date"))
        .where(Dbi.stock_id == Dq.stock_id, Dbi.trade_date <= dp)
        .order_by(Dbi.trade_date.desc())
        .limit(1)
        .correlate(Dq)
        .lateral("latest_basic")
    )
    return (
        select(Stock.csrc_desc, Stock.province, Dq.pct_chg, Dq.amount, lb.c.basic_date)
        .select_from(Dq)
        .join(Stock, Stock.id == Dq.stock_id)
        .outerjoin(lb, true())
        .where(Dq.trade_date == dp)
        .order_by(Dq.stock_id)
    )


def _normalize_row(row: Mapping[Any, Any]) -> Row:
    out: Row = {}
    for k in ROW_KEYS:
        v = row[k]
        if k in _FLOAT_KEYS:
            if v is not None and not isinstance(v, (int, float, Decimal)):
                raise TypeError(f"snapshot field is not numeric: {type(v).__name__}")
            out[k] = None if v is None else float(v)
        elif k in _DATE_KEYS:
            if v is None:
                out[k] = None
            elif isinstance(v, date):
                out[k] = v.isoformat()
            elif isinstance(v, str):
                out[k] = date.fromisoformat(v).isoformat()
            else:
                raise TypeError(f"snapshot field is not a date: {type(v).__name__}")
        elif k in _STRING_KEYS:
            if v is not None and not isinstance(v, str):
                raise TypeError(f"snapshot field {k!r} is not a string: {type(v).__name__}")
            out[k] = v
    return out


def _from_payload(payload: Any) -> Rows | None:
    if isinstance(payload, list) and payload:
        try:
            return [_normalize_row(i) for i in payload]
        except (KeyError, TypeError, ValueError, OverflowError):
            pass
    logger.warning("load_day_rows: unusable cache payload %s", repr(payload)[:200])
    return None


async def _fetch_rows(db: Db, day: date) -> list[Mapping[Any, Any]]:
    return list((await db.execute(_snapshot_stmt(day))).mappings())


async def load_day_rows(db: Db, day: date, *, cache: Cache = None) -> Rows:
    ck = SNAPSHOT_CACHE_KEY.format(day=day.isoformat())
    if cache is not None and (hit := await cache.get(ck)) is not None:
        if (rows := _from_payload(hit)) is not None:
            return rows
    payload = [_normalize_row(r) for r in await _fetch_rows(db, day)]
    if cache is not None and payload:
        await cache.set(ck, payload, SNAPSHOT_TTL)
    return payload


def _to_payload(rows: Iterable[Mapping[Any, Any]]) -> Rows:
    return [_normalize_row(r) for r in rows]


def group_by(rows: Rows, key: str) -> dict[str, Rows]:
    grps: dict[str, Rows] = {}
    for r in rows:
        if (v := r.get(key)) is not None and v != "":
            grps.setdefault(str(v), []).append(r)
    return grps


def summarize_group(items: Rows) -> Row:
    up = flat = down = counted = 0
    total = 0.0
    for it in items:
        if (chg := it.get("pct_chg")) is None:
            flat += 1
            continue
        if chg > 0:
            up += 1
        elif chg < 0:
            down += 1
        else:
            flat += 1
        total, counted = total + float(chg), counted + 1
    avg = total / counted if counted else 0.0
    return {
        "total": len(items),
        "up_count": up,
        "flat_count": flat,
        "down_count": down,
        "avg_chg": avg,
    }
