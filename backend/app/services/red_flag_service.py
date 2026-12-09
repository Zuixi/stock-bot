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
from collections.abc import Mapping, Sequence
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
from app.models.index_daily import IndexDaily
from app.models.market_data import ShareFloat
from app.models.stock import Stock
from app.services import regulatory_anomaly as reg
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
    quotes_by_sym: Mapping[str, Sequence[ra.QuoteBar]] | None = None,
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

    # 5. Regulatory anomaly (held-stocks-only 3d deviation; avoids 2s+ market scan)
    if enable_regulatory and quotes_by_sym:
        try:
            async with db.begin_nested():
                board_rows = (
                    await db.execute(
                        select(Stock.symbol, Stock.exchange, Stock.market, Stock.name).where(
                            Stock.id.in_(stock_ids)
                        )
                    )
                ).all()
                rules_by_sym: dict[str, reg.ResolvedRule] = {}
                needed_benchmarks: set[str] = set()
                for sym_raw, ex, brd, nm in board_rows:
                    sym_n = _norm_symbol(sym_raw)
                    if sym_n in flags and len(quotes_by_sym.get(sym_n, ())) >= 4:
                        rr = reg.resolve_rule(ex, brd, nm)
                        rules_by_sym[sym_n] = rr
                        needed_benchmarks.add(rr.benchmark_code)

                if needed_benchmarks:
                    bench_lo = ref_dt - timedelta(days=20)
                    idx_rows = (
                        await db.execute(
                            select(
                                IndexDaily.ts_code,
                                IndexDaily.trade_date,
                                IndexDaily.close,
                            )
                            .where(
                                IndexDaily.ts_code.in_(list(needed_benchmarks)),
                                IndexDaily.trade_date >= bench_lo,
                                IndexDaily.trade_date <= ref_dt,
                            )
                            .order_by(IndexDaily.ts_code.asc(), IndexDaily.trade_date.asc())
                        )
                    ).all()
                    idx_pct_map: dict[str, dict[date, float]] = {}
                    prev_by_code: dict[str, float] = {}
                    for ts_code, td, close_v in idx_rows:
                        c = float(close_v)
                        prev_c = prev_by_code.get(ts_code)
                        if prev_c is not None and prev_c > 0:
                            pct = reg.pct_change(c, prev_c)
                            if pct is not None:
                                idx_pct_map.setdefault(ts_code, {})[td] = pct
                        prev_by_code[ts_code] = c

                    for sym_n, rr in rules_by_sym.items():
                        bars = quotes_by_sym.get(sym_n, ())
                        if len(bars) < 4:
                            continue
                        b_map = idx_pct_map.get(rr.benchmark_code, {})
                        tail = bars[-4:]
                        devs: list[float | None] = []
                        for i in range(1, len(tail)):
                            prev_bar, curr_bar = tail[i - 1], tail[i]
                            if (
                                prev_bar.adj_factor is not None
                                and curr_bar.adj_factor is not None
                                and prev_bar.adj_factor > 0
                                and curr_bar.adj_factor > 0
                            ):
                                sp = reg.pct_change(
                                    curr_bar.close * curr_bar.adj_factor,
                                    prev_bar.close * prev_bar.adj_factor,
                                )
                            else:
                                sp = reg.pct_change(curr_bar.close, prev_bar.close)
                            ip = b_map.get(curr_bar.trade_date)
                            devs.append(reg.daily_deviation(sp, ip))
                        dev3 = reg.window_sum(devs, reg.WINDOW_DAYS)
                        best_status = "watch"
                        for direction in reg.DIRECTIONS:
                            st = reg.status_of(dev3, rr.threshold_pct, direction=direction)
                            if st == "triggered":
                                best_status = "triggered"
                                break
                            if st == "near":
                                best_status = "near"
                        if best_status in ("triggered", "near"):
                            reg_lvl: Literal["crit", "warn"] = (
                                "crit" if best_status == "triggered" else "warn"
                            )
                            flags[sym_n].append(
                                ra.RedFlagItem(
                                    level=reg_lvl,
                                    code="regulatory",
                                    label=f"监管异动({best_status})",
                                )
                            )
        except Exception as exc:
            logger.debug("regulatory anomaly check skipped: %s", exc)
            notes.append("监管异动雷达暂不可用")

    return flags, notes
