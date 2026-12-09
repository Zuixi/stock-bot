"""Dashboard, What-If, Stress, and Systemic Risk with Redis cache & thread offload."""

from __future__ import annotations

import asyncio
import uuid
from contextvars import ContextVar
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import CacheClient
from app.models.risk import RiskAuditLog
from app.schemas import risk as sr
from app.services import risk_analytics as ra
from app.services.risk.audit_service import _db_action_to_api, list_audit_logs
from app.services.risk.market_loader import (
    _load_bench_quotes,
    _load_red_flags,
    _load_stock_meta_and_quotes,
    _load_watchlist_symbols,
    _norm_symbol,
    _read_market_regime_out,
    _to_uuid,
    load_systemic_raw,
    today_sh,
)
from app.services.risk.portfolio_repo import (
    RISK_CACHE_TTL,
    SYSTEMIC_CACHE_TTL,
    get_portfolio_readonly,
    get_rules,
    get_user_risk_cache_version,
)

_last_cache_hit: ContextVar[bool | None] = ContextVar("_risk_last_cache_hit", default=None)


def consume_last_cache_hit() -> bool | None:
    """Return and reset the cache-hit status set by the most recent cached call."""
    val = _last_cache_hit.get()
    _last_cache_hit.set(None)
    return val


async def _resolve_positions_and_analytics(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    requested_source: Literal["portfolio", "watchlist"],
    window_days: int,
) -> tuple[
    Literal["portfolio", "watchlist", "empty"],
    sr.RiskPortfolioOut,
    ra.RiskRules,
    ra.PortfolioRiskResult,
    list[str],
]:
    uid = _to_uuid(user_id)
    pf = await get_portfolio_readonly(db, uid)
    rules, _, _ = await get_rules(db, uid)
    notes: list[str] = []

    effective_source: Literal["portfolio", "watchlist", "empty"]
    pos_inputs: list[ra.PositionInput] = []
    cash = pf.cash
    peak_nav = pf.peak_nav

    use_watchlist = requested_source == "watchlist" or (
        requested_source == "portfolio" and len(pf.positions) == 0
    )

    if not use_watchlist and pf.positions:
        effective_source = "portfolio"
        symbols = [p.symbol for p in pf.positions]
        meta, quotes_by_sym, bench = await _load_stock_meta_and_quotes(db, symbols, window_days)
        as_of_cand = bench[-1].trade_date if bench else None
        flags_by_sym, rf_notes = await _load_red_flags(
            db, cache, meta, as_of_cand, rules, quotes_by_sym=quotes_by_sym
        )
        notes.extend(rf_notes)
        for p in pf.positions:
            m = meta.get(p.symbol)
            pos_inputs.append(
                ra.PositionInput(
                    symbol=p.symbol,
                    shares=p.shares,
                    cost_price=p.cost_price,
                    name=m[1] if m else p.name,
                    exchange=m[3] if m else None,
                    sector=m[2] if m else None,
                    fixed_stop_pct=p.fixed_stop_pct,
                    atr_multiplier=p.atr_multiplier,
                    custom_stop_price=p.custom_stop_price,
                    quotes=quotes_by_sym.get(p.symbol, ()),
                    red_flags=tuple(flags_by_sym.get(p.symbol, ())),
                )
            )
    else:
        wl_symbols = await _load_watchlist_symbols(db, uid)
        if wl_symbols:
            effective_source = "watchlist"
            meta, quotes_by_sym, bench = await _load_stock_meta_and_quotes(
                db, wl_symbols, window_days
            )
            as_of_cand = bench[-1].trade_date if bench else None
            flags_by_sym, rf_notes = await _load_red_flags(
                db, cache, meta, as_of_cand, rules, quotes_by_sym=quotes_by_sym
            )
            notes.extend(rf_notes)
            budget = 1_000_000.0
            per_stock = budget / len(wl_symbols)
            cash = 0.0
            peak_nav = budget
            for sym in wl_symbols:
                m = meta.get(sym)
                qs = quotes_by_sym.get(sym, ())
                px = qs[-1].close if qs else 10.0
                shares = round(per_stock / px, 4) if px > 0 else 100.0
                pos_inputs.append(
                    ra.PositionInput(
                        symbol=sym,
                        shares=shares,
                        cost_price=px,
                        name=m[1] if m else None,
                        exchange=m[3] if m else None,
                        sector=m[2] if m else None,
                        quotes=qs,
                        red_flags=tuple(flags_by_sym.get(sym, ())),
                    )
                )
        else:
            effective_source = "empty"
            bench = await _load_bench_quotes(db, window_days)

    result = await asyncio.to_thread(
        ra.compute_portfolio_risk,
        positions=pos_inputs,
        cash=cash,
        peak_nav=peak_nav,
        bench_quotes=bench,
        rules=rules,
        corr_window=min(60, window_days),
    )
    if not bench:
        notes.append("基准指数(000300.SH)行情缺失，Beta 指标暂不可用")
    if result.insufficient_history and result.missing_reason:
        notes.append(result.missing_reason)
    return effective_source, pf, rules, result, notes


