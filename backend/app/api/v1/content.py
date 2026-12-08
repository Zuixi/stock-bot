"""Content feed & user state endpoints (`/api/v1/content`)."""

from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DbDep, Lim100, OptionalUserDep
from app.models.content import ContentEntity, ContentItem, ContentMetric, UserContentState
from app.repositories import content_repo
from app.schemas.content import ContentEntityOut, ContentItemOut, ContentMetricOut, ContentStateIn
from app.services.research_report_service import evaluate_report

router = APIRouter()
StatusFilter = Literal["new", "read", "processed", "ignored", "archived"]
CE, CI, CM, UCS = ContentEntity, ContentItem, ContentMetric, UserContentState
_ITEM_ATTRS = (
    "content_type source_name publisher_tier publisher title "
    "published_at ingested_at url review_status"
).split()


def _build_item(
    item: ContentItem,
    user_state: str | None,
    es: list[ContentEntityOut],
    ms: list[ContentMetricOut],
    *,
    include_ineffective: bool = True,
) -> ContentItemOut | None:
    ex = item.extracted or {}
    ev = (
        evaluate_report(
            review_status=item.review_status,
            extracted=ex,
            title=item.title,
            metrics=ms,
            entities=es,
        )
        if item.content_type == "report"
        else None
    )
    if ev is not None and not ev.effective and not include_ineffective:
        return None
    return ContentItemOut(
        id=int(item.id),
        **{k: getattr(item, k) for k in _ITEM_ATTRS},
        extracted=ex,
        user_state=user_state,
        entities=es,
        metrics=ms,
        effective=None if ev is None else ev.effective,
        ineffective_reasons=[] if ev is None else list(ev.reasons),
    )


async def _load_maps(
    db: AsyncSession, ids: list[int]
) -> tuple[dict[int, list[ContentEntityOut]], dict[int, list[ContentMetricOut]]]:
    emap: dict[int, list[ContentEntityOut]] = defaultdict(list)
    mmap: dict[int, list[ContentMetricOut]] = defaultdict(list)
    if not ids:
        return emap, mmap
    eq = select(CE).where(CE.content_id.in_(ids)).order_by(CE.entity_type, CE.entity_id)
    for r in (await db.execute(eq)).scalars().all():
        emap[int(r.content_id)].append(
            ContentEntityOut(entity_type=r.entity_type, entity_id=r.entity_id)
        )
    mq = (
        select(CM)
        .where(CM.content_id.in_(ids))
        .order_by(CM.content_id, CM.metric_key, CM.period, CM.id)
    )
    for m in (await db.execute(mq)).scalars().all():
        mmap[int(m.content_id)].append(
            ContentMetricOut(
                metric_key=m.metric_key,
                period=m.period,
                value=None if m.value is None else float(m.value),
                value_text=m.value_text,
                unit=m.unit,
                source_span=m.source_span or {},
            )
        )
    return emap, mmap


def _user_id(user: Any) -> UUID | None:
    raw = getattr(user, "user_id", None)
    if not raw or not getattr(user, "is_authenticated", False):
        return None
    try:
        return UUID(str(raw))
    except ValueError:
        return None


@router.get("", response_model=list[ContentItemOut])
async def list_content(
    db: DbDep,
    user: OptionalUserDep,
    content_type: Annotated[str | None, Query(max_length=24)] = None,
    subtype: Annotated[str | None, Query(max_length=64)] = None,
    entity_type: Annotated[str | None, Query(max_length=24)] = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    content_status: Annotated[StatusFilter | None, Query(alias="status")] = None,
    include_ineffective: bool = False,
    limit: Lim100 = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ContentItemOut]:
    if (entity_type is None) != (entity_id is None):
        raise HTTPException(422, "entity_type 与 entity_id 必须成对提供（只给一个无法定位实体）")
    uid = _user_id(user)
    if content_status is not None and uid is None:
        raise HTTPException(401, "按 status 过滤需要登录（status 是当前用户自己的状态）")
    q = select(CI, UCS.status).outerjoin(UCS, (UCS.content_id == CI.id) & (UCS.user_id == uid))
    if content_type is not None:
        q = q.where(CI.content_type == content_type)
    if subtype is not None:
        q = q.where(CI.extracted["subtype"].astext == subtype)
    if entity_type is not None and entity_id is not None:
        sub = select(CE.content_id).where(CE.entity_type == entity_type, CE.entity_id == entity_id)
        q = q.where(CI.id.in_(sub))
    if content_status is not None:
        q = q.where(UCS.status == content_status)
    q = q.order_by(CI.published_at.desc(), CI.id.desc()).limit(limit).offset(offset)
    rows = (await db.execute(q)).all()
    emap, mmap = await _load_maps(db, [int(item.id) for item, _ in rows])
    out = [
        built
        for item, state in rows
        if (
            built := _build_item(
                item,
                state,
                emap.get(int(item.id), []),
                mmap.get(int(item.id), []),
                include_ineffective=include_ineffective,
            )
        )
        is not None
    ]
    return out


@router.get("/{content_id}", response_model=ContentItemOut)
async def get_content(content_id: int, db: DbDep, user: OptionalUserDep) -> ContentItemOut:
    item = (await db.execute(select(CI).where(CI.id == content_id))).scalar_one_or_none()
    if item is None:
        raise HTTPException(404, f"内容不存在：{content_id}")
    uid = _user_id(user)
    row = await content_repo.get_user_state(db, uid, content_id) if uid is not None else None
    emap, mmap = await _load_maps(db, [content_id])
    built = _build_item(
        item, row.status if row else None, emap.get(content_id, []), mmap.get(content_id, [])
    )
    assert built is not None
    return built


@router.patch("/{content_id}/state")
async def patch_content_state(
    content_id: int, payload: ContentStateIn, db: DbDep, user: OptionalUserDep
) -> dict[str, str]:
    if (uid := _user_id(user)) is None:
        raise HTTPException(401, "标记内容状态需要登录")
    if (await db.execute(select(CI.id).where(CI.id == content_id))).scalar_one_or_none() is None:
        raise HTTPException(404, f"内容不存在：{content_id}")
    await content_repo.upsert_user_state(db, uid, content_id, payload.status, payload.note)
    return {"status": payload.status}
