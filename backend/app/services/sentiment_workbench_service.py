"""Sentiment workbench analytics, sector crowding, stock sentiment, and BFF bootstrap.

Performance architecture (Tier B):
- Pre-aggregated `sw_l1_sentiment_daily` table (~31 rows/trading day) with transparent fallback.
- Post-close active prewarm hooked into `derived_metrics_service.converge` (24h TTL).
- Single-flight coalescing + zero-copy raw JSON Redis pass-through for warm reads (<2ms).
- O(N log W) sliding sorted window percentiles and NumPy-vectorized Spearman Rank IC.
"""

from __future__ import annotations

import asyncio
import bisect
import logging
import statistics
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import date, timedelta
from typing import Any, Literal, TypeVar

import numpy as np
import orjson
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.daily_basic import DailyBasicIndicator
from app.models.industry_research import IndustryMetric
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.models.sw_industry import SwL1SentimentDaily
from app.repositories import index_repo, limit_up_repo
from app.schemas import sentiment_workbench as sw
from app.services import _market_common as mc
from app.services import industry_metric_service as im_svc
from app.services import industry_registry as registry
from app.services import limit_up_service as lu_svc
from app.services import market_regime_service as regime_svc
from app.services import market_sentiment_composite_service as composite_svc
from app.services._market_common import Cache, Db, OptDate, OptFloat, OptStr

logger = logging.getLogger(__name__)

# 24h TTL — actively overwritten after post-close convergence so warm reads stay hot all day.
ANALYTICS_CACHE_TTL = 86_400
BENCHMARK_MAP: dict[str, str] = {
    "000300.SH": "沪深300",
    "399006.SZ": "创业板指",
    "000001.SH": "上证指数",
}
DEFAULT_BENCHMARK = "000300.SH"
BACKTEST_HORIZONS: tuple[int, ...] = (5, 10, 20, 60)
BACKTEST_MIN_SAMPLES = 5
IC_MIN_SAMPLES = 30
SECTOR_MIN_HISTORY = 10
HIST_EDGES: tuple[float, ...] = (-8.0, -4.0, 0.0, 4.0, 8.0, 12.0)
HIST_LABELS: list[str] = ["<-8%", "-8~-4%", "-4~0%", "0~4%", "4~8%", "8~12%", ">12%"]

_PILLAR_META: tuple[tuple[str, str, str], ...] = (
    ("breadth_momentum", "市场宽度与接力", "breadth_momentum"),
    ("volatility_derivatives", "衍生品与波动率", "volatility_derivatives"),
    ("activity_leverage", "交易活跃与杠杆", "activity_leverage"),
)

_METRIC_LABELS: dict[str, str] = {m.key: m.name for m in registry.MARKET_SENTIMENT_METRICS_ALL}
_BOOTSTRAP_METRIC_KEYS: list[str] = [
    m.key for m in registry.MARKET_SENTIMENT_METRICS_ALL if m.key != composite_svc.METRIC_KEY
]

# Process-local single-flight lock table to coalesce concurrent cold cache misses.
_FLIGHT_LOCKS: dict[str, asyncio.Lock] = {}
_T = TypeVar("_T")


def _flight_lock(key: str) -> asyncio.Lock:
    lock = _FLIGHT_LOCKS.get(key)
    if lock is None:
        if len(_FLIGHT_LOCKS) > 512:
            for k in [k for k, lk in _FLIGHT_LOCKS.items() if not lk.locked()]:
                _FLIGHT_LOCKS.pop(k, None)
        lock = asyncio.Lock()
        _FLIGHT_LOCKS[key] = lock
    return lock


async def _single_flight_raw(
    cache: Cache,
    key: str,
    compute_json: Callable[[], Awaitable[str]],
    *,
    ttl: int = ANALYTICS_CACHE_TTL,
) -> str:
    """Zero-copy raw JSON cache read with single-flight coalescing on cold miss."""
    if cache is not None and hasattr(cache, "get_raw"):
        if (raw := await cache.get_raw(key)) is not None:
            return str(raw)
    async with _flight_lock(key):
        if cache is not None and hasattr(cache, "get_raw"):
            if (raw := await cache.get_raw(key)) is not None:
                return str(raw)
        raw_out = await compute_json()
        if cache is not None and hasattr(cache, "set_raw"):
            await cache.set_raw(key, raw_out, ttl)
        elif cache is not None:
            await cache.set(key, orjson.loads(raw_out), ttl)
        return raw_out


def _dump_json(obj: Any) -> str:
    return orjson.dumps(obj, default=str, option=orjson.OPT_NON_STR_KEYS).decode("utf-8")


def _avg_ranks_np(
    arr: np.ndarray[Any, np.dtype[np.float64]],
) -> np.ndarray[Any, np.dtype[np.float64]]:
    n = arr.shape[0]
    order = np.argsort(arr, kind="mergesort")
    sorted_vals = arr[order]
    ranks = np.empty(n, dtype=np.float64)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and sorted_vals[j + 1] == sorted_vals[i]:
            j += 1
        avg = (i + j) * 0.5 + 1.0
        ranks[order[i : j + 1]] = avg
        i = j + 1
    return ranks


def spearman_rank_ic(xs: Sequence[float], ys: Sequence[float]) -> OptFloat:
    """Vectorized Spearman rank correlation (NumPy)."""
    n = len(xs)
    if n != len(ys) or n < IC_MIN_SAMPLES:
        return None
    rx = _avg_ranks_np(np.asarray(xs, dtype=np.float64))
    ry = _avg_ranks_np(np.asarray(ys, dtype=np.float64))
    dx = rx - rx.mean()
    dy = ry - ry.mean()
    denom = float(np.sqrt(np.dot(dx, dx) * np.dot(dy, dy)))
    if denom <= 0.0:
        return None
    return round(float(np.dot(dx, dy) / denom), 4)


def _trailing_pctile_series(
    values: Sequence[OptFloat], window: int = 120, min_samples: int = SECTOR_MIN_HISTORY
) -> list[OptFloat]:
    """O(N log W) sliding-window trailing percentile using a sorted list + FIFO deque."""
    buf: deque[OptFloat] = deque()
    sorted_vals: list[float] = []
    out: list[OptFloat] = []
    for val in values:
        buf.append(val)
        if val is not None:
            bisect.insort(sorted_vals, val)
        if len(buf) > window:
            old = buf.popleft()
            if old is not None:
                pos = bisect.bisect_left(sorted_vals, old)
                if pos < len(sorted_vals) and sorted_vals[pos] == old:
                    sorted_vals.pop(pos)
        if val is None or len(sorted_vals) < min_samples:
            out.append(None)
        else:
            le = bisect.bisect_right(sorted_vals, val)
            out.append(round(100.0 * le / len(sorted_vals), 1))
    return out


def _regime_tag_from_score(score: OptFloat) -> str:
    if score is None:
        return "样本不足"
    if score >= 85.0:
        return "极端过热"
    if score >= 70.0:
        return "偏热活跃"
    if score >= 35.0:
        return "中性温和"
    if score >= 15.0:
        return "偏冷收缩"
    return "冰点冷门"