async def get_dashboard(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    source: Literal["portfolio", "watchlist"] = "portfolio",
    window_days: int = 250,
) -> sr.RiskDashboardOut:
    uid = _to_uuid(user_id)
    cache_key: str | None = None
    if cache is not None:
        ver = await get_user_risk_cache_version(cache, uid)
        cache_key = f"risk:v1:dash:{uid}:v{ver}:{source}:{window_days}"
        cached = await cache.get(cache_key)
        if isinstance(cached, dict):
            _last_cache_hit.set(True)
            return sr.RiskDashboardOut.model_validate(cached)

    eff_src, pf, rules, res, notes = await _resolve_positions_and_analytics(
        db, cache, uid, source, window_days
    )
    regime = _read_market_regime_out(res.as_of)
    audit_summary = await list_audit_logs(db, uid, limit=100)

    today = today_sh()
    resolved_rows = (
        (
            await db.execute(
                select(RiskAuditLog)
                .where(RiskAuditLog.user_id == uid, RiskAuditLog.trigger_date == today)
                .order_by(RiskAuditLog.created_at.desc(), RiskAuditLog.id.desc())
            )
        )
        .scalars()
        .all()
    )
    resolved_map: dict[tuple[str, str], str] = {}
    for r in resolved_rows:
        key = (r.rule_key, r.symbol or "")
        if key not in resolved_map:
            resolved_map[key] = _db_action_to_api(r.action)

    out = sr.RiskDashboardOut(
        as_of=res.as_of,
        requested_source=source,
        effective_source=eff_src,
        window_days=window_days,
        sample_days=res.sample_days,
        portfolio_meta=sr.RiskPortfolioMetaOut(
            id=pf.id if eff_src == "portfolio" else None,
            name=pf.name if eff_src == "portfolio" else "自选等权模拟组合",
            total_nav=res.total_nav,
            market_value=res.market_value,
            cash=res.cash,
            position_pct=res.position_pct,
            peak_nav=res.peak_nav,
            current_drawdown_pct=res.current_drawdown_pct,
            recovery_needed_pct=res.recovery_needed_pct,
            position_count=len(res.positions),
        ),
        glidepath=sr.RiskGlidepathOut(
            current_tier=res.active_tier.level,  # type: ignore[arg-type]
            current_tier_label=res.active_tier.label,
            max_position_pct=res.active_tier.max_pos_pct,
            single_cap_pct=res.effective_single_cap_pct,
            overweight_pct=res.overweight_pct,
            tiers=[
                sr.DrawdownTierSchema(
                    level=t.level,  # type: ignore[arg-type]
                    label=t.label,
                    min_dd=t.min_dd,
                    max_dd=t.max_dd,
                    max_pos_pct=t.max_pos_pct,
                    single_cap_pct=t.single_cap_pct,
                    atr_mult_override=t.atr_mult_override,
                    desc=t.desc,
                )
                for t in rules.drawdown_tiers
            ],
        ),
        kpis=sr.RiskKpisOut(
            risk_budget_used_pct=res.risk_budget_used_pct,
            annualized_vol_pct=res.annualized_vol_pct,
            vol_budget_pct=rules.vol_budget_pct,
            var_95_yuan=res.var_95_yuan,
            var_95_pct=res.var_95_pct,
            cvar_95_yuan=res.cvar_95_yuan,
            cvar_95_pct=res.cvar_95_pct,
            var_99_yuan=res.var_99_yuan,
            var_99_pct=res.var_99_pct,
            portfolio_beta=res.portfolio_beta,
            effective_n=res.effective_n,
            weighted_dtl_days=res.weighted_dtl_days,
            override_count_90d=audit_summary.override_count_90d,
            override_cost_90d_yuan=audit_summary.override_cost_90d_yuan,
            insufficient_history=res.insufficient_history,
            missing_reason=res.missing_reason,
        ),
        market_regime=regime,
        breaches=[
            sr.RiskBreachOut(
                id=b.id,
                rule_key=b.rule_key,
                rule_label=b.rule_label,
                severity=b.severity,  # type: ignore[arg-type]
                symbol=b.symbol,
                name=b.name,
                detail=b.detail,
                suggestion=b.suggestion,
                trigger_price=b.trigger_price,
                resolved_action=resolved_map.get((b.rule_key, b.symbol or "")),
            )
            for b in res.breaches
        ],
        underwater_series=[
            sr.UnderwaterPointOut(
                trade_date=u.trade_date,
                nav_index=u.nav_index,
                drawdown_pct=u.drawdown_pct,
            )
            for u in res.underwater_series
        ],
        positions=[
            sr.RiskPositionAnalyticsOut(
                symbol=p.symbol,
                name=p.name,
                exchange=p.exchange,
                sw_l1=p.sw_l1,
                shares=p.shares,
                cost_price=p.cost_price,
                latest_price=p.latest_price,
                market_value=p.market_value,
                pnl_yuan=p.pnl_yuan,
                pnl_pct=p.pnl_pct,
                weight_pct=p.weight_pct,
                cap_pct=p.cap_pct,
                atr_20=p.atr_20,
                atr_pct=p.atr_pct,
                ma20=p.ma20,
                fixed_stop_pct=p.fixed_stop_pct,
                atr_multiplier=p.atr_multiplier,
                fixed_stop_price=p.fixed_stop_price,
                atr_stop_price=p.atr_stop_price,
                tech_stop_price=p.tech_stop_price,
                custom_stop_price=p.custom_stop_price,
                effective_stop_price=p.effective_stop_price,
                stop_source=p.stop_source,  # type: ignore[arg-type]
                stop_buffer_pct=p.stop_buffer_pct,
                max_stop_loss_yuan=p.max_stop_loss_yuan,
                mcr_pct=p.mcr_pct,
                beta=p.beta,
                dtl_days=p.dtl_days,
                sample_days=p.sample_days,
                red_flags=[
                    sr.RedFlagOut(
                        level=rf.level,  # type: ignore[arg-type]
                        code=rf.code,
                        label=rf.label,
                    )
                    for rf in p.red_flags
                ],
            )
            for p in res.positions
        ],
        sector_exposures=[
            sr.SectorExposureOut(
                sector=s.sector,
                weight_pct=s.weight_pct,
                cap_pct=s.cap_pct,
                breached=s.breached,
                symbols=list(s.symbols),
            )
            for s in res.sector_exposures
        ],
        correlation=sr.CorrelationMatrixOut(
            symbols=list(res.corr_symbols),
            names=list(res.corr_names),
            matrix=[list(row) for row in res.corr_matrix],
            high_corr_pairs=[
                sr.HighCorrPairOut(a=a, a_name=an, b=b, b_name=bn, corr=c)
                for a, an, b, bn, c in res.high_corr_pairs
            ],
            window_days=60,
        ),
        unavailable_notes=notes,
    )
    if cache is not None and cache_key is not None:
        await cache.set(cache_key, out.model_dump(mode="json"), ttl=RISK_CACHE_TTL)
    _last_cache_hit.set(False)
    return out


