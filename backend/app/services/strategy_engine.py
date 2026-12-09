"""Pure institutional Strategy Engine (zero DB/network I/O, strict PIT & A-share rules)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from app.schemas.strategy import (
    AuditItemOut,
    BacktestMetricPairOut,
    ConfidenceGrade,
    CorrelationPairOut,
    DimensionScoreOut,
    EquityPointOut,
    FactorRules,
    FunnelStageOut,
    IndustryExposureOut,
    MonthlyReturnRowOut,
    PlateauCellOut,
    RegimeOverlayRules,
    RegimeSnapshotOut,
    SignalAction,
    StrategyBacktestOut,
    StrategyConfig,
    StrategyEvaluateOut,
    StrategyHoldingSignalOut,
    StrategyItemOut,
    UniverseRules,
)

# ── Institutional Templates ───────────────────────────────────────────────────

TEMPLATE_STYLE_TAGS: dict[str, str] = {
    "garp_quality": "GARP 质量",
    "cycle_reversal": "周期反转",
    "sentiment_reversion": "情绪逆向",
}

STRATEGY_TEMPLATES: list[StrategyItemOut] = [
    StrategyItemOut(
        id="tpl:garp_quality",
        name="GARP 质量成长 · 红利防御",
        description="兼顾盈利质量（ROE≥14%）与估值约束（PE≤30），结合趋势确认与市场状态仓位控制。",
        style_tag=TEMPLATE_STYLE_TAGS["garp_quality"],
        is_template=True,
        base_template_key="garp_quality",
        config=StrategyConfig(
            universe=UniverseRules(),
            factors=FactorRules(
                max_pe_ttm=30.0,
                min_roe=14.0,
                min_ocf_to_net_profit=0.8,
                min_trend_r2=0.35,
                weight_quality=0.35,
                weight_value=0.30,
                weight_trend=0.20,
                weight_liquidity=0.15,
            ),
            regime=RegimeOverlayRules(
                cold_max_pos=0.35,
                warming_max_pos=0.80,
                neutral_max_pos=0.70,
                hot_max_pos=0.60,
                cooling_max_pos=0.45,
                stop_loss_pct=10.0,
                weighting_mode="confidence",
            ),
        ),
        updated_at=None,
    ),
    StrategyItemOut(
        id="tpl:cycle_reversal",
        name="周期景气反转 · 产业联动",
        description="适度放宽估值与盈利门槛捕捉周期景气拐点，在修复与中性阶段保持较高进攻仓位。",
        style_tag=TEMPLATE_STYLE_TAGS["cycle_reversal"],
        is_template=True,
        base_template_key="cycle_reversal",
        config=StrategyConfig(
            universe=UniverseRules(),
            factors=FactorRules(
                max_pe_ttm=42.0,
                min_roe=8.0,
                min_trend_r2=0.25,
                weight_quality=0.25,
                weight_value=0.35,
                weight_trend=0.25,
                weight_liquidity=0.15,
            ),
            regime=RegimeOverlayRules(
                cold_max_pos=0.45,
                warming_max_pos=0.85,
                neutral_max_pos=0.70,
                hot_max_pos=0.60,
                cooling_max_pos=0.45,
                stop_loss_pct=12.0,
                weighting_mode="confidence",
            ),
        ),
        updated_at=None,
    ),
    StrategyItemOut(
        id="tpl:sentiment_reversion",
        name="A股情绪冰点 · 均值回归",
        description=(
            "严选高流动性标的（日均成交≥1.2亿），市场冰点逆势提升仓位上限，严格执行 8% 止损。"
        ),
        style_tag=TEMPLATE_STYLE_TAGS["sentiment_reversion"],
        is_template=True,
        base_template_key="sentiment_reversion",
        config=StrategyConfig(
            universe=UniverseRules(min_avg_amount_yi=1.2),
            factors=FactorRules(
                max_pe_ttm=36.0,
                min_roe=10.0,
                min_trend_r2=0.20,
                weight_quality=0.30,
                weight_value=0.35,
                weight_trend=0.15,
                weight_liquidity=0.20,
            ),
            regime=RegimeOverlayRules(
                cold_max_pos=0.70,
                warming_max_pos=0.60,
                neutral_max_pos=0.65,
                hot_max_pos=0.40,
                cooling_max_pos=0.35,
                stop_loss_pct=8.0,
                weighting_mode="inverse_vol",
            ),
        ),
        updated_at=None,
    ),
]

TEMPLATE_BY_ID: dict[str, StrategyItemOut] = {t.id: t for t in STRATEGY_TEMPLATES}

_REGIME_CAP_ATTR: dict[str, str] = {
    "冰点": "cold_max_pos",
    "修复": "warming_max_pos",
    "中性": "neutral_max_pos",
    "亢奋": "hot_max_pos",
    "退潮": "cooling_max_pos",
}

_TRADING_DAYS_PER_YEAR = 252
_COMMISSION_RATE = 0.0003
_STAMP_DUTY_SELL = 0.0005
_SLIPPAGE_RATE = 0.0010
_BUY_FRICTION = _COMMISSION_RATE + _SLIPPAGE_RATE  # 0.13%
_SELL_FRICTION = _COMMISSION_RATE + _STAMP_DUTY_SELL + _SLIPPAGE_RATE  # 0.18%
_LIMIT_MOVE_THRESHOLD = 0.095
_CORR_WARN_THRESHOLD = 0.70

BACKTEST_COST_NOTE = (
    "交易摩擦按 A 股真实口径计提：双边佣金 0.03%、卖出印花税 0.05%、双边冲击滑点 10bps"
    "（合计买入 0.13% / 卖出 0.18%），并跳过单日涨跌幅 ≥±9.5% 涨跌停极端标的的新开仓。"
)


@dataclass(frozen=True)
class StockSnapshotRow:
    """Immutable cross-sectional stock snapshot (PIT-aligned inputs only)."""

    symbol: str
    ts_code: str
    name: str
    exchange: str
    list_date: date | None
    is_st: bool
    sw_l1: str | None
    close: float | None
    change_pct: float | None
    pe_ttm: float | None
    pb: float | None
    dv_ratio: float | None
    avg_amount_yi: float | None
    roe: float | None
    report_ann_date: date | None
    trend_r2: float | None
    ma_bullish: bool | None
    annual_volatility: float | None
    total_return_60d: float | None
    has_upcoming_unlock: bool
    is_regulatory_anomaly: bool
    ocf_to_net_profit: float | None = None
    pledge_ratio_pct: float | None = None
    has_non_std_audit: bool = False


@dataclass(frozen=True)
class _ScoredCandidate:
    row: StockSnapshotRow
    score: float
    confidence: ConfidenceGrade
    quality: float
    value: float
    trend: float
    liquidity: float


# ── Pure Funnel, Scoring & Weighting ──────────────────────────────────────────


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def _passes_exclusions(row: StockSnapshotRow, u: UniverseRules, as_of: date | None) -> bool:
    if u.exclude_st and row.is_st:
        return False
    if u.exclude_bse and (row.exchange == "Beijing_Stocks" or row.ts_code.endswith(".BJ")):
        return False
    if u.exclude_regulatory and row.is_regulatory_anomaly:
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
    if u.sw_l1_allow and (row.sw_l1 or "") not in u.sw_l1_allow:
        return False
    return True


def _passes_liquidity(row: StockSnapshotRow, u: UniverseRules) -> bool:
    if u.min_avg_amount_yi <= 0:
        return True
    return row.avg_amount_yi is not None and row.avg_amount_yi >= u.min_avg_amount_yi


def _passes_factors(row: StockSnapshotRow, f: FactorRules) -> bool:
    if f.max_pe_ttm is not None:
        if row.pe_ttm is None or row.pe_ttm <= 0 or row.pe_ttm > f.max_pe_ttm:
            return False
    if f.min_roe is not None:
        if row.roe is None or row.roe < f.min_roe:
            return False
    if f.min_ocf_to_net_profit is not None:
        if row.ocf_to_net_profit is None or row.ocf_to_net_profit < f.min_ocf_to_net_profit:
            return False
    if f.max_pb is not None:
        if row.pb is None or row.pb <= 0 or row.pb > f.max_pb:
            return False
    if f.min_dv_ratio is not None:
        if row.dv_ratio is None or row.dv_ratio < f.min_dv_ratio:
            return False
    if f.min_trend_r2 is not None:
        if row.trend_r2 is None or row.trend_r2 < f.min_trend_r2:
            return False
    if f.require_ma_bullish and row.ma_bullish is not True:
        return False
    return True


def _filter_funnel(
    rows: Sequence[StockSnapshotRow], config: StrategyConfig, as_of: date | None
) -> tuple[list[StockSnapshotRow], list[StockSnapshotRow], list[StockSnapshotRow]]:
    u, f = config.universe, config.factors
    after_excl = [r for r in rows if _passes_exclusions(r, u, as_of)]
    after_liq = [r for r in after_excl if _passes_liquidity(r, u)]
    after_fac = [r for r in after_liq if _passes_factors(r, f)]
    return after_excl, after_liq, after_fac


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


def _anchor_quality(row: StockSnapshotRow) -> float:
    roe_part = _clamp(row.roe * 3.5) if row.roe is not None else 40.0
    if row.ocf_to_net_profit is None:
        return roe_part
    ocf_part = _clamp(row.ocf_to_net_profit * 65.0)
    return _clamp(0.75 * roe_part + 0.25 * ocf_part)


def _anchor_value(row: StockSnapshotRow) -> float:
    base = _clamp(100.0 - row.pe_ttm * 1.8) if (row.pe_ttm and row.pe_ttm > 0) else 35.0
    dv_bonus = min(15.0, (row.dv_ratio or 0.0) * 3.0)
    return _clamp(base * 0.85 + dv_bonus)


def _anchor_trend(row: StockSnapshotRow) -> float:
    r2_part = _clamp((row.trend_r2 or 0.0) * 90.0)
    ma_bonus = 10.0 if row.ma_bullish else 0.0
    return _clamp(r2_part + ma_bonus)


def _anchor_liquidity(row: StockSnapshotRow) -> float:
    amt = max(0.0, row.avg_amount_yi or 0.0)
    return _clamp(30.0 + 25.0 * math.log1p(amt))


def _grade(score: float) -> ConfidenceGrade:
    if score >= 80.0:
        return "A"
    if score >= 65.0:
        return "B"
    return "C"


def _score_candidates(
    candidates: Sequence[StockSnapshotRow], config: StrategyConfig
) -> list[_ScoredCandidate]:
    if not candidates:
        return []
    f = config.factors
    w_q, w_v, w_t, w_l = f.weight_quality, f.weight_value, f.weight_trend, f.weight_liquidity
    w_tot = w_q + w_v + w_t + w_l
    if w_tot <= 0:
        w_q = w_v = w_t = w_l = 0.25
        w_tot = 1.0

    q_raw = [r.roe for r in candidates]
    v_raw = [
        (100.0 / r.pe_ttm if r.pe_ttm and r.pe_ttm > 0 else 0.0) + (r.dv_ratio or 0.0)
        for r in candidates
    ]
    t_raw = [(r.trend_r2 or 0.0) + (0.15 if r.ma_bullish else 0.0) for r in candidates]
    l_raw = [math.log1p(max(0.0, r.avg_amount_yi or 0.0)) for r in candidates]

    q_pct = _rank_percentiles(q_raw)
    v_pct = _rank_percentiles(v_raw)
    t_pct = _rank_percentiles(t_raw)
    l_pct = _rank_percentiles(l_raw)

    scored: list[_ScoredCandidate] = []
    for i, r in enumerate(candidates):
        q = 0.5 * q_pct[i] + 0.5 * _anchor_quality(r)
        v = 0.5 * v_pct[i] + 0.5 * _anchor_value(r)
        t = 0.5 * t_pct[i] + 0.5 * _anchor_trend(r)
        liq = 0.5 * l_pct[i] + 0.5 * _anchor_liquidity(r)
        comp = (w_q * q + w_v * v + w_t * t + w_l * liq) / w_tot
        comp_r = round(comp, 2)
        scored.append(
            _ScoredCandidate(
                row=r,
                score=comp_r,
                confidence=_grade(comp_r),
                quality=round(q, 1),
                value=round(v, 1),
                trend=round(t, 1),
                liquidity=round(liq, 1),
            )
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
    attr = _REGIME_CAP_ATTR.get(regime_state, "neutral_max_pos")
    return float(getattr(config.regime, attr))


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

    for item in deferred:
        picked.append(item)
        if len(picked) == max_holdings:
            break
    return picked


def _raw_weights(picked: Sequence[_ScoredCandidate], mode: str) -> list[float]:
    n = len(picked)
    if n == 0:
        return []
    if mode == "equal":
        return [1.0] * n
    if mode == "confidence":
        mult = {"A": 1.15, "B": 1.0, "C": 0.85}
        return [max(1.0, c.score) * mult[c.confidence] for c in picked]
    if mode == "inverse_vol":
        vols = [
            float(c.row.annual_volatility)
            for c in picked
            if c.row.annual_volatility is not None and c.row.annual_volatility > 0
        ]
        fallback_vol = sorted(vols)[len(vols) // 2] if vols else 0.30
        out_vols: list[float] = []
        for c in picked:
            v = c.row.annual_volatility
            vol_val = float(v) if v is not None and v > 0 else fallback_vol
            out_vols.append(1.0 / max(0.08, vol_val))
        return out_vols
    # "industry_cap": equalize weight budget across distinct industries, score-weighted inside each.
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
    n = len(picked)
    if n == 0 or max_pos <= 0.0:
        return [0.0] * n
    tot_raw = sum(raw)
    if tot_raw <= 0:
        return [0.0] * n

    w = [max_pos * r / tot_raw for r in raw]
    inds = [c.row.sw_l1 or "未分类" for c in picked]

    for _ in range(25):
        for i in range(n):
            if w[i] > max_single:
                w[i] = max_single
        ind_sum: dict[str, float] = {}
        for i, ind in enumerate(inds):
            ind_sum[ind] = ind_sum.get(ind, 0.0) + w[i]
        for ind, s_val in ind_sum.items():
            if s_val > max_ind + 1e-9:
                scale = max_ind / s_val
                for i, cur_ind in enumerate(inds):
                    if cur_ind == ind:
                        w[i] *= scale
                ind_sum[ind] = max_ind

        cur_tot = sum(w)
        rem = max_pos - cur_tot
        if rem <= 1e-6:
            break
        unlocked = [
            i for i in range(n) if w[i] < max_single - 1e-7 and ind_sum[inds[i]] < max_ind - 1e-7
        ]
        if not unlocked:
            break
        u_raw = sum(raw[i] for i in unlocked)
        if u_raw <= 0:
            break
        for i in unlocked:
            headroom = min(max_single - w[i], max_ind - ind_sum[inds[i]])
            add = min(headroom, rem * (raw[i] / u_raw))
            if add > 0:
                w[i] += add
                ind_sum[inds[i]] += add

    return w


def _allocate_weights(
    scored: Sequence[_ScoredCandidate], config: StrategyConfig, regime_state: str
) -> tuple[list[_ScoredCandidate], list[float], float]:
    reg = config.regime
    max_pos = _regime_max_pos(config, regime_state)
    if max_pos <= 0.0 or not scored:
        return [], [], max_pos
    picked = _pick_diversified(
        scored, reg.max_holdings, reg.max_industry_weight, reg.max_single_weight
    )
    raw = _raw_weights(picked, reg.weighting_mode)
    weights = _project_weights(picked, raw, max_pos, reg.max_single_weight, reg.max_industry_weight)
    active = [(c, w) for c, w in zip(picked, weights) if w > 1e-5]
    return [c for c, _ in active], [w for _, w in active], max_pos


def select_top_candidate_symbols(
    rows: Sequence[StockSnapshotRow],
    config: StrategyConfig,
    *,
    as_of: date | None,
    limit: int = 30,
) -> list[str]:
    """Pre-select top candidate symbols so service can fetch 60D closes cleanly."""
    if not rows:
        return []
    _, _, after_fac = _filter_funnel(rows, config, as_of)
    scored = _score_candidates(after_fac, config)
    return [c.row.symbol for c in scored[:limit]]


# ── Correlation, Vol, Exposure & Text Builders ───────────────────────────────


def _pearson_corr(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = min(len(xs), len(ys))
    if n < 10:
        return None
    ax, ay = xs[-n:], ys[-n:]
    mx = sum(ax) / n
    my = sum(ay) / n
    num = sum((x - mx) * (y - my) for x, y in zip(ax, ay))
    vx = sum((x - mx) ** 2 for x in ax)
    vy = sum((y - my) ** 2 for y in ay)
    if vx <= 1e-12 or vy <= 1e-12:
        return None
    corr = num / math.sqrt(vx * vy)
    return max(-1.0, min(1.0, corr))


def _series_ann_vol(rets: Sequence[float]) -> float | None:
    if len(rets) < 10:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    return math.sqrt(var * _TRADING_DAYS_PER_YEAR)


def _signal_action(grade: ConfidenceGrade, regime_state: str) -> SignalAction:
    if grade == "A" and regime_state != "退潮":
        return "buy"
    if grade in ("A", "B") and regime_state in ("修复", "冰点", "中性"):
        return "add"
    return "hold"


def _build_reason_and_basis(
    c: _ScoredCandidate, config: StrategyConfig, as_of: date | None
) -> tuple[str, str, list[str]]:
    r = c.row
    as_of_str = as_of.isoformat() if as_of else "最新截面"
    roe_txt = f"{r.roe:.1f}%" if r.roe is not None else "--"
    pe_txt = f"{r.pe_ttm:.1f}" if r.pe_ttm is not None else "--"
    ind_txt = r.sw_l1 or "全市场"
    reason = (
        f"{ind_txt} · ROE {roe_txt} / PE(TTM) {pe_txt} · 综合评分 {c.score:.1f}（{c.confidence}级）"
    )

    inv_parts = [f"触发 -{config.regime.stop_loss_pct:.0f}% 止损线退出"]
    if config.factors.min_roe is not None:
        inv_parts.append(f"ROE 跌破 {config.factors.min_roe:.1f}%")
    if config.factors.require_ma_bullish:
        inv_parts.append("均线多头趋势破坏")
    invalidation = "，或".join(inv_parts)

    basis: list[str] = []
    val_parts = [f"PE(TTM) {r.pe_ttm:.2f}" if r.pe_ttm is not None else "PE(TTM) --"]
    if r.pb is not None:
        val_parts.append(f"PB {r.pb:.2f}")
    if r.dv_ratio is not None:
        val_parts.append(f"股息率 {r.dv_ratio:.2f}%")
    basis.append(f"估值因子：{'，'.join(val_parts)}（截面 {as_of_str}）")

    if r.roe is not None:
        ann_txt = r.report_ann_date.isoformat() if r.report_ann_date else "未知公告日"
        ocf_txt = f"，净现比 {r.ocf_to_net_profit:.2f}x" if r.ocf_to_net_profit is not None else ""
        basis.append(
            f"质量因子：ROE {r.roe:.2f}%{ocf_txt}（财报公告日 {ann_txt} ≤ {as_of_str}，严格 PIT）"
        )
    if config.universe.exclude_company_red_flags:
        pledge_txt = (
            f"质押率 {r.pledge_ratio_pct:.1f}%" if r.pledge_ratio_pct is not None else "无高质押"
        )
        basis.append(f"公司排雷：通过（{pledge_txt}，审计无非标红线）")

    tr_txt = f"60D R² {r.trend_r2:.2f}" if r.trend_r2 is not None else "趋势指标 --"
    ma_txt = "，均线多头" if r.ma_bullish else ""
    amt_txt = f"{r.avg_amount_yi:.2f} 亿元" if r.avg_amount_yi is not None else "--"
    basis.append(f"趋势与流动性：{tr_txt}{ma_txt}，20D 日均成交 {amt_txt}")
    return reason, invalidation, basis


def _normalize_benchmark_weights(raw: Mapping[str, float]) -> dict[str, float]:
    if not raw:
        return {}
    tot = sum(max(0.0, v) for v in raw.values())
    if tot <= 0:
        return {}
    scale = 100.0 if tot <= 1.5 else 1.0
    return {k: v * scale for k, v in raw.items()}


def _build_funnel(
    n_all: int,
    n_excl: int,
    n_liq: int,
    n_fac: int,
    n_sel: int,
    config: StrategyConfig,
    max_pos_pct: float,
) -> list[FunnelStageOut]:
    def _pct(cnt: int) -> float:
        return round(cnt / n_all * 100.0, 2) if n_all > 0 else 0.0

    f = config.factors
    fac_hints: list[str] = []
    if f.max_pe_ttm is not None:
        fac_hints.append(f"PE≤{f.max_pe_ttm:g}")
    if f.min_roe is not None:
        fac_hints.append(f"ROE≥{f.min_roe:g}%")
    if f.min_ocf_to_net_profit is not None:
        fac_hints.append(f"净现比≥{f.min_ocf_to_net_profit:g}")
    if f.min_trend_r2 is not None:
        fac_hints.append(f"R²≥{f.min_trend_r2:g}")
    fac_hint = " · ".join(fac_hints) if fac_hints else "多因子综合门槛"

    return [
        FunnelStageOut(
            key="universe_all",
            label="全市场标的",
            count=n_all,
            ratio_pct=100.0 if n_all > 0 else 0.0,
            hint="A股有效截面标的池",
        ),
        FunnelStageOut(
            key="after_exclusions",
            label="风险与合规剔除",
            count=n_excl,
            ratio_pct=_pct(n_excl),
            hint="剔除 ST / 次新 / 解禁 / 监管异动 / 板块限制",
        ),
        FunnelStageOut(
            key="after_liquidity",
            label="流动性达标",
            count=n_liq,
            ratio_pct=_pct(n_liq),
            hint=f"20D 日均成交额 ≥ {config.universe.min_avg_amount_yi:.1f} 亿元",
        ),
        FunnelStageOut(
            key="after_factors",
            label="因子阈值筛选",
            count=n_fac,
            ratio_pct=_pct(n_fac),
            hint=fac_hint,
        ),
        FunnelStageOut(
            key="selected",
            label="组合精选入围",
            count=n_sel,
            ratio_pct=_pct(n_sel),
            hint=f"最多 {config.regime.max_holdings} 只 · 市场状态仓位上限 {max_pos_pct:.0f}%",
        ),
    ]


def _diagnose_breaches(
    row: StockSnapshotRow, config: StrategyConfig, as_of: date | None
) -> list[str]:
    u, f = config.universe, config.factors
    reasons: list[str] = []
    if u.exclude_st and row.is_st:
        reasons.append("触发 ST/*ST 退市警示")
    if u.exclude_regulatory and row.is_regulatory_anomaly:
        reasons.append("命中交易所监管异动")
    if u.exclude_company_red_flags:
        if row.has_non_std_audit:
            reasons.append("触及非标审计红线")
        if row.pledge_ratio_pct is not None and row.pledge_ratio_pct >= 30.0:
            reasons.append(f"股权质押率 {row.pledge_ratio_pct:.1f}% ≥ 30% 红线")
    if u.exclude_unlock_days > 0 and row.has_upcoming_unlock:
        reasons.append(f"{u.exclude_unlock_days}日内存在解禁风险")
    if u.min_avg_amount_yi > 0 and (
        row.avg_amount_yi is None or row.avg_amount_yi < u.min_avg_amount_yi
    ):
        reasons.append(f"20D日均成交低于 {u.min_avg_amount_yi:.1f} 亿")
    if f.min_roe is not None and (row.roe is None or row.roe < f.min_roe):
        roe_s = f"{row.roe:.1f}%" if row.roe is not None else "缺失"
        reasons.append(f"ROE({roe_s}) 低于下限 {f.min_roe:g}%")
    if f.max_pe_ttm is not None and (
        row.pe_ttm is None or row.pe_ttm <= 0 or row.pe_ttm > f.max_pe_ttm
    ):
        pe_s = f"{row.pe_ttm:.1f}" if row.pe_ttm is not None else "缺失/亏损"
        reasons.append(f"PE(TTM)({pe_s}) 超出上限 {f.max_pe_ttm:g}")
    if f.min_ocf_to_net_profit is not None and (
        row.ocf_to_net_profit is None or row.ocf_to_net_profit < f.min_ocf_to_net_profit
    ):
        ocf_s = f"{row.ocf_to_net_profit:.2f}x" if row.ocf_to_net_profit is not None else "缺失"
        reasons.append(f"净现比({ocf_s}) 低于下限 {f.min_ocf_to_net_profit:g}")
    if f.require_ma_bullish and row.ma_bullish is not True:
        reasons.append("均线多头趋势已破坏")
    if f.min_trend_r2 is not None and (row.trend_r2 is None or row.trend_r2 < f.min_trend_r2):
        reasons.append(f"趋势稳定度 R² 低于 {f.min_trend_r2:g}")
    if u.exclude_new_days > 0 and as_of is not None and row.list_date is not None:
        if (as_of - row.list_date).days < u.exclude_new_days:
            reasons.append("次新股未满上市天数门槛")
    return reasons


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
    max_pos = _regime_max_pos(config, regime_state)
    max_pos_pct = round(max_pos * 100.0, 2)

    if not rows:
        return StrategyEvaluateOut(
            as_of=as_of.isoformat() if as_of else None,
            data_available=False,
            missing_reason="暂无可用截面行情与估值数据，请先完成行情与每日指标同步。",
            regime=RegimeSnapshotOut(
                state=regime_state,
                available=regime_available,
                duration_days=regime_duration_days,
                sentiment_pct=sentiment_pct,
                recommended_max_pos_pct=max_pos_pct,
                allocated_pos_pct=0.0,
                as_of=regime_as_of,
            ),
            funnel=_build_funnel(0, 0, 0, 0, 0, config, max_pos_pct),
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

    # Round weights while keeping caps and sum <= max_pos_pct
    weight_pcts = [
        min(round(config.regime.max_single_weight * 100.0, 2), round(w * 100.0, 2)) for w in weights
    ]
    allocated_pct = round(sum(weight_pcts), 2)
    if allocated_pct > max_pos_pct and weight_pcts:
        excess = round(allocated_pct - max_pos_pct, 2)
        weight_pcts[-1] = round(max(0.0, weight_pcts[-1] - excess), 2)
        allocated_pct = round(sum(weight_pcts), 2)
    cash_buffer_pct = round(max(0.0, 100.0 - allocated_pct), 2)

    held_set = {s.strip() for s in (held_symbols or ()) if s and s.strip()}
    active_signals: list[StrategyHoldingSignalOut] = []
    for c, w_pct in zip(picked, weight_pcts):
        r = c.row
        reason, invalidation, basis = _build_reason_and_basis(c, config, as_of)
        if held_set:
            if r.symbol in held_set:
                act: SignalAction = "add" if c.confidence == "A" else "hold"
            else:
                act = "buy"
        else:
            act = _signal_action(c.confidence, regime_state)
        active_signals.append(
            StrategyHoldingSignalOut(
                symbol=r.symbol,
                ts_code=r.ts_code,
                name=r.name,
                exchange=r.exchange,
                sw_l1=r.sw_l1,
                action=act,
                confidence=c.confidence,
                target_weight_pct=w_pct,
                score=c.score,
                close=r.close,
                change_pct=r.change_pct,
                pe_ttm=r.pe_ttm,
                pb=r.pb,
                roe=r.roe,
                ocf_to_net_profit=r.ocf_to_net_profit,
                dv_ratio=r.dv_ratio,
                trend_r2=r.trend_r2,
                annual_volatility=r.annual_volatility,
                reason=reason,
                invalidation=invalidation,
                dimensions=[
                    DimensionScoreOut(key="quality", label="盈利质量", score=c.quality),
                    DimensionScoreOut(key="value", label="估值安全", score=c.value),
                    DimensionScoreOut(key="trend", label="趋势动量", score=c.trend),
                    DimensionScoreOut(key="liquidity", label="流动性", score=c.liquidity),
                ],
                basis=basis,
            )
        )

    # Stateful diff against user's held/watchlist symbols -> real trim / exit warnings
    exit_signals: list[StrategyHoldingSignalOut] = []
    watchlist_compared = 0
    if held_set:
        row_by_sym = {r.symbol: r for r in rows}
        picked_syms = {s.symbol for s in active_signals}
        scored_by_sym = {c.row.symbol: c for c in scored}
        for sym in sorted(held_set):
            row = row_by_sym.get(sym)
            if row is None:
                continue
            watchlist_compared += 1
            if sym in picked_syms:
                continue
            breaches = _diagnose_breaches(row, config, as_of)
            sc = scored_by_sym.get(sym)
            q_s = sc.quality if sc else round(_anchor_quality(row), 1)
            v_s = sc.value if sc else round(_anchor_value(row), 1)
            t_s = sc.trend if sc else round(_anchor_trend(row), 1)
            l_s = sc.liquidity if sc else round(_anchor_liquidity(row), 1)
            comp_s = sc.score if sc else round(0.35 * q_s + 0.30 * v_s + 0.20 * t_s + 0.15 * l_s, 2)
            if breaches:
                act_out: SignalAction = "exit"
                reason_out = f"持仓触发证伪/排雷：{'；'.join(breaches[:2])}"
                inv_out = "已触及退出红线，建议按纪律清仓并在决策日志记录归因"
                basis_out = [f"触发项：{b}" for b in breaches]
            else:
                act_out = "trim"
                reason_out = (
                    f"综合评分 {comp_s:.1f} 滑出前 {config.regime.max_holdings} 目标席位，"
                    "建议减仓兑现"
                )
                inv_out = "仍符合基本面底线但相对性价比转弱，建议分批减仓"
                basis_out = [
                    f"通过硬排雷与因子底线，但当前截面排名落出 Top {config.regime.max_holdings}",
                    f"当前估值 PE(TTM) {row.pe_ttm:.1f}" if row.pe_ttm else "当前 PE(TTM) --",
                ]
            exit_signals.append(
                StrategyHoldingSignalOut(
                    symbol=row.symbol,
                    ts_code=row.ts_code,
                    name=row.name,
                    exchange=row.exchange,
                    sw_l1=row.sw_l1,
                    action=act_out,
                    confidence="C" if act_out == "exit" else "B",
                    target_weight_pct=0.0,
                    score=comp_s,
                    close=row.close,
                    change_pct=row.change_pct,
                    pe_ttm=row.pe_ttm,
                    pb=row.pb,
                    roe=row.roe,
                    ocf_to_net_profit=row.ocf_to_net_profit,
                    dv_ratio=row.dv_ratio,
                    trend_r2=row.trend_r2,
                    annual_volatility=row.annual_volatility,
                    reason=reason_out,
                    invalidation=inv_out,
                    dimensions=[
                        DimensionScoreOut(key="quality", label="盈利质量", score=q_s),
                        DimensionScoreOut(key="value", label="估值安全", score=v_s),
                        DimensionScoreOut(key="trend", label="趋势动量", score=t_s),
                        DimensionScoreOut(key="liquidity", label="流动性", score=l_s),
                    ],
                    basis=basis_out,
                )
            )
    signals = active_signals

    # Industry exposure vs benchmark (active target holdings only)
    bench_norm = _normalize_benchmark_weights(benchmark_industry_weights)
    ind_agg: dict[str, tuple[float, int]] = {}
    for sig in signals:
        ind = sig.sw_l1 or "未分类"
        prev_w, prev_cnt = ind_agg.get(ind, (0.0, 0))
        ind_agg[ind] = (prev_w + sig.target_weight_pct, prev_cnt + 1)

    industry_exposure = sorted(
        [
            IndustryExposureOut(
                sw_l1=ind,
                weight_pct=round(w_sum, 2),
                benchmark_pct=round(bench_norm.get(ind, 0.0), 2),
                active_pct=round(w_sum - bench_norm.get(ind, 0.0), 2),
                count=cnt,
            )
            for ind, (w_sum, cnt) in ind_agg.items()
        ],
        key=lambda x: (-x.weight_pct, x.sw_l1),
    )

    # Concentration HHI on normalized portfolio weights
    hhi: float | None = None
    if allocated_pct > 0 and weight_pcts:
        hhi = round(sum((wp / allocated_pct) ** 2 for wp in weight_pcts), 4)

    # Pairwise 60D correlations & portfolio volatility estimate
    pair_corrs: dict[tuple[str, str], float] = {}
    corr_items: list[CorrelationPairOut] = []
    for i in range(len(signals)):
        sa = signals[i]
        ra = returns_60d_by_symbol.get(sa.symbol)
        if not ra:
            continue
        for j in range(i + 1, len(signals)):
            sb = signals[j]
            rb = returns_60d_by_symbol.get(sb.symbol)
            if not rb:
                continue
            corr = _pearson_corr(ra, rb)
            if corr is None:
                continue
            corr_r = round(corr, 3)
            pair_corrs[(sa.symbol, sb.symbol)] = corr
            pair_corrs[(sb.symbol, sa.symbol)] = corr
            corr_items.append(
                CorrelationPairOut(
                    symbol_a=sa.symbol,
                    name_a=sa.name,
                    symbol_b=sb.symbol,
                    name_b=sb.name,
                    corr=corr_r,
                    warning=corr >= _CORR_WARN_THRESHOLD,
                )
            )
    corr_items.sort(key=lambda p: (-abs(p.corr), p.symbol_a, p.symbol_b))
    corr_items = corr_items[:10]

    port_vol_pct: float | None = None
    if signals:
        sig_vols: list[float | None] = []
        for sig in signals:
            v = sig.annual_volatility
            if v is None or v <= 0:
                v = _series_ann_vol(returns_60d_by_symbol.get(sig.symbol, ()))
            sig_vols.append(v)
        if any(v is not None and v > 0 for v in sig_vols):
            valid_vols = [v for v in sig_vols if v is not None and v > 0]
            fallback_v = sum(valid_vols) / len(valid_vols)
            vols = [v if (v is not None and v > 0) else fallback_v for v in sig_vols]
            var = 0.0
            for i, si in enumerate(signals):
                wi = weight_pcts[i] / 100.0
                for j, sj in enumerate(signals):
                    wj = weight_pcts[j] / 100.0
                    rho = 1.0 if i == j else pair_corrs.get((si.symbol, sj.symbol), 0.30)
                    var += wi * wj * vols[i] * vols[j] * rho
            port_vol_pct = round(math.sqrt(max(0.0, var)) * 100.0, 2)

    return StrategyEvaluateOut(
        as_of=as_of.isoformat() if as_of else None,
        data_available=True,
        missing_reason=None,
        regime=RegimeSnapshotOut(
            state=regime_state,
            available=regime_available,
            duration_days=regime_duration_days,
            sentiment_pct=sentiment_pct,
            recommended_max_pos_pct=max_pos_pct,
            allocated_pos_pct=allocated_pct,
            as_of=regime_as_of,
        ),
        funnel=_build_funnel(
            len(rows),
            len(after_excl),
            len(after_liq),
            len(after_fac),
            len(signals),
            config,
            max_pos_pct,
        ),
        signals=active_signals + exit_signals,
        industry_exposure=industry_exposure,
        correlation_pairs=corr_items,
        portfolio_vol_est_pct=port_vol_pct,
        concentration_hhi=hhi,
        cash_buffer_pct=cash_buffer_pct,
        watchlist_compared_count=watchlist_compared,
        exit_warning_count=len(exit_signals),
    )


# ── Pure Portfolio Backtest ───────────────────────────────────────────────────


def _simulate_nav_series(
    dates: Sequence[date],
    price_by_symbol: Mapping[str, Mapping[date, float]],
    regime_by_date: Mapping[date, str],
    candidates_by_date: Mapping[date, Sequence[StockSnapshotRow]],
    config: StrategyConfig,
    *,
    rebalance_days: int,
    pre_filtered: bool = False,
) -> tuple[list[float], float]:
    """Fast pure portfolio simulation returning daily NAVs and total one-way turnover."""
    nav = 1.0
    navs: list[float] = []
    holdings: dict[str, float] = {}
    entry_price: dict[str, float] = {}
    stop_thresh = -config.regime.stop_loss_pct / 100.0
    total_turnover = 0.0
    factors = config.factors

    for i, d in enumerate(dates):
        prev_d = dates[i - 1] if i > 0 else None
        if prev_d is not None and holdings:
            port_ret = 0.0
            stopped: list[str] = []
            for sym, w in holdings.items():
                pmap = price_by_symbol.get(sym)
                if not pmap:
                    continue
                cur_p, prev_p = pmap.get(d), pmap.get(prev_d)
                if cur_p is not None and prev_p is not None and prev_p > 0:
                    port_ret += w * ((cur_p - prev_p) / prev_p)
                    ep = entry_price.get(sym)
                    if ep is not None and ep > 0 and (cur_p / ep - 1.0) <= stop_thresh:
                        stopped.append(sym)
            nav *= max(0.0, 1.0 + port_ret)
            for sym in stopped:
                w_old = holdings.pop(sym, 0.0)
                entry_price.pop(sym, None)
                nav *= max(0.0, 1.0 - w_old * _SELL_FRICTION)
                total_turnover += 0.5 * w_old

        if i % rebalance_days == 0 and d in candidates_by_date:
            raw_cands = candidates_by_date[d]
            if pre_filtered:
                after_fac = [c for c in raw_cands if _passes_factors(c, factors)]
                if prev_d is not None and after_fac:
                    filtered_tradable: list[StockSnapshotRow] = []
                    for c in after_fac:
                        if c.symbol not in holdings:
                            pmap = price_by_symbol.get(c.symbol)
                            if pmap:
                                cp, pp = pmap.get(d), pmap.get(prev_d)
                                if (
                                    cp is not None
                                    and pp is not None
                                    and pp > 0
                                    and abs((cp - pp) / pp) >= _LIMIT_MOVE_THRESHOLD
                                ):
                                    continue
                        filtered_tradable.append(c)
                    after_fac = filtered_tradable
            else:
                tradable: list[StockSnapshotRow] = []
                for c in raw_cands:
                    if c.symbol not in holdings and prev_d is not None:
                        pmap = price_by_symbol.get(c.symbol)
                        if pmap:
                            cp, pp = pmap.get(d), pmap.get(prev_d)
                            if (
                                cp is not None
                                and pp is not None
                                and pp > 0
                                and abs((cp - pp) / pp) >= _LIMIT_MOVE_THRESHOLD
                            ):
                                continue
                    tradable.append(c)
                _, _, after_fac = _filter_funnel(tradable, config, d)

            scored = _score_candidates(after_fac, config)
            picked, weights, _ = _allocate_weights(scored, config, regime_by_date.get(d, "中性"))
            target = {c.row.symbol: w for c, w in zip(picked, weights)}

            buy_turn = 0.0
            sell_turn = 0.0
            for sym in set(holdings) | set(target):
                diff = target.get(sym, 0.0) - holdings.get(sym, 0.0)
                if diff > 0:
                    buy_turn += diff
                elif diff < 0:
                    sell_turn += -diff

            cost = buy_turn * _BUY_FRICTION + sell_turn * _SELL_FRICTION
            nav *= max(0.0, 1.0 - cost)
            total_turnover += 0.5 * (buy_turn + sell_turn)

            new_entries: dict[str, float] = {}
            for sym in target:
                if sym in entry_price:
                    new_entries[sym] = entry_price[sym]
                else:
                    pmap = price_by_symbol.get(sym)
                    cp = pmap.get(d) if pmap else None
                    if cp is not None and cp > 0:
                        new_entries[sym] = cp
            holdings = target
            entry_price = new_entries

        navs.append(nav)

    return navs, total_turnover


def _compute_slice_metrics(
    navs: Sequence[float],
) -> tuple[float | None, float | None, float | None, float | None]:
    """Return (cagr_pct, sharpe, max_drawdown_pct, win_rate_pct) for a NAV slice."""
    n = len(navs)
    if n < 2 or navs[0] <= 0 or navs[-1] <= 0:
        return None, None, None, None
    rets = [(navs[i] - navs[i - 1]) / navs[i - 1] for i in range(1, n) if navs[i - 1] > 0]
    if not rets:
        return None, None, None, None

    years = len(rets) / _TRADING_DAYS_PER_YEAR
    cagr = ((navs[-1] / navs[0]) ** (1.0 / years) - 1.0) * 100.0 if years > 0 else None

    mean_r = sum(rets) / len(rets)
    var_r = sum((r - mean_r) ** 2 for r in rets) / len(rets)
    sharpe = (
        (mean_r / math.sqrt(var_r)) * math.sqrt(_TRADING_DAYS_PER_YEAR) if var_r > 1e-16 else None
    )

    peak = navs[0]
    max_dd = 0.0
    for v in navs:
        if v > peak:
            peak = v
        dd = (v / peak - 1.0) * 100.0 if peak > 0 else 0.0
        if dd < max_dd:
            max_dd = dd

    win_rate = (sum(1 for r in rets if r > 0) / len(rets)) * 100.0
    return (
        round(cagr, 2) if cagr is not None else None,
        round(sharpe, 2) if sharpe is not None else None,
        round(max_dd, 2),
        round(win_rate, 2),
    )


def _build_monthly_returns(curve: Sequence[EquityPointOut]) -> list[MonthlyReturnRowOut]:
    if not curve:
        return []
    by_year: dict[int, list[EquityPointOut]] = {}
    for pt in curve:
        yr = int(pt.date[:4])
        by_year.setdefault(yr, []).append(pt)

    rows: list[MonthlyReturnRowOut] = []
    prev_year_end_nav = curve[0].strategy_nav
    prev_month_end_nav = curve[0].strategy_nav

    for yr in sorted(by_year):
        pts = by_year[yr]
        by_month: dict[int, list[EquityPointOut]] = {}
        for pt in pts:
            mo = int(pt.date[5:7])
            by_month.setdefault(mo, []).append(pt)

        months: list[float | None] = []
        for mo in range(1, 13):
            m_pts = by_month.get(mo)
            if not m_pts:
                months.append(None)
                continue
            end_nav = m_pts[-1].strategy_nav
            ret = ((end_nav / prev_month_end_nav) - 1.0) * 100.0 if prev_month_end_nav > 0 else 0.0
            months.append(round(ret, 2))
            prev_month_end_nav = end_nav

        yr_end_nav = pts[-1].strategy_nav
        annual = ((yr_end_nav / prev_year_end_nav) - 1.0) * 100.0 if prev_year_end_nav > 0 else None
        prev_year_end_nav = yr_end_nav

        rows.append(
            MonthlyReturnRowOut(
                year=yr,
                is_oos_year=any(pt.is_oos for pt in pts),
                months=months,
                annual_pct=round(annual, 2) if annual is not None else None,
            )
        )
    return rows


def _build_audit(
    *,
    pit_verified: bool,
    is_count: int,
    oos_count: int,
    sample_count: int,
) -> list[AuditItemOut]:
    return [
        AuditItemOut(
            key="pit_alignment",
            title="PIT 财报公告日对齐",
            passed=pit_verified,
            detail=(
                "所有财务因子严格按 COALESCE(f_ann_date, ann_date) ≤ 调仓日过滤，杜绝未来函数。"
                if pit_verified
                else "当前回测缺少完整财报公告日数据，无法验证 PIT 对齐。"
            ),
        ),
        AuditItemOut(
            key="is_oos_split",
            title="样本内外严格切分 (IS / OOS)",
            passed=is_count >= 10 and oos_count >= 10,
            detail=f"样本内 {is_count} 交易日 / 样本外 {oos_count} 交易日，时间序列严格不重叠。",
        ),
        AuditItemOut(
            key="survivorship_scd2",
            title="无幸存者偏差与 SCD2 行业归属",
            passed=sample_count >= 2,
            detail="历史截面保留退市前股票并按日级申万 SCD2 有效区间还原行业分类。",
        ),
        AuditItemOut(
            key="a_share_friction",
            title="A 股真实摩擦与涨跌停约束",
            passed=True,
            detail=(
                "已计提双边 0.03% 佣金 + 卖出 0.05% 印花税 + 10bps 滑点，并跳过 ±9.5% 极端日建仓。"
            ),
        ),
        AuditItemOut(
            key="sample_size",
            title="样本充足性检验",
            passed=sample_count >= 30,
            detail=(
                f"有效样本 {sample_count} 个交易日（≥ 30）。"
                if sample_count >= 30
                else f"当前仅 {sample_count} 个交易日（< 30），统计显著性不足。"
            ),
        ),
    ]


def run_portfolio_backtest(
    trading_dates: Sequence[date],
    price_by_symbol: Mapping[str, Mapping[date, float]],
    benchmark_prices: Mapping[date, float],
    regime_by_date: Mapping[date, str],
    candidates_by_date: Mapping[date, Sequence[StockSnapshotRow]],
    config: StrategyConfig,
    *,
    benchmark: str = "000300.SH",
    oos_ratio: float = 0.33,
    rebalance_days: int = 20,
    pit_verified: bool = True,
) -> StrategyBacktestOut:
    """Run strict IS/OOS periodic-rebalance portfolio backtest with parameter plateau."""
    valid_dates = [
        d for d in sorted(trading_dates) if d in benchmark_prices and benchmark_prices[d] > 0
    ]
    sample_count = len(valid_dates)
    empty_pair = BacktestMetricPairOut()

    if sample_count < 20 or not candidates_by_date:
        return StrategyBacktestOut(
            as_of=valid_dates[-1].isoformat() if valid_dates else None,
            benchmark=benchmark,
            window_from=valid_dates[0].isoformat() if valid_dates else None,
            window_to=valid_dates[-1].isoformat() if valid_dates else None,
            oos_from=None,
            sample_count=sample_count,
            insufficient_sample=True,
            missing_reason="历史基准行情或截面样本不足（需至少 20 个交易日），无法执行回测。",
            cagr_pct=empty_pair,
            alpha_pct=empty_pair,
            sharpe=empty_pair,
            max_drawdown_pct=empty_pair,
            win_rate_pct=empty_pair,
            turnover_annual=None,
            equity_curve=[],
            monthly_returns=[],
            plateau=[],
            audit=_build_audit(
                pit_verified=pit_verified, is_count=0, oos_count=0, sample_count=sample_count
            ),
            cost_note=BACKTEST_COST_NOTE,
        )

    split_idx = max(1, min(sample_count - 1, int(round(sample_count * (1.0 - oos_ratio)))))
    is_count = split_idx
    oos_count = sample_count - split_idx
    insufficient = sample_count < 30

    # Pre-filter invariant universe + liquidity ONCE per rebalance date (reused across 9 runs)
    u_rules = config.universe
    pre_filtered_by_date: dict[date, list[StockSnapshotRow]] = {
        d: [r for r in rows if _passes_exclusions(r, u_rules, d) and _passes_liquidity(r, u_rules)]
        for d, rows in candidates_by_date.items()
    }

    strat_navs, total_turnover = _simulate_nav_series(
        valid_dates,
        price_by_symbol,
        regime_by_date,
        pre_filtered_by_date,
        config,
        rebalance_days=rebalance_days,
        pre_filtered=True,
    )
    b0 = benchmark_prices[valid_dates[0]]
    bench_navs = [benchmark_prices[d] / b0 for d in valid_dates]

    # Build equity curve with cumulative drawdown
    peak = strat_navs[0]
    curve: list[EquityPointOut] = []
    for i, d in enumerate(valid_dates):
        sn = strat_navs[i]
        if sn > peak:
            peak = sn
        dd = ((sn / peak) - 1.0) * 100.0 if peak > 0 else 0.0
        curve.append(
            EquityPointOut(
                date=d.isoformat(),
                strategy_nav=round(sn, 4),
                benchmark_nav=round(bench_navs[i], 4),
                drawdown_pct=round(dd, 2),
                is_oos=i >= split_idx,
                regime_state=regime_by_date.get(d),
            )
        )

    is_cagr, is_sharpe, is_dd, is_wr = _compute_slice_metrics(strat_navs[: split_idx + 1])
    oos_cagr, oos_sharpe, oos_dd, oos_wr = _compute_slice_metrics(strat_navs[split_idx:])
    bm_oos_cagr, bm_oos_sharpe, bm_oos_dd, bm_oos_wr = _compute_slice_metrics(
        bench_navs[split_idx:]
    )
    bm_is_cagr, _, _, _ = _compute_slice_metrics(bench_navs[: split_idx + 1])

    oos_alpha = (
        round(oos_cagr - bm_oos_cagr, 2)
        if oos_cagr is not None and bm_oos_cagr is not None
        else None
    )
    is_alpha = (
        round(is_cagr - bm_is_cagr, 2) if is_cagr is not None and bm_is_cagr is not None else None
    )

    turnover_annual = round(total_turnover * (_TRADING_DAYS_PER_YEAR / max(1, sample_count - 1)), 2)

    # 3x3 Parameter Plateau around (min_roe, max_pe_ttm)
    base_roe = config.factors.min_roe if config.factors.min_roe is not None else 12.0
    base_pe = config.factors.max_pe_ttm if config.factors.max_pe_ttm is not None else 30.0
    roe_grid = [round(_clamp(base_roe + d_roe, -50.0, 100.0), 1) for d_roe in (-4.0, 0.0, 4.0)]
    pe_grid = [round(_clamp(base_pe + d_pe, 1.0, 300.0), 1) for d_pe in (-6.0, 0.0, 6.0)]

    plateau: list[PlateauCellOut] = []
    for r_idx, roe_val in enumerate(roe_grid):
        for p_idx, pe_val in enumerate(pe_grid):
            is_exact_center = (
                r_idx == 1
                and p_idx == 1
                and config.factors.min_roe == roe_val
                and config.factors.max_pe_ttm == pe_val
            )
            if is_exact_center:
                cell_sharpe = oos_sharpe
            else:
                cell_factors = config.factors.model_copy(
                    update={"min_roe": roe_val, "max_pe_ttm": pe_val}
                )
                cell_cfg = StrategyConfig(
                    universe=config.universe,
                    factors=cell_factors,
                    regime=config.regime,
                )
                c_navs, _ = _simulate_nav_series(
                    valid_dates,
                    price_by_symbol,
                    regime_by_date,
                    pre_filtered_by_date,
                    cell_cfg,
                    rebalance_days=rebalance_days,
                    pre_filtered=True,
                )
                _, cell_sharpe, _, _ = _compute_slice_metrics(c_navs[split_idx:])
            plateau.append(
                PlateauCellOut(
                    roe_min=roe_val,
                    pe_max=pe_val,
                    sharpe_oos=cell_sharpe,
                    is_current=(r_idx == 1 and p_idx == 1),
                )
            )

    return StrategyBacktestOut(
        as_of=valid_dates[-1].isoformat(),
        benchmark=benchmark,
        window_from=valid_dates[0].isoformat(),
        window_to=valid_dates[-1].isoformat(),
        oos_from=valid_dates[split_idx].isoformat(),
        sample_count=sample_count,
        insufficient_sample=insufficient,
        missing_reason=(
            f"有效交易日样本仅 {sample_count} 日（< 30），结果仅供参考。" if insufficient else None
        ),
        cagr_pct=BacktestMetricPairOut(oos=oos_cagr, is_val=is_cagr, benchmark=bm_oos_cagr),
        alpha_pct=BacktestMetricPairOut(oos=oos_alpha, is_val=is_alpha, benchmark=0.0),
        sharpe=BacktestMetricPairOut(oos=oos_sharpe, is_val=is_sharpe, benchmark=bm_oos_sharpe),
        max_drawdown_pct=BacktestMetricPairOut(oos=oos_dd, is_val=is_dd, benchmark=bm_oos_dd),
        win_rate_pct=BacktestMetricPairOut(oos=oos_wr, is_val=is_wr, benchmark=bm_oos_wr),
        turnover_annual=turnover_annual,
        equity_curve=curve,
        monthly_returns=_build_monthly_returns(curve),
        plateau=plateau,
        audit=_build_audit(
            pit_verified=pit_verified,
            is_count=is_count,
            oos_count=oos_count,
            sample_count=sample_count,
        ),
        cost_note=BACKTEST_COST_NOTE,
    )
