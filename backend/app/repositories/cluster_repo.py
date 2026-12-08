"""Cluster repository: runs, members, explanations."""

from __future__ import annotations

import uuid
from typing import Any, cast

from sqlalchemy import desc, func, select

from app.models.cluster import ClusterExplanation, ClusteringMember, ClusteringRun
from app.models.stock import Stock
from app.repositories._pg import DB, get_by_pk_fn, scalar_opt, scalars_all

CR = ClusteringRun
CM = ClusteringMember
CE = ClusterExplanation

get_run = get_by_pk_fn(CR)


async def list_runs(db: DB, limit: int = 20) -> list[CR]:
    return await scalars_all(db, select(CR).order_by(desc(CR.created_at)).limit(limit))


async def get_default_run(db: DB) -> CR | None:
    return cast(CR | None, await scalar_opt(db, select(CR).where(CR.is_default.is_(True)).limit(1)))


async def get_cluster_distribution(db: DB, run_id: uuid.UUID) -> list[tuple[int, int]]:
    q = select(CM.cluster_label, func.count().label("c")).where(CM.run_id == run_id)
    rows = await db.execute(q.group_by(CM.cluster_label).order_by(CM.cluster_label))
    return [(cast(int, r.cluster_label), cast(int, r.c)) for r in rows]


async def get_cluster_members(
    db: DB, run_id: uuid.UUID, cluster_label: int, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    cond = (CM.run_id == run_id, CM.cluster_label == cluster_label)
    total = (await db.execute(select(func.count()).select_from(CM).where(*cond))).scalar_one()
    q = select(CM.stock_id, CM.cluster_label, CM.distance, Stock.symbol, Stock.name, Stock.exchange)
    res = await db.execute(
        q.join(Stock, CM.stock_id == Stock.id).where(*cond).offset(offset).limit(limit)
    )
    rows = [
        {
            "stock_id": r.stock_id,
            "symbol": r.symbol,
            "name": r.name,
            "exchange": r.exchange,
            "cluster_label": r.cluster_label,
            "distance": float(r.distance) if r.distance else None,
        }
        for r in res
    ]
    return rows, total


async def list_explanations(db: DB, run_id: uuid.UUID) -> list[CE]:
    return await scalars_all(db, select(CE).where(CE.run_id == run_id).order_by(CE.cluster_label))


async def create_run(db: DB, run: CR) -> CR:
    db.add(run)
    await db.flush()
    return run
