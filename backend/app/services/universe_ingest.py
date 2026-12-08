"""Universe ingest helpers and shared normalization/cache/content utilities."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Awaitable, Callable, Mapping
from datetime import date, datetime
from typing import Any, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
EXCHANGE_TO_CANONICAL = {
    "sse": "Shanghai_Stocks",
    "szse": "Shenzen_Stocks",
    "bse": "Beijing_Stocks",
}
EXCHANGE_TO_TS_SUFFIX = {"Shanghai_Stocks": "SH", "Shenzen_Stocks": "SZ", "Beijing_Stocks": "BJ"}
SUFFIX_TO_EXCHANGE = {v: k for k, v in EXCHANGE_TO_TS_SUFFIX.items()}
_T = TypeVar("_T")
AnyDict = dict[str, Any]
OptDate = date | None
Sess = AsyncSession


def normalize_exchange(exchange: str) -> tuple[str, str]:
    key = exchange.strip().lower()
    if key in EXCHANGE_TO_CANONICAL:
        return key, EXCHANGE_TO_CANONICAL[key]
    for short, canonical in EXCHANGE_TO_CANONICAL.items():
        if canonical.lower() == key:
            return short, canonical
    raise ValueError(f"Unsupported exchange: {exchange}")


def parse_listing_date(value: Any) -> OptDate:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s or s.lower() in {"nan", "none", "nat"}:
        return None
    cut = s[:10] if "-" in s or "/" in s else s[:8]
    for fmt in ("%Y%m%d", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(cut, fmt).date()
        except ValueError:
            continue
    return None


def _to_builtin(value: Any) -> Any:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return None
    if isinstance(value, dict):
        return {str(k): _to_builtin(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_builtin(v) for v in value]
    if isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            return str(value)
    return str(value)


merge_detail_into_record = lambda r, d: {**r, "detail": d} if d else r  # noqa: E731
iso = lambda v: v.isoformat() if v is not None else None  # noqa: E731
to_float = lambda v: None if v is None else float(v)  # noqa: E731


def pick_attrs(obj: Any, names: str) -> AnyDict:
    return {k: getattr(obj, k) for k in names.split()}


def pick_keys(d: Mapping[str, Any], names: str) -> AnyDict:
    return {k: d.get(k) for k in names.split()}


def content_metric_row(
    cid: int,
    code: str,
    key: str,
    span: AnyDict,
    *,
    period: str | None = None,
    val: Any = None,
    txt: str | None = None,
    unit: str | None = None,
) -> AnyDict:
    r1: AnyDict = {"content_id": cid, "entity_type": "stock", "entity_id": code, "metric_key": key}
    row: AnyDict = {**r1, "period": period, "value": val, "unit": unit, "source_span": span}
    if txt is not None or val is None:
        row["value_text"] = txt
    return row


async def cached_model(
    cache: Any, key: str, ttl: int, cls: type[_T], loader: Callable[[], Awaitable[_T | None]]
) -> _T | None:
    if cached := await cache.get(key):
        return cls(**cached)
    if (out := await loader()) is not None:
        await cache.set(key, out.model_dump(mode="json"), ttl=ttl)  # type: ignore[attr-defined]
    return out


async def upsert_content_batch(
    db: Sess, rows: list[AnyDict], source_name: str
) -> tuple[int, dict[str, int]]:
    from app.repositories import content_repo, market_data_repo  # noqa: PLC0415

    ins = sum(
        [await content_repo.upsert_content_items(db, b) for b in market_data_repo.chunk_rows(rows)]
    )
    return ins, await content_repo.get_content_ids_by_hashes(
        db, [r["raw_hash"] for r in rows], source_name
    )


async def read_redis_json_hash(client: Any, key: str) -> list[AnyDict]:
    from app.core import redis as redis_mod  # noqa: PLC0415

    r = client if client is not None else await redis_mod.get_redis_pool()
    raw = await r.hgetall(key)
    if not isinstance(raw, dict):
        return []
    out: list[AnyDict] = []
    for v in raw.values():
        try:
            if isinstance(item := json.loads(v), dict):
                out.append(item)
        except (TypeError, ValueError):
            pass
    return out
