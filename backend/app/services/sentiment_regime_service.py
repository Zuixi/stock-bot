"""Heuristic short-term sentiment cycle regime classifier (PIT trailing 250-day percentiles)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.services._market_common import OptFloat, Row, Rows, kv

REGIME_VERSION, REGIME_WINDOW, MIN_REGIME_SAMPLES, REGIME_PERSIST_DAYS = "s1.r2", 250, 20, 2
Stage = Literal["ice", "ebb", "repair", "ferment", "climax", "mixed", "unknown"]
Tone = Literal["cold", "neutral", "hot", "extreme", "muted"]

_STAGES: tuple[Stage, ...] = ("ice", "ebb", "repair", "ferment", "climax", "mixed", "unknown")
STAGE_LABEL: dict[Stage, str] = dict(
    zip(_STAGES, "冰点 退潮 修复 发酵 高潮 分歧 数据不足".split(), strict=True)
)
STAGE_TONE: dict[Stage, Tone] = dict(
    zip(_STAGES, ("cold", "cold", "neutral", "hot", "extreme", "neutral", "muted"), strict=True)
)


@dataclass(frozen=True)
class StageInputs:
    zt_count: OptFloat
    zt_pct: OptFloat
    broken_rate: OptFloat
    broken_pct: OptFloat
    max_streak: OptFloat
    streak_pct: OptFloat


def trailing_percentiles(values: list[OptFloat], *, window: int = REGIME_WINDOW) -> list[OptFloat]:
    out: list[OptFloat] = []
    for i, val in enumerate(values):
        if val is None:
            out.append(None)
            continue
        prior = [v for v in values[max(0, i - window + 1) : i + 1] if v is not None]
        p = (
            None
            if len(prior) < MIN_REGIME_SAMPLES
            else round(100 * sum(1 for v in prior if v <= val) / len(prior), 2)
        )
        out.append(p)
    return out


def classify(
    *,
    zt_count: OptFloat,
    zt_pct: OptFloat,
    broken_pct: OptFloat,
    max_streak: OptFloat,
    streak_pct: OptFloat,
) -> Stage:
    if zt_pct is None or broken_pct is None or zt_count is None:
        return "unknown"
    if zt_count <= 40 and zt_pct <= 25 and broken_pct <= 60:
        return "ice"
    if zt_pct < 50:
        return "ebb" if broken_pct >= 60 else "repair"
    if zt_count >= 80 and zt_pct >= 85 and (max_streak or 0) >= 5 and (streak_pct or 0) >= 80:
        return "climax"
    return "ferment" if broken_pct < 60 else "mixed"


def _num(row: Row, key: str) -> OptFloat:
    return None if (v := row.get(key)) is None else float(v)


def build_regime(series: Rows) -> Row:
    if not series:
        return {"version": REGIME_VERSION, "current": None, "segments": []}
    zt = [_num(r, "zt_count") for r in series]
    brk = [_num(r, "broken_rate") for r in series]
    stk = [_num(r, "max_streak") for r in series]
    zp, bp, sp = trailing_percentiles(zt), trailing_percentiles(brk), trailing_percentiles(stk)
    raw: list[Stage] = [
        classify(
            zt_count=zt[i], zt_pct=zp[i], broken_pct=bp[i], max_streak=stk[i], streak_pct=sp[i]
        )
        for i in range(len(series))
    ]
    stages: list[Stage] = []
    for i, st in enumerate(raw):
        if i == 0 or st == stages[-1]:
            stages.append(st)
        else:
            w = raw[i : i + REGIME_PERSIST_DAYS]
            stages.append(
                st if len(w) == REGIME_PERSIST_DAYS and all(x == st for x in w) else stages[-1]
            )
    stages[-1] = raw[-1]

    segs: Rows = []
    start = 0
    for i in range(1, len(series) + 1):
        if i == len(series) or stages[i] != stages[start]:
            st = stages[start]
            v = (
                st,
                STAGE_LABEL[st],
                STAGE_TONE[st],
                series[start]["trade_date"],
                series[i - 1]["trade_date"],
                i - start,
            )
            segs.append(kv("stage label tone from to days", v))
            start = i

    last, lseg = len(series) - 1, segs[-1]
    lst = stages[last]
    rows_in = (
        ("zt_count", "涨停家数", zt[last], zp[last], "count"),
        ("broken_rate", "炸板率", brk[last], bp[last], "ratio"),
        ("max_streak", "最高板", stk[last], sp[last], "board"),
    )
    inputs = [kv("key label value percentile unit", t) for t in rows_in]
    cur = kv(
        "stage label tone since days inputs",
        (lst, STAGE_LABEL[lst], STAGE_TONE[lst], lseg["from"], lseg["days"], inputs),
    )
    return {"version": REGIME_VERSION, "current": cur, "segments": segs}


def zt_percentile_series(series: Rows) -> list[OptFloat]:
    return trailing_percentiles([_num(r, "zt_count") for r in series])


def dates_of(series: Rows) -> list[date]:
    return [r["trade_date"] for r in series]
