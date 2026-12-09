"""Pure Python risk analytics engine (zero DB/network IO)."""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass(frozen=True)
class DrawdownTier:
    key: str
    label: str
    min_dd: float
    max_dd: float
    max_pos_pct: float
    single_cap_pct: float
    atr_mult_override: float | None
    desc: str


DEFAULT_DRAWDOWN_TIERS: tuple[DrawdownTier, ...] = (
    DrawdownTier(
        key="normal",
        label="绿区 · 正常",
        min_dd=0.0,
        max_dd=-5.0,
        max_pos_pct=90.0,
        single_cap_pct=20.0,
        atr_mult_override=None,
        desc="仓位上限 90% · 单票 20%",
    ),
    DrawdownTier(
        key="warn",
        label="黄区 · 警戒",
        min_dd=-5.0,
        max_dd=-8.0,
        max_pos_pct=60.0,
        single_cap_pct=15.0,
        atr_mult_override=None,
        desc="仓位上限 60% · 禁开高Beta",
    ),
    DrawdownTier(
        key="defense",
        label="橙区 · 防御",
        min_dd=-8.0,
        max_dd=-12.0,
        max_pos_pct=35.0,
        single_cap_pct=10.0,
        atr_mult_override=1.5,
        desc="仓位上限 35% · 1.5×ATR紧止损",
    ),
    DrawdownTier(
        key="halt",
        label="红区 · 熔断",
        min_dd=-12.0,
        max_dd=-100.0,
        max_pos_pct=0.0,
        single_cap_pct=0.0,
        atr_mult_override=1.2,
        desc="仅允许减仓 · 强制复盘解锁",
    ),
)


@dataclass(frozen=True)
class RiskRules:
    single_position_cap_pct: float = 20.0
    single_sector_cap_pct: float = 30.0
    default_fixed_stop_pct: float = 8.0
    default_atr_multiplier: float = 2.0
    use_ma20_tech_stop: bool = True
    daily_var95_cap_pct: float = 2.5
    vol_budget_pct: float = 28.0
    high_beta_threshold: float = 1.3
    enable_redflag_penetration: bool = True
    drawdown_tiers: tuple[DrawdownTier, ...] = DEFAULT_DRAWDOWN_TIERS


def merge_rules(raw: dict[str, Any] | None) -> RiskRules:
    if not raw:
        return RiskRules()
    tiers_raw = raw.get("drawdown_tiers")
    tiers: tuple[DrawdownTier, ...]
    if isinstance(tiers_raw, list) and tiers_raw:
        tiers = tuple(
            DrawdownTier(
                key=str(t["key"]),
                label=str(t["label"]),
                min_dd=float(t["min_dd"]),
                max_dd=float(t["max_dd"]),
                max_pos_pct=float(t["max_pos_pct"]),
                single_cap_pct=float(t["single_cap_pct"]),
                atr_mult_override=(
                    float(t["atr_mult_override"])
                    if t.get("atr_mult_override") is not None
                    else None
                ),
                desc=str(t.get("desc") or ""),
            )
            for t in tiers_raw
        )
    else:
        tiers = DEFAULT_DRAWDOWN_TIERS
    return RiskRules(
        single_position_cap_pct=float(raw.get("single_position_cap_pct", 20.0)),
        single_sector_cap_pct=float(raw.get("single_sector_cap_pct", 30.0)),
        default_fixed_stop_pct=float(raw.get("default_fixed_stop_pct", 8.0)),
        default_atr_multiplier=float(raw.get("default_atr_multiplier", 2.0)),
        use_ma20_tech_stop=bool(raw.get("use_ma20_tech_stop", True)),
        daily_var95_cap_pct=float(raw.get("daily_var95_cap_pct", 2.5)),
        vol_budget_pct=float(raw.get("vol_budget_pct", 28.0)),
        high_beta_threshold=float(raw.get("high_beta_threshold", 1.3)),
        enable_redflag_penetration=bool(raw.get("enable_redflag_penetration", True)),
        drawdown_tiers=tiers,
    )


def rules_to_dict(rules: RiskRules) -> dict[str, Any]:
    return {
        "single_position_cap_pct": rules.single_position_cap_pct,
        "single_sector_cap_pct": rules.single_sector_cap_pct,
        "default_fixed_stop_pct": rules.default_fixed_stop_pct,
        "default_atr_multiplier": rules.default_atr_multiplier,
        "use_ma20_tech_stop": rules.use_ma20_tech_stop,
        "daily_var95_cap_pct": rules.daily_var95_cap_pct,
        "vol_budget_pct": rules.vol_budget_pct,
        "high_beta_threshold": rules.high_beta_threshold,
        "enable_redflag_penetration": rules.enable_redflag_penetration,
        "drawdown_tiers": [
            {
                "key": t.key,
                "label": t.label,
                "min_dd": t.min_dd,
                "max_dd": t.max_dd,
                "max_pos_pct": t.max_pos_pct,
                "single_cap_pct": t.single_cap_pct,
                "atr_mult_override": t.atr_mult_override,
                "desc": t.desc,
            }
            for t in rules.drawdown_tiers
        ],
    }


@dataclass(frozen=True)
class QuoteBar:
    trade_date: date
    close: float
    high: float | None = None
    low: float | None = None
    amount: float | None = None
    adj_factor: float | None = None


@dataclass(frozen=True)
class RedFlagItem:
    kind: str
    severity: str
    label: str
    detail: str


@dataclass(frozen=True)
class PositionInput:
    symbol: str
    shares: float
    cost_price: float
    name: str | None = None
    sector: str | None = None
    fixed_stop_pct: float | None = None
    atr_multiplier: float | None = None
    custom_stop_price: float | None = None
    quotes: tuple[QuoteBar, ...] = ()
    red_flags: tuple[RedFlagItem, ...] = ()


