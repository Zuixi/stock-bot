"""Single Source of Truth (SSOT) for stock red-flag thresholds and DB penetration.

Thresholds are aligned with `app.services.company_analytics.count_screener_red_flags`:
- Pledge ratio: >= 30% -> crit (high), >= 15% -> warn (medium)
- Upcoming 90d float unlock ratio: >= 5% -> crit (high), >= 1.5% -> warn (medium)
- Non-standard audit opinion -> crit (high)
- Negative earnings guidance (60d lookback) -> warn
- Regulatory anomaly radar: triggered -> crit, near -> warn
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import CacheClient
from app.models.company_dossier import (
    CompanyAuditOpinion,
    CompanyEarningsEvent,
    CompanyPledgeStat,
)
from app.models.market_data import ShareFloat
from app.services import regulatory_anomaly_service
from app.services import risk_analytics as ra

logger = logging.getLogger(__name__)
_SH_TZ = ZoneInfo("Asia/Shanghai")

PLEDGE_CRIT_PCT = 30.0
PLEDGE_WARN_PCT = 15.0
UNLOCK_CRIT_PCT = 5.0
UNLOCK_WARN_PCT = 1.5
UNLOCK_WINDOW_DAYS = 90
EARNINGS_LOOKBACK_DAYS = 60
EARNINGS_NEG_TYPES: frozenset[str] = frozenset({"预减", "首亏", "续亏", "略减", "不确定"})


def _today_sh() -> date:
    return datetime.now(_SH_TZ).date()


def _norm_symbol(symbol: str) -> str:
    s = symbol.strip().upper()
    if "." in s:
        s = s.split(".", 1)[0]
    return s


def classify_pledge_level(pledge_ratio: float | None) -> Literal["crit", "warn"] | None:
    """Classify equity pledge ratio into crit/warn aligned with company_analytics."""
    if pledge_ratio is None:
        return None
    if pledge_ratio >= PLEDGE_CRIT_PCT:
        return "crit"
    if pledge_ratio >= PLEDGE_WARN_PCT:
        return "warn"
    return None


def classify_unlock_level(float_ratio: float | None) -> Literal["crit", "warn"] | None:
    """Classify upcoming 90d share unlock ratio into crit/warn aligned with company_analytics."""
    if float_ratio is None:
        return None
    if float_ratio >= UNLOCK_CRIT_PCT:
        return "crit"
    if float_ratio >= UNLOCK_WARN_PCT:
        return "warn"
    return None


async def load_stock_red_flags(
    db: AsyncSession,
    cache: CacheClient | None,
    meta: dict[str, tuple[int, str, str | None, str | None]],
    as_of: date | None,
    *,
    enable_unlock: bool = True,
    enable_regulatory: bool = True,
) -> tuple[dict[str, list[ra.RedFlagItem]], list[str]]:
    """Load stock red flags across pledge, audit, 90d unlock, earnings, and regulatory radar."""
    flags: dict[str, list[ra.RedFlagItem]] = {sym: [] for sym in meta}
    notes: list[str] = []
    if not meta:
        return flags, notes

    id_to_sym = {sid: sym for sym, (sid, _name, _sec, _ex) in meta.items()}
    stock_ids = list(id_to_sym)
    ref_dt = as_of or _today_sh()

    # 1. Pledge stat
    try:
        async with db.begin_nested():
            pledge_rows = (
                (
                    await db.execute(
                        select(CompanyPledgeStat)
                        .where(CompanyPledgeStat.stock_id.in_(stock_ids))
                        .order_by(
                            CompanyPledgeStat.stock_id.asc(),
                            CompanyPledgeStat.end_date.desc(),
                        )
                    )
                )
                .scalars()
                .all()
            )
            seen_p: set[int] = set()
            for p_row in pledge_rows:
                if p_row.stock_id in seen_p:
                    continue
                seen_p.add(p_row.stock_id)
                lvl = classify_pledge_level(p_row.pledge_ratio)
                if lvl is not None and p_row.pledge_ratio is not None:
                    sym = id_to_sym[p_row.stock_id]
                    flags[sym].append(
                        ra.RedFlagItem(
                            level=lvl,
                            code="pledge",
                            label=f"高质押 {p_row.pledge_ratio:.1f}%",
                        )
                    )
    except Exception as exc:
        logger.debug("pledge red-flag query skipped: %s", exc)
        notes.append("股权质押数据暂不可用")

    # 2. Audit opinion
    try:
        async with db.begin_nested():
            audit_rows = (
                (
                    await db.execute(
                        select(CompanyAuditOpinion)
                        .where(CompanyAuditOpinion.stock_id.in_(stock_ids))
                        .order_by(
                            CompanyAuditOpinion.stock_id.asc(),
                            CompanyAuditOpinion.end_date.desc(),
                        )
                    )
                )
                .scalars()
                .all()
            )
            seen_a: set[int] = set()
            for a_row in audit_rows:
                if a_row.stock_id in seen_a:
                    continue
                seen_a.add(a_row.stock_id)
                if a_row.audit_result and "标准无保留" not in a_row.audit_result:
                    sym = id_to_sym[a_row.stock_id]
                    flags[sym].append(
                        ra.RedFlagItem(
                            level="crit",
                            code="audit",
                            label=f"非标审计({a_row.audit_result})",
                        )
                    )
    except Exception as exc:
        logger.debug("audit red-flag query skipped: %s", exc)
        notes.append("审计意见数据暂不可用")

    # 3. Upcoming 90d share unlock
    if enable_unlock:
        try:
            async with db.begin_nested():
                hi_dt = ref_dt + timedelta(days=UNLOCK_WINDOW_DAYS)
                ts_codes = (
                    [f"{sym}.SH" for sym in meta]
                    + [f"{sym}.SZ" for sym in meta]
                    + [f"{sym}.BJ" for sym in meta]
                )
                unlock_rows = (
                    (
                        await db.execute(
                            select(ShareFloat).where(
                                ShareFloat.ts_code.in_(ts_codes),
                                ShareFloat.float_date >= ref_dt,
                                ShareFloat.float_date <= hi_dt,
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for u_row in unlock_rows:
                    lvl = classify_unlock_level(u_row.float_ratio)
                    if lvl is not None and u_row.float_ratio is not None:
                        sym = _norm_symbol(u_row.ts_code)
                        if sym in flags:
                            flags[sym].append(
                                ra.RedFlagItem(
                                    level=lvl,
                                    code="unlock",
                                    label=f"{u_row.float_date} 解禁 {u_row.float_ratio:.1f}%",
                                )
                            )
        except Exception as exc:
            logger.debug("share_floats red-flag query skipped: %s", exc)
            notes.append("限售解禁数据暂不可用")

    # 4. Earnings guidance negative
    try:
        async with db.begin_nested():
            lo_dt = ref_dt - timedelta(days=EARNINGS_LOOKBACK_DAYS)
            earn_rows = (
                (
                    await db.execute(
                        select(CompanyEarningsEvent)
                        .where(
                            CompanyEarningsEvent.stock_id.in_(stock_ids),
                            CompanyEarningsEvent.ann_date >= lo_dt,
                        )
                        .order_by(CompanyEarningsEvent.ann_date.desc())
                    )
                )
                .scalars()
                .all()
            )
            seen_e: set[int] = set()
            for e_row in earn_rows:
                if e_row.stock_id in seen_e:
                    continue
                seen_e.add(e_row.stock_id)
                if e_row.event_type in EARNINGS_NEG_TYPES:
                    sym = id_to_sym[e_row.stock_id]
                    flags[sym].append(
                        ra.RedFlagItem(
                            level="warn",
                            code="earnings",
                            label=f"业绩{e_row.event_type}",
                        )
                    )
    except Exception as exc:
        logger.debug("earnings red-flag query skipped: %s", exc)
        notes.append("业绩预告数据暂不可用")

    # 5. Regulatory anomaly radar
    if enable_regulatory and cache is not None:
        try:
            async with db.begin_nested():
                radar = await regulatory_anomaly_service.get_radar(cache, as_of, 10)
                for item in radar.get("items", []):
                    sym = _norm_symbol(str(item.get("symbol") or ""))
                    status = str(item.get("status") or "")
                    if sym in flags and status in ("triggered", "near"):
                        reg_lvl: Literal["crit", "warn"] = (
                            "crit" if status == "triggered" else "warn"
                        )
                        flags[sym].append(
                            ra.RedFlagItem(
                                level=reg_lvl,
                                code="regulatory",
                                label=f"监管异动({status})",
                            )
                        )
        except Exception as exc:
            logger.debug("regulatory radar penetration skipped: %s", exc)
            notes.append("监管异动雷达暂不可用")

    return flags, notes
