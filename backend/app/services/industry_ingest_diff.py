"""ingest 行级 diff + 内容哈希 + 源节奏表（纯函数，无 IO/环境依赖）。"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from typing import Any

_VALUE_TOL = 1e-6
_ROW_KEYS = tuple(
    "industry_key stock_id metric_key source source_tier freq period value unit extra".split()
)
_SOURCE_CADENCE_DAYS = {"xuantian": 30, "caaa": 32, "akshare_soozhu": 1, "akshare_sina": 1}


def next_due(source: str, now: datetime) -> datetime:
    return now + timedelta(days=_SOURCE_CADENCE_DAYS.get(source, 1))


def is_due(next_due_at: datetime | None, now: datetime, *, force: bool = False) -> bool:
    return force or next_due_at is None or now >= next_due_at


def _diff_key(r: dict[str, Any]) -> tuple[str, str, date]:
    return (r["metric_key"], r["freq"], r["period"])


def canonical_content_hash(rows: list[dict[str, Any]]) -> str:
    canon = sorted(
        (
            {
                "metric_key": r["metric_key"],
                "freq": r["freq"],
                "period": r["period"].isoformat(),
                "value": round(float(r["value"]), 4),
            }
            for r in rows
        ),
        key=lambda x: (x["metric_key"], x["freq"], x["period"]),
    )
    return hashlib.sha256(json.dumps(canon, ensure_ascii=False).encode()).hexdigest()[:16]


def compute_ingest_actions(
    fetched: list[dict[str, Any]], existing: list[dict[str, Any]]
) -> dict[str, Any]:
    by_key = {_diff_key(r): r for r in existing}
    seen: set[tuple[str, str, date]] = set()
    new: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    revisions: list[dict[str, Any]] = []
    unchanged = 0
    for r in fetched:
        k = _diff_key(r)
        seen.add(k)
        cur = by_key.get(k)
        if cur is None:
            new.append(r)
        elif abs(float(r["value"]) - float(cur["value"])) > _VALUE_TOL:
            changed.append(r)
            revisions.append(
                {
                    "metric_key": k[0],
                    "freq": k[1],
                    "period": k[2],
                    "old": float(cur["value"]),
                    "new": float(r["value"]),
                }
            )
        else:
            unchanged += 1
    return {
        "new": new,
        "changed": changed,
        "unchanged_count": unchanged,
        "orphaned_count": sum(1 for k in by_key if k not in seen),
        "revisions": revisions,
    }