async def evaluate_what_if(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    payload: sr.WhatIfRequestIn,
) -> sr.WhatIfOut:
    _eff_src, _pf, rules, res, _notes = await _resolve_positions_and_analytics(
        db, cache, user_id, payload.source, 250
    )
    cand_sym = _norm_symbol(payload.symbol)
    meta, quotes_by_sym, bench = await _load_stock_meta_and_quotes(db, [cand_sym], 250)
    m = meta.get(cand_sym)
    regime = _read_market_regime_out(res.as_of)

    wf = await asyncio.to_thread(
        ra.compute_what_if,
        port_result=res,
        candidate_symbol=cand_sym,
        candidate_name=m[1] if m else None,
        candidate_sector=m[2] if m else None,
        candidate_quotes=quotes_by_sym.get(cand_sym, ()),
        bench_quotes=bench,
        planned_amount_yuan=payload.planned_amount_yuan,
        risk_budget_pct=payload.risk_budget_pct,
        atr_multiplier=payload.atr_multiplier,
        rules=rules,
        regime_state=regime.state or "中性",
    )
    return sr.WhatIfOut(
        symbol=wf.symbol,
        name=wf.name,
        latest_price=wf.latest_price,
        planned_amount_yuan=wf.planned_amount_yuan,
        planned_shares=wf.planned_shares,
        atr_20=wf.atr_20,
        atr_stop_price=wf.atr_stop_price,
        atr_suggested_amount_yuan=wf.atr_suggested_amount_yuan,
        atr_suggested_shares=wf.atr_suggested_shares,
        risk_per_share=wf.risk_per_share,
        planned_risk_yuan=wf.planned_risk_yuan,
        risk_budget_yuan=wf.risk_budget_yuan,
        pre_weight_pct=wf.pre_weight_pct,
        post_weight_pct=wf.post_weight_pct,
        single_cap_pct=wf.single_cap_pct,
        sector=wf.sector,
        pre_sector_pct=wf.pre_sector_pct,
        post_sector_pct=wf.post_sector_pct,
        sector_cap_pct=wf.sector_cap_pct,
        pre_var_95_yuan=wf.pre_var_95_yuan,
        post_var_95_yuan=wf.post_var_95_yuan,
        var_delta_yuan=wf.var_delta_yuan,
        max_corr_symbol=wf.max_corr_symbol,
        max_corr_name=wf.max_corr_name,
        max_corr_value=wf.max_corr_value,
        verdict=wf.verdict,  # type: ignore[arg-type]
        checks=[
            sr.WhatIfCheckOut(
                key=c.key,
                label=c.label,
                status=c.status,  # type: ignore[arg-type]
                detail=c.detail,
            )
            for c in wf.checks
        ],
        missing_reason=wf.missing_reason,
    )