def compute_clock_trail(
    points: Sequence[tuple[date, OptFloat]], trail_len: int = 10
) -> tuple[OptFloat, OptFloat, list[sw.ClockTrailPointOut]]:
    valid = [(d, float(v)) for d, v in points if v is not None]
    if not valid:
        return None, None, []
    last_v = valid[-1][1]
    d5 = round(last_v - valid[-6][1], 2) if len(valid) >= 6 else None
    d20 = round(last_v - valid[-21][1], 2) if len(valid) >= 21 else None
    trail: list[sw.ClockTrailPointOut] = []
    start = max(0, len(valid) - trail_len)
    for i in range(start, len(valid)):
        mom20 = round(valid[i][1] - valid[i - 20][1], 2) if i >= 20 else None
        trail.append(
            sw.ClockTrailPointOut(
                period=valid[i][0], value=round(valid[i][1], 2), momentum_20d=mom20
            )
        )
    return d5, d20, trail


def compute_pillar_attribution(
    latest_extra: Mapping[str, Any] | None,
    erp_pctile: OptFloat = None,
) -> tuple[list[sw.SentimentPillarOut], OptFloat]:
    constituents = latest_extra.get("constituents") if isinstance(latest_extra, Mapping) else None
    c_map: Mapping[str, Any] = constituents if isinstance(constituents, Mapping) else {}
    pillars: list[sw.SentimentPillarOut] = []
    active_scores: list[float] = []

    for p_key, p_label, g_code in _PILLAR_META:
        specs = [c for c in registry.COMPOSITE_CONSTITUENTS if c.group == g_code]
        cfg_w = round(sum(c.weight for c in specs), 4)
        eff_w = 0.0
        weighted_pct = 0.0
        part_cnt = 0
        for c in specs:
            detail = c_map.get(c.metric_key)
            if not isinstance(detail, Mapping):
                continue
            if detail.get("participated") and detail.get("percentile") is not None:
                ew = mc.to_float(detail.get("weight_effective")) or 0.0
                pct = float(detail["percentile"]) * 100.0
                eff_w += ew
                weighted_pct += ew * pct
                part_cnt += 1
        score = round(weighted_pct / eff_w, 1) if eff_w > 0 else None
        contrib = round(eff_w * (score - 50.0), 2) if score is not None else None
        if score is not None:
            active_scores.append(score)
        pillars.append(
            sw.SentimentPillarOut(
                key=p_key,
                label=p_label,
                weight=cfg_w,
                effective_weight=round(eff_w, 4),
                score=score,
                contribution=contrib,
                participating_count=part_cnt,
                total_count=len(specs),
                metric_keys=[c.metric_key for c in specs],
            )
        )

    pillars.append(
        sw.SentimentPillarOut(
            key="valuation_anchor",
            label="估值与风险溢价锚（慢变量）",
            weight=0.0,
            effective_weight=0.0,
            score=erp_pctile,
            contribution=None,
            participating_count=1 if erp_pctile is not None else 0,
            total_count=1,
            metric_keys=["erp_10y", "pe_csi300", "cn_treasury_yield_10y"],
        )
    )
    dispersion = round(statistics.pstdev(active_scores), 2) if len(active_scores) >= 2 else None
    return pillars, dispersion


def _bin_returns(returns: Sequence[float]) -> list[int]:
    bins = [0] * (len(HIST_EDGES) + 1)
    for r in returns:
        bins[bisect.bisect_right(HIST_EDGES, r)] += 1
    return bins


def compute_conditional_backtest(
    triggers: Sequence[tuple[date, str]],
    bench_dates: Sequence[date],
    bench_closes: Sequence[float],
    *,
    key: str,
    label: str,
    description: str,
    horizons: Sequence[int] = BACKTEST_HORIZONS,
    cooldown_days: int = 5,
) -> sw.BacktestScenarioOut:
    """PIT forward return backtest with de-clustering cooldown to avoid overlapping clusters."""
    idx_by_day = {d: i for i, d in enumerate(bench_dates)}
    deduped: list[tuple[date, str, int]] = []
    last_idx = -10_000
    for day, reading in sorted(triggers, key=lambda x: x[0]):
        idx = idx_by_day.get(day)
        if idx is None or bench_closes[idx] <= 0:
            continue
        if idx - last_idx < cooldown_days:
            continue
        deduped.append((day, reading, idx))
        last_idx = idx

    out_horizons: list[sw.BacktestHorizonOut] = []
    n_bench = len(bench_dates)
    for h in horizons:
        rets: list[float] = []
        events: list[sw.BacktestEventOut] = []
        for day, reading, idx in deduped:
            if idx + h >= n_bench:
                continue
            fwd = round((bench_closes[idx + h] / bench_closes[idx] - 1.0) * 100.0, 2)
            rets.append(fwd)
            events.append(
                sw.BacktestEventOut(trigger_date=day, reading=reading, forward_return_pct=fwd)
            )
        n = len(rets)
        if n < BACKTEST_MIN_SAMPLES:
            out_horizons.append(
                sw.BacktestHorizonOut(
                    horizon_days=h,
                    sample_count=n,
                    bins=_bin_returns(rets) if rets else [],
                    bin_labels=HIST_LABELS,
                    recent_events=events[-5:][::-1],
                )
            )
            continue
        ordered = sorted(rets)
        wins = [r for r in rets if r > 0]
        losses = [abs(r) for r in rets if r < 0]
        payoff = (
            round(statistics.fmean(wins) / statistics.fmean(losses), 2) if wins and losses else None
        )
        out_horizons.append(
            sw.BacktestHorizonOut(
                horizon_days=h,
                sample_count=n,
                win_rate=round(100.0 * len(wins) / n, 1),
                median_return_pct=round(statistics.median(ordered), 2),
                mean_return_pct=round(statistics.fmean(ordered), 2),
                p05_return_pct=round(mc.nearest_rank(ordered, 5), 2),
                p95_return_pct=round(mc.nearest_rank(ordered, 95), 2),
                payoff_ratio=payoff,
                bins=_bin_returns(rets),
                bin_labels=HIST_LABELS,
                recent_events=events[-5:][::-1],
            )
        )
    return sw.BacktestScenarioOut(
        key=key, label=label, description=description, horizons=out_horizons
    )


def detect_volume_turn_dates(
    turnover_points: Sequence[tuple[date, float]],
    *,
    low_pctile: float = 20.0,
    min_low_days: int = 3,
    expand_ratio: float = 1.35,
) -> list[tuple[date, str]]:
    """O(N log W) detection of consecutive low volume followed by volume expansion."""
    vals: list[OptFloat] = [v for _, v in turnover_points]
    pcts = _trailing_pctile_series(vals, window=120)
    hits: list[tuple[date, str]] = []
    low_streak = 0
    for i, (day, val) in enumerate(turnover_points):
        pct = pcts[i]
        if pct is None:
            low_streak = 0
            continue
        prev_slice = [v for v in vals[max(0, i - 5) : i] if v is not None]
        if (
            low_streak >= min_low_days
            and prev_slice
            and (avg_prev := statistics.fmean(prev_slice)) > 0
            and val / avg_prev >= expand_ratio
        ):
            hits.append((day, f"地量{low_streak}日后放量 {val / avg_prev:.2f}x"))
            low_streak = 0
            continue
        if pct <= low_pctile:
            low_streak += 1
        else:
            low_streak = 0
    return hits