@dataclass(frozen=True)
class ThreeLineStopResult:
    fixed_stop: float
    atr_20: float | None
    atr_pct: float | None
    atr_stop: float | None
    ma20: float | None
    tech_stop: float | None
    effective_stop: float
    stop_source: str
    stop_buffer_pct: float | None


def compute_atr_20(quotes: Sequence[QuoteBar]) -> float | None:
    if len(quotes) < 5:
        return None
    trs: list[float] = []
    for i, q in enumerate(quotes):
        if i == 0:
            if q.high is not None and q.low is not None and q.high >= q.low:
                trs.append(q.high - q.low)
            continue
        prev_c = quotes[i - 1].close
        if q.high is not None and q.low is not None and q.high >= q.low and prev_c > 0:
            tr = max(q.high - q.low, abs(q.high - prev_c), abs(q.low - prev_c))
            trs.append(tr)
        elif q.high is not None and q.low is not None and q.high >= q.low:
            trs.append(q.high - q.low)
        elif prev_c > 0:
            trs.append(abs(q.close - prev_c))
    if len(trs) < 5:
        return None
    window = trs[-20:]
    return sum(window) / len(window)


def compute_three_line_stop(
    cost_price: float,
    latest_price: float,
    quotes: Sequence[QuoteBar],
    fixed_stop_pct: float,
    atr_mult: float,
    use_ma20_tech_stop: bool,
    custom_stop_price: float | None = None,
) -> ThreeLineStopResult:
    fixed_stop = cost_price * (1.0 - fixed_stop_pct / 100.0)
    atr_20 = compute_atr_20(quotes)
    atr_pct = (atr_20 / latest_price * 100.0) if (atr_20 is not None and latest_price > 0) else None
    atr_stop = (max(cost_price, latest_price) - atr_20 * atr_mult) if atr_20 is not None else None

    ma20: float | None = None
    tech_stop: float | None = None
    if len(quotes) >= 20:
        ma20 = sum(q.close for q in quotes[-20:]) / 20.0
        if use_ma20_tech_stop:
            tech_stop = ma20 * 0.975

    candidates: list[tuple[str, float]] = [("fixed", fixed_stop)]
    if atr_stop is not None:
        candidates.append(("atr", atr_stop))
    if tech_stop is not None:
        candidates.append(("tech_ma20", tech_stop))
    if custom_stop_price is not None and custom_stop_price > 0:
        candidates.append(("custom", custom_stop_price))

    stop_source, effective_stop = max(candidates, key=lambda item: item[1])
    stop_buffer_pct = (
        (latest_price - effective_stop) / latest_price * 100.0 if latest_price > 0 else None
    )
    return ThreeLineStopResult(
        fixed_stop=round(fixed_stop, 4),
        atr_20=round(atr_20, 4) if atr_20 is not None else None,
        atr_pct=round(atr_pct, 2) if atr_pct is not None else None,
        atr_stop=round(atr_stop, 4) if atr_stop is not None else None,
        ma20=round(ma20, 4) if ma20 is not None else None,
        tech_stop=round(tech_stop, 4) if tech_stop is not None else None,
        effective_stop=round(effective_stop, 4),
        stop_source=stop_source,
        stop_buffer_pct=round(stop_buffer_pct, 2) if stop_buffer_pct is not None else None,
    )


def compute_daily_returns(quotes: Sequence[QuoteBar]) -> dict[date, float]:
    out: dict[date, float] = {}
    for i in range(1, len(quotes)):
        prev_q, curr_q = quotes[i - 1], quotes[i]
        if prev_q.close <= 0 or curr_q.close <= 0:
            continue
        if (
            prev_q.adj_factor is not None
            and curr_q.adj_factor is not None
            and prev_q.adj_factor > 0
            and curr_q.adj_factor > 0
        ):
            r = (curr_q.close * curr_q.adj_factor) / (prev_q.close * prev_q.adj_factor) - 1.0
        else:
            r = curr_q.close / prev_q.close - 1.0
        out[curr_q.trade_date] = r
    return out


