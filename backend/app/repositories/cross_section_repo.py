"""Shared async cross-section repository primitives (SW L1, 60D features, PIT, red flags)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company_dossier import CompanyAuditOpinion, CompanyPledgeStat
from app.models.financial import FinancialMetric, FinancialReportVersion
from app.models.market_data import ShareFloat
from app.models.sw_industry import SwIndustryClass, SwIndustryMember

logger = logging.getLogger(__name__)

_NATIVE_60D_SQL = text(
    """
    WITH d60 AS (
        SELECT trade_date, row_number() OVER (ORDER BY trade_date ASC) AS rn
        FROM (
            SELECT DISTINCT trade_date FROM daily_quotes
            WHERE trade_date <= :as_of
            ORDER BY trade_date DESC LIMIT 60
        ) t
    )
    SELECT
        q.stock_id,
        avg(q.amount) FILTER (WHERE d.rn > 40) / 100000.0 AS avg_amount_yi,
        regr_r2((q.close * coalesce(q.adj_factor, 1))::float8, d.rn::float8) AS trend_r2,
        (avg(q.close * coalesce(q.adj_factor, 1)) FILTER (WHERE d.rn > 40)
         > avg(q.close * coalesce(q.adj_factor, 1))) AS ma_bullish,
        stddev_samp(q.pct_chg::float8 / 100.0) * sqrt(252.0) AS annual_vol
    FROM daily_quotes q
    JOIN d60 d ON d.trade_date = q.trade_date
    WHERE q.trade_date >= (SELECT min(trade_date) FROM d60)
      AND q.trade_date <= :as_of
      AND q.close > 0
    GROUP BY q.stock_id
    """
)


def build_l1_name_map(classes: Sequence[SwIndustryClass]) -> dict[str, str]:
    """Map every Shenwan industry_code (L1/L2/L3) to its root L1 industry_name."""
    by_code = {c.industry_code: c for c in classes}
    out: dict[str, str] = {}
    for code, node in by_code.items():
        cur: SwIndustryClass | None = node
        for _ in range(4):
            if cur is None:
                break
            if cur.level == 1:
                out[code] = cur.industry_name
                break
            cur = by_code.get(cur.parent_code) if cur.parent_code else None
    return out


async def load_sw_l1_by_symbol(db: AsyncSession) -> dict[str, str]:
    """Walk SwIndustryClass tree to L1 name and map SwIndustryMember.symbol -> l1_name."""
    classes = (await db.execute(select(SwIndustryClass))).scalars().all()
    l1_map = build_l1_name_map(classes)
    members = (
        await db.execute(select(SwIndustryMember.symbol, SwIndustryMember.industry_code))
    ).all()
    return {str(sym): l1_map[code] for sym, code in members if code in l1_map}


async def load_native_60d_features(
    db: AsyncSession, as_of: date
) -> dict[int, tuple[float | None, float | None, bool | None, float | None]]:
    """Compute 20D avg amount (yi) + 60D R2, MA20>MA60, and annualized vol natively in Postgres."""
    out: dict[int, tuple[float | None, float | None, bool | None, float | None]] = {}
    for r in (await db.execute(_NATIVE_60D_SQL, {"as_of": as_of})).all():
        out[int(r.stock_id)] = (
            float(r.avg_amount_yi) if r.avg_amount_yi is not None else None,
            float(r.trend_r2) if r.trend_r2 is not None else None,
            bool(r.ma_bullish) if r.ma_bullish is not None else None,
            float(r.annual_vol) if r.annual_vol is not None else None,
        )
    return out


async def load_latest_pit_metrics(
    db: AsyncSession,
    as_of: date,
    metric_keys: Sequence[str],
    *,
    lookback_days: int = 550,
) -> dict[tuple[int, str], tuple[float, date]]:
    """Load latest PIT financial metrics as of `as_of` keyed by `(stock_id, metric_key)`."""
    keys = tuple(metric_keys)
    if not keys:
        return {}
    ann_expr = func.coalesce(FinancialReportVersion.f_ann_date, FinancialReportVersion.ann_date)
    stmt = (
        select(
            FinancialMetric.stock_id,
            FinancialMetric.metric_key,
            FinancialMetric.value,
            ann_expr.label("ann_date"),
        )
        .join(
            FinancialReportVersion,
            FinancialMetric.report_version_id == FinancialReportVersion.id,
        )
        .where(
            FinancialMetric.metric_key.in_(keys),
            FinancialMetric.value.is_not(None),
            ann_expr.is_not(None),
            ann_expr <= as_of,
            FinancialReportVersion.end_date >= as_of - timedelta(days=lookback_days),
        )
        .distinct(FinancialMetric.stock_id, FinancialMetric.metric_key)
        .order_by(
            FinancialMetric.stock_id,
            FinancialMetric.metric_key,
            FinancialReportVersion.end_date.desc(),
            ann_expr.desc(),
            FinancialReportVersion.id.desc(),
        )
    )
    out: dict[tuple[int, str], tuple[float, date]] = {}
    for sid, mkey, val, ann in (await db.execute(stmt)).all():
        if val is not None and ann is not None:
            out[(int(sid), str(mkey))] = (float(val), ann)
    return out


async def load_dossier_red_flags(
    db: AsyncSession, as_of: date
) -> tuple[dict[int, float], set[int]]:
    """Return `(latest_pledge_ratio_by_sid, non_std_audit_sids)` gracefully."""
    pledge_by_sid: dict[int, float] = {}
    non_std_audit_sids: set[int] = set()
    try:
        p_stmt = (
            select(CompanyPledgeStat.stock_id, CompanyPledgeStat.pledge_ratio)
            .where(
                CompanyPledgeStat.end_date <= as_of,
                CompanyPledgeStat.pledge_ratio.is_not(None),
            )
            .distinct(CompanyPledgeStat.stock_id)
            .order_by(CompanyPledgeStat.stock_id, CompanyPledgeStat.end_date.desc())
        )
        for sid, pr in (await db.execute(p_stmt)).all():
            if pr is not None:
                pledge_by_sid[int(sid)] = float(pr)
    except Exception:
        logger.debug("CompanyPledgeStat unavailable; skipping pledge red-flag filter")
    try:
        a_stmt = (
            select(CompanyAuditOpinion.stock_id, CompanyAuditOpinion.audit_result)
            .where(
                func.coalesce(CompanyAuditOpinion.ann_date, CompanyAuditOpinion.end_date) <= as_of,
            )
            .distinct(CompanyAuditOpinion.stock_id)
            .order_by(CompanyAuditOpinion.stock_id, CompanyAuditOpinion.end_date.desc())
        )
        for sid, res in (await db.execute(a_stmt)).all():
            if res and "标准无保留" not in str(res):
                non_std_audit_sids.add(int(sid))
    except Exception:
        logger.debug("CompanyAuditOpinion unavailable; skipping audit red-flag filter")
    return pledge_by_sid, non_std_audit_sids


async def load_upcoming_unlock_ts_codes(db: AsyncSession, as_of: date, days: int) -> set[str]:
    """Return distinct `ts_code`s with share float unlock dates in `(as_of, as_of + days]`."""
    if days <= 0:
        return set()
    unlock_end = as_of + timedelta(days=days)
    rows = (
        (
            await db.execute(
                select(ShareFloat.ts_code)
                .where(ShareFloat.float_date > as_of, ShareFloat.float_date <= unlock_end)
                .distinct()
            )
        )
        .scalars()
        .all()
    )
    return {str(tc) for tc in rows if tc}
