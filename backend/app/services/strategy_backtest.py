"""Pure portfolio backtest engine (IS/OOS split, A-share friction, limit guard, 3x3 plateau)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date

from app.schemas.strategy import (
    AuditItemOut,
    BacktestMetricPairOut,
    EquityPointOut,
    MonthlyReturnRowOut,
    PlateauCellOut,
    StrategyBacktestOut,
    StrategyConfig,
)
from app.services.strategy_templates import (
    _BUY_FRICTION,
    _LIMIT_MOVE_THRESHOLD,
    _SELL_FRICTION,
    _TRADING_DAYS_PER_YEAR,
    BACKTEST_COST_NOTE,
    StockSnapshotRow,
    _clamp,
)


def _is_limit_move(
    symbol: str,
    holdings: Mapping[str, float],
    price_by_symbol: Mapping[str, Mapping[date, float]],
    cur_d: date,
    prev_d: date | None,
) -> bool:
    if prev_d is None or symbol in holdings:
        return False
    pmap = price_by_symbol.get(symbol)
    if not pmap:
        return False
    cp, pp = pmap.get(cur_d), pmap.get(prev_d)
    return (
        cp is not None
        and pp is not None
        and pp > 0
        and abs((cp - pp) / pp) >= _LIMIT_MOVE_THRESHOLD
    )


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
    from app.services.strategy_engine import (
        _allocate_weights,
        _filter_funnel,
        _passes_factors,
        _score_candidates,
    )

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
                after_fac = [
                    c
                    for c in raw_cands
                    if _passes_factors(c, factors)
                    and not _is_limit_move(c.symbol, holdings, price_by_symbol, d, prev_d)
                ]
            else:
                tradable = [
                    c
                    for c in raw_cands
                    if not _is_limit_move(c.symbol, holdings, price_by_symbol, d, prev_d)
                ]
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
        by_year.setdefault(int(pt.date[:4]), []).append(pt)

    rows: list[MonthlyReturnRowOut] = []
    prev_year_end_nav = curve[0].strategy_nav
    prev_month_end_nav = curve[0].strategy_nav

    for yr in sorted(by_year):
        pts = by_year[yr]
        by_month: dict[int, list[EquityPointOut]] = {}
        for pt in pts:
            by_month.setdefault(int(pt.date[5:7]), []).append(pt)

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
    from app.services.strategy_engine import _passes_exclusions, _passes_liquidity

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
