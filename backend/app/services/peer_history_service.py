"""同类历史（peer history）：L1 本人历史 + L2 全市场同桶统计（spec §S9.6）。"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.journal import DecisionJournalEntry, DecisionJournalReview

_SH = ZoneInfo("Asia/Shanghai")
PEER_HISTORY_VERSION = "ph-v1"
SENTIMENT_BOUNDS: tuple[float, ...] = (20.0, 40.0, 60.0, 80.0)
SENTIMENT_LABELS: tuple[str, ...] = ("lt_20", "20_40", "40_60", "60_80", "ge_80")
SECTOR_BOUNDS: tuple[float, float] = (-2.0, 2.0)
SECTOR_LABELS: tuple[str, str, str] = ("below_-2", "mid", "above_2")
MA20_BOUNDS: tuple[float, float] = (-5.0, 5.0)
MA20_LABELS: tuple[str, str, str] = ("neg_5", "mid", "pos_5")
UNKNOWN_BUCKET, MA_DAYS, MIN_SELF_SAMPLE, MIN_MARKET_SAMPLE = "unknown", 20, 5, 30
STATS_PATH = Path(__file__).with_name("peer_history_stats.json")
NOTE_PAST_ONLY = "该统计只描述过去，不预测结果"
NOTE_NO_PRODUCT, NOTE_PIPELINE, NOTE_STALE = "no_stats_product", "pipeline_error", "stale_guard"
WRONG_VERDICTS: tuple[str, ...] = ("thesis_wrong", "timing_wrong", "discipline_break")
SIMILARITY_BUCKETS: dict[str, tuple[str, ...]] = {
    "sentiment": (*SENTIMENT_LABELS, UNKNOWN_BUCKET),
    "sector": (*SECTOR_LABELS, UNKNOWN_BUCKET),
    "ma20": (*MA20_LABELS, UNKNOWN_BUCKET),
}


def _as_float(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def sentiment_label(value: Any) -> str:
    if (pct := _as_float(value)) is None:
        return UNKNOWN_BUCKET
    pairs = zip(SENTIMENT_BOUNDS, SENTIMENT_LABELS, strict=False)
    return next((lb for b, lb in pairs if pct < b), SENTIMENT_LABELS[-1])


def sector_label(value: Any) -> str:
    if (pct := _as_float(value)) is None:
        return UNKNOWN_BUCKET
    lo, hi = SECTOR_BOUNDS
    return SECTOR_LABELS[0] if pct <= lo else (SECTOR_LABELS[1] if pct < hi else SECTOR_LABELS[2])


def ma20_label(value: Any) -> str:
    if (pct := _as_float(value)) is None:
        return UNKNOWN_BUCKET
    lo, hi = MA20_BOUNDS
    return MA20_LABELS[0] if pct < lo else (MA20_LABELS[1] if pct <= hi else MA20_LABELS[2])


def bucket_of(snapshot: dict[str, Any] | None) -> dict[str, str]:
    snap = snapshot or {}
    sec = snap.get("sector_flow_state")
    return {
        "sentiment": sentiment_label(snap.get("sentiment_percentile")),
        "sector": sector_label(sec.get("pct") if isinstance(sec, dict) else None),
        "ma20": ma20_label(snap.get("ma20_dist_pct")),
    }


def bucket_key(bucket: dict[str, str]) -> str:
    return "|".join(str(bucket.get(k) or UNKNOWN_BUCKET) for k in ("sentiment", "sector", "ma20"))


def _empty_group() -> dict[str, Any]:
    return {
        "n": 0,
        "right": 0,
        "wrong": 0,
        "wrong_by": {},
        "right_for_wrong_reason": 0,
        "luck": 0,
        "insufficient": True,
    }


def _accumulate(group: dict[str, Any], verdict: str) -> None:
    group["n"] += 1
    if verdict in WRONG_VERDICTS:
        group["wrong"] += 1
        wb: dict[str, int] = group["wrong_by"]
        wb[verdict] = wb.get(verdict, 0) + 1
    elif verdict in ("right_for_wrong_reason", "luck"):
        group[verdict] += 1


def _finish(group: dict[str, Any]) -> dict[str, Any]:
    group["right"], group["insufficient"] = (
        group["n"] - group["wrong"],
        group["n"] < MIN_SELF_SAMPLE,
    )
    return group


async def self_history(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    *,
    bucket: dict[str, str],
    symbol: str | None,
    before: datetime,
) -> dict[str, Any]:
    uid = user_id if isinstance(user_id, uuid.UUID) else uuid.UUID(str(user_id))
    e, r = DecisionJournalEntry, DecisionJournalReview
    stmt = (
        select(e.symbol, e.snapshot, r.verdict)
        .join(r, r.entry_id == e.id)
        .where(e.user_id == uid, e.created_at < before)
    )
    same_sym, same_bkt, target_key = _empty_group(), _empty_group(), bucket_key(bucket)
    for esym, snap, verdict in (await db.execute(stmt)).all():
        v = str(verdict)
        if symbol is not None and esym == symbol:
            _accumulate(same_sym, v)
        if bucket_key(bucket_of(snap)) == target_key:
            _accumulate(same_bkt, v)
    return {
        "same_symbol": _finish(same_sym),
        "same_bucket": _finish(same_bkt),
        "min_sample": MIN_SELF_SAMPLE,
    }


@lru_cache(maxsize=4)
def _load_document(path: str, mtime_ns: int) -> dict[str, Any]:
    del mtime_ns
    loaded: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    return loaded


def load_stats(path: Path | None = None) -> dict[str, Any] | None:
    target = path or STATS_PATH
    try:
        return _load_document(str(target), target.stat().st_mtime_ns)
    except (OSError, ValueError):
        return None


def market_history(
    bucket: dict[str, str], snapshot_day: date, *, path: Path | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    doc = load_stats(path)
    if doc is None or not doc.get("as_of"):
        return None, NOTE_NO_PRODUCT
    try:
        as_of = date.fromisoformat(str(doc["as_of"]))
    except ValueError:
        return None, NOTE_NO_PRODUCT
    if as_of >= snapshot_day:
        return None, NOTE_STALE
    entry = (doc.get("buckets") or {}).get(bucket_key(bucket)) or {}
    min_s, n = int(doc.get("min_sample") or MIN_MARKET_SAMPLE), int(entry.get("n") or 0)
    ok = n >= min_s
    out = {
        "as_of": as_of.isoformat(),
        "n": n,
        "t20_n": int(entry.get("t20_n") or 0),
        "t5_excess_med": entry.get("t5_excess_med") if ok else None,
        "t20_excess_med": entry.get("t20_excess_med") if ok else None,
        "min_sample": min_s,
        "insufficient": not ok,
    }
    return out, None


def failure(reason: str = NOTE_PIPELINE) -> dict[str, Any]:
    return {
        "version": PEER_HISTORY_VERSION,
        "computed_at": datetime.now(_SH).isoformat(),
        "bucket": None,
        "self": None,
        "market": None,
        "notes": [reason],
    }


async def peer_history(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    *,
    snapshot: dict[str, Any],
    symbol: str | None,
    computed_at: datetime,
    path: Path | None = None,
) -> dict[str, Any]:
    bucket, snap_day = bucket_of(snapshot), computed_at.date()
    if raw := str(snapshot.get("as_of") or ""):
        try:
            snap_day = date.fromisoformat(raw)
        except ValueError:
            pass
    self_blk = await self_history(db, user_id, bucket=bucket, symbol=symbol, before=computed_at)
    mkt_blk, mkt_note = market_history(bucket, snap_day, path=path)
    return {
        "version": PEER_HISTORY_VERSION,
        "computed_at": computed_at.isoformat(),
        "bucket": bucket,
        "self": self_blk,
        "market": mkt_blk,
        "notes": [NOTE_PAST_ONLY, *([mkt_note] if mkt_note else [])],
    }
