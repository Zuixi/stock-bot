"""Strategy Engine templates, shared constants, and immutable snapshot row contract."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.schemas.strategy import (
    ConfidenceGrade,
    DimensionScoreOut,
    FactorRules,
    FunnelStageOut,
    RegimeOverlayRules,
    SignalAction,
    StrategyConfig,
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


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


_DIM_META = (
    ("quality", "盈利质量"),
    ("value", "估值安全"),
    ("trend", "趋势动量"),
    ("liquidity", "流动性"),
)


def _build_reason_and_basis(
    r: StockSnapshotRow,
    score: float,
    confidence: ConfidenceGrade,
    config: StrategyConfig,
    as_of: date | None,
) -> tuple[str, str, list[str]]:
    as_of_str = as_of.isoformat() if as_of else "最新截面"
    roe_txt = f"{r.roe:.1f}%" if r.roe is not None else "--"
    pe_txt = f"{r.pe_ttm:.1f}" if r.pe_ttm is not None else "--"
    reason = (
        f"{r.sw_l1 or '全市场'} · ROE {roe_txt} / PE(TTM) {pe_txt}"
        f" · 综合评分 {score:.1f}（{confidence}级）"
    )
    inv = [f"触发 -{config.regime.stop_loss_pct:.0f}% 止损线退出"]
    if config.factors.min_roe is not None:
        inv.append(f"ROE 跌破 {config.factors.min_roe:.1f}%")
    if config.factors.require_ma_bullish:
        inv.append("均线多头趋势破坏")
    val_p = [f"PE(TTM) {r.pe_ttm:.2f}" if r.pe_ttm is not None else "PE(TTM) --"]
    if r.pb is not None:
        val_p.append(f"PB {r.pb:.2f}")
    if r.dv_ratio is not None:
        val_p.append(f"股息率 {r.dv_ratio:.2f}%")
    basis = [f"估值因子：{'，'.join(val_p)}（截面 {as_of_str}）"]
    if r.roe is not None:
        ann = r.report_ann_date.isoformat() if r.report_ann_date else "未知公告日"
        ocf = f"，净现比 {r.ocf_to_net_profit:.2f}x" if r.ocf_to_net_profit is not None else ""
        basis.append(f"质量因子：ROE {r.roe:.2f}%{ocf}（财报公告日 {ann} ≤ {as_of_str}，严格 PIT）")
    if config.universe.exclude_company_red_flags:
        pt = f"质押率 {r.pledge_ratio_pct:.1f}%" if r.pledge_ratio_pct is not None else "无高质押"
        basis.append(f"公司排雷：通过（{pt}，审计无非标红线）")
    tr = f"60D R² {r.trend_r2:.2f}" if r.trend_r2 is not None else "趋势指标 --"
    amt = f"{r.avg_amount_yi:.2f} 亿元" if r.avg_amount_yi is not None else "--"
    basis.append(f"趋势与流动性：{tr}{'，均线多头' if r.ma_bullish else ''}，20D 日均成交 {amt}")
    return reason, "，或".join(inv), basis


def _build_funnel(
    counts: tuple[int, int, int, int, int], config: StrategyConfig, max_pos_pct: float
) -> list[FunnelStageOut]:
    n_all, f = counts[0], config.factors
    hints = [
        fmt.format(v)
        for v, fmt in (
            (f.max_pe_ttm, "PE≤{0:g}"),
            (f.min_roe, "ROE≥{0:g}%"),
            (f.min_ocf_to_net_profit, "净现比≥{0:g}"),
            (f.min_trend_r2, "R²≥{0:g}"),
        )
        if v is not None
    ]
    specs = (
        ("universe_all", "全市场标的", "A股有效截面标的池"),
        ("after_exclusions", "风险与合规剔除", "剔除 ST / 次新 / 解禁 / 监管异动 / 板块限制"),
        (
            "after_liquidity",
            "流动性达标",
            f"20D 日均成交额 ≥ {config.universe.min_avg_amount_yi:.1f} 亿元",
        ),
        ("after_factors", "因子阈值筛选", " · ".join(hints) if hints else "多因子综合门槛"),
        (
            "selected",
            "组合精选入围",
            f"最多 {config.regime.max_holdings} 只 · 市场状态仓位上限 {max_pos_pct:.0f}%",
        ),
    )
    return [
        FunnelStageOut(
            key=k,
            label=lb,
            count=c,
            hint=h,
            ratio_pct=(
                100.0
                if (i == 0 and n_all > 0)
                else (round(c / n_all * 100.0, 2) if n_all > 0 else 0.0)
            ),
        )
        for i, ((k, lb, h), c) in enumerate(zip(specs, counts))
    ]


def _diagnose_breaches(
    row: StockSnapshotRow, config: StrategyConfig, as_of: date | None
) -> list[str]:
    u, f, out = config.universe, config.factors, []
    if u.exclude_st and row.is_st:
        out.append("触发 ST/*ST 退市警示")
    if u.exclude_regulatory and row.is_regulatory_anomaly:
        out.append("命中交易所监管异动")
    if u.exclude_company_red_flags and row.has_non_std_audit:
        out.append("触及非标审计红线")
    if (
        u.exclude_company_red_flags
        and row.pledge_ratio_pct is not None
        and row.pledge_ratio_pct >= 30.0
    ):
        out.append(f"股权质押率 {row.pledge_ratio_pct:.1f}% ≥ 30% 红线")
    if u.exclude_unlock_days > 0 and row.has_upcoming_unlock:
        out.append(f"{u.exclude_unlock_days}日内存在解禁风险")
    if u.min_avg_amount_yi > 0 and (
        row.avg_amount_yi is None or row.avg_amount_yi < u.min_avg_amount_yi
    ):
        out.append(f"20D日均成交低于 {u.min_avg_amount_yi:.1f} 亿")
    if f.min_roe is not None and (row.roe is None or row.roe < f.min_roe):
        roe_s = f"{row.roe:.1f}%" if row.roe is not None else "缺失"
        out.append(f"ROE({roe_s}) 低于下限 {f.min_roe:g}%")
    if f.max_pe_ttm is not None and (
        row.pe_ttm is None or row.pe_ttm <= 0 or row.pe_ttm > f.max_pe_ttm
    ):
        pe_s = f"{row.pe_ttm:.1f}" if row.pe_ttm is not None else "缺失/亏损"
        out.append(f"PE(TTM)({pe_s}) 超出上限 {f.max_pe_ttm:g}")
    if f.min_ocf_to_net_profit is not None and (
        row.ocf_to_net_profit is None or row.ocf_to_net_profit < f.min_ocf_to_net_profit
    ):
        ocf_s = f"{row.ocf_to_net_profit:.2f}x" if row.ocf_to_net_profit is not None else "缺失"
        out.append(f"净现比({ocf_s}) 低于下限 {f.min_ocf_to_net_profit:g}")
    if f.require_ma_bullish and row.ma_bullish is not True:
        out.append("均线多头趋势已破坏")
    if f.min_trend_r2 is not None and (row.trend_r2 is None or row.trend_r2 < f.min_trend_r2):
        out.append(f"趋势稳定度 R² 低于 {f.min_trend_r2:g}")
    if (
        u.exclude_new_days > 0
        and as_of is not None
        and row.list_date is not None
        and (as_of - row.list_date).days < u.exclude_new_days
    ):
        out.append("次新股未满上市天数门槛")
    return out


def _holding_signal(
    row: StockSnapshotRow,
    action: SignalAction,
    confidence: ConfidenceGrade,
    weight_pct: float,
    score: float,
    dims: tuple[float, float, float, float],
    reason: str,
    invalidation: str,
    basis: list[str],
) -> StrategyHoldingSignalOut:
    return StrategyHoldingSignalOut(
        symbol=row.symbol,
        ts_code=row.ts_code,
        name=row.name,
        exchange=row.exchange,
        sw_l1=row.sw_l1,
        action=action,
        confidence=confidence,
        target_weight_pct=weight_pct,
        score=score,
        close=row.close,
        change_pct=row.change_pct,
        pe_ttm=row.pe_ttm,
        pb=row.pb,
        roe=row.roe,
        ocf_to_net_profit=row.ocf_to_net_profit,
        dv_ratio=row.dv_ratio,
        trend_r2=row.trend_r2,
        annual_volatility=row.annual_volatility,
        reason=reason,
        invalidation=invalidation,
        dimensions=[
            DimensionScoreOut(key=k, label=lb, score=v) for (k, lb), v in zip(_DIM_META, dims)
        ],
        basis=basis,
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