def _lead_tag(ic5: OptFloat, ic20: OptFloat) -> str:
    if ic5 is None and ic20 is None:
        return "样本不足"
    best = max(v for v in (ic5, ic20) if v is not None)
    if best >= 0.15:
        return "强领先"
    if best >= 0.08:
        return "温和领先"
    if best <= -0.08:
        return "逆向/滞后"
    return "中性同步"


def compute_leading_indicators(
    series_by_key: Mapping[str, Sequence[tuple[date, float]]],
    bench_dates: Sequence[date],
    bench_closes: Sequence[float],
) -> list[sw.LeadingIndicatorOut]:
    n_bench = len(bench_dates)
    fwd_by_h: dict[int, dict[date, float]] = {}
    for h in (5, 10, 20):
        fmap: dict[date, float] = {}
        for i, d in enumerate(bench_dates):
            if i + h < n_bench and bench_closes[i] > 0:
                fmap[d] = (bench_closes[i + h] / bench_closes[i] - 1.0) * 100.0
        fwd_by_h[h] = fmap

    candidates: list[tuple[str, str, int]] = [
        (c.metric_key, c.group, c.direction) for c in registry.COMPOSITE_CONSTITUENTS
    ] + [("erp_10y", "valuation", 1)]

    results: list[sw.LeadingIndicatorOut] = []
    for key, group, direction in candidates:
        pts = series_by_key.get(key, ())
        ics: dict[int, OptFloat] = {}
        max_n = 0
        for h in (5, 10, 20):
            fmap = fwd_by_h[h]
            xs = [v * direction for d, v in pts if d in fmap]
            ys = [fmap[d] for d, _ in pts if d in fmap]
            max_n = max(max_n, len(xs))
            ics[h] = spearman_rank_ic(xs, ys)
        results.append(
            sw.LeadingIndicatorOut(
                metric_key=key,
                label=_METRIC_LABELS.get(key, key),
                group=group,
                direction=direction,
                ic_5d=ics[5],
                ic_10d=ics[10],
                ic_20d=ics[20],
                sample_count=max_n,
                lead_tag=_lead_tag(ics[5], ics[20]),
            )
        )
    results.sort(key=lambda r: r.ic_20d if r.ic_20d is not None else -9.0, reverse=True)
    return results


