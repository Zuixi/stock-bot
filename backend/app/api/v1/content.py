"""Content feed, briefing, context, user state & quantitative news-board endpoints."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.api.deps import CurrentUserDep, DbDep, Lim100
from app.models.content import ContentItem
from app.repositories import content_repo
from app.schemas.content import (
    ContentBatchStateIn,
    ContentBatchStateOut,
    ContentBriefOut,
    ContentContextOut,
    ContentFeedOut,
    ContentItemOut,
    ContentNavSummaryOut,
    ContentStateIn,
    ContentStatusFilter,
    ImpactLevel,
    NewsBlockTradeBoardOut,
    NewsDragonTigerBoardOut,
)
from app.services import content_service, news_boards_service

router = APIRouter()
WindowFilter = Literal["1d", "3d", "7d", "30d", "all"]
SortMode = Literal["published_at", "priority"]


def _require_uid(user: Any) -> UUID:
    raw = getattr(user, "user_id", None)
    if not raw or not getattr(user, "is_authenticated", False):
        raise HTTPException(401, "访问资讯中心需要登录")
    try:
        return UUID(str(raw))
    except ValueError:
        raise HTTPException(401, "无效的用户身份标识") from None


def _parse_trade_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        raise HTTPException(400, "date 须为 ISO 格式，例如 2026-12-08") from None


@router.get("", response_model=list[ContentItemOut])
async def list_content(
    db: DbDep,
    user: CurrentUserDep,
    content_type: Annotated[str | None, Query(max_length=24)] = None,
    subtype: Annotated[str | None, Query(max_length=64)] = None,
    entity_type: Annotated[str | None, Query(max_length=24)] = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    symbol: Annotated[str | None, Query(max_length=16)] = None,
    content_status: Annotated[ContentStatusFilter | None, Query(alias="status")] = None,
    watchlist_only: bool = False,
    impact: ImpactLevel | None = None,
    window: WindowFilter | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    sort: SortMode = "published_at",
    include_ineffective: bool = False,
    limit: Lim100 = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ContentItemOut]:
    if (entity_type is None) != (entity_id is None):
        raise HTTPException(422, "entity_type 与 entity_id 必须成对提供（只给一个无法定位实体）")
    uid = _require_uid(user)
    feed = await content_service.query_content_feed(
        db,
        uid,
        content_type=content_type,
        subtype=subtype,
        entity_type=entity_type,
        entity_id=entity_id,
        symbol=symbol,
        content_status=content_status,
        watchlist_only=watchlist_only,
        impact=impact,
        window=window,
        q_text=q,
        sort=sort,
        include_ineffective=include_ineffective,
        limit=limit,
        offset=offset,
    )
    return feed.items


@router.get("/feed", response_model=ContentFeedOut)
async def get_content_feed(
    db: DbDep,
    user: CurrentUserDep,
    content_type: Annotated[str | None, Query(max_length=24)] = None,
    content_types: Annotated[str | None, Query(max_length=120)] = None,
    subtype: Annotated[str | None, Query(max_length=64)] = None,
    entity_type: Annotated[str | None, Query(max_length=24)] = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    symbol: Annotated[str | None, Query(max_length=16)] = None,
    content_status: Annotated[ContentStatusFilter | None, Query(alias="status")] = None,
    watchlist_only: bool = False,
    impact: ImpactLevel | None = None,
    window: WindowFilter | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    sort: SortMode = "priority",
    include_ineffective: bool = False,
    limit: Lim100 = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ContentFeedOut:
    if (entity_type is None) != (entity_id is None):
        raise HTTPException(422, "entity_type 与 entity_id 必须成对提供（只给一个无法定位实体）")
    uid = _require_uid(user)
    types_list = (
        [t.strip() for t in content_types.split(",") if t.strip()] if content_types else None
    )
    return await content_service.query_content_feed(
        db,
        uid,
        content_type=content_type,
        content_types=types_list,
        subtype=subtype,
        entity_type=entity_type,
        entity_id=entity_id,
        symbol=symbol,
        content_status=content_status,
        watchlist_only=watchlist_only,
        impact=impact,
        window=window,
        q_text=q,
        sort=sort,
        include_ineffective=include_ineffective,
        limit=limit,
        offset=offset,
    )


@router.get("/nav-summary", response_model=ContentNavSummaryOut)
async def get_nav_summary(db: DbDep, user: CurrentUserDep) -> ContentNavSummaryOut:
    return await content_service.get_nav_summary(db, _require_uid(user))


@router.get("/brief", response_model=ContentBriefOut)
async def get_content_brief(db: DbDep, user: CurrentUserDep) -> ContentBriefOut:
    return await content_service.get_brief(db, _require_uid(user))


@router.post("/batch-state", response_model=ContentBatchStateOut)
async def batch_update_content_state(
    payload: ContentBatchStateIn, db: DbDep, user: CurrentUserDep
) -> ContentBatchStateOut:
    uid = _require_uid(user)
    updated = await content_service.batch_update_state(db, uid, payload.ids, payload.status)
    return ContentBatchStateOut(updated=updated, status=payload.status)


@router.get("/market/dragon-tiger", response_model=NewsDragonTigerBoardOut)
async def get_news_dragon_tiger(
    db: DbDep,
    user: CurrentUserDep,
    date_str: Annotated[str | None, Query(alias="date")] = None,
    watchlist_only: bool = False,
    direction: Literal["all", "net_buy", "net_sell"] = "all",
    q: Annotated[str | None, Query(max_length=64)] = None,
    limit: Lim100 = 100,
) -> NewsDragonTigerBoardOut:
    return await news_boards_service.get_news_dragon_tiger_board(
        db,
        _require_uid(user),
        trade_date=_parse_trade_date(date_str),
        watchlist_only=watchlist_only,
        q_text=q,
        direction=direction,
        limit=limit,
    )


@router.get("/market/block-trades", response_model=NewsBlockTradeBoardOut)
async def get_news_block_trades(
    db: DbDep,
    user: CurrentUserDep,
    date_str: Annotated[str | None, Query(alias="date")] = None,
    watchlist_only: bool = False,
    signal: Literal["all", "high_discount", "premium", "inst_buyer"] = "all",
    q: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 120,
) -> NewsBlockTradeBoardOut:
    return await news_boards_service.get_news_block_trades_board(
        db,
        _require_uid(user),
        trade_date=_parse_trade_date(date_str),
        watchlist_only=watchlist_only,
        q_text=q,
        signal_filter=signal,
        limit=limit,
    )


@router.get("/{content_id}", response_model=ContentItemOut)
async def get_content(content_id: int, db: DbDep, user: CurrentUserDep) -> ContentItemOut:
    built = await content_service.get_content_item(db, _require_uid(user), content_id)
    if built is None:
        raise HTTPException(404, f"内容不存在：{content_id}")
    return built


@router.get("/{content_id}/context", response_model=ContentContextOut)
async def get_content_context(
    content_id: int, db: DbDep, user: CurrentUserDep
) -> ContentContextOut:
    ctx = await content_service.get_content_context(db, _require_uid(user), content_id)
    if ctx is None:
        raise HTTPException(404, f"内容不存在：{content_id}")
    return ctx


@router.patch("/{content_id}/state")
async def patch_content_state(
    content_id: int, payload: ContentStateIn, db: DbDep, user: CurrentUserDep
) -> dict[str, str]:
    uid = _require_uid(user)
    if (
        await db.execute(select(ContentItem.id).where(ContentItem.id == content_id))
    ).scalar_one_or_none() is None:
        raise HTTPException(404, f"内容不存在：{content_id}")
    await content_repo.upsert_user_state(db, uid, content_id, payload.status, payload.note)
    return {"status": payload.status}
