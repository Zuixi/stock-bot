"""Provenance 溯源读面：显示值 → 口径 → 来源表 → 批次 → 质量与新鲜度 (P7)。"""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select, text

from app.models.data_quality import IngestBatch
from app.services import data_expectations, lineage_registry, market_day_service
from app.services.industry_registry import find_metric
from app.services.universe_ingest import AnyDict, Sess, iso, to_float

logger = logging.getLogger(__name__)
_DEF_SQL = text(
    "SELECT value, period, published_at, source, caliber_version FROM industry_metrics "
    "WHERE industry_key = :scope AND stock_id = 0 AND metric_key = :key "
    "AND (published_at IS NULL OR published_at::date <= :day) "
    "ORDER BY period DESC, published_at DESC NULLS LAST LIMIT 1"
)
_TD_SQL = text(
    "SELECT count(DISTINCT trade_date) FROM daily_quotes "
    "WHERE trade_date > :start AND trade_date <= :end"
)
_DEF_NOTE = (
    "该指标已登记定义与读取面，但未接入 ingest_batches 批次账本；"
    "上面的来源行是实际读取行，不代表完整血缘。"
)


async def resolve_value(
    db: Sess, *, lineage: lineage_registry.MetricLineage, day: date, scope_key: str | None = None
) -> float | None:
    row = (await db.execute(text(lineage.value_sql), {"day": day, "scope_key": scope_key})).first()
    return to_float(row[0]) if row is not None else None


async def _build_definition_only(
    db: Sess, *, metric_key: str, day: date, scope_key: str | None
) -> AnyDict | None:
    if (found := find_metric(metric_key)) is None:
        return None
    owner, m = found
    scope = scope_key or owner
    r = (await db.execute(_DEF_SQL, {"scope": scope, "key": metric_key, "day": day})).first()
    val = to_float(r[0]) if r is not None else None
    as_of = (
        r[2].date() if (r is not None and r[2] is not None) else (r[1] if r is not None else day)
    )
    s1: AnyDict = {
        "table": "industry_metrics",
        "domain": "industry_metrics",
        "rows": int(r is not None),
    }
    s2: AnyDict = {"batch_id": None, "batch_status": None, "raw_path": None}
    src: AnyDict = {
        **s1,
        **s2,
        "source": r[3] if r else None,
        "caliber_version": r[4] if r else m.caliber_version,
    }
    m1: AnyDict = {
        "key": m.key,
        "label": m.name,
        "unit": m.unit,
        "caliber_version": m.caliber_version,
    }
    metric: AnyDict = {**m1, "definition": m.description or "", "consumers": []}
    fresh = {"expected_as_of": None, "lag_trading_days": 0, "stale": False}
    val_d = {"as_of": as_of.isoformat(), "value": val, "scope_key": scope}
    return {
        "metric": metric,
        "value": val_d,
        "sources": [src],
        "quality": [],
        "freshness": fresh,
        "lineage_status": "definition_only",
        "note": _DEF_NOTE,
    }


async def build(
    db: Sess, *, metric_key: str, day: date, scope_key: str | None = None
) -> AnyDict | None:
    ln = lineage_registry.get(metric_key)
    if ln is None:
        return await _build_definition_only(db, metric_key=metric_key, day=day, scope_key=scope_key)
    if ln.scope_required and not scope_key:
        return None
    value = await resolve_value(db, lineage=ln, day=day, scope_key=scope_key)
    sources, batch, ib = [], None, IngestBatch
    for ref in ln.sources:
        q = text(f"SELECT count(*) FROM {ref.table} WHERE {ref.date_column} = :day")
        cnt = int((await db.execute(q, {"day": day})).scalar_one())
        item: AnyDict = {"table": ref.table, "domain": ref.domain, "rows": cnt}
        if batch is None:
            conds = (
                ib.domain == ref.domain,
                ib.business_date == day,
                ib.status.in_(("accepted", "replayed", "partial")),
            )
            bq = select(ib).where(*conds).order_by(ib.finished_at.desc().nullslast()).limit(1)
            if (batch := (await db.execute(bq)).scalar_one_or_none()) is not None:
                item.update(
                    batch_id=batch.id,
                    batch_status=batch.status,
                    raw_path=batch.raw_path,
                    content_hash=batch.content_hash,
                )
        sources.append(item)
    doms = {r.domain for r in ln.sources}
    qs = await data_expectations.latest_for_day(db, day=day)
    quality = [q.as_dict() for q in qs if q.domain in doms]
    latest = await market_day_service.resolve_latest_complete_day(db)
    exp = latest.day if latest is not None else None
    lag: int | None = None
    if exp is not None:
        lag = (
            0
            if exp <= day
            else int((await db.execute(_TD_SQL, {"start": day, "end": exp})).scalar_one())
        )
    m1: AnyDict = {
        "key": ln.key,
        "label": ln.label,
        "unit": ln.unit,
        "caliber_version": ln.caliber_version,
    }
    metric: AnyDict = {**m1, "definition": ln.definition, "consumers": list(ln.consumers)}
    fresh = {"expected_as_of": iso(exp), "lag_trading_days": lag, "stale": bool(exp and day < exp)}
    val_d = {"as_of": day.isoformat(), "value": value, "scope_key": scope_key}
    return {
        "metric": metric,
        "value": val_d,
        "sources": sources,
        "quality": quality,
        "freshness": fresh,
    }