async def _compute_sentiment_analytics(
    db: Db, *, days: int = 250, benchmark_code: str = DEFAULT_BENCHMARK
) -> sw.SentimentAnalyticsOut:
    # Single query fetching composite + constituent/auxiliary series in 1 DB roundtrip.
    m = IndustryMetric
    lookback_start = mc.today_sh() - timedelta(days=max(days * 2, 1200))
    need_keys = [
        composite_svc.METRIC_KEY,
        *composite_svc.CONSTITUENT_KEYS,
        "market_turnover_amount",
        "erp_10y",
        "im_discount_rate",
        "ic_discount_rate",
    ]
    q_all = (
        select(m.metric_key, m.period, m.value, m.caliber_version, m.extra)
        .where(
            m.industry_key == "market",
            m.stock_id == 0,
            m.metric_key.in_(need_keys),
            m.period >= lookback_start,
        )
        .order_by(m.period.asc())
    )
    comp_pts: list[tuple[date, OptFloat]] = []
    valid_comp: list[tuple[date, float, OptStr, Any]] = []
    series_by_key: dict[str, list[tuple[date, float]]] = defaultdict(list)

    for r in (await db.execute(q_all)).all():
        mk = str(r.metric_key)
        fv = mc.to_float(r.value)
        if mk == composite_svc.METRIC_KEY:
            comp_pts.append((r.period, fv))
            if fv is not None:
                valid_comp.append((r.period, fv, r.caliber_version, r.extra))
        elif fv is not None:
            series_by_key[mk].append((r.period, fv))

    latest_as_of = valid_comp[-1][0] if valid_comp else None
    caliber = valid_comp[-1][2] if valid_comp else None
    latest_extra = valid_comp[-1][3] if valid_comp else None
    d5, d20, trail = compute_clock_trail(comp_pts)

    erp_pts = series_by_key.get("erp_10y", [])
    erp_pctile = (
        _trailing_pctile_series([v for _, v in erp_pts], window=252)[-1] if erp_pts else None
    )
    pillars, dispersion = compute_pillar_attribution(latest_extra, erp_pctile=erp_pctile)

    bm_start = (comp_pts[0][0] if comp_pts else lookback_start) - timedelta(days=10)
    bm_rows = await index_repo.get_kline(db, benchmark_code, start_date=bm_start)
    bm_dates = [r.trade_date for r in bm_rows if mc.to_float(r.close) is not None]
    bm_closes = [float(r.close) for r in bm_rows if mc.to_float(r.close) is not None]

    extremes: list[sw.ExtremeSignalOut] = []
    if valid_comp:
        cur_d, cur_v, _, _ = valid_comp[-1]
        if cur_v >= 85.0:
            extremes.append(
                sw.ExtremeSignalOut(
                    scope="market",
                    key=composite_svc.METRIC_KEY,
                    label="市场情绪综合指数",
                    value=round(cur_v, 2),
                    percentile=round(cur_v, 1),
                    direction="extreme_hot",
                    as_of=cur_d,
                    detail="综合情绪进入高位过热区（≥85），注意风险控制",
                )
            )
        elif cur_v <= 15.0:
            extremes.append(
                sw.ExtremeSignalOut(
                    scope="market",
                    key=composite_svc.METRIC_KEY,
                    label="市场情绪综合指数",
                    value=round(cur_v, 2),
                    percentile=round(cur_v, 1),
                    direction="extreme_cold",
                    as_of=cur_d,
                    detail="综合情绪落入历史冰点区（≤15），关注左侧赔率",
                )
            )
    c_detail = latest_extra.get("constituents") if isinstance(latest_extra, Mapping) else None
    if isinstance(c_detail, Mapping):
        for k, info in c_detail.items():
            if not isinstance(info, Mapping) or not info.get("participated"):
                continue
            raw_pct = mc.to_float(info.get("percentile"))
            raw_val = mc.to_float(info.get("value"))
            if raw_pct is None or raw_val is None:
                continue
            pct100 = round(raw_pct * 100.0, 1)
            if pct100 >= 90.0 or pct100 <= 10.0:
                direction: Literal["extreme_hot", "extreme_cold"] = (
                    "extreme_hot" if pct100 >= 90.0 else "extreme_cold"
                )
                tag_cn = "极热" if direction == "extreme_hot" else "极冷"
                extremes.append(
                    sw.ExtremeSignalOut(
                        scope="market",
                        key=str(k),
                        label=_METRIC_LABELS.get(str(k), str(k)),
                        value=round(raw_val, 3),
                        percentile=pct100,
                        direction=direction,
                        as_of=latest_as_of,
                        detail=f"252日滚动分位 P{pct100:.1f}（{tag_cn}越界）",
                    )
                )

    turning_points: list[sw.TurningPointOut] = []
    turnover_pts = series_by_key.get("market_turnover_amount", [])
    vol_turns = detect_volume_turn_dates(turnover_pts)
    if vol_turns:
        td, desc = vol_turns[-1]
        if latest_as_of is None or (latest_as_of - td).days <= 15:
            turning_points.append(
                sw.TurningPointOut(
                    scope="market",
                    key="market_turnover_amount",
                    label="全市场成交额",
                    pattern="连续缩量后放量反转",
                    tone="warming",
                    as_of=td,
                    detail=desc,
                )
            )
    if d5 is not None and d20 is not None and valid_comp:
        cur_d, cur_v, _, _ = valid_comp[-1]
        if cur_v <= 35.0 and d5 >= 6.0:
            turning_points.append(
                sw.TurningPointOut(
                    scope="market",
                    key=composite_svc.METRIC_KEY,
                    label="市场情绪综合指数",
                    pattern="低位情绪拐头修复",
                    tone="warming",
                    as_of=cur_d,
                    detail=f"当前 {cur_v:.1f} 分，5日反弹 +{d5:.1f} 分",
                )
            )
        elif cur_v >= 75.0 and d5 <= -6.0:
            turning_points.append(
                sw.TurningPointOut(
                    scope="market",
                    key=composite_svc.METRIC_KEY,
                    label="市场情绪综合指数",
                    pattern="高位情绪钝化回落",
                    tone="cooling",
                    as_of=cur_d,
                    detail=f"当前 {cur_v:.1f} 分，5日回落 {d5:.1f} 分",
                )
            )
    im_disc = series_by_key.get("im_discount_rate", [])
    if im_disc:
        im_d, im_v = im_disc[-1]
        im_pct = _trailing_pctile_series([v for _, v in im_disc], window=252)[-1]
        if im_pct is not None and im_pct <= 15.0 and im_v < 0:
            turning_points.append(
                sw.TurningPointOut(
                    scope="market",
                    key="im_discount_rate",
                    label="IM 贴水率",
                    pattern="期指深度贴水告警",
                    tone="hot",
                    as_of=im_d,
                    detail=f"当前贴水率 {im_v:.2f}%（历史分位 P{im_pct:.1f}），提示小盘对冲拥挤",
                )
            )

    cold_triggers = [(d, f"{v:.1f}分") for d, v, _, _ in valid_comp if v <= 15.0]
    hot_triggers = [(d, f"{v:.1f}分") for d, v, _, _ in valid_comp if v >= 85.0]
    bm_name = BENCHMARK_MAP[benchmark_code]
    backtests = [
        compute_conditional_backtest(
            cold_triggers,
            bm_dates,
            bm_closes,
            key="cold_p15",
            label="综合情绪极冷 (≤15分)",
            description=f"综合指数 ≤15 分后，{bm_name} 未来收益（PIT 无前视，5日去重冷却）",
        ),
        compute_conditional_backtest(
            hot_triggers,
            bm_dates,
            bm_closes,
            key="hot_p85",
            label="综合情绪极热 (≥85分)",
            description=f"综合指数 ≥85 分后，{bm_name} 未来收益（PIT 无前视，5日去重冷却）",
        ),
        compute_conditional_backtest(
            vol_turns,
            bm_dates,
            bm_closes,
            key="vol_turn",
            label="连续缩量后放量拐点",
            description=f"成交额连续≥3日低于20%分位后放量≥1.35x，{bm_name} 未来收益",
        ),
    ]

    leading = compute_leading_indicators(series_by_key, bm_dates, bm_closes)
    bm_tail = [
        sw.BenchmarkPointOut(period=d, close=round(c, 2))
        for d, c in zip(bm_dates[-days:], bm_closes[-days:], strict=True)
    ]

    return sw.SentimentAnalyticsOut(
        as_of=latest_as_of,
        caliber_version=caliber,
        benchmark_code=benchmark_code,
        benchmark_name=bm_name,
        delta_5d=d5,
        delta_20d=d20,
        dispersion=dispersion,
        clock_trail=trail,
        pillars=pillars,
        extremes=extremes,
        turning_points=turning_points,
        backtests=backtests,
        leading_indicators=leading,
        benchmark_series=bm_tail,
        notes=[
            "历史回测与领先性分析基于 PIT 已发布日频序列计算，统计描述历史分布，不构成交易预测。",
            (
                f"样本数 < {BACKTEST_MIN_SAMPLES} 的回测窗口不输出胜率与分位；"
                f"Rank IC 需 ≥ {IC_MIN_SAMPLES} 个有效样本。"
            ),
        ],
    )


async def get_sentiment_analytics_raw(
    db: Db, cache: Cache, *, days: int = 250, benchmark_code: str = DEFAULT_BENCHMARK
) -> str:
    if benchmark_code not in BENCHMARK_MAP:
        raise KeyError(benchmark_code)
    key = f"sentiment:workbench:analytics:{benchmark_code}:{days}"

    async def _build() -> str:
        out = await _compute_sentiment_analytics(db, days=days, benchmark_code=benchmark_code)
        return _dump_json(out.model_dump(mode="json"))

    return await _single_flight_raw(cache, key, _build)


async def get_sentiment_analytics(
    db: Db, cache: Cache, *, days: int = 250, benchmark_code: str = DEFAULT_BENCHMARK
) -> sw.SentimentAnalyticsOut:
    raw = await get_sentiment_analytics_raw(db, cache, days=days, benchmark_code=benchmark_code)
    return sw.SentimentAnalyticsOut.model_validate(orjson.loads(raw))


