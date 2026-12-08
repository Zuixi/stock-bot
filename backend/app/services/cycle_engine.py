"""Cycle phase / signal / position rules engine — pure functions, no I/O."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.services import industry_registry as reg

PHASE_PROSPERITY, PHASE_RECESSION, PHASE_DEPRESSION, PHASE_RECOVERY = (
    "prosperity",
    "recession",
    "depression",
    "recovery",
)
RATIO_LEVEL1, RATIO_LEVEL2, RATIO_OVERHEAT = 5.0, 6.0, 9.0


@dataclass
class CycleInput:
    ratio: float | None = None
    price: float | None = None
    cost: float | None = None
    sow_mom_series: list[float] = field(default_factory=list)
    ratio_series: list[float] = field(default_factory=list)


@dataclass
class CycleOutput:
    phase: str
    signal: str
    reasons: list[str]
    basis: dict[str, Any]
    positions: list[reg.PositionSlice]


def count_consecutive_negative(series: list[float]) -> int:
    n = 0
    for v in reversed(series):
        if v is None or v >= 0:
            break
        n += 1
    return n


def _ratio_falling(inp: CycleInput) -> bool:
    s = [v for v in inp.ratio_series if v is not None][-6:]
    return len(s) >= 3 and inp.ratio is not None and inp.ratio < sum(s[:-1]) / (len(s) - 1)


def evaluate_pig_cycle(inp: CycleInput, cfg: reg.IndustryConfig | None = None) -> CycleOutput:
    cfg = cfg or reg.PIG_INDUSTRY
    reasons: list[str] = []
    rdef = cfg.metric("hog_corn_ratio")
    rband = rdef.band_label(inp.ratio) if inp.ratio is not None and rdef is not None else None
    loss = (inp.price < inp.cost) if (inp.price is not None and inp.cost is not None) else None
    sow_m = count_consecutive_negative(inp.sow_mom_series)
    sow_down, breakeven = sow_m >= 3, loss is not None or inp.ratio is not None
    r_low = inp.ratio is not None and inp.ratio < RATIO_LEVEL2
    r_deep = inp.ratio is not None and inp.ratio < RATIO_LEVEL1
    r_hot = inp.ratio is not None and inp.ratio > RATIO_OVERHEAT

    if r_hot:
        phase = PHASE_PROSPERITY
        reasons.append(f"猪粮比 {inp.ratio:.2f} 处于过度上涨区间（>{RATIO_OVERHEAT}）")
    elif loss is True or r_low:
        phase = PHASE_DEPRESSION
        if loss is True:
            reasons.append(
                f"生猪均价 {inp.price:.2f} 元/kg 低于行业平均成本 {inp.cost:.2f} 元/kg，全行业亏损"
            )
        if r_low:
            reasons.append(f"猪粮比 {inp.ratio:.2f} 处于{rband}区间，行业处于亏损预警区间")
    elif sow_down and breakeven:
        phase = PHASE_RECOVERY
        reasons.append("猪价站上盈亏平衡线，且能繁产能持续去化")
    elif loss is False:
        phase = PHASE_RECESSION if _ratio_falling(inp) else PHASE_PROSPERITY
        reasons.append(
            "猪价高于行业成本、盈利为正，产能仍在扩张"
            if phase == PHASE_PROSPERITY
            else "猪价高于行业成本但猪粮比自高位回落，进入衰退"
        )
    else:
        phase = PHASE_DEPRESSION
        reasons.append("关键指标缺失，按保守口径判定为萧条磨底")

    if sow_down:
        reasons.append(f"能繁存栏环比连续 {sow_m} 个月回落，产能去化进行中")

    if phase == PHASE_PROSPERITY and r_hot:
        signal, msg = reg.SIGNAL_SELL, "周期繁荣+猪粮比过热，兑现收益"
    elif phase == PHASE_DEPRESSION and sow_down and breakeven:
        signal, msg = reg.SIGNAL_WATCH, "产能去化提速，左侧布局窗口临近"
    elif phase == PHASE_DEPRESSION:
        signal, msg = reg.SIGNAL_EMPTY, "行业亏损且去化未确认，信号转防守"
    elif phase == PHASE_RECOVERY:
        signal, msg = reg.SIGNAL_BUY, "供给收缩驱动盈利修复，右侧趋势确认"
    else:
        signal, msg = reg.SIGNAL_WATCH, "周期中段，跟踪等待更明确信号"
    reasons.append(msg)
    if signal == reg.SIGNAL_WATCH and phase == PHASE_DEPRESSION and r_deep:
        reasons.append("猪粮比触发一级预警，国储收储预期强化底部判断")

    basis = {
        "ratio": inp.ratio,
        "ratio_band": rband,
        "price": inp.price,
        "cost": inp.cost,
        "loss": loss,
        "sow_mom_series": inp.sow_mom_series[-6:],
        "sow_consecutive_decline": sow_m,
    }
    return CycleOutput(phase, signal, reasons, basis, list(cfg.position_template(signal)))


def phase_index(cfg: reg.IndustryConfig, phase_key: str) -> int:
    return next((i for i, p in enumerate(cfg.phases) if p.key == phase_key), -1)
