"""§S10 market regime state machine: features, 5-state hysteresis, transitions & forward stats."""

from __future__ import annotations

import json
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal, get_args

from app.services._market_common import OptDate, OptFloat, OptStr, Row, Rows, as_date

RegimeState = Literal["亢奋", "冰点", "退潮", "修复", "中性"]
STATES: tuple[str, ...] = get_args(RegimeState)
REGIME_VERSION = "s10.2"

_T_STR = (
    "amount_pctile_window=250 amount_pctile_min_days=60 vol_window=20 new_high_window=60 "
    "new_high_min_universe=100 ice_amount_pctile_below=0.30 ice_median_pct_chg_below=0.0 "
    "ice_new_high_below=0.15 repair_amount_pctile_min=0.20 repair_amount_pctile_max=0.80 "
    "repair_median_pct_chg_above=0.0 repair_new_high_lookback_days=5 "
    "frenzy_amount_pctile_above=0.70 frenzy_new_high_above=0.08 frenzy_median_pct_chg_above=0.0 "
    "retreat_pctile_lookback_days=20 retreat_amount_pctile_drop=0.05 "
    "retreat_new_high_lookback_days=1 hysteresis_days=3 "
    "forward_horizon_short=5 forward_horizon_long=20 forward_min_samples=30 winsorize=0.5"
)
REGIME_THRESHOLDS: dict[str, int | float] = {
    k: (float(v) if "." in v else int(v)) for p in _T_STR.split() for k, v in (p.split("="),)
}
REQUIRED_THRESHOLDS: tuple[str, ...] = tuple(REGIME_THRESHOLDS)
HISTORY_PATH = Path(__file__).with_name("market_regime_history.json")
MISSING_NOTE = "状态产物尚未生成（运行 backend/scripts/build_market_regime.py）"
BROKEN_NOTE = "状态产物无法解析（重新运行 backend/scripts/build_market_regime.py）"
BASIS_NOTE, SAMPLES_NOTE = "状态由固定规则判定，不预测未来", "每态样本 <30 不给分布（只给 n）"
FORWARD_NOTE = (
    "同态后续 5/20 个交易日为全市场中位收益（按交易日连乘），winsorize ±50%；"
    "样本期整体有漂移，读绝对水平时应与「中性」态同期对比（spec §S10.3）"
)


@dataclass(frozen=True)
class DailyRaw:
    trade_date: date
    total_amount: float
    advancers: int
    decliners: int
    median_pct_chg: float
    new_highs: int
    new_high_universe: int


@dataclass(frozen=True)
class DayFeatures:
    trade_date: date
    amount_pctile: OptFloat
    adv_dec_ratio: OptFloat
    median_pct_chg: OptFloat
    new_high_ratio: OptFloat
    realized_vol_20d: OptFloat = None
    amount_pctile_20d_ago: OptFloat = None
    new_high_ratio_prev: OptFloat = None
    new_high_ratio_5d_ago: OptFloat = None


@dataclass(frozen=True)
class RegimePoint:
    trade_date: date
    state: str
    since: date


def compute_features(rows: Sequence[DailyRaw]) -> list[DayFeatures]:
    t, ordered = REGIME_THRESHOLDS, sorted(rows, key=lambda r: r.trade_date)
    win, min_d = int(t["amount_pctile_window"]), int(t["amount_pctile_min_days"])
    vol_w, min_u = int(t["vol_window"]), int(t["new_high_min_universe"])
    l_ret, l_nh, l_rep = (
        int(t["retreat_pctile_lookback_days"]),
        int(t["retreat_new_high_lookback_days"]),
        int(t["repair_new_high_lookback_days"]),
    )
    amts, meds = [r.total_amount for r in ordered], [r.median_pct_chg for r in ordered]
    pcts: list[OptFloat] = []
    for i, r in enumerate(ordered):
        w = amts[max(0, i - win + 1) : i + 1]
        pcts.append(sum(1 for x in w if x <= r.total_amount) / len(w) if i + 1 >= min_d else None)
    rats = [
        r.new_highs / r.new_high_universe if r.new_high_universe >= min_u > 0 else None
        for r in ordered
    ]
    vols = [
        statistics.pstdev(meds[i - vol_w + 1 : i + 1]) if i + 1 >= vol_w else None
        for i in range(len(ordered))
    ]
    out: list[DayFeatures] = []
    for i, r in enumerate(ordered):
        adr = r.advancers / r.decliners if r.decliners > 0 else None
        p20 = pcts[i - l_ret] if i >= l_ret else None
        nh1, nh5 = (
            (rats[i - l_nh] if i >= l_nh else None),
            (rats[i - l_rep] if i >= l_rep else None),
        )
        out.append(
            DayFeatures(
                r.trade_date, pcts[i], adr, r.median_pct_chg, rats[i], vols[i], p20, nh1, nh5
            )
        )
    return out