# Single-pass sector daily SQL: computes market share via window SUM(), no 2nd table scan.
_SECTOR_DAILY_SQL = text(
    """
    WITH l1_map AS (
        SELECT DISTINCT ON (m.symbol)
            m.symbol,
            c1.industry_code AS l1_code,
            c1.industry_name AS l1_name
        FROM sw_industry_members m
        JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
        JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2
        JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code AND c1.level = 1
        WHERE (:l1_filter = '' OR c1.industry_code = :l1_filter)
        ORDER BY m.symbol, c1.industry_code
    ),
    mapped_stocks AS (
        SELECT s.id AS stock_id, lm.l1_code, lm.l1_name
        FROM l1_map lm
        JOIN stocks s ON s.symbol = lm.symbol
    ),
    q_win AS (
        SELECT
            ms.stock_id,
            ms.l1_code,
            ms.l1_name,
            q.trade_date,
            q.close,
            q.pct_chg,
            q.amount,
            AVG(q.close) OVER (
                PARTITION BY q.stock_id ORDER BY q.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            ) AS ma20,
            COUNT(q.close) OVER (
                PARTITION BY q.stock_id ORDER BY q.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            ) AS ma20_cnt
        FROM mapped_stocks ms
        JOIN daily_quotes q ON q.stock_id = ms.stock_id
        WHERE q.trade_date >= :start_date
    ),
    agg AS (
        SELECT
            qw.l1_code,
            qw.l1_name,
            qw.trade_date,
            COUNT(*) AS member_count,
            COALESCE(SUM(qw.amount), 0) AS total_amount,
            AVG(CASE WHEN qw.pct_chg > 0 THEN 1.0
                     WHEN qw.pct_chg IS NOT NULL THEN 0.0 END) * 100.0 AS advance_ratio,
            AVG(CASE WHEN qw.ma20_cnt >= 20 AND qw.close > qw.ma20 THEN 1.0
                     WHEN qw.ma20_cnt >= 20 THEN 0.0 END) * 100.0 AS above_ma20_ratio,
            AVG(b.turnover_rate_f) AS avg_turnover_rate,
            AVG(qw.pct_chg) AS pct_chg_avg
        FROM q_win qw
        LEFT JOIN daily_basic_indicators b
            ON b.stock_id = qw.stock_id
            AND b.trade_date = qw.trade_date
            AND b.trade_date >= :display_start
        WHERE qw.trade_date >= :display_start
        GROUP BY qw.l1_code, qw.l1_name, qw.trade_date
    )
    SELECT
        a.*,
        CASE
            WHEN :l1_filter = '' THEN
                a.total_amount
                / NULLIF(SUM(a.total_amount) OVER (PARTITION BY a.trade_date), 0) * 100.0
            ELSE NULL
        END AS amount_share_pct
    FROM agg a
    ORDER BY a.l1_code, a.trade_date
    """
)

_SECTOR_LATEST_PE_SQL = text(
    """
    WITH l1_map AS (
        SELECT DISTINCT ON (m.symbol)
            m.symbol,
            c1.industry_code AS l1_code
        FROM sw_industry_members m
        JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
        JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2
        JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code AND c1.level = 1
        WHERE (:l1_filter = '' OR c1.industry_code = :l1_filter)
        ORDER BY m.symbol, c1.industry_code
    )
    SELECT
        lm.l1_code,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY b.pe_ttm)
            FILTER (WHERE b.pe_ttm > 0 AND b.pe_ttm < 500) AS pe_ttm_median
    FROM l1_map lm
    JOIN stocks s ON s.symbol = lm.symbol
    JOIN daily_basic_indicators b ON b.stock_id = s.id AND b.trade_date = :as_of
    GROUP BY lm.l1_code
    """
)

_MARKET_DAY_TOTAL_SQL = text(
    """
    SELECT trade_date, COALESCE(SUM(amount), 0) AS mkt_amount
    FROM daily_quotes
    WHERE trade_date >= :display_start
    GROUP BY trade_date
    """
)


def build_sector_series_from_rows(
    rows: Sequence[Mapping[str, Any]],
    mkt_amount_by_day: Mapping[date, float] | None = None,
) -> tuple[sw.SectorSentimentItemOut, list[sw.SectorSentimentPointOut]]:
    ordered = sorted(rows, key=lambda r: r["trade_date"])
    shares: list[OptFloat] = []
    advs: list[OptFloat] = []
    ma20s: list[OptFloat] = []
    turns: list[OptFloat] = []
    for r in ordered:
        pre_share = mc.to_float(r.get("amount_share_pct"))
        if pre_share is not None:
            shares.append(round(pre_share, 3))
        elif mkt_amount_by_day is not None:
            mkt_amt = mkt_amount_by_day.get(r["trade_date"], 0.0)
            sec_amt = mc.to_float(r.get("total_amount")) or 0.0
            shares.append(round(sec_amt / mkt_amt * 100.0, 3) if mkt_amt > 0 else None)
        else:
            shares.append(None)
        advs.append(mc.round_opt(mc.to_float(r.get("advance_ratio")), 2))
        ma20s.append(mc.round_opt(mc.to_float(r.get("above_ma20_ratio")), 2))
        turns.append(mc.round_opt(mc.to_float(r.get("avg_turnover_rate")), 3))

    share_pctiles = _trailing_pctile_series(shares, window=120)
    adv_pctiles = _trailing_pctile_series(advs, window=120)
    ma20_pctiles = _trailing_pctile_series(ma20s, window=120)

    series: list[sw.SectorSentimentPointOut] = []
    for i, r in enumerate(ordered):
        comps = [v for v in (share_pctiles[i], adv_pctiles[i], ma20_pctiles[i]) if v is not None]
        score = round(statistics.fmean(comps), 1) if comps else None
        series.append(
            sw.SectorSentimentPointOut(
                trade_date=r["trade_date"],
                score=score,
                amount_share_pct=shares[i],
                advance_ratio=advs[i],
                above_ma20_ratio=ma20s[i],
                avg_turnover_rate=turns[i],
                pct_chg_avg=mc.round_opt(mc.to_float(r.get("pct_chg_avg")), 2),
            )
        )

    last_r = ordered[-1]
    last_pt = series[-1]
    last_sp = share_pctiles[-1]
    turn_pts = [
        (r["trade_date"], amt)
        for r in ordered
        if (amt := mc.to_float(r.get("total_amount"))) is not None and amt > 0
    ]
    vol_hits = detect_volume_turn_dates(turn_pts, low_pctile=25.0, min_low_days=3, expand_ratio=1.3)
    turning_sig: OptStr = None
    if vol_hits and (last_r["trade_date"] - vol_hits[-1][0]).days <= 5:
        turning_sig = f"缩量放量拐点（{vol_hits[-1][1]}）"
    elif last_sp is not None and last_sp >= 90.0:
        turning_sig = "成交拥挤极值告警"

    summary = sw.SectorSentimentItemOut(
        industry_code=str(last_r["l1_code"]),
        industry_name=str(last_r["l1_name"]),
        as_of=last_r["trade_date"],
        member_count=int(last_r["member_count"]),
        score=last_pt.score,
        amount_share_pct=last_pt.amount_share_pct,
        amount_share_pctile=last_sp,
        advance_ratio=last_pt.advance_ratio,
        above_ma20_ratio=last_pt.above_ma20_ratio,
        avg_turnover_rate=last_pt.avg_turnover_rate,
        pct_chg_avg=last_pt.pct_chg_avg,
        pe_ttm_median=mc.round_opt(mc.to_float(last_r.get("pe_ttm_median")), 2),
        regime_tag=_regime_tag_from_score(last_pt.score),
        turning_signal=turning_sig,
    )
    return summary, series


