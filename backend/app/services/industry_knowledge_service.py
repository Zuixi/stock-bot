"""Industry knowledge service (P6): 机构图谱 / 数据权威性原则 / 思维导图 读路径。"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import industry_knowledge_repo as repo
from app.schemas.industry import IndustryKnowledgeOut, KnowledgeOrgOut, KnowledgePrincipleOut
from app.services.industry_metric_service import UnknownIndustryError
from app.services.industry_registry import get_industry

logger = logging.getLogger(__name__)


def assemble_knowledge(entries: list[tuple[str, dict[str, Any]]]) -> IndustryKnowledgeOut:
    orgs: list[KnowledgeOrgOut] = []
    principle: KnowledgePrincipleOut | None = None
    mindmap: dict[str, Any] | None = None
    for kind, payload in entries:
        if not isinstance(payload, dict):
            logger.warning("knowledge row kind=%s has non-dict payload (skipped)", kind)
            continue
        try:
            if kind == "org":
                orgs.append(KnowledgeOrgOut(**payload))
            elif kind == "principle" and principle is None:
                principle = KnowledgePrincipleOut(**payload)
            elif kind == "mindmap" and mindmap is None:
                mindmap = payload
        except Exception as exc:
            logger.warning("knowledge row kind=%s malformed (skipped): %s", kind, exc)
    return IndustryKnowledgeOut(org=orgs, principle=principle, mindmap=mindmap)


async def get_industry_knowledge(db: AsyncSession, industry_key: str) -> IndustryKnowledgeOut:
    cfg = get_industry(industry_key)
    if cfg is None or not cfg.is_industry:
        raise UnknownIndustryError(f"Industry '{industry_key}' is not configured in registry")
    rows = await repo.list_knowledge(db, industry_key)
    return assemble_knowledge([(r.kind, r.payload) for r in rows])
