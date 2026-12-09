"""Pure institutional Strategy Engine (zero DB/network I/O, strict PIT & A-share rules)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from app.schemas.strategy import (
    ConfidenceGrade,
    CorrelationPairOut,
    FactorRules,
    IndustryExposureOut,
    RegimeSnapshotOut,
    SignalAction,
    StrategyConfig,
    StrategyEvaluateOut,
    StrategyHoldingSignalOut,
    UniverseRules,
)
from app.services.strategy_backtest import run_portfolio_backtest as run_portfolio_backtest
from app.services.strategy_templates import (
    _CORR_WARN_THRESHOLD,
    _REGIME_CAP_ATTR,
    _TRADING_DAYS_PER_YEAR,
    _build_funnel,
    _build_reason_and_basis,
    _clamp,
    _diagnose_breaches,
    _holding_signal,
)
from app.services.strategy_templates import BACKTEST_COST_NOTE as BACKTEST_COST_NOTE
from app.services.strategy_templates import STRATEGY_TEMPLATES as STRATEGY_TEMPLATES
from app.services.strategy_templates import TEMPLATE_BY_ID as TEMPLATE_BY_ID
from app.services.strategy_templates import TEMPLATE_STYLE_TAGS as TEMPLATE_STYLE_TAGS
from app.services.strategy_templates import StockSnapshotRow as StockSnapshotRow


@dataclass(frozen=True)
class _ScoredCandidate:
    row: StockSnapshotRow
    score: float
    confidence: ConfidenceGrade
    quality: float
    value: float
    trend: float
    liquidity: float


def _passes_exclusions(row: StockSnapshotRow, u: UniverseRules, as_of: date | None) -> bool:
    if (u.exclude_st and row.is_st) or (u.exclude_regulatory and row.is_regulatory_anomaly):
        return False
    if u.exclude_bse and (row.exchange == "Beijing_Stocks" or row.ts_code.endswith(".BJ")):
        return False
    if u.exclude_company_red_flags and (
        row.has_non_std_audit or (row.pledge_ratio_pct is not None and row.pledge_ratio_pct >= 30.0)
    ):
        return False
    if u.exclude_unlock_days > 0 and row.has_upcoming_unlock:
        return False
    if u.exclude_new_days > 0 and as_of is not None and row.list_date is not None:
        if (as_of - row.list_date).days < u.exclude_new_days:
            return False
    return not (u.sw_l1_allow and (row.sw_l1 or "") not in u.sw_l1_allow)


def _passes_liquidity(row: StockSnapshotRow, u: UniverseRules) -> bool:
    return u.min_avg_amount_yi <= 0 or (
        row.avg_amount_yi is not None and row.avg_amount_yi >= u.min_avg_amount_yi
    )


def _passes_factors(row: StockSnapshotRow, f: FactorRules) -> bool:
    bad = (
        (
            f.max_pe_ttm is not None
            and (row.pe_ttm is None or row.pe_ttm <= 0 or row.pe_ttm > f.max_pe_ttm)
        ),
        (f.min_roe is not None and (row.roe is None or row.roe < f.min_roe)),
        (
            f.min_ocf_to_net_profit is not None
            and (row.ocf_to_net_profit is None or row.ocf_to_net_profit < f.min_ocf_to_net_profit)
        ),
        (f.max_pb is not None and (row.pb is None or row.pb <= 0 or row.pb > f.max_pb)),
        (f.min_dv_ratio is not None and (row.dv_ratio is None or row.dv_ratio < f.min_dv_ratio)),
        (f.min_trend_r2 is not None and (row.trend_r2 is None or row.trend_r2 < f.min_trend_r2)),
        (f.require_ma_bullish and row.ma_bullish is not True),
    )
    return not any(bad)


def _filter_funnel(
    rows: Sequence[StockSnapshotRow], config: StrategyConfig, as_of: date | None
) -> tuple[list[StockSnapshotRow], list[StockSnapshotRow], list[StockSnapshotRow]]:
    u, f = config.universe, config.factors
    after_excl = [r for r in rows if _passes_exclusions(r, u, as_of)]
    after_liq = [r for r in after_excl if _passes_liquidity(r, u)]
    return after_excl, after_liq, [r for r in after_liq if _passes_factors(r, f)]


def _rank_percentiles(values: Sequence[float | None]) -> list[float]:
    valid_idx = [i for i, v in enumerate(values) if v is not None]
    out = [50.0] * len(values)
    if len(valid_idx) < 2:
        return out
    ordered = sorted(valid_idx, key=lambda i: float(values[i] or 0.0))
    span = len(ordered) - 1
    for rank, idx in enumerate(ordered):
        out[idx] = (rank / span) * 100.0
    return out


def _anchor_scores(row: StockSnapshotRow) -> tuple[float, float, float, float]:
    roe_part = _clamp(row.roe * 3.5) if row.roe is not None else 40.0
    q = (
        roe_part
        if row.ocf_to_net_profit is None
        else _clamp(0.75 * roe_part + 0.25 * _clamp(row.ocf_to_net_profit * 65.0))
    )
    pe_base = _clamp(100.0 - row.pe_ttm * 1.8) if (row.pe_ttm and row.pe_ttm > 0) else 35.0
    v = _clamp(pe_base * 0.85 + min(15.0, (row.dv_ratio or 0.0) * 3.0))
    t = _clamp(_clamp((row.trend_r2 or 0.0) * 90.0) + (10.0 if row.ma_bullish else 0.0))
    liq = _clamp(30.0 + 25.0 * math.log1p(max(0.0, row.avg_amount_yi or 0.0)))
    return q, v, t, liq


def _score_candidates(
    candidates: Sequence[StockSnapshotRow], config: StrategyConfig
) -> list[_ScoredCandidate]:
    if not candidates:
        return []
    f = config.factors
    wq, wv, wt, wl = f.weight_quality, f.weight_value, f.weight_trend, f.weight_liquidity
    w_tot = wq + wv + wt + wl
    if w_tot <= 0:
        wq = wv = wt = wl = 0.25
        w_tot = 1.0
    q_pct = _rank_percentiles([r.roe for r in candidates])
    v_pct = _rank_percentiles(
        [
            (100.0 / r.pe_ttm if r.pe_ttm and r.pe_ttm > 0 else 0.0) + (r.dv_ratio or 0.0)
            for r in candidates
        ]
    )
    t_pct = _rank_percentiles(
        [(r.trend_r2 or 0.0) + (0.15 if r.ma_bullish else 0.0) for r in candidates]
    )
    l_pct = _rank_percentiles([math.log1p(max(0.0, r.avg_amount_yi or 0.0)) for r in candidates])
    scored: list[_ScoredCandidate] = []
    for i, r in enumerate(candidates):
        aq, av, at, al = _anchor_scores(r)
        q, v, t, liq = (
            0.5 * (q_pct[i] + aq),
            0.5 * (v_pct[i] + av),
            0.5 * (t_pct[i] + at),
            0.5 * (l_pct[i] + al),
        )
        comp = round((wq * q + wv * v + wt * t + wl * liq) / w_tot, 2)
        grade: ConfidenceGrade = "A" if comp >= 80.0 else ("B" if comp >= 65.0 else "C")
        scored.append(
            _ScoredCandidate(r, comp, grade, round(q, 1), round(v, 1), round(t, 1), round(liq, 1))
        )
    scored.sort(
        key=lambda c: (
            -c.score,
            -(c.row.roe if c.row.roe is not None else -1e9),
            -(c.row.avg_amount_yi or 0.0),
            c.row.symbol,
        )
    )
    return scored


def _regime_max_pos(config: StrategyConfig, regime_state: str) -> float:
    return float(getattr(config.regime, _REGIME_CAP_ATTR.get(regime_state, "neutral_max_pos")))


def _pick_diversified(
    scored: Sequence[_ScoredCandidate], max_holdings: int, max_ind: float, max_single: float
) -> list[_ScoredCandidate]:
    if max_holdings <= 0 or not scored:
        return []
    max_per_ind = max(1, math.ceil(max_ind / max(max_single, 1e-6)))
    picked: list[_ScoredCandidate] = []
    deferred: list[_ScoredCandidate] = []
    ind_counts: dict[str, int] = {}
    for item in scored:
        ind = item.row.sw_l1 or "未分类"
        if ind_counts.get(ind, 0) < max_per_ind:
            picked.append(item)
            ind_counts[ind] = ind_counts.get(ind, 0) + 1
            if len(picked) == max_holdings:
                return picked
        else:
            deferred.append(item)
    return picked + deferred[: max(0, max_holdings - len(picked))]


def _raw_weights(picked: Sequence[_ScoredCandidate], mode: str) -> list[float]:
    if not picked:
        return []
    if mode == "equal":
        return [1.0] * len(picked)
    if mode == "confidence":
        mult = {"A": 1.15, "B": 1.0, "C": 0.85}
        return [max(1.0, c.score) * mult[c.confidence] for c in picked]
    if mode == "inverse_vol":
        vols = [float(v) for c in picked if (v := c.row.annual_volatility) and v > 0]
        fb = sorted(vols)[len(vols) // 2] if vols else 0.30
        return [
            1.0 / max(0.08, float(v) if (v := c.row.annual_volatility) and v > 0 else fb)
            for c in picked
        ]
    ind_totals: dict[str, float] = {}
    for c in picked:
        ind = c.row.sw_l1 or "未分类"
        ind_totals[ind] = ind_totals.get(ind, 0.0) + max(1.0, c.score)
    n_ind = max(1, len(ind_totals))
    return [(max(1.0, c.score) / ind_totals[c.row.sw_l1 or "未分类"]) / n_ind for c in picked]


def _project_weights(
    picked: Sequence[_ScoredCandidate],
    raw: Sequence[float],
    max_pos: float,
    max_single: float,
    max_ind: float,
) -> list[float]:
    n, tot_raw = len(picked), sum(raw)
    if n == 0 or max_pos <= 0.0 or tot_raw <= 0:
        return [0.0] * n
    w = [max_pos * r / tot_raw for r in raw]
    inds = [c.row.sw_l1 or "未分类" for c in picked]
    for _ in range(25):
        w = [min(x, max_single) for x in w]
        ind_sum: dict[str, float] = {}
        for i, ind in enumerate(inds):
            ind_sum[ind] = ind_sum.get(ind, 0.0) + w[i]
        for ind, s_val in ind_sum.items():
            if s_val > max_ind + 1e-9:
                scale = max_ind / s_val
                for i, cur in enumerate(inds):
                    if cur == ind:
                        w[i] *= scale
                ind_sum[ind] = max_ind
        rem = max_pos - sum(w)
        if rem <= 1e-6:
            break
        unlocked = [
            i for i in range(n) if w[i] < max_single - 1e-7 and ind_sum[inds[i]] < max_ind - 1e-7
        ]
        u_raw = sum(raw[i] for i in unlocked)
        if not unlocked or u_raw <= 0:
            break
        for i in unlocked:
            add = min(max_single - w[i], max_ind - ind_sum[inds[i]], rem * (raw[i] / u_raw))
            if add > 0:
                w[i] += add
                ind_sum[inds[i]] += add
    return w


def _allocate_weights(
    scored: Sequence[_ScoredCandidate], config: StrategyConfig, regime_state: str
) -> tuple[list[_ScoredCandidate], list[float], float]:
    reg, max_pos = config.regime, _regime_max_pos(config, regime_state)
    if max_pos <= 0.0 or not scored:
        return [], [], max_pos
    picked = _pick_diversified(
        scored, reg.max_holdings, reg.max_industry_weight, reg.max_single_weight
    )
    weights = _project_weights(
        picked,
        _raw_weights(picked, reg.weighting_mode),
        max_pos,
        reg.max_single_weight,
        reg.max_industry_weight,
    )
    active = [(c, w) for c, w in zip(picked, weights) if w > 1e-5]
    return [c for c, _ in active], [w for _, w in active], max_pos


def select_top_candidate_symbols(
    rows: Sequence[StockSnapshotRow], config: StrategyConfig, *, as_of: date | None, limit: int = 30
) -> list[str]:
    """Pre-select top candidate symbols so service can fetch 60D closes cleanly."""
    if not rows:
        return []
    _, _, after_fac = _filter_funnel(rows, config, as_of)
    return [c.row.symbol for c in _score_candidates(after_fac, config)[:limit]]


def _pearson_corr(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = min(len(xs), len(ys))
    if n < 10:
        return None
    ax, ay = xs[-n:], ys[-n:]
    mx, my = sum(ax) / n, sum(ay) / n
    vx, vy = sum((x - mx) ** 2 for x in ax), sum((y - my) ** 2 for y in ay)
    if vx <= 1e-12 or vy <= 1e-12:
        return None
    return max(
        -1.0, min(1.0, sum((x - mx) * (y - my) for x, y in zip(ax, ay)) / math.sqrt(vx * vy))
    )


def _series_ann_vol(rets: Sequence[float]) -> float | None:
    if len(rets) < 10:
        return None
    mean = sum(rets) / len(rets)
    return math.sqrt((sum((r - mean) ** 2 for r in rets) / len(rets)) * _TRADING_DAYS_PER_YEAR)


def _build_exit_signals(
    rows: Sequence[StockSnapshotRow],
    scored: Sequence[_ScoredCandidate],
    picked_syms: set[str],
    held_set: set[str],
    config: StrategyConfig,
    as_of: date | None,
) -> tuple[list[StrategyHoldingSignalOut], int]:
    if not held_set:
        return [], 0
    row_by_sym, scored_by_sym = {r.symbol: r for r in rows}, {c.row.symbol: c for c in scored}
    exit_signals, compared = [], 0
    for sym in sorted(held_set):
        if (row := row_by_sym.get(sym)) is None:
            continue
        compared += 1
        if sym in picked_syms:
            continue
        breaches = _diagnose_breaches(row, config, as_of)
        if sc := scored_by_sym.get(sym):
            dims, comp_s = (sc.quality, sc.value, sc.trend, sc.liquidity), sc.score
        else:
            dims = tuple(round(v, 1) for v in _anchor_scores(row))  # type: ignore[assignment]
            comp_s = round(0.35 * dims[0] + 0.30 * dims[1] + 0.20 * dims[2] + 0.15 * dims[3], 2)
        if breaches:
            act_out: SignalAction = "exit"
            reason_out = f"持仓触发证伪/排雷：{'；'.join(breaches[:2])}"
            inv_out = "已触及退出红线，建议按纪律清仓并在决策日志记录归因"
            basis_out = [f"触发项：{b}" for b in breaches]
        else:
            act_out = "trim"
            reason_out = (
                f"综合评分 {comp_s:.1f} 滑出前 {config.regime.max_holdings} 目标席位，建议减仓兑现"
            )
            inv_out = "仍符合基本面底线但相对性价比转弱，建议分批减仓"
            basis_out = [
                f"通过硬排雷与因子底线，但当前截面排名落出 Top {config.regime.max_holdings}",
                f"当前估值 PE(TTM) {row.pe_ttm:.1f}" if row.pe_ttm else "当前 PE(TTM) --",
            ]
        exit_signals.append(
            _holding_signal(
                row,
                act_out,
                "C" if act_out == "exit" else "B",
                0.0,
                comp_s,
                dims,
                reason_out,
                inv_out,
                basis_out,
            )
        )
    return exit_signals, compared


def _compute_corr_and_vol(
    signals: Sequence[StrategyHoldingSignalOut],
    weight_pcts: Sequence[float],
    returns_60d_by_symbol: Mapping[str, Sequence[float]],
) -> tuple[list[CorrelationPairOut], float | None]:
    pair_corrs: dict[tuple[str, str], float] = {}
    corr_items: list[CorrelationPairOut] = []
    for i, sa in enumerate(signals):
        if not (ra := returns_60d_by_symbol.get(sa.symbol)):
            continue
        for j in range(i + 1, len(signals)):
            sb = signals[j]
            if (rb := returns_60d_by_symbol.get(sb.symbol)) and (
                corr := _pearson_corr(ra, rb)
            ) is not None:
                pair_corrs[(sa.symbol, sb.symbol)] = pair_corrs[(sb.symbol, sa.symbol)] = corr
                corr_items.append(
                    CorrelationPairOut(
                        symbol_a=sa.symbol,
                        name_a=sa.name,
                        symbol_b=sb.symbol,
                        name_b=sb.name,
                        corr=round(corr, 3),
                        warning=corr >= _CORR_WARN_THRESHOLD,
                    )
                )
    corr_items.sort(key=lambda p: (-abs(p.corr), p.symbol_a, p.symbol_b))
    port_vol_pct: float | None = None
    if signals:
        sig_vols = [
            s.annual_volatility
            if (s.annual_volatility is not None and s.annual_volatility > 0)
            else _series_ann_vol(returns_60d_by_symbol.get(s.symbol, ()))
            for s in signals
        ]
        if valid_vols := [v for v in sig_vols if v is not None and v > 0]:
            fb = sum(valid_vols) / len(valid_vols)
            vols = [v if (v is not None and v > 0) else fb for v in sig_vols]
            var = sum(
                (weight_pcts[i] / 100.0)
                * (weight_pcts[j] / 100.0)
                * vols[i]
                * vols[j]
                * (1.0 if i == j else pair_corrs.get((si.symbol, sj.symbol), 0.30))
                for i, si in enumerate(signals)
                for j, sj in enumerate(signals)
            )
            port_vol_pct = round(math.sqrt(max(0.0, var)) * 100.0, 2)
    return corr_items[:10], port_vol_pct


def evaluate_snapshot(
    rows: Sequence[StockSnapshotRow],
    config: StrategyConfig,
    *,
    as_of: date | None,
    regime_state: str,
    regime_available: bool,
    regime_duration_days: int | None,
    sentiment_pct: float | None,
    regime_as_of: str | None,
    returns_60d_by_symbol: Mapping[str, Sequence[float]],
    benchmark_industry_weights: Mapping[str, float],
    held_symbols: Sequence[str] | None = None,
) -> StrategyEvaluateOut:
    """Evaluate strategy rules purely on a cross-sectional snapshot."""
    max_pos_pct = round(_regime_max_pos(config, regime_state) * 100.0, 2)
    reg_out = RegimeSnapshotOut(
        state=regime_state,
        available=regime_available,
        duration_days=regime_duration_days,
        sentiment_pct=sentiment_pct,
        recommended_max_pos_pct=max_pos_pct,
        allocated_pos_pct=0.0,
        as_of=regime_as_of,
    )
    if not rows:
        return StrategyEvaluateOut(
            as_of=as_of.isoformat() if as_of else None,
            data_available=False,
            missing_reason="暂无可用截面行情与估值数据，请先完成行情与每日指标同步。",
            regime=reg_out,
            funnel=_build_funnel((0, 0, 0, 0, 0), config, max_pos_pct),
            signals=[],
            industry_exposure=[],
            correlation_pairs=[],
            portfolio_vol_est_pct=None,
            concentration_hhi=None,
            cash_buffer_pct=100.0,
        )

    after_excl, after_liq, after_fac = _filter_funnel(rows, config, as_of)
    scored = _score_candidates(after_fac, config)
    picked, weights, _ = _allocate_weights(scored, config, regime_state)
    max_single_pct = round(config.regime.max_single_weight * 100.0, 2)
    weight_pcts = [min(max_single_pct, round(w * 100.0, 2)) for w in weights]
    allocated_pct = round(sum(weight_pcts), 2)
    if allocated_pct > max_pos_pct and weight_pcts:
        weight_pcts[-1] = round(
            max(0.0, weight_pcts[-1] - round(allocated_pct - max_pos_pct, 2)), 2
        )
        allocated_pct = round(sum(weight_pcts), 2)

    held_set = {s.strip() for s in (held_symbols or ()) if s and s.strip()}
    active_signals = [
        _holding_signal(
            c.row,
            (("add" if c.confidence == "A" else "hold") if c.row.symbol in held_set else "buy")
            if held_set
            else (
                "buy"
                if c.confidence == "A" and regime_state != "退潮"
                else (
                    "add"
                    if c.confidence in ("A", "B") and regime_state in ("修复", "冰点", "中性")
                    else "hold"
                )
            ),
            c.confidence,
            w_pct,
            c.score,
            (c.quality, c.value, c.trend, c.liquidity),
            *_build_reason_and_basis(c.row, c.score, c.confidence, config, as_of),
        )
        for c, w_pct in zip(picked, weight_pcts)
    ]
    exit_signals, watchlist_compared = _build_exit_signals(
        rows, scored, {s.symbol for s in active_signals}, held_set, config, as_of
    )
    tot_bm = sum(max(0.0, v) for v in benchmark_industry_weights.values())
    bench_norm = (
        {k: v * (100.0 if tot_bm <= 1.5 else 1.0) for k, v in benchmark_industry_weights.items()}
        if tot_bm > 0
        else {}
    )
    ind_agg: dict[str, tuple[float, int]] = {}
    for sig in active_signals:
        ind = sig.sw_l1 or "未分类"
        pw, pc = ind_agg.get(ind, (0.0, 0))
        ind_agg[ind] = (pw + sig.target_weight_pct, pc + 1)
    industry_exposure = sorted(
        [
            IndustryExposureOut(
                sw_l1=ind,
                weight_pct=round(ws, 2),
                benchmark_pct=round(bench_norm.get(ind, 0.0), 2),
                active_pct=round(ws - bench_norm.get(ind, 0.0), 2),
                count=cnt,
            )
            for ind, (ws, cnt) in ind_agg.items()
        ],
        key=lambda x: (-x.weight_pct, x.sw_l1),
    )
    hhi = (
        round(sum((wp / allocated_pct) ** 2 for wp in weight_pcts), 4)
        if allocated_pct > 0 and weight_pcts
        else None
    )
    corr_items, port_vol_pct = _compute_corr_and_vol(
        active_signals, weight_pcts, returns_60d_by_symbol
    )
    return StrategyEvaluateOut(
        as_of=as_of.isoformat() if as_of else None,
        data_available=True,
        missing_reason=None,
        regime=reg_out.model_copy(update={"allocated_pos_pct": allocated_pct}),
        funnel=_build_funnel(
            (len(rows), len(after_excl), len(after_liq), len(after_fac), len(active_signals)),
            config,
            max_pos_pct,
        ),
        signals=active_signals + exit_signals,
        industry_exposure=industry_exposure,
        correlation_pairs=corr_items,
        portfolio_vol_est_pct=port_vol_pct,
        concentration_hhi=hhi,
        cash_buffer_pct=round(max(0.0, 100.0 - allocated_pct), 2),
        watchlist_compared_count=watchlist_compared,
        exit_warning_count=len(exit_signals),
    )