async def _try_load_materialized_sectors(
    db: Db, *, display_start: date, latest: date, l1_filter: str = ""
) -> dict[str, list[dict[str, Any]]] | None:
    """Fast path (<3ms): read pre-aggregated `sw_l1_sentiment_daily` when up to date."""
    tbl = SwL1SentimentDaily
    try:
        max_mat = (await db.execute(select(func.max(tbl.trade_date)))).scalar_one_or_none()
        if max_mat is None or max_mat < latest:
            return None
        q = select(tbl).where(tbl.trade_date >= display_start)
        if l1_filter:
            q = q.where(tbl.l1_code == l1_filter)
        q = q.order_by(tbl.l1_code.asc(), tbl.trade_date.asc())
        rows = (await db.execute(q)).scalars().all()
    except Exception:  # noqa: BLE001
        return None
    if not rows:
        return None
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        grouped[r.l1_code].append(
            {
                "l1_code": r.l1_code,
                "l1_name": r.l1_name,
                "trade_date": r.trade_date,
                "member_count": r.member_count,
                "total_amount": mc.to_float(r.total_amount),
                "amount_share_pct": mc.to_float(r.amount_share_pct),
                "advance_ratio": mc.to_float(r.advance_ratio),
                "above_ma20_ratio": mc.to_float(r.above_ma20_ratio),
                "avg_turnover_rate": mc.to_float(r.avg_turnover_rate),
                "pct_chg_avg": mc.to_float(r.pct_chg_avg),
                "pe_ttm_median": mc.to_float(r.pe_ttm_median),
            }
        )
    return grouped


async def _load_sector_daily(
    db: Db, *, days: int, l1_filter: str = ""
) -> tuple[dict[str, list[dict[str, Any]]], dict[date, float] | None, OptDate]:
    latest = (await db.execute(select(func.max(DailyQuote.trade_date)))).scalar_one_or_none()
    if latest is None:
        return {}, None, None
    cal_days = max(days * 2, 180)
    display_start = latest - timedelta(days=cal_days)

    # Fast path: pre-aggregated sw_l1_sentiment_daily (~3,700 rows vs 800,000 daily_quotes rows).
    if (
        mat := await _try_load_materialized_sectors(
            db, display_start=display_start, latest=latest, l1_filter=l1_filter
        )
    ) is not None:
        return mat, None, latest

    # Fallback path: single-pass window SQL when pre-aggregated table has not been populated yet.
    start_date = display_start - timedelta(days=40)
    sec_rows = (
        (
            await db.execute(
                _SECTOR_DAILY_SQL,
                {"start_date": start_date, "display_start": display_start, "l1_filter": l1_filter},
            )
        )
        .mappings()
        .all()
    )
    pe_rows = (
        (
            await db.execute(
                _SECTOR_LATEST_PE_SQL,
                {"as_of": latest, "l1_filter": l1_filter},
            )
        )
        .mappings()
        .all()
    )
    pe_by_l1 = {str(r["l1_code"]): mc.to_float(r.get("pe_ttm_median")) for r in pe_rows}
    mkt_amount: dict[date, float] | None = None
    if l1_filter:
        mkt_rows = (await db.execute(_MARKET_DAY_TOTAL_SQL, {"display_start": display_start})).all()
        mkt_amount = {r.trade_date: float(r.mkt_amount) for r in mkt_rows}

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in sec_rows:
        item = dict(row)
        if item["trade_date"] == latest:
            item["pe_ttm_median"] = pe_by_l1.get(str(item["l1_code"]))
        grouped[str(item["l1_code"])].append(item)
    return grouped, mkt_amount, latest


async def refresh_sw_l1_sentiment_daily(db: Db, *, days: int = 120) -> int:
    """Materialize SW L1 daily sector sentiment rows idempotently (called post-close)."""
    latest = (await db.execute(select(func.max(DailyQuote.trade_date)))).scalar_one_or_none()
    if latest is None:
        return 0
    display_start = latest - timedelta(days=max(days * 2, 180))
    start_date = display_start - timedelta(days=40)
    sec_rows = (
        (
            await db.execute(
                _SECTOR_DAILY_SQL,
                {"start_date": start_date, "display_start": display_start, "l1_filter": ""},
            )
        )
        .mappings()
        .all()
    )
    if not sec_rows:
        return 0
    pe_rows = (
        (await db.execute(_SECTOR_LATEST_PE_SQL, {"as_of": latest, "l1_filter": ""}))
        .mappings()
        .all()
    )
    pe_by_l1 = {str(r["l1_code"]): mc.to_float(r.get("pe_ttm_median")) for r in pe_rows}

    payload = [
        {
            "trade_date": r["trade_date"],
            "l1_code": str(r["l1_code"]),
            "l1_name": str(r["l1_name"]),
            "member_count": int(r["member_count"]),
            "total_amount": mc.to_float(r.get("total_amount")),
            "amount_share_pct": mc.to_float(r.get("amount_share_pct")),
            "advance_ratio": mc.to_float(r.get("advance_ratio")),
            "above_ma20_ratio": mc.to_float(r.get("above_ma20_ratio")),
            "avg_turnover_rate": mc.to_float(r.get("avg_turnover_rate")),
            "pct_chg_avg": mc.to_float(r.get("pct_chg_avg")),
            "pe_ttm_median": pe_by_l1.get(str(r["l1_code"])) if r["trade_date"] == latest else None,
        }
        for r in sec_rows
    ]
    tbl = SwL1SentimentDaily
    for i in range(0, len(payload), 500):
        batch = payload[i : i + 500]
        stmt = pg_insert(tbl).values(batch)
        upd = {
            c: getattr(stmt.excluded, c)
            for c in (
                "l1_name",
                "member_count",
                "total_amount",
                "amount_share_pct",
                "advance_ratio",
                "above_ma20_ratio",
                "avg_turnover_rate",
                "pct_chg_avg",
                "pe_ttm_median",
            )
        }
        await db.execute(
            stmt.on_conflict_do_update(constraint="uq_sw_l1_sentiment_date_code", set_=upd)
        )
    await db.commit()
    return len(payload)


async def get_sector_sentiments_raw(db: Db, cache: Cache, *, days: int = 120) -> str:
    key = f"sentiment:workbench:sectors:{days}"

    async def _build() -> str:
        grouped, mkt_amount, latest = await _load_sector_daily(db, days=days)
        items: list[sw.SectorSentimentItemOut] = []
        for rows in grouped.values():
            if not rows:
                continue
            summary, _ = build_sector_series_from_rows(rows[-days:], mkt_amount)
            items.append(summary)
        items.sort(key=lambda x: x.score if x.score is not None else -1.0, reverse=True)
        shares = sorted(
            (x.amount_share_pct for x in items if x.amount_share_pct is not None), reverse=True
        )
        top5 = round(sum(shares[:5]), 2) if shares else None
        out = sw.SectorSentimentListOut(
            as_of=latest, window_days=days, top5_concentration_pct=top5, items=items
        )
        return _dump_json(out.model_dump(mode="json"))

    return await _single_flight_raw(cache, key, _build)


async def get_sector_sentiments(
    db: Db, cache: Cache, *, days: int = 120
) -> sw.SectorSentimentListOut:
    return sw.SectorSentimentListOut.model_validate(
        orjson.loads(await get_sector_sentiments_raw(db, cache, days=days))
    )


