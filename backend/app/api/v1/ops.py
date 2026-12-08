"""Ops read-only endpoints: data quality, DB health, retries, verification, consistency."""

from __future__ import annotations

import hmac
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import text

from app.api.deps import DateQ, DbDep
from app.config import settings
from app.services import (
    consistency_service,
    data_expectations,
    market_day_service,
    verification_service,
)


async def require_ops_token(
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
) -> None:
    if expected := settings.ops_api_token:
        if not hmac.compare_digest(x_internal_token or "", expected):
            raise HTTPException(401, "OPS_UNAUTHORIZED")
        return
    if settings.app_env == "production":
        raise HTTPException(503, "OPS_TOKEN_NOT_CONFIGURED")


router = APIRouter(dependencies=[Depends(require_ops_token)])


async def _resolve_day(db: Any, value: date | None) -> date:
    if value is not None:
        return value
    if (latest := await market_day_service.resolve_latest_complete_day(db)) is None:
        raise HTTPException(503, "NO_COMPLETE_TRADING_DAY")
    return latest.day


@router.get("/data-quality")
async def data_quality(db: DbDep, date_: DateQ = None) -> dict[str, Any]:
    day = await _resolve_day(db, date_)
    results = await data_expectations.evaluate(db, day=day)
    summary = {
        "total": len(results),
        **{k: sum(1 for i in results if i.status == k) for k in ("pass", "warn", "fail", "error")},
        "blocking": data_expectations.has_blocking_failure(results),
    }
    return {
        "as_of": day.isoformat(),
        "summary": summary,
        "expectations": [i.as_dict() for i in results],
    }


@router.get("/db-health")
async def db_health(db: DbDep) -> dict[str, Any]:
    sql = text(
        "SELECT relname, n_live_tup, n_dead_tup, last_autovacuum, last_autoanalyze, last_analyze, "
        "pg_total_relation_size(relid) AS bytes FROM pg_stat_user_tables "
        "ORDER BY pg_total_relation_size(relid) DESC LIMIT 15"
    )
    tables = [
        {
            "table": r[0],
            "live_tuples": int(r[1] or 0),
            "dead_tuples": int(r[2] or 0),
            "dead_ratio": round((r[2] or 0) / max(r[1] or 0, 1), 4),
            "last_autovacuum": r[3].isoformat() if r[3] else None,
            "last_autoanalyze": r[4].isoformat() if r[4] else None,
            "last_analyze": r[5].isoformat() if r[5] else None,
            "stats_stale": r[4] is None and r[5] is None,
            "bytes": int(r[6] or 0),
        }
        for r in (await db.execute(sql)).all()
    ]
    q_rk = text("SELECT relkind FROM pg_class WHERE relname = 'daily_quotes'")
    rk = (await db.execute(q_rk)).scalar_one_or_none()
    relkind = rk.decode() if isinstance(rk, (bytes, bytearray)) else rk
    q_p = text("SELECT count(*) FROM pg_inherits WHERE inhparent = 'daily_quotes'::regclass")
    parts = int((await db.execute(q_p)).scalar_one()) if relkind == "p" else 0
    return {
        "daily_quotes": {"relkind": relkind, "partitioned": relkind == "p", "partitions": parts},
        "tables": tables,
        "bloat_alerts": [t["table"] for t in tables if t["dead_ratio"] > 0.2],
    }


@router.get("/retries")
async def retries() -> dict[str, Any]:
    from app.services import retry_queue_service as rqs

    pol = {"max_attempts": rqs.MAX_ATTEMPTS, "backoff_seconds": list(rqs.BACKOFF_SECONDS)}
    return {"queued": await rqs.list_queued(), "dead": await rqs.list_dead(), "policy": pol}


@router.get("/verification")
async def verification(db: DbDep, date_: DateQ = None) -> dict[str, Any]:
    if (row := await verification_service.latest(db, date_)) is None:
        raise HTTPException(404, "NO_VERIFICATION_RUN")
    return row


@router.get("/consistency")
async def consistency(db: DbDep, date_: DateQ = None) -> dict[str, Any]:
    day = await _resolve_day(db, date_)
    checks = await consistency_service.check(db, day=day)
    mm = [c["key"] for c in checks if c["status"] == "mismatch"]
    return {"as_of": day.isoformat(), "mismatched": mm, "checks": checks}