def classify(f: DayFeatures) -> RegimeState | None:
    t, p, m, r = REGIME_THRESHOLDS, f.amount_pctile, f.median_pct_chg, f.new_high_ratio
    if p is None or m is None or r is None:
        return None
    if (
        p > t["frenzy_amount_pctile_above"]
        and r > t["frenzy_new_high_above"]
        and m > t["frenzy_median_pct_chg_above"]
    ):
        return "亢奋"
    if (
        p < t["ice_amount_pctile_below"]
        and m < t["ice_median_pct_chg_below"]
        and r < t["ice_new_high_below"]
    ):
        return "冰点"
    if (
        f.amount_pctile_20d_ago is not None
        and f.new_high_ratio_prev is not None
        and f.amount_pctile_20d_ago - p > t["retreat_amount_pctile_drop"]
        and r < f.new_high_ratio_prev
    ):
        return "退潮"
    if (
        t["repair_amount_pctile_min"] <= p <= t["repair_amount_pctile_max"]
        and m > t["repair_median_pct_chg_above"]
        and f.new_high_ratio_5d_ago is not None
        and r > f.new_high_ratio_5d_ago
    ):
        return "修复"
    return "中性"


def classify_series(features: Sequence[DayFeatures]) -> list[RegimePoint]:
    need, pts = int(REGIME_THRESHOLDS["hysteresis_days"]), []
    cur = pend = None
    since: OptDate = None
    streak = 0
    for f in features:
        if (raw := classify(f)) is None:
            continue
        if cur is None:
            cur, since, pend, streak = raw, f.trade_date, None, 0
        elif raw == cur:
            pend, streak = None, 0
        else:
            pend, streak = (raw, streak + 1) if raw == pend else (raw, 1)
            if streak >= need:
                cur, since, pend, streak = raw, f.trade_date, None, 0
        assert since is not None
        pts.append(RegimePoint(f.trade_date, cur, since))
    return pts


def build_series(rows: Sequence[DailyRaw]) -> Rows:
    return [
        {"date": p.trade_date, "state": p.state} for p in classify_series(compute_features(rows))
    ]


def _series_points(series: Sequence[Mapping[str, Any]]) -> list[tuple[date, str]]:
    out: list[tuple[date, str]] = []
    for item in series:
        if (st := item.get("state")) not in STATES:
            raise ValueError(f"序列里有未知状态 {st!r}：只允许 {STATES}")
        out.append((as_date(item.get("date")), str(st)))
    return out


def transition_matrix(series: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, float]]:
    pts = _series_points(series)
    counts: dict[str, dict[str, int]] = {}
    for (_, prev), (_, cur) in zip(pts, pts[1:]):
        row = counts.setdefault(prev, {})
        row[cur] = row.get(cur, 0) + 1
    return {
        st: {tgt: rc.get(tgt, 0) / sum(rc.values()) for tgt in STATES}
        for st in STATES
        if (rc := counts.get(st))
    }


def _quantile(values: Sequence[float], q: float) -> float:
    o = sorted(values)
    if len(o) == 1:
        return o[0]
    pos = (len(o) - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, len(o) - 1)
    return o[lo] * (1.0 - (pos - lo)) + o[hi] * (pos - lo)


def forward_stats(
    series: Sequence[Mapping[str, Any]], daily_market_returns: Mapping[date, float]
) -> dict[str, dict[str, float | int | None]]:
    t = REGIME_THRESHOLDS
    horizons = (int(t["forward_horizon_short"]), int(t["forward_horizon_long"]))
    winsor, min_s = float(t["winsorize"]) * 100.0, int(t["forward_min_samples"])
    cal = sorted(daily_market_returns)
    idx_of = {d: i for i, d in enumerate(cal)}
    buckets: dict[str, dict[int, list[float]]] = {}
    for entry_day, state in _series_points(series):
        if (start := idx_of.get(entry_day)) is None:
            continue
        for h in horizons:
            if len(win := cal[start + 1 : start + 1 + h]) < h:
                continue
            g = math.prod(1.0 + float(daily_market_returns[d]) for d in win)
            buckets.setdefault(state, {}).setdefault(h, []).append(
                max(-winsor, min(winsor, (g - 1.0) * 100.0))
            )

    stats: dict[str, dict[str, float | int | None]] = {}
    for st in STATES:
        if not (by_h := buckets.get(st)):
            continue
        row: dict[str, float | int | None] = {}
        for h in horizons:
            vals = by_h.get(h, [])
            ok = len(vals) >= min_s
            row[f"n{h}"] = len(vals)
            row[f"t{h}_median"] = round(statistics.median(vals), 2) if ok else None
            row[f"t{h}_p05"] = round(_quantile(vals, 0.05), 2) if ok else None
        stats[st] = row
    return stats