_SECTOR_TOP_STOCKS_SQL = text(
    """
    WITH members AS (
        SELECT DISTINCT m.symbol
        FROM sw_industry_members m
        JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
        JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2
        WHERE c2.parent_code = :l1_code
    )
    SELECT
        s.symbol,
        s.name,
        q.pct_chg,
        q.amount,
        b.turnover_rate_f,
        b.volume_ratio
    FROM members mem
    JOIN stocks s ON s.symbol = mem.symbol
    JOIN daily_quotes q ON q.stock_id = s.id AND q.trade_date = :as_of
    LEFT JOIN daily_basic_indicators b
        ON b.stock_id = s.id AND b.trade_date = :as_of
    ORDER BY q.amount DESC NULLS LAST
    LIMIT 15
    """
)


async def get_sector_sentiment_detail_raw(
    db: Db, cache: Cache, *, industry_code: str, days: int = 120
) -> str:
    key = f"sentiment:workbench:sector:{industry_code}:{days}"

    async def _build() -> str:
        grouped, mkt_amount, latest = await _load_sector_daily(
            db, days=days, l1_filter=industry_code
        )
        rows = grouped.get(industry_code)
        if not rows or latest is None:
            raise KeyError(industry_code)
        summary, series = build_sector_series_from_rows(rows[-days:], mkt_amount)
        top_rows = (
            (await db.execute(_SECTOR_TOP_STOCKS_SQL, {"l1_code": industry_code, "as_of": latest}))
            .mappings()
            .all()
        )
        top_stocks: list[sw.SectorStockSignalOut] = []
        for r in top_rows:
            tr = mc.round_opt(mc.to_float(r.get("turnover_rate_f")), 2)
            vr = mc.round_opt(mc.to_float(r.get("volume_ratio")), 2)
            pct = mc.round_opt(mc.to_float(r.get("pct_chg")), 2)
            sig: OptStr = None
            if vr is not None and vr >= 2.0:
                sig = f"放量异动 (量比 {vr:.2f})"
            elif pct is not None and pct >= 9.5:
                sig = "涨停强势"
            top_stocks.append(
                sw.SectorStockSignalOut(
                    symbol=str(r["symbol"]),
                    name=str(r["name"] or r["symbol"]),
                    score=None,
                    pct_chg=pct,
                    turnover_rate=tr,
                    volume_ratio=vr,
                    turning_signal=sig,
                )
            )
        out = sw.SectorSentimentDetailOut(summary=summary, series=series, top_stocks=top_stocks)
        return _dump_json(out.model_dump(mode="json"))

    return await _single_flight_raw(cache, key, _build)


async def get_sector_sentiment_detail(
    db: Db, cache: Cache, *, industry_code: str, days: int = 120
) -> sw.SectorSentimentDetailOut:
    raw = await get_sector_sentiment_detail_raw(db, cache, industry_code=industry_code, days=days)
    return sw.SectorSentimentDetailOut.model_validate(orjson.loads(raw))


_STOCK_L1_SQL = text(
    """
    SELECT c1.industry_code AS l1_code, c1.industry_name AS l1_name
    FROM sw_industry_members m
    JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
    JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2
    JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code AND c1.level = 1
    WHERE m.symbol = :symbol
    LIMIT 1
    """
)


def build_stock_sentiment_series(
    rows: Sequence[Mapping[str, Any]],
) -> tuple[list[sw.StockSentimentPointOut], OptFloat, OptFloat, OptFloat, OptFloat, OptStr]:
    ordered = sorted(rows, key=lambda r: r["trade_date"])
    turns: list[OptFloat] = [mc.to_float(r.get("turnover_rate_f")) for r in ordered]
    vrs: list[OptFloat] = [mc.to_float(r.get("volume_ratio")) for r in ordered]
    closes: list[OptFloat] = [mc.to_float(r.get("close")) for r in ordered]
    pes: list[OptFloat] = [
        v if (v := mc.to_float(r.get("pe_ttm"))) is not None and 0 < v < 500 else None
        for r in ordered
    ]

    ret20s: list[OptFloat] = []
    for i, c in enumerate(closes):
        prev_c = closes[i - 20] if i >= 20 else None
        if c is not None and prev_c is not None and prev_c > 0:
            ret20s.append(round((c / prev_c - 1.0) * 100.0, 2))
        else:
            ret20s.append(None)

    turn_pcts = _trailing_pctile_series(turns, window=120)
    vr_pcts = _trailing_pctile_series(vrs, window=120)
    ret_pcts = _trailing_pctile_series(ret20s, window=120)
    pe_pcts = _trailing_pctile_series(pes, window=240)

    series: list[sw.StockSentimentPointOut] = []
    for i, r in enumerate(ordered):
        parts = [v for v in (turn_pcts[i], vr_pcts[i], ret_pcts[i]) if v is not None]
        score = round(statistics.fmean(parts), 1) if parts else None
        series.append(
            sw.StockSentimentPointOut(
                trade_date=r["trade_date"],
                score=score,
                close=mc.round_opt(closes[i], 2),
                pct_chg=mc.round_opt(mc.to_float(r.get("pct_chg")), 2),
                turnover_rate=mc.round_opt(turns[i], 2),
                volume_ratio=mc.round_opt(vrs[i], 2),
                amount=mc.round_opt(mc.to_float(r.get("amount")), 2),
            )
        )

    last_turn_pct = turn_pcts[-1] if turn_pcts else None
    last_pe_pct = pe_pcts[-1] if pe_pcts else None
    last_ret20 = ret20s[-1] if ret20s else None
    amt_pts = [
        (r["trade_date"], amt)
        for r in ordered
        if (amt := mc.to_float(r.get("amount"))) is not None and amt > 0
    ]
    vol_hits = detect_volume_turn_dates(amt_pts, low_pctile=20.0, min_low_days=4, expand_ratio=1.5)
    sig: OptStr = None
    if vol_hits and (ordered[-1]["trade_date"] - vol_hits[-1][0]).days <= 5:
        sig = f"地量放量拐点（{vol_hits[-1][1]}）"
    elif last_turn_pct is not None and last_turn_pct >= 92.0:
        sig = "高位天量换手警示"
    return series, last_turn_pct, last_pe_pct, last_ret20, mc.round_opt(pes[-1], 2), sig


def _triple_summary(mkt: OptFloat, sec: OptFloat, stk: OptFloat, sec_name: OptStr) -> str:
    if stk is None:
        return "个股历史样本不足，暂无法生成三层共振摘要。"
    parts = []
    if mkt is not None:
        parts.append(f"全市场 {mkt:.1f}（{_regime_tag_from_score(mkt)}）")
    if sec is not None and sec_name:
        parts.append(f"{sec_name}板块 {sec:.1f}（{_regime_tag_from_score(sec)}）")
    parts.append(f"个股 {stk:.1f}（{_regime_tag_from_score(stk)}）")
    head = " · ".join(parts)
    if sec is not None:
        diff = stk - sec
        if diff >= 15.0:
            return f"{head} —— 个股情绪显著强于板块（+{diff:.1f}），关注龙头溢价与高位分歧。"
        if diff <= -15.0:
            return f"{head} —— 个股情绪明显滞后于板块（{diff:.1f}），关注低位补涨或弱势背离。"
    return f"{head} —— 个股与所属层级节奏基本同步。"