def _sample_cov(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / (n - 1)


def compute_beta(
    asset_returns: dict[date, float],
    bench_returns: dict[date, float],
    min_overlap: int = 20,
) -> float | None:
    common_dates = sorted(set(asset_returns) & set(bench_returns))
    if len(common_dates) < min_overlap:
        return None
    xs = [asset_returns[d] for d in common_dates]
    ys = [bench_returns[d] for d in common_dates]
    var_b = _sample_cov(ys, ys)
    if var_b <= 1e-12:
        return None
    return _sample_cov(xs, ys) / var_b


def compute_correlation(
    ret_a: dict[date, float],
    ret_b: dict[date, float],
    window_days: int = 60,
    min_overlap: int = 20,
) -> float | None:
    common_dates = sorted(set(ret_a) & set(ret_b))
    if window_days > 0:
        common_dates = common_dates[-window_days:]
    if len(common_dates) < min_overlap:
        return None
    xs = [ret_a[d] for d in common_dates]
    ys = [ret_b[d] for d in common_dates]
    vx = _sample_cov(xs, xs)
    vy = _sample_cov(ys, ys)
    if vx <= 1e-12 or vy <= 1e-12:
        return None
    corr = _sample_cov(xs, ys) / math.sqrt(vx * vy)
    return max(-1.0, min(1.0, corr))


def select_drawdown_tier(
    current_drawdown_pct: float,
    tiers: Sequence[DrawdownTier] = DEFAULT_DRAWDOWN_TIERS,
) -> DrawdownTier:
    ordered = sorted(tiers, key=lambda t: t.min_dd, reverse=True)
    if not ordered:
        return DEFAULT_DRAWDOWN_TIERS[0]
    for tier in ordered:
        if current_drawdown_pct > tier.max_dd:
            return tier
    return ordered[-1]


@dataclass(frozen=True)
class PositionAnalytics:
    symbol: str
    name: str | None
    sector: str | None
    shares: float
    cost_price: float
    latest_price: float | None
    market_value: float
    weight_nav_pct: float
    weight_equity_pct: float
    pnl_yuan: float | None
    pnl_pct: float | None
    atr_20: float | None
    atr_pct: float | None
    ma20: float | None
    fixed_stop: float
    atr_stop: float | None
    tech_stop: float | None
    custom_stop_price: float | None
    effective_stop: float
    stop_source: str
    stop_buffer_pct: float | None
    beta: float | None
    mcr_pct: float | None
    days_to_liquidate: float | None
    red_flags: tuple[RedFlagItem, ...] = ()


@dataclass(frozen=True)
class BreachItem:
    rule_key: str
    rule_label: str
    severity: str
    symbol: str | None
    name: str | None
    detail: str
    trigger_price: float | None
    suggested_action: str


@dataclass(frozen=True)
class SectorExposure:
    sector: str
    market_value: float
    weight_nav_pct: float
    cap_pct: float
    is_over_cap: bool
    symbols: tuple[str, ...]


@dataclass(frozen=True)
class UnderwaterPoint:
    trade_date: date
    nav: float
    peak_nav: float
    drawdown_pct: float


@dataclass(frozen=True)
class PortfolioRiskResult:
    as_of: date | None
    sample_days: int
    cash: float
    equity_value: float
    total_nav: float
    peak_nav: float
    total_position_pct: float
    unrealized_pnl_yuan: float
    unrealized_pnl_pct: float | None
    current_drawdown_pct: float
    active_tier: DrawdownTier
    effective_single_cap_pct: float
    overweight_pct: float
    is_overweight: bool
    var_95_pct: float | None
    var_95_yuan: float | None
    cvar_95_pct: float | None
    cvar_95_yuan: float | None
    var_99_pct: float | None
    annualized_vol_pct: float | None
    risk_budget_used_pct: float | None
    portfolio_beta: float | None
    effective_n: float | None
    insufficient_history: bool
    missing_reason: str | None
    positions: tuple[PositionAnalytics, ...]
    sector_exposures: tuple[SectorExposure, ...]
    corr_symbols: tuple[str, ...]
    corr_matrix: tuple[tuple[float | None, ...], ...]
    high_corr_pairs: tuple[tuple[str, str, float], ...]
    breaches: tuple[BreachItem, ...]
    underwater_series: tuple[UnderwaterPoint, ...]
    portfolio_returns_by_date: dict[date, float] = field(default_factory=dict)
    stock_returns_by_symbol: dict[str, dict[date, float]] = field(default_factory=dict)


def _compute_var_metrics(
    returns: Sequence[float],
    total_nav: float,
    vol_budget_pct: float,
) -> tuple[
    float | None,
    float | None,
    float | None,
    float | None,
    float | None,
    float | None,
    float | None,
    bool,
    str | None,
]:
    n = len(returns)
    if n < 20:
        return (
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            True,
            f"历史行情样本仅 {n} 个交易日（需 >= 20 日）",
        )
    sorted_r = sorted(returns)
    idx95 = max(0, min(n - 1, math.ceil(0.05 * n) - 1))
    q95 = sorted_r[idx95]
    tail95 = [r for r in sorted_r if r <= q95]
    var_95_pct = max(0.0, -q95 * 100.0)
    cvar_95_pct = max(0.0, -statistics.mean(tail95) * 100.0) if tail95 else var_95_pct

    idx99 = max(0, min(n - 1, math.ceil(0.01 * n) - 1))
    var_99_pct = max(0.0, -sorted_r[idx99] * 100.0)

    var_95_yuan = total_nav * var_95_pct / 100.0
    cvar_95_yuan = total_nav * cvar_95_pct / 100.0

    daily_std = statistics.stdev(returns)
    ann_vol = daily_std * math.sqrt(252.0) * 100.0
    budget_used = min(200.0, ann_vol / vol_budget_pct * 100.0) if vol_budget_pct > 0 else None
    return (
        round(var_95_pct, 2),
        round(var_95_yuan, 2),
        round(cvar_95_pct, 2),
        round(cvar_95_yuan, 2),
        round(var_99_pct, 2),
        round(ann_vol, 2),
        round(budget_used, 1) if budget_used is not None else None,
        False,
        None,
    )


def _compute_underwater_series(
    sorted_dates: Sequence[date],
    port_returns: dict[date, float],
    current_nav: float,
    historical_peak_nav: float,
    tail_days: int = 60,
) -> tuple[UnderwaterPoint, ...]:
    if not sorted_dates or current_nav <= 0:
        return ()
    dates_tail = list(sorted_dates[-tail_days:])
    # Reconstruct relative wealth backwards from current_nav
    navs: list[float] = [current_nav] * len(dates_tail)
    for idx in range(len(dates_tail) - 1, 0, -1):
        r = port_returns.get(dates_tail[idx], 0.0)
        denom = 1.0 + r
        navs[idx - 1] = navs[idx] / denom if denom > 0.05 else navs[idx]

    running_peak = max(historical_peak_nav, navs[0]) if historical_peak_nav > 0 else navs[0]
    points: list[UnderwaterPoint] = []
    for d, nav in zip(dates_tail, navs, strict=True):
        if nav > running_peak:
            running_peak = nav
        dd = (nav - running_peak) / running_peak * 100.0 if running_peak > 0 else 0.0
        points.append(
            UnderwaterPoint(
                trade_date=d,
                nav=round(nav, 2),
                peak_nav=round(running_peak, 2),
                drawdown_pct=round(min(0.0, dd), 2),
            )
        )
    return tuple(points)


def compute_portfolio_risk(
    positions: Sequence[PositionInput],
    cash: float,
    peak_nav: float | None,
    bench_quotes: Sequence[QuoteBar],
    rules: RiskRules,
    corr_window: int = 60,
) -> PortfolioRiskResult:
    if not positions:
        nav = max(0.0, cash)
        pk = max(nav, peak_nav or nav)
        dd = ((nav - pk) / pk * 100.0) if pk > 0 else 0.0
        tier = select_drawdown_tier(dd, rules.drawdown_tiers)
        return PortfolioRiskResult(
            as_of=bench_quotes[-1].trade_date if bench_quotes else None,
            sample_days=0,
            cash=round(cash, 2),
            equity_value=0.0,
            total_nav=round(nav, 2),
            peak_nav=round(pk, 2),
            total_position_pct=0.0,
            unrealized_pnl_yuan=0.0,
            unrealized_pnl_pct=None,
            current_drawdown_pct=round(min(0.0, dd), 2),
            active_tier=tier,
            effective_single_cap_pct=min(rules.single_position_cap_pct, tier.single_cap_pct),
            overweight_pct=0.0,
            is_overweight=False,
            var_95_pct=None,
            var_95_yuan=None,
            cvar_95_pct=None,
            cvar_95_yuan=None,
            var_99_pct=None,
            annualized_vol_pct=None,
            risk_budget_used_pct=None,
            portfolio_beta=None,
            effective_n=None,
            insufficient_history=True,
            missing_reason="当前组合无持仓",
            positions=(),
            sector_exposures=(),
            corr_symbols=(),
            corr_matrix=(),
            high_corr_pairs=(),
            breaches=(),
            underwater_series=(),
        )

    latest_dates: list[date] = []
    pos_latest_price: list[float | None] = []
    pos_mv: list[float] = []
    pos_cost_val: list[float] = []
    stock_returns: dict[str, dict[date, float]] = {}

    for p in positions:
        qs = sorted(p.quotes, key=lambda q: q.trade_date)
        if qs:
            latest_dates.append(qs[-1].trade_date)
            lp: float | None = qs[-1].close
            price_for_mv = qs[-1].close
        else:
            lp = None
            price_for_mv = p.cost_price
        pos_latest_price.append(lp)
        pos_mv.append(p.shares * price_for_mv)
        pos_cost_val.append(p.shares * p.cost_price)
        stock_returns[p.symbol] = compute_daily_returns(qs)

    as_of = max(latest_dates) if latest_dates else (
        bench_quotes[-1].trade_date if bench_quotes else None
    )
    equity_value = sum(pos_mv)
    total_nav = cash + equity_value
    effective_peak = max(total_nav, peak_nav or total_nav)
    current_dd_pct = (
        ((total_nav - effective_peak) / effective_peak * 100.0) if effective_peak > 0 else 0.0
    )
    current_dd_pct = min(0.0, current_dd_pct)
    active_tier = select_drawdown_tier(current_dd_pct, rules.drawdown_tiers)

    effective_single_cap_pct = (
        0.0
        if active_tier.single_cap_pct == 0.0
        else min(rules.single_position_cap_pct, active_tier.single_cap_pct)
    )
    total_pos_pct = (equity_value / total_nav * 100.0) if total_nav > 0 else 0.0
    overweight_pct = max(0.0, total_pos_pct - active_tier.max_pos_pct)
    is_overweight = overweight_pct > 0.01

    total_cost_val = sum(pos_cost_val)
    unrealized_pnl_yuan = sum(
        (mv - cv) for mv, cv, lp in zip(pos_mv, pos_cost_val, pos_latest_price, strict=True)
        if lp is not None
    )
    unrealized_pnl_pct = (
        (unrealized_pnl_yuan / total_cost_val * 100.0) if total_cost_val > 0 else None
    )

    # Align portfolio daily returns
    all_ret_dates = sorted({d for rets in stock_returns.values() for d in rets})
    nav_weights = [(mv / total_nav if total_nav > 0 else 0.0) for mv in pos_mv]
    eq_weights = [(mv / equity_value if equity_value > 0 else 0.0) for mv in pos_mv]

    port_returns_by_date: dict[date, float] = {}
    for d in all_ret_dates:
        port_returns_by_date[d] = sum(
            w * stock_returns[p.symbol].get(d, 0.0)
            for p, w in zip(positions, nav_weights, strict=True)
        )
    ordered_port_returns = [port_returns_by_date[d] for d in all_ret_dates]
    sample_days = len(ordered_port_returns)

    (
        var_95_pct,
        var_95_yuan,
        cvar_95_pct,
        cvar_95_yuan,
        var_99_pct,
        ann_vol_pct,
        budget_used_pct,
        insufficient_history,
        missing_reason,
    ) = _compute_var_metrics(ordered_port_returns, total_nav, rules.vol_budget_pct)

    bench_sorted = sorted(bench_quotes, key=lambda q: q.trade_date)
    bench_returns = compute_daily_returns(bench_sorted)
    portfolio_beta = compute_beta(port_returns_by_date, bench_returns)

    # MCR% via Euler decomposition
    mcr_by_symbol: dict[str, float | None] = {}
    if sample_days >= 20:
        var_p = _sample_cov(ordered_port_returns, ordered_port_returns)
        if var_p > 1e-12:
            raw_mcrs: list[float] = []
            for p, w in zip(positions, nav_weights, strict=True):
                s_rets = [stock_returns[p.symbol].get(d, 0.0) for d in all_ret_dates]
                raw_mcrs.append(w * _sample_cov(s_rets, ordered_port_returns))
            total_raw = sum(raw_mcrs)
            if total_raw > 1e-12:
                for p, rm in zip(positions, raw_mcrs, strict=True):
                    mcr_by_symbol[p.symbol] = round(rm / total_raw * 100.0, 2)
            else:
                for p in positions:
                    mcr_by_symbol[p.symbol] = None
        else:
            for p in positions:
                mcr_by_symbol[p.symbol] = None
    else:
        for p in positions:
            mcr_by_symbol[p.symbol] = None

    # Correlation matrix & Effective N
    corr_syms = tuple(p.symbol for p in positions)
    n_pos = len(positions)
    corr_rows: list[list[float | None]] = [[None] * n_pos for _ in range(n_pos)]
    high_corr_pairs: list[tuple[str, str, float]] = []
    for i in range(n_pos):
        corr_rows[i][i] = 1.0
        for j in range(i + 1, n_pos):
            c = compute_correlation(
                stock_returns[corr_syms[i]],
                stock_returns[corr_syms[j]],
                window_days=corr_window,
            )
            c_round = round(c, 3) if c is not None else None
            corr_rows[i][j] = c_round
            corr_rows[j][i] = c_round
            if c is not None and c >= 0.70:
                high_corr_pairs.append((corr_syms[i], corr_syms[j], round(c, 3)))
    high_corr_pairs.sort(key=lambda item: item[2], reverse=True)

    denom_eff = 0.0
    for i in range(n_pos):
        for j in range(n_pos):
            cij = corr_rows[i][j]
            c_val = cij if cij is not None else (1.0 if i == j else 0.0)
            denom_eff += eq_weights[i] * eq_weights[j] * c_val
    effective_n = round(1.0 / denom_eff, 2) if denom_eff > 1e-9 else None

    # Per-position analytics
    pos_analytics: list[PositionAnalytics] = []
    breaches: list[BreachItem] = []

    for idx, p in enumerate(positions):
        qs = sorted(p.quotes, key=lambda q: q.trade_date)
        lp = pos_latest_price[idx]
        mv = pos_mv[idx]
        w_nav = (mv / total_nav * 100.0) if total_nav > 0 else 0.0
        w_eq = (mv / equity_value * 100.0) if equity_value > 0 else 0.0
        pnl_yuan = (mv - pos_cost_val[idx]) if lp is not None else None
        pnl_pct = (
            ((lp - p.cost_price) / p.cost_price * 100.0)
            if (lp is not None and p.cost_price > 0)
            else None
        )

        eff_fixed_pct = (
            p.fixed_stop_pct if p.fixed_stop_pct is not None else rules.default_fixed_stop_pct
        )
        eff_atr_mult = (
            p.atr_multiplier
            if p.atr_multiplier is not None
            else (
                active_tier.atr_mult_override
                if active_tier.atr_mult_override is not None
                else rules.default_atr_multiplier
            )
        )
        stop_res = compute_three_line_stop(
            cost_price=p.cost_price,
            latest_price=lp if lp is not None else p.cost_price,
            quotes=qs,
            fixed_stop_pct=eff_fixed_pct,
            atr_mult=eff_atr_mult,
            use_ma20_tech_stop=rules.use_ma20_tech_stop,
            custom_stop_price=p.custom_stop_price,
        )
        stock_beta = compute_beta(stock_returns[p.symbol], bench_returns)
        amts = [q.amount for q in qs[-20:] if q.amount is not None and q.amount > 0]
        dtl = (mv / (0.10 * (sum(amts) / len(amts)))) if amts else None

        pa = PositionAnalytics(
            symbol=p.symbol,
            name=p.name,
            sector=p.sector or "未分类",
            shares=round(p.shares, 4),
            cost_price=round(p.cost_price, 4),
            latest_price=round(lp, 4) if lp is not None else None,
            market_value=round(mv, 2),
            weight_nav_pct=round(w_nav, 2),
            weight_equity_pct=round(w_eq, 2),
            pnl_yuan=round(pnl_yuan, 2) if pnl_yuan is not None else None,
            pnl_pct=round(pnl_pct, 2) if pnl_pct is not None else None,
            atr_20=stop_res.atr_20,
            atr_pct=stop_res.atr_pct,
            ma20=stop_res.ma20,
            fixed_stop=stop_res.fixed_stop,
            atr_stop=stop_res.atr_stop,
            tech_stop=stop_res.tech_stop,
            custom_stop_price=round(p.custom_stop_price, 4) if p.custom_stop_price else None,
            effective_stop=stop_res.effective_stop,
            stop_source=stop_res.stop_source,
            stop_buffer_pct=stop_res.stop_buffer_pct,
            beta=round(stock_beta, 2) if stock_beta is not None else None,
            mcr_pct=mcr_by_symbol.get(p.symbol),
            days_to_liquidate=round(dtl, 2) if dtl is not None else None,
            red_flags=p.red_flags if rules.enable_redflag_penetration else (),
        )
        pos_analytics.append(pa)

        # Breach detection per position
        if lp is not None and stop_res.stop_buffer_pct is not None:
            if stop_res.stop_buffer_pct <= 0.0:
                breaches.append(
                    BreachItem(
                        rule_key="stop_loss_breach",
                        rule_label="三线止损击穿",
                        severity="crit",
                        symbol=p.symbol,
                        name=p.name,
                        detail=(
                            f"{p.symbol} 现价 {lp:.2f} 已跌破有效止损线 "
                            f"{stop_res.effective_stop:.2f} ({stop_res.stop_source})"
                        ),
                        trigger_price=stop_res.effective_stop,
                        suggested_action="立即执行止损清仓，或记录覆写原因",
                    )
                )
            elif stop_res.stop_buffer_pct <= 2.5:
                breaches.append(
                    BreachItem(
                        rule_key="stop_loss_near",
                        rule_label="临近止损线",
                        severity="warn",
                        symbol=p.symbol,
                        name=p.name,
                        detail=(
                            f"{p.symbol} 距离有效止损线 {stop_res.effective_stop:.2f} "
                            f"仅余 {stop_res.stop_buffer_pct:.2f}%"
                        ),
                        trigger_price=stop_res.effective_stop,
                        suggested_action="准备减仓预案，禁止逆势加仓摊薄成本",
                    )
                )

        if w_nav > effective_single_cap_pct + 0.01:
            breaches.append(
                BreachItem(
                    rule_key="position_cap_breach",
                    rule_label="单票仓位超限",
                    severity="crit",
                    symbol=p.symbol,
                    name=p.name,
                    detail=(
                        f"{p.symbol} 占总资产 {w_nav:.2f}%，"
                        f"超过当前上限 {effective_single_cap_pct:.1f}%"
                    ),
                    trigger_price=lp,
                    suggested_action=f"减仓至 {effective_single_cap_pct:.1f}% 以下",
                )
            )

        if rules.enable_redflag_penetration and p.red_flags:
            for rf in p.red_flags:
                breaches.append(
                    BreachItem(
                        rule_key="fundamental_red_flag",
                        rule_label=f"红旗预警 · {rf.label}",
                        severity="warn" if rf.severity != "crit" else "crit",
                        symbol=p.symbol,
                        name=p.name,
                        detail=f"{p.symbol}: {rf.detail}",
                        trigger_price=lp,
                        suggested_action="核查基本面/监管公告风险，评估降仓或剔除",
                    )
                )

    # Sector exposures
    sector_map: dict[str, list[PositionAnalytics]] = {}
    for pa in pos_analytics:
        sec = pa.sector or "未分类"
        sector_map.setdefault(sec, []).append(pa)
    sector_exposures: list[SectorExposure] = []
    for sec, items in sector_map.items():
        smv = sum(i.market_value for i in items)
        sw = (smv / total_nav * 100.0) if total_nav > 0 else 0.0
        over = sw > rules.single_sector_cap_pct + 0.01
        sector_exposures.append(
            SectorExposure(
                sector=sec,
                market_value=round(smv, 2),
                weight_nav_pct=round(sw, 2),
                cap_pct=rules.single_sector_cap_pct,
                is_over_cap=over,
                symbols=tuple(i.symbol for i in items),
            )
        )
        if over:
            breaches.append(
                BreachItem(
                    rule_key="sector_cap_breach",
                    rule_label="单一行业集中度超限",
                    severity="crit",
                    symbol=None,
                    name=sec,
                    detail=(
                        f"行业「{sec}」合计占比 {sw:.2f}%，"
                        f"超过上限 {rules.single_sector_cap_pct:.1f}%"
                    ),
                    trigger_price=None,
                    suggested_action=f"分散「{sec}」持仓至 {rules.single_sector_cap_pct:.1f}% 以内",
                )
            )
    sector_exposures.sort(key=lambda s: s.weight_nav_pct, reverse=True)

    if is_overweight:
        breaches.append(
            BreachItem(
                rule_key="glidepath_overweight",
                rule_label="回撤降档超仓",
                severity="crit" if active_tier.key in ("defense", "halt") else "warn",
                symbol=None,
                name=active_tier.label,
                detail=(
                    f"当前回撤 {current_dd_pct:.2f}% 处于{active_tier.label}，"
                    f"总仓位 {total_pos_pct:.1f}% 超出上限 {active_tier.max_pos_pct:.1f}%"
                ),
                trigger_price=None,
                suggested_action=f"至少减仓 {overweight_pct:.1f}% 以满足滑行道纪律",
            )
        )

    sev_rank = {"crit": 0, "warn": 1, "info": 2}
    breaches.sort(key=lambda b: sev_rank.get(b.severity, 9))

    underwater = _compute_underwater_series(
        all_ret_dates, port_returns_by_date, total_nav, effective_peak, tail_days=60
    )

    return PortfolioRiskResult(
        as_of=as_of,
        sample_days=sample_days,
        cash=round(cash, 2),
        equity_value=round(equity_value, 2),
        total_nav=round(total_nav, 2),
        peak_nav=round(effective_peak, 2),
        total_position_pct=round(total_pos_pct, 2),
        unrealized_pnl_yuan=round(unrealized_pnl_yuan, 2),
        unrealized_pnl_pct=round(unrealized_pnl_pct, 2) if unrealized_pnl_pct is not None else None,
        current_drawdown_pct=round(current_dd_pct, 2),
        active_tier=active_tier,
        effective_single_cap_pct=round(effective_single_cap_pct, 2),
        overweight_pct=round(overweight_pct, 2),
        is_overweight=is_overweight,
        var_95_pct=var_95_pct,
        var_95_yuan=var_95_yuan,
        cvar_95_pct=cvar_95_pct,
        cvar_95_yuan=cvar_95_yuan,
        var_99_pct=var_99_pct,
        annualized_vol_pct=ann_vol_pct,
        risk_budget_used_pct=budget_used_pct,
        portfolio_beta=round(portfolio_beta, 2) if portfolio_beta is not None else None,
        effective_n=effective_n,
        insufficient_history=insufficient_history,
        missing_reason=missing_reason,
        positions=tuple(pos_analytics),
        sector_exposures=tuple(sector_exposures),
        corr_symbols=corr_syms,
        corr_matrix=tuple(tuple(row) for row in corr_rows),
        high_corr_pairs=tuple(high_corr_pairs),
        breaches=tuple(breaches),
        underwater_series=underwater,
        portfolio_returns_by_date=port_returns_by_date,
        stock_returns_by_symbol=stock_returns,
    )


@dataclass(frozen=True)
class WhatIfResult:
    symbol: str
    name: str | None
    sector: str | None
    latest_price: float | None
    atr_20: float | None
    atr_pct: float | None
    stop_distance_pct: float
    suggested_amount_yuan: float
    suggested_shares: int
    planned_amount_yuan: float
    planned_shares: int
    planned_weight_pct: float
    pre_var_95_pct: float | None
    post_var_95_pct: float | None
    incremental_var_95_pct: float | None
    pre_beta: float | None
    post_beta: float | None
    post_sector_weight_pct: float
    max_corr_with_holdings: float | None
    max_corr_symbol: str | None
    passed: bool
    violations: tuple[tuple[str, str, str], ...]


def compute_what_if(
    port_result: PortfolioRiskResult,
    candidate_symbol: str,
    candidate_name: str | None,
    candidate_sector: str | None,
    candidate_quotes: Sequence[QuoteBar],
    bench_quotes: Sequence[QuoteBar],
    planned_amount_yuan: float,
    risk_budget_pct: float,
    atr_multiplier: float,
    rules: RiskRules,
    regime_state: str = "中性",
) -> WhatIfResult:
    qs = sorted(candidate_quotes, key=lambda q: q.trade_date)
    latest_price = qs[-1].close if qs else None
    atr_20 = compute_atr_20(qs)
    atr_pct = (atr_20 / latest_price * 100.0) if (atr_20 is not None and latest_price) else None
    stop_distance_pct = (
        atr_pct * atr_multiplier
        if atr_pct is not None and atr_pct > 0
        else rules.default_fixed_stop_pct
    )

    base_nav = port_result.total_nav if port_result.total_nav > 0 else planned_amount_yuan
    cap_pct = port_result.effective_single_cap_pct
    risk_money = base_nav * risk_budget_pct / 100.0
    max_by_cap = base_nav * cap_pct / 100.0
    max_by_risk = risk_money / (stop_distance_pct / 100.0) if stop_distance_pct > 0 else max_by_cap
    suggested_amount = min(max_by_cap, max_by_risk)

    if latest_price is not None and latest_price > 0:
        suggested_shares = int(math.floor(suggested_amount / latest_price / 100.0) * 100)
        planned_shares = int(math.floor(planned_amount_yuan / latest_price / 100.0) * 100)
    else:
        suggested_shares = 0
        planned_shares = 0

    post_nav = port_result.total_nav + max(0.0, planned_amount_yuan - port_result.cash)
    if post_nav <= 0:
        post_nav = planned_amount_yuan
    existing_sym_mv = sum(
        p.market_value for p in port_result.positions if p.symbol == candidate_symbol
    )
    planned_weight_pct = ((existing_sym_mv + planned_amount_yuan) / post_nav * 100.0)

    cand_sec = candidate_sector or "未分类"
    existing_sec_mv = sum(
        p.market_value for p in port_result.positions if (p.sector or "未分类") == cand_sec
    )
    post_sector_weight_pct = (existing_sec_mv + planned_amount_yuan) / post_nav * 100.0

    cand_rets = compute_daily_returns(qs)
    bench_rets = compute_daily_returns(sorted(bench_quotes, key=lambda q: q.trade_date))
    cand_beta = compute_beta(cand_rets, bench_rets)

    max_corr: float | None = None
    max_corr_sym: str | None = None
    for p in port_result.positions:
        if p.symbol == candidate_symbol:
            continue
        c = compute_correlation(cand_rets, port_result.stock_returns_by_symbol.get(p.symbol, {}))
        if c is not None and (max_corr is None or c > max_corr):
            max_corr = round(c, 3)
            max_corr_sym = p.symbol

    # Post-trade VaR & Beta
    post_var_95_pct: float | None = None
    inc_var_95_pct: float | None = None
    post_beta: float | None = None
    all_dates = sorted(set(port_result.portfolio_returns_by_date) | set(cand_rets))
    if len(all_dates) >= 20 and post_nav > 0:
        w_port = port_result.total_nav / post_nav
        w_cand = planned_amount_yuan / post_nav
        post_rets = {
            d: w_port * port_result.portfolio_returns_by_date.get(d, 0.0)
            + w_cand * cand_rets.get(d, 0.0)
            for d in all_dates
        }
        p_var, _, _, _, _, _, _, insuff, _ = _compute_var_metrics(
            [post_rets[d] for d in all_dates], post_nav, rules.vol_budget_pct
        )
        if not insuff and p_var is not None:
            post_var_95_pct = p_var
            if port_result.var_95_pct is not None:
                inc_var_95_pct = round(p_var - port_result.var_95_pct, 2)
        pb = compute_beta(post_rets, bench_rets)
        if pb is not None:
            post_beta = round(pb, 2)

    violations: list[tuple[str, str, str]] = []
    if port_result.active_tier.key == "halt":
        violations.append(
            (
                "glidepath_halt",
                "crit",
                "当前处于红区熔断期，禁止新增开仓",
            )
        )
    if planned_weight_pct > cap_pct + 0.01:
        violations.append(
            (
                "single_position_cap",
                "crit",
                f"买入后单票占比 {planned_weight_pct:.2f}% 超过当前上限 {cap_pct:.1f}%",
            )
        )
    if post_sector_weight_pct > rules.single_sector_cap_pct + 0.01:
        violations.append(
            (
                "single_sector_cap",
                "crit",
                f"买入后「{cand_sec}」行业占比 {post_sector_weight_pct:.2f}% "
                f"超过上限 {rules.single_sector_cap_pct:.1f}%",
            )
        )
    post_pos_pct = (port_result.equity_value + planned_amount_yuan) / post_nav * 100.0
    if post_pos_pct > port_result.active_tier.max_pos_pct + 0.01:
        violations.append(
            (
                "glidepath_overweight",
                "warn",
                f"买入后总仓位 {post_pos_pct:.1f}% 超过{port_result.active_tier.label}"
                f"上限 {port_result.active_tier.max_pos_pct:.1f}%",
            )
        )
    if (
        regime_state in ("退潮", "冰点")
        and cand_beta is not None
        and cand_beta > rules.high_beta_threshold
    ):
        violations.append(
            (
                "high_beta_in_retreat",
                "warn",
                f"市场处于「{regime_state}」期，标的 Beta={cand_beta:.2f} 高于阈值 "
                f"{rules.high_beta_threshold:.2f}",
            )
        )
    if max_corr is not None and max_corr >= 0.75:
        violations.append(
            (
                "high_correlation",
                "warn",
                f"与现有持仓 {max_corr_sym} 相关性高达 {max_corr:.2f}，分散收益有限",
            )
        )

    passed = not any(sev == "crit" for _, sev, _ in violations)
    return WhatIfResult(
        symbol=candidate_symbol,
        name=candidate_name,
        sector=cand_sec,
        latest_price=round(latest_price, 4) if latest_price is not None else None,
        atr_20=round(atr_20, 4) if atr_20 is not None else None,
        atr_pct=round(atr_pct, 2) if atr_pct is not None else None,
        stop_distance_pct=round(stop_distance_pct, 2),
        suggested_amount_yuan=round(suggested_amount, 2),
        suggested_shares=suggested_shares,
        planned_amount_yuan=round(planned_amount_yuan, 2),
        planned_shares=planned_shares,
        planned_weight_pct=round(planned_weight_pct, 2),
        pre_var_95_pct=port_result.var_95_pct,
        post_var_95_pct=post_var_95_pct,
        incremental_var_95_pct=inc_var_95_pct,
        pre_beta=port_result.portfolio_beta,
        post_beta=post_beta,
        post_sector_weight_pct=round(post_sector_weight_pct, 2),
        max_corr_with_holdings=max_corr,
        max_corr_symbol=max_corr_sym,
        passed=passed,
        violations=tuple(violations),
    )


@dataclass(frozen=True)
class StressPositionImpact:
    symbol: str
    name: str | None
    sector: str | None
    shock_pct: float
    loss_yuan: float
    stop_triggered: bool


@dataclass(frozen=True)
class StressScenarioResult:
    key: str
    name: str
    description: str
    index_shock_pct: float
    estimated_loss_yuan: float
    estimated_loss_pct: float
    post_shock_nav: float
    post_shock_drawdown_pct: float
    stops_triggered_count: int
    worst_positions: tuple[StressPositionImpact, ...]
    cro_advice: str


_TECH_SECTORS = ("电子", "计算机", "通信", "半导体", "传媒", "电力设备")


def _scenario_stock_shock(
    pos: PositionAnalytics,
    scenario_key: str,
    index_shock_pct: float,
) -> float:
    beta = pos.beta if pos.beta is not None else 1.0
    sec = pos.sector or ""
    if scenario_key == "trade2018":
        sec_mult = 1.35 if any(k in sec for k in _TECH_SECTORS) else 1.0
        return max(-30.0, index_shock_pct * max(0.8, beta) * sec_mult)
    if scenario_key == "micro2024":
        high_beta_mult = 1.45 if beta >= 1.2 else 1.05
        return max(-30.0, index_shock_pct * max(0.9, beta) * high_beta_mult)
    if scenario_key == "crash2015":
        # Correlation goes to 1.0 in systemic crash
        return max(-30.0, index_shock_pct * max(1.0, beta * 1.1))
    return max(-30.0, index_shock_pct * max(0.5, beta))


def compute_single_stress_scenario(
    port_result: PortfolioRiskResult,
    key: str,
    name: str,
    description: str,
    index_shock_pct: float,
) -> StressScenarioResult:
    impacts: list[StressPositionImpact] = []
    total_loss_yuan = 0.0
    stops_triggered = 0

    for p in port_result.positions:
        shock_pct = _scenario_stock_shock(p, key, index_shock_pct)
        loss_yuan = p.market_value * (-shock_pct / 100.0)
        total_loss_yuan += loss_yuan
        lp = p.latest_price if p.latest_price is not None else p.cost_price
        shocked_price = lp * (1.0 + shock_pct / 100.0)
        stop_hit = shocked_price <= p.effective_stop
        if stop_hit:
            stops_triggered += 1
        impacts.append(
            StressPositionImpact(
                symbol=p.symbol,
                name=p.name,
                sector=p.sector,
                shock_pct=round(shock_pct, 2),
                loss_yuan=round(loss_yuan, 2),
                stop_triggered=stop_hit,
            )
        )

    impacts.sort(key=lambda i: i.loss_yuan, reverse=True)
    nav = port_result.total_nav
    post_nav = max(0.0, nav - total_loss_yuan)
    est_loss_pct = (total_loss_yuan / nav * 100.0) if nav > 0 else 0.0
    post_dd_pct = (
        (post_nav - port_result.peak_nav) / port_result.peak_nav * 100.0
        if port_result.peak_nav > 0
        else 0.0
    )
    post_dd_pct = min(0.0, post_dd_pct)

    if post_dd_pct <= -12.0:
        advice = "将触发红区熔断（回撤 <= -12%），建议提前将高Beta或超限仓位降至35%以下。"
    elif stops_triggered >= max(1, len(port_result.positions) // 2):
        advice = f"预计触发 {stops_triggered} 只持仓止损线，建议分散行业集中度并收紧ATR止损。"
    elif est_loss_pct >= 5.0:
        advice = "单日组合回撤超过 5%，建议控制总仓位并配置低相关性防守标的。"
    else:
        advice = "组合在该情景下回撤可控，维持现有止损纪律即可。"

    return StressScenarioResult(
        key=key,
        name=name,
        description=description,
        index_shock_pct=round(index_shock_pct, 2),
        estimated_loss_yuan=round(total_loss_yuan, 2),
        estimated_loss_pct=round(est_loss_pct, 2),
        post_shock_nav=round(post_nav, 2),
        post_shock_drawdown_pct=round(post_dd_pct, 2),
        stops_triggered_count=stops_triggered,
        worst_positions=tuple(impacts[:5]),
        cro_advice=advice,
    )


def compute_stress_tests(port_result: PortfolioRiskResult) -> tuple[StressScenarioResult, ...]:
    scenarios = (
        (
            "micro2024",
            "2024 微盘流动性冲击",
            "高Beta与中小盘流动性踩踏，Beta>=1.2 放大 1.45×",
            -6.5,
        ),
        ("trade2018", "2018 外部关税/科技冲击", "科技与电子产业链承压 1.35×，指数单周急挫", -8.0),
        ("crash2015", "2015 流动性千股跌停", "全市场相关性趋近 1.0，系统性去杠杆冲击", -12.0),
        ("hs300_drop5", "沪深300 单日暴跌 -5%", "基准指数单日极端尾部冲击，按个股Beta传导", -5.0),
    )
    return tuple(
        compute_single_stress_scenario(port_result, key, name, desc, shock)
        for key, name, desc, shock in scenarios
    )