def _stress_to_out(s: ra.StressScenarioResult) -> sr.StressScenarioOut:
    return sr.StressScenarioOut(
        key=s.key,
        name=s.name,
        description=s.description,
        index_shock_pct=s.index_shock_pct,
        estimated_pnl_yuan=s.estimated_pnl_yuan,
        estimated_pnl_pct=s.estimated_pnl_pct,
        post_nav=s.post_nav,
        post_drawdown_pct=s.post_drawdown_pct,
        post_tier=s.post_tier,  # type: ignore[arg-type]
        post_tier_label=s.post_tier_label,
        top_impacts=[
            sr.StressPositionImpactOut(
                symbol=p.symbol,
                name=p.name,
                beta=p.beta,
                shock_pct=p.shock_pct,
                pnl_yuan=p.pnl_yuan,
            )
            for p in s.top_impacts
        ],
    )


async def run_stress_tests(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    source: Literal["portfolio", "watchlist"] = "portfolio",
) -> sr.StressTestOut:
    uid = _to_uuid(user_id)
    cache_key: str | None = None
    if cache is not None:
        ver = await get_user_risk_cache_version(cache, uid)
        cache_key = f"risk:v1:stress:{uid}:v{ver}:{source}"
        cached = await cache.get(cache_key)
        if isinstance(cached, dict):
            _last_cache_hit.set(True)
            return sr.StressTestOut.model_validate(cached)

    eff_src, _pf, rules, res, notes = await _resolve_positions_and_analytics(
        db, cache, uid, source, 250
    )
    scenarios = await asyncio.to_thread(ra.compute_stress_tests, res, rules=rules)
    out = sr.StressTestOut(
        as_of=res.as_of,
        source=eff_src,
        total_nav=res.total_nav,
        scenarios=[_stress_to_out(s) for s in scenarios],
        unavailable_notes=notes,
    )
    if cache is not None and cache_key is not None:
        await cache.set(cache_key, out.model_dump(mode="json"), ttl=RISK_CACHE_TTL)
    _last_cache_hit.set(False)
    return out


async def run_custom_stress(
    db: AsyncSession,
    cache: CacheClient | None,
    user_id: uuid.UUID | str,
    payload: sr.CustomStressIn,
) -> sr.StressScenarioOut:
    _eff_src, _pf, rules, res, _notes = await _resolve_positions_and_analytics(
        db, cache, user_id, payload.source, 250
    )
    sc = await asyncio.to_thread(
        ra.compute_single_stress_scenario,
        res,
        key="custom",
        name=f"自定义指数冲击 ({payload.index_shock_pct:.1f}%)",
        description=f"按持仓个股Beta传导沪深300单日冲击 {payload.index_shock_pct:.1f}%",
        index_shock_pct=payload.index_shock_pct,
        rules=rules,
    )
    return _stress_to_out(sc)


