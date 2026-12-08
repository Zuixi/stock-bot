"""离线产物自愈（spec §S12.3）：对账尾步将三个离线 JSON 产物原子推进至目标交易日。"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import job_alert_service, market_regime_service, peer_history_service
from app.services.universe_ingest import AnyDict
from scripts import build_market_regime, build_peer_history_stats, build_triage_rule_stats

logger = logging.getLogger(__name__)
__all__ = ["ARTIFACTS", "Artifact", "refresh_stale_artifacts", "stale_artifacts"]


@dataclass(frozen=True)
class Artifact:
    path: Path
    build: Callable[[AsyncSession], Awaitable[AnyDict]]
    write: Callable[[AnyDict, Path], Path]
    version: str | None = None


_SPECS: tuple[tuple[str, Any, str | None], ...] = (
    ("market_regime_history", build_market_regime, market_regime_service.REGIME_VERSION),
    ("peer_history_stats", build_peer_history_stats, peer_history_service.PEER_HISTORY_VERSION),
    ("triage_rule_stats", build_triage_rule_stats, None),
)
ARTIFACTS: dict[str, Artifact] = {
    k: Artifact(m.OUT_PATH, m.build, m.write_document, v) for k, m, v in _SPECS
}


def _as_of_of(doc: Any) -> date | None:
    raw = doc.get("as_of") if isinstance(doc, dict) else None
    if isinstance(raw, date):
        return raw
    try:
        return date.fromisoformat(raw[:10]) if isinstance(raw, str) else None
    except ValueError:
        return None


def _is_stale(art: Artifact, day: date) -> tuple[bool, date | None]:
    doc: Any = None
    try:
        parsed = json.loads(art.path.read_text(encoding="utf-8"))
        doc = parsed if isinstance(parsed, dict) else None
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        logger.warning(f"Artifact unreadable, will rebuild: {art.path}", exc_info=True)
    as_of = _as_of_of(doc)
    if as_of is None or as_of < day:
        return True, as_of
    ver = doc.get("version") if doc else None
    return art.version is not None and (ver if isinstance(ver, str) else None) != art.version, as_of


def stale_artifacts(day: date) -> list[str]:
    return [name for name, art in ARTIFACTS.items() if _is_stale(art, day)[0]]


async def refresh_stale_artifacts(db: AsyncSession, day: date) -> dict[str, list[str]]:
    """原子重建所有过期产物；单产物失败保留旧文件并记告警，不阻断其余产物。"""
    refreshed, skipped, failed = [], [], []
    for name, art in ARTIFACTS.items():
        stale, as_of = _is_stale(art, day)
        if not stale:
            skipped.append(name)
            continue
        try:
            doc = await art.build(db)
            if (new_as_of := _as_of_of(doc)) is None:
                raise ValueError(f"产物文档缺少可解析的 as_of（{art.path.name}）")
            if as_of is not None and new_as_of <= as_of:
                logger.info(f"Artifact rebuild did not advance: {name} ({new_as_of} <= {as_of})")
                skipped.append(name)
                continue
            tmp = art.path.with_name(f".{art.path.name}.tmp")
            try:
                art.write(doc, tmp)
                os.replace(tmp, art.path)
            finally:
                tmp.unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001
            failed.append(name)
            logger.warning(f"Artifact refresh failed: {name}", exc_info=True)
            await job_alert_service.record_job_failure(f"artifacts_refresh:{name}", repr(exc))
            continue
        refreshed.append(name)
        logger.info(f"Artifact refreshed: {name} as_of {as_of} -> {new_as_of}")
    return {"refreshed": refreshed, "skipped": skipped, "failed": failed}