def build_document(
    rows: Sequence[DailyRaw],
    daily_market_returns: Mapping[date, float],
    *,
    version: str = REGIME_VERSION,
) -> Row:
    series = build_series(rows)
    if not series:
        raise ValueError("没有任何可判定的交易日：特征窗口不足或 daily_quotes 为空")
    ser = [{"date": as_date(p["date"]).isoformat(), "state": p["state"]} for p in series]
    return {
        "version": version,
        "as_of": as_date(series[-1]["date"]).isoformat(),
        "basis": FORWARD_NOTE,
        "thresholds": dict(REGIME_THRESHOLDS),
        "series": ser,
        "transitions": transition_matrix(series),
        "forward": forward_stats(series, daily_market_returns),
    }


def dump_document(document: Mapping[str, Any]) -> str:
    return json.dumps(dict(document), ensure_ascii=False, indent=2) + "\n"


@dataclass(frozen=True)
class RegimeRead:
    state: OptStr
    since: OptDate
    duration_days: int
    transition: dict[str, float]
    forward: dict[str, dict[str, float | int | None] | None]
    notes: list[str]
    as_of: OptDate
    version: OptStr


def _empty_read(note: str) -> RegimeRead:
    return RegimeRead(None, None, 0, {}, {"5d": None, "20d": None}, [note, BASIS_NOTE], None, None)


def _forward_bucket(entry: Any, h: int) -> dict[str, float | int | None] | None:
    if not isinstance(entry, dict):
        return None
    raw_n = entry.get(f"n{h}")
    if not isinstance(raw_n, int | float) or isinstance(raw_n, bool):
        return None
    med, p05 = entry.get(f"t{h}_median"), entry.get(f"t{h}_p05")
    m_v = float(med) if isinstance(med, int | float) else None
    p_v = float(p05) if isinstance(p05, int | float) else None
    return {"n": int(raw_n), "median_pct": m_v, "p05_pct": p_v}


def read_regime(path: Path | None = None, *, latest_trade_date: OptDate = None) -> RegimeRead:
    p = HISTORY_PATH if path is None else path
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty_read(MISSING_NOTE)
    except (OSError, json.JSONDecodeError):
        return _empty_read(BROKEN_NOTE)
    if not isinstance(doc, dict) or not isinstance(raw_s := doc.get("series"), list) or not raw_s:
        return _empty_read(BROKEN_NOTE)
    try:
        pts = _series_points([x for x in raw_s if isinstance(x, dict)])
    except (TypeError, ValueError):
        return _empty_read(BROKEN_NOTE)
    if len(pts) != len(raw_s):
        return _empty_read(BROKEN_NOTE)

    last_day, state = pts[-1]
    dur = 1
    for _, prev in reversed(pts[:-1]):
        if prev != state:
            break
        dur += 1
    since = pts[len(pts) - dur][0]

    trans, fwd_doc, t = doc.get("transitions"), doc.get("forward"), REGIME_THRESHOLDS
    short, long = int(t["forward_horizon_short"]), int(t["forward_horizon_long"])
    fwd_e = fwd_doc.get(state) if isinstance(fwd_doc, dict) else None
    forward = {f"{h}d": _forward_bucket(fwd_e, h) for h in (short, long)}
    notes, version = [BASIS_NOTE, SAMPLES_NOTE, FORWARD_NOTE], doc.get("version")
    if version != REGIME_VERSION:
        notes.append(
            f"产物版本 {version!r} 与当前阈值版本 {REGIME_VERSION!r} 不一致，"
            "需复跑 build_market_regime.py"
        )
    if latest_trade_date is not None and latest_trade_date > last_day:
        notes.append(
            f"产物截至 {last_day.isoformat()}，最新交易日已是 "
            f"{latest_trade_date.isoformat()}（需复跑更新）"
        )
    for h in (short, long):
        b = forward[f"{h}d"]
        cnt = int(b["n"]) if b is not None and isinstance(b["n"], int | float) else 0
        if cnt == 0:
            notes.append(f"当前态「{state}」没有完整的 {h} 个交易日后续样本")
        elif cnt < int(t["forward_min_samples"]):
            notes.append(f"当前态「{state}」{h} 日样本 n={cnt}（<30），不给中位/最差 5%")

    tr = trans.get(state) if isinstance(trans, dict) else None
    t_row: dict[str, float] = {}
    if isinstance(tr, dict):
        t_row = {
            s: float(v)
            for s in STATES
            if isinstance(v := tr.get(s), int | float) and not isinstance(v, bool)
        }
    ver = str(version) if version is not None else None
    return RegimeRead(state, since, dur, t_row, forward, notes, last_day, ver)