async def get_systemic_risk(
    db: AsyncSession, cache: CacheClient | None = None
) -> sr.SystemicRiskOut:
    cache_key = "risk:v1:systemic"
    if cache is not None:
        cached = await cache.get(cache_key)
        if isinstance(cached, dict):
            _last_cache_hit.set(True)
            return sr.SystemicRiskOut.model_validate(cached)

    sent_row, breadth_row, hs_row, events = await load_systemic_raw(db)
    as_of = (
        (sent_row.trade_date if sent_row else None)
        or (breadth_row.trade_date if breadth_row else None)
        or (hs_row.trade_date if hs_row else None)
    )
    reg_out = _read_market_regime_out(as_of)

    regime_labels = {
        "亢奋": "亢奋期 · 注意止盈",
        "冰点": "冰点期 · 严控仓位",
        "退潮": "退潮期 · 防守减仓",
        "修复": "修复期 · 逐步试错",
        "中性": "中性震荡 · 纪律执行",
    }
    sys_regime = sr.SystemicMarketRegimeOut(
        state=reg_out.state,
        label=regime_labels.get(reg_out.state or "", reg_out.state),
        since=reg_out.since,
        streak_days=reg_out.streak_days,
        available=reg_out.available,
    )

    sent_avail = sent_row is not None
    sentiment = sr.SystemicSentimentOut(
        percentile=None,
        state=reg_out.state,
        available=sent_avail,
    )

    total_amt_yi = (
        round(float(breadth_row.amount) / 1e8, 2)
        if (breadth_row and breadth_row.amount is not None)
        else None
    )
    liq_avail = breadth_row is not None or sent_row is not None
    liquidity = sr.SystemicLiquidityOut(
        turnover_yi=total_amt_yi,
        turnover_pctile=None,
        limit_down_count=sent_row.dt_count if sent_row else None,
        limit_up_count=(
            sent_row.zt_count if sent_row else (breadth_row.limit_up_count if breadth_row else None)
        ),
        broken_rate=(
            round(sent_row.broken_rate, 2)
            if (sent_row and sent_row.broken_rate is not None)
            else None
        ),
        available=liq_avail,
    )

    rec_key: Literal["normal", "retreat", "crisis"] = "normal"
    if reg_out.state == "冰点" or (sent_row and sent_row.dt_count >= 50):
        rec_key = "crisis"
    elif reg_out.state == "退潮":
        rec_key = "retreat"

    playbooks = [
        sr.PlaybookOut(
            key="normal",
            title="常态纪律执行手册",
            subtitle="中性 / 修复 / 亢奋期",
            trigger_desc="市场处于中性/修复/亢奋期，组合回撤 > -5%",
            max_position_pct=90.0,
            checklist=[
                sr.PlaybookChecklistItemOut(
                    id="norm_1",
                    label="单票与行业上限校验",
                    action="确认单票 <= 20%，单一申万行业 <= 30%",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="norm_2",
                    label="三线止损跟踪",
                    action="严格执行固定/ATR/MA20 最严止损线",
                    priority="medium",
                ),
            ],
        ),
        sr.PlaybookOut(
            key="retreat",
            title="退潮期降杠杆手册",
            subtitle="情绪退潮 / 警戒回撤",
            trigger_desc="市场状态进入「退潮」或组合回撤 -5% ~ -8%",
            max_position_pct=60.0,
            checklist=[
                sr.PlaybookChecklistItemOut(
                    id="ret_1",
                    label="禁止新开高 Beta 仓位",
                    action="停止买入 Beta > 1.3 的高弹性标的",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="ret_2",
                    label="兑现跌破 MA20 持仓",
                    action="对跌破 20 日均线的盈利仓位执行移动止盈",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="ret_3",
                    label="降低相关性拥挤度",
                    action="优先削减相关性 >= 0.70 的同质化持仓",
                    priority="medium",
                ),
            ],
        ),
        sr.PlaybookOut(
            key="crisis",
            title="极端风险熔断手册",
            subtitle="冰点 / 千股跌停 / 熔断回撤",
            trigger_desc="市场处于「冰点」、跌停家数 >= 50 或回撤 <= -12%",
            max_position_pct=35.0,
            checklist=[
                sr.PlaybookChecklistItemOut(
                    id="cri_1",
                    label="冻结新增开仓",
                    action="仅允许减仓与风险对冲，禁止开立新多头仓位",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="cri_2",
                    label="收紧 ATR 止损乘数",
                    action="将 ATR 止损乘数下调至 1.2×~1.5×",
                    priority="high",
                ),
                sr.PlaybookChecklistItemOut(
                    id="cri_3",
                    label="强制审计复盘",
                    action="所有违约或覆写必须录入风控审计日志后方可解锁",
                    priority="medium",
                ),
            ],
        ),
    ]

    out = sr.SystemicRiskOut(
        as_of=as_of,
        market_regime=sys_regime,
        sentiment=sentiment,
        liquidity=liquidity,
        black_swan_events=events,
        recommended_playbook_key=rec_key,
        playbooks=playbooks,
    )
    if cache is not None:
        await cache.set(cache_key, out.model_dump(mode="json"), ttl=SYSTEMIC_CACHE_TTL)
    _last_cache_hit.set(False)
    return out
