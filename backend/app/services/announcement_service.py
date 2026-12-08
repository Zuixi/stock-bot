"""公告快讯：巨潮采集（仅写 content 事实层，只存链接）与缓存读取。"""

from __future__ import annotations

import hashlib
import logging
from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.providers.cninfo_client import (
    ANNOUNCEMENT_CATEGORIES,
    CninfoClient,
    get_announcement_client,
)
from app.repositories import content_repo, market_data_repo
from app.services.content_ingest.entity_resolver import resolve_stock_entities
from app.services.extraction.financial_join import upsert_financial_metrics_for_content
from app.services.universe_ingest import AnyDict, pick_attrs, upsert_content_batch

logger = logging.getLogger(__name__)
CONTENT_TYPE, SOURCE_NAME, PUBLISHER_TIER = "announcement", "cninfo", "legal"
ANNOUNCEMENTS_CACHE_KEY = "market:announcements:{category}:{symbol}"
ANNOUNCEMENTS_CACHE_LIMIT, ANNOUNCEMENTS_TTL = 100, 300
_SH = ZoneInfo("Asia/Shanghai")


def _raw_hash(announcement_id: str) -> str:
    return hashlib.sha256(f"cninfo:{announcement_id}".encode()).hexdigest()


def normalize_category(category: str | None) -> str | None:
    if not category:
        return None
    if category not in ANNOUNCEMENT_CATEGORIES:
        raise ValueError(f"未知公告类目 {category!r}；可用：{', '.join(ANNOUNCEMENT_CATEGORIES)}")
    return category


async def ingest_announcements_window(
    db: AsyncSession, se_date: str, categories: tuple[str, ...] | None = None
) -> dict[str, int]:
    client: CninfoClient = get_announcement_client()
    result: dict[str, int] = {}
    base: AnyDict = {
        "content_type": CONTENT_TYPE,
        "source_name": SOURCE_NAME,
        "publisher_tier": PUBLISHER_TIER,
    }
    for cat in categories or ANNOUNCEMENT_CATEGORIES:
        rows = await client.fetch_announcements(se_date, cat)  # type: ignore[arg-type]
        seen, content_rows = set(), []
        for r in rows:
            aid = r["announcement_id"]
            if aid in seen:
                continue
            seen.add(aid)
            if not r.get("pdf_url"):
                logger.warning(
                    f"skip announcement without pdf_url: {aid} {r.get('sec_code')} {r.get('title')}"
                )
                continue
            pub = r["announce_time"]
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=_SH)
            ext = {
                "source_item_id": aid,
                "subtype": r["category"],
                "sec_code": r["sec_code"],
                "sec_name": r["sec_name"],
            }
            c2: AnyDict = {"publisher": r.get("sec_name"), "title": r["title"], "published_at": pub}
            content_rows.append(
                {**base, **c2, "url": r["pdf_url"], "raw_hash": _raw_hash(aid), "extracted": ext}
            )
        inserted, ids_by_hash = await upsert_content_batch(db, content_rows, SOURCE_NAME)
        for row in content_rows:
            if (cid := ids_by_hash.get(row["raw_hash"])) is None:
                continue
            ext = row["extracted"]
            code, name = ext.get("sec_code"), ext.get("sec_name")
            ents: list[tuple[str, str]] = [("stock", code)] if code else []
            if code and name:
                ents.extend(resolve_stock_entities(row["title"], {name: code}))
            await content_repo.insert_content_entities(db, cid, list(dict.fromkeys(ents)))
            if ext.get("subtype") == "report":
                await upsert_financial_metrics_for_content(db, cid)
        result[cat] = inserted
        logger.info(f"ingest_announcements {cat} {se_date} -> {inserted}")
    return result


async def ingest_announcements(db: AsyncSession, days: int = 3) -> dict[str, int]:
    from app.services.market_data_service import _today_sh  # noqa: PLC0415

    today = _today_sh()
    win = f"{(today - timedelta(days=days)).isoformat()}~{today.isoformat()}"
    return await ingest_announcements_window(db, win)


async def get_announcements(
    cache: Any | None, symbol: str | None = None, limit: int = 30, category: str | None = None
) -> list[AnyDict]:
    norm = normalize_category(category)
    key = ANNOUNCEMENTS_CACHE_KEY.format(category=norm or "all", symbol=symbol or "all")
    if cache is not None and (cached := await cache.get(key)):
        return list(cached)[:limit]
    from app.core.database import async_session_factory  # noqa: PLC0415

    async with async_session_factory() as db:
        listed = await market_data_repo.list_announcements(
            db, symbol, ANNOUNCEMENTS_CACHE_LIMIT, norm
        )
        attrs = "announcement_id sec_code sec_name title category pdf_url"
        rows = [
            {**pick_attrs(a, attrs), "announce_time": a.announce_time.isoformat()} for a in listed
        ]
    if cache is not None and rows:
        await cache.set(key, rows, ttl=ANNOUNCEMENTS_TTL)
    return rows[:limit]
