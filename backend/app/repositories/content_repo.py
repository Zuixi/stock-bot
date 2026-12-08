"""Content fact-layer & user-state repository."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, cast
from uuid import UUID

from sqlalchemy import func, select

from app.models.content import ContentEntity, ContentItem, ContentMetric, UserContentState
from app.repositories._pg import DB, pg_upsert, scalar_opt, scalars_all

CI = ContentItem
CM = ContentMetric
UCS = UserContentState


async def upsert_content_items(db: DB, rows: list[dict[str, Any]]) -> int:
    return await pg_upsert(db, CI, rows, constraint="uq_content_items_source_hash")


async def get_content_ids_by_hashes(
    db: DB, hashes: Sequence[str], source_name: str | None = None
) -> dict[str, int]:
    if not hashes:
        return {}
    q = select(CI.raw_hash, CI.id).where(CI.raw_hash.in_(list(hashes)))
    if source_name is not None:
        q = q.where(CI.source_name == source_name)
    return {h: int(cid) for h, cid in (await db.execute(q)).all()}


async def insert_content_entities(
    db: DB, content_id: int, entities: Sequence[tuple[str, str]]
) -> int:
    vals = [{"content_id": content_id, "entity_type": et, "entity_id": eid} for et, eid in entities]
    return await pg_upsert(db, ContentEntity, vals)


async def upsert_content_metrics(db: DB, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    cols = "value value_text unit source_span"
    with_p = [r for r in rows if r.get("period") is not None]
    no_p = [r for r in rows if r.get("period") is None]
    n = await pg_upsert(
        db, CM, with_p, constraint="uq_content_metrics_key", update_cols=cols, flush=False
    )
    idx = ["content_id", "entity_id", "metric_key"]
    n += await pg_upsert(
        db,
        CM,
        no_p,
        index_elements=idx,
        index_where=CM.period.is_(None),
        update_cols=cols,
        flush=False,
    )
    await db.flush()
    return n


async def get_user_state(db: DB, user_id: UUID, content_id: int) -> UCS | None:
    q = select(UCS).where(UCS.user_id == user_id, UCS.content_id == content_id)
    return cast(UCS | None, await scalar_opt(db, q))


async def upsert_user_state(
    db: DB, user_id: UUID, content_id: int, status: str, note: str | None = None
) -> None:
    row = {"user_id": user_id, "content_id": content_id, "status": status, "note": note}
    ex = {"status": status, "note": note, "updated_at": func.now()}
    await pg_upsert(db, UCS, [row], index_elements=["user_id", "content_id"], extra_set=ex)


async def list_content_items(
    db: DB,
    *,
    content_type: str | None = None,
    subtype: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[CI]:
    q = select(CI)
    if content_type is not None:
        q = q.where(CI.content_type == content_type)
    if subtype is not None:
        q = q.where(CI.extracted["subtype"].astext == subtype)
    q = q.order_by(CI.published_at.desc(), CI.id.desc()).limit(limit).offset(offset)
    return await scalars_all(db, q)