async def get_stock_sentiment_detail_raw(
    db: Db, cache: Cache, *, symbol: str, days: int = 120
) -> str:
    sym = symbol.strip().upper()
    key = f"sentiment:workbench:stock:{sym}:{days}"

    async def _build() -> str:
        stock = (await db.execute(select(Stock).where(Stock.symbol == sym))).scalar_one_or_none()
        if stock is None:
            raise KeyError(sym)
        start_date = mc.today_sh() - timedelta(days=max(days * 2, 360))
        q = (
            select(
                DailyQuote.trade_date,
                DailyQuote.close,
                DailyQuote.pct_chg,
                DailyQuote.amount,
                DailyBasicIndicator.turnover_rate_f,
                DailyBasicIndicator.volume_ratio,
                DailyBasicIndicator.pe_ttm,
            )
            .outerjoin(
                DailyBasicIndicator,
                (DailyBasicIndicator.stock_id == DailyQuote.stock_id)
                & (DailyBasicIndicator.trade_date == DailyQuote.trade_date),
            )
            .where(DailyQuote.stock_id == stock.id, DailyQuote.trade_date >= start_date)
            .order_by(DailyQuote.trade_date.asc())
        )
        rows = [dict(r) for r in (await db.execute(q)).mappings().all()]
        if not rows:
            raise KeyError(sym)

        series, turn_pct, pe_pct, ret20, pe_val, sig = build_stock_sentiment_series(rows)
        disp_series = series[-days:]
        last_pt = disp_series[-1]

        q_mkt = (
            select(IndustryMetric.value)
            .where(
                IndustryMetric.industry_key == "market",
                IndustryMetric.stock_id == 0,
                IndustryMetric.metric_key == composite_svc.METRIC_KEY,
                IndustryMetric.value.is_not(None),
            )
            .order_by(IndustryMetric.period.desc())
            .limit(1)
        )
        mkt_score = mc.round_opt(mc.to_float((await db.execute(q_mkt)).scalar_one_or_none()), 1)

        l1_row = (await db.execute(_STOCK_L1_SQL, {"symbol": stock.symbol})).mappings().first()
        sec_code = str(l1_row["l1_code"]) if l1_row else None
        sec_name = str(l1_row["l1_name"]) if l1_row else None
        sec_score: OptFloat = None
        if sec_code:
            try:
                sec_detail = await get_sector_sentiment_detail(
                    db, cache, industry_code=sec_code, days=min(days, 120)
                )
                sec_score = sec_detail.summary.score
            except KeyError:
                sec_score = None

        spread = (
            round(last_pt.score - sec_score, 1)
            if last_pt.score is not None and sec_score is not None
            else None
        )
        triple = sw.TripleAlignmentOut(
            market_score=mkt_score,
            sector_code=sec_code,
            sector_name=sec_name,
            sector_score=sec_score,
            stock_score=last_pt.score,
            vs_sector_spread=spread,
            summary=_triple_summary(mkt_score, sec_score, last_pt.score, sec_name),
        )
        out = sw.StockSentimentDetailOut(
            symbol=stock.symbol,
            name=stock.name or stock.symbol,
            as_of=last_pt.trade_date,
            score=last_pt.score,
            regime_tag=_regime_tag_from_score(last_pt.score),
            turnover_rate=last_pt.turnover_rate,
            turnover_pctile=turn_pct,
            volume_ratio=last_pt.volume_ratio,
            pe_ttm=pe_val,
            pe_pctile=pe_pct,
            pct_chg_20d=ret20,
            turning_signal=sig,
            triple=triple,
            series=disp_series,
        )
        return _dump_json(out.model_dump(mode="json"))

    return await _single_flight_raw(cache, key, _build)


async def get_stock_sentiment_detail(
    db: Db, cache: Cache, *, symbol: str, days: int = 120
) -> sw.StockSentimentDetailOut:
    raw = await get_stock_sentiment_detail_raw(db, cache, symbol=symbol, days=days)
    return sw.StockSentimentDetailOut.model_validate(orjson.loads(raw))


async def get_sentiment_bootstrap_raw(db: Db, cache: Cache) -> str:
    """1-RTT BFF bootstrap payload combining all first-paint /sentiment reads in a single JSON."""
    key = "sentiment:workbench:bootstrap:v1"

    async def _build() -> str:
        composite = await composite_svc.get_composite_hero(cache=cache)
        metrics = [
            m.model_dump(mode="json")
            for m in await im_svc.get_latest_metrics_across_scopes(
                db, scope_keys=["market"], metric_keys=_BOOTSTRAP_METRIC_KEYS
            )
        ]
        series = (await im_svc.get_series(db, "market", composite_svc.METRIC_KEY, "1y")).model_dump(
            mode="json"
        )
        trends = await lu_svc.get_sentiment_trends(cache, days=250)
        analytics = orjson.loads(
            await get_sentiment_analytics_raw(db, cache, days=250, benchmark_code=DEFAULT_BENCHMARK)
        )
        latest_q = await limit_up_repo.latest_quote_date(db)
        reg_view = regime_svc.read_regime(latest_trade_date=latest_q)
        regime_dict = {
            "state": reg_view.state,
            "since": mc.iso_or_none(reg_view.since),
            "duration_days": reg_view.duration_days,
            "transition": reg_view.transition,
            "forward": reg_view.forward,
            "notes": reg_view.notes,
            "as_of": mc.iso_or_none(reg_view.as_of),
            "version": reg_view.version,
        }
        return _dump_json(
            {
                "composite": composite,
                "metrics": metrics,
                "composite_series": series,
                "trends": trends,
                "analytics": analytics,
                "regime": regime_dict,
            }
        )

    return await _single_flight_raw(cache, key, _build)


async def prewarm_sentiment_workbench(db: Db, cache: Cache) -> dict[str, Any]:
    """Post-close active prewarm: materialize SW L1 daily table & refresh 24h Redis caches."""
    mat_rows = 0
    try:
        mat_rows = await refresh_sw_l1_sentiment_daily(db, days=120)
    except Exception:  # noqa: BLE001
        logger.warning("sentiment prewarm: sw_l1_sentiment_daily refresh skipped", exc_info=True)
        await db.rollback()

    warmed: list[str] = []
    if cache is not None:
        await cache.delete(
            "sentiment:workbench:bootstrap:v1",
            f"sentiment:workbench:analytics:{DEFAULT_BENCHMARK}:250",
            "sentiment:workbench:sectors:120",
        )
    for name, fn in (
        ("analytics", lambda: get_sentiment_analytics_raw(db, cache, days=250)),
        ("sectors", lambda: get_sector_sentiments_raw(db, cache, days=120)),
        ("bootstrap", lambda: get_sentiment_bootstrap_raw(db, cache)),
    ):
        try:
            await fn()
            warmed.append(name)
        except Exception:  # noqa: BLE001
            logger.warning("sentiment prewarm: %s failed", name, exc_info=True)
    return {"materialized_rows": mat_rows, "warmed": warmed}
