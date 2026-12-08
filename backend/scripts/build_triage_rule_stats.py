#!/usr/bin/env python3
"""生成「自选体检」规则标定统计（`app/services/triage_rule_stats.json`，只读、可复跑）。"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

import scripts._common as c  # noqa: E402
from app.services import triage_detectors as td  # noqa: E402

WINDOW_MONTHS, LOOKBACK_NATURAL_DAYS = 12, 130
OUT_PATH = Path(__file__).resolve().parents[1] / "app" / "services" / "triage_rule_stats.json"
DROP_SHARP_ROWS, PCT, EXCESS_DIGITS, PER_DAY_DIGITS = 5, 100, 3, 2
BASIS = (
    "收益 = close/pre_close 按交易日连乘（T 与 T+N 均为市场交易日，停牌无 T+N 行情则不计），"
    "winsorize ±50%；超额 = 信号组中位收益 − 当日全市场中位收益；"
    "tN_excess_med 为跨日中位数（%），t5_p05 为信号组 5 日收益 5% 分位（%）；"
    "tN 仅含已有 T+N 行情的信号日"
)
DATE_COLUMN = dict(
    item.split(":")
    for item in (
        "daily_quotes:trade_date stock_price_limits:trade_date announcements:announce_time "
        "dragon_tiger_entries:trade_date sw_industry_members: share_floats:float_date "
        "index_dailies:trade_date"
    ).split()
)
UNCALIBRATED = {
    "unlock_soon": "该规则（S11 unlock_soon）尚未纳入标定 SQL，stats=null 不代表窗口内无信号"
}
NO_SIGNAL_NOTE = "窗口内无信号（signals=0），样本不足"
SNAPSHOT_NOTE = "板块成分用 sw_industry_members 当前快照（非 PIT），历史回放会把今天的归属套到过去"


def _sql() -> str:
    w = lambda e, lo, hi="1 PRECEDING": f"{e} OVER (w ROWS BETWEEN {lo} PRECEDING AND {hi})"  # noqa: E731
    rm = lambda col, a: f"round({c.med_sql(col)}::numeric, {EXCESS_DIGITS}) AS {a}"  # noqa: E731
    ms = lambda p: ", ".join(f"{c.med_sql(f'r{h}')} AS {p}{h}" for h in (1, 5, 20))  # noqa: E731
    sigs = "\nUNION ALL\n".join(
        [
            "SELECT 'break_ma20'::text AS rule, stock_id, trade_date FROM feat "
            "WHERE rn >= :ma_need AND trade_date >= :window_start "
            "AND close < ma_today AND prev_close >= ma_before",
            f"SELECT 'drop_sharp', stock_id, trade_date FROM feat "
            f"WHERE rn >= :drop_need AND trade_date >= :window_start AND ("
            f"(close / pre_close - 1) * {PCT} <= :day_pct "
            f"OR (close / base_close - 1) * {PCT} <= :five_day_pct)",
            f"SELECT 'volume_spike', stock_id, trade_date FROM feat "
            f"WHERE rn >= :volumes_need AND trade_date >= :window_start AND amount_avg > 0 "
            f"AND amount >= :amount_ratio * amount_avg "
            f"AND abs((close / pre_close - 1) * {PCT}) >= :abs_pct",
            "SELECT 'limit_up_state', f.stock_id, f.trade_date FROM feat f "
            "JOIN stock_price_limits l USING (stock_id, trade_date) "
            "WHERE f.trade_date >= :window_start AND l.up_limit > 0 AND "
            "(f.close >= l.up_limit - :touch_tolerance OR f.high >= l.up_limit - :touch_tolerance)",
            "SELECT 'new_announcement', f.stock_id, f.trade_date FROM feat f "
            "JOIN stocks s ON s.id = f.stock_id WHERE f.trade_date BETWEEN :ann_lo AND :ann_hi "
            "AND EXISTS (SELECT 1 FROM announcements a WHERE a.sec_code = s.symbol "
            "AND a.announce_time >= f.trade_date - make_interval(days => :ann_days) "
            "AND a.announce_time < f.trade_date + INTERVAL '1 day')",
            "SELECT 'dragon_tiger', s.id, c2.trade_date FROM dragon_tiger_entries d "
            "JOIN stocks s ON s.symbol = split_part(d.ts_code, '.', 1) "
            "JOIN cal_idx c1 ON c1.trade_date = d.trade_date "
            "JOIN cal_idx c2 ON c2.idx BETWEEN c1.idx AND c1.idx + :dt_days "
            "WHERE c2.trade_date <= :as_of",
            "SELECT 'new_high_low', stock_id, trade_date FROM feat "
            "WHERE rn >= :hl_need AND trade_date >= :window_start "
            "AND (close > high_before OR close < low_before)",
            "SELECT 'sector_move', f.stock_id, f.trade_date FROM feat f "
            "JOIN stocks s ON s.id = f.stock_id JOIN sector_l1 l1 USING (symbol) "
            "JOIN sector_rank r ON r.trade_date = f.trade_date AND r.l1_code = l1.l1_code "
            "WHERE f.trade_date >= :window_start AND r.pr >= 1 - :top_ratio "
            "AND abs(r.pct) >= :min_abs_pct",
        ]
    )
    return f"""
WITH {c.fwd_return_ctes((1, 5, 20), extra_cols=", high, amount")},
feat AS (
    SELECT stock_id, trade_date, close, pre_close, high, amount,
           row_number() OVER w AS rn, lag(close, 1) OVER w AS prev_close,
           lag(close, :drop_rows) OVER w AS base_close,
           {w("avg(close)", ":ma_prev", "CURRENT ROW")} AS ma_today,
           {w("avg(close)", ":ma_full")} AS ma_before,
           {w("avg(amount)", ":avg_days")} AS amount_avg,
           {w("max(close)", ":hl_days")} AS high_before, {w("min(close)", ":hl_days")} AS low_before
    FROM base WINDOW w AS (PARTITION BY stock_id ORDER BY trade_date)
),
sector_day AS (
    SELECT f.trade_date, l1.l1_code, avg((f.close / f.pre_close - 1) * {PCT}) AS pct
    FROM feat f JOIN stocks s ON s.id = f.stock_id JOIN sector_l1 l1 USING (symbol)
    WHERE f.trade_date >= :window_start GROUP BY f.trade_date, l1.l1_code
),
sector_rank AS (
    SELECT trade_date, l1_code, pct,
           percent_rank() OVER (PARTITION BY trade_date ORDER BY abs(pct)) AS pr FROM sector_day
),
sig AS ({sigs}),
sig_ret AS (
    SELECT s.rule, s.trade_date, r.r1, r.r5, r.r20 FROM sig s
    LEFT JOIN ret r USING (stock_id, trade_date) WHERE s.trade_date >= :window_start
),
mkt AS (SELECT trade_date, {ms("m")} FROM ret GROUP BY trade_date),
per_day AS (SELECT rule, trade_date, count(*)::int AS n, {ms("s")} FROM sig_ret GROUP BY 1, 2),
excess AS (
    SELECT p.rule, p.n, (p.s1 - m.m1) * {PCT} AS e1, (p.s5 - m.m5) * {PCT} AS e5,
           (p.s20 - m.m20) * {PCT} AS e20 FROM per_day p LEFT JOIN mkt m USING (trade_date)
),
agg AS (
    SELECT rule, sum(n)::int AS signals, count(*)::int AS days,
           round(sum(n)::numeric / greatest(count(*), 1), {PER_DAY_DIGITS}) AS per_day,
           {rm("e1", "t1")}, {rm("e5", "t5")}, {rm("e20", "t20")} FROM excess GROUP BY rule
),
worst AS (
    SELECT rule, round(({c.med_sql("r5", 0.05)} * {PCT})::numeric, {EXCESS_DIGITS}) AS t5_p05
    FROM sig_ret WHERE r5 IS NOT NULL GROUP BY rule
)
SELECT a.rule, a.signals, a.days, a.per_day, a.t1, a.t5, a.t20, w.t5_p05
FROM agg a LEFT JOIN worst w USING (rule)
"""


def _params(as_of: date, win_s: date, lb_s: date, ann_lo: date, ann_hi: date) -> dict[str, Any]:
    th = {s.key: s.thresholds for s in td.TRIAGE_DETECTORS}
    ma_n, hl_d = int(th["break_ma20"]["ma_days"]) + 1, int(th["new_high_low"]["days"])
    vals = (
        as_of,
        win_s,
        lb_s,
        ann_lo,
        ann_hi,
        DROP_SHARP_ROWS,
        DROP_SHARP_ROWS + 1,
        ma_n,
        ma_n - 2,
        ma_n - 1,
        int(th["volume_spike"]["avg_days"]) + 1,
        hl_d,
        max(hl_d, td.MIN_HISTORY_DAYS) + 1,
        th["limit_up_state"]["touch_tolerance"],
        int(th["new_announcement"]["days"]),
        int(th["dragon_tiger"]["days"]) - 1,
    )
    ks = (
        "as_of window_start lookback_start ann_lo ann_hi drop_rows drop_need ma_need ma_prev "
        "ma_full volumes_need hl_days hl_need touch_tolerance ann_days dt_days"
    ).split()
    return {**th["drop_sharp"], **th["volume_spike"], **th["sector_move"], **dict(zip(ks, vals))}


async def _read_span(session: AsyncSession, table: str) -> tuple[date | None, date | None]:
    if (col := DATE_COLUMN.get(table)) is None:
        raise KeyError(f"{table} 没有登记日期列")
    if (await session.execute(text("SELECT to_regclass(:n)"), {"n": table})).scalar() is None:
        return None, None
    if not col:
        ok = (await session.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))).scalar()
        return (date.min, date.min) if ok else (None, None)
    q = text(f"SELECT min({col})::date, max({col})::date FROM {table}")
    s, e = (await session.execute(q)).one()
    return s, e


def _cov_note(table: str, start: date | None, win_s: date, as_of: date) -> str | None:
    if start is None:
        return f"{table} 表不存在或为空，无法统计"
    if start == date.min or start <= win_s:
        return None
    m = (as_of - start).days / 30.44
    return f"{table} 仅覆盖自 {start} 起的 {m:.1f} 个月，不足 {WINDOW_MONTHS} 个月"


async def build(session: AsyncSession) -> dict[str, Any]:
    if (as_of := await c.latest_quote_day(session)) is None:
        raise RuntimeError("daily_quotes 为空")
    win_s = c.shift_months(as_of, -WINDOW_MONTHS)
    lb_s = win_s - timedelta(days=LOOKBACK_NATURAL_DAYS)
    spans = {t: await _read_span(session, t) for t in DATE_COLUMN}
    ann_s, ann_e = spans["announcements"]
    ann_lo = as_of + timedelta(1) if ann_s is None else min(max(ann_s - timedelta(1), lb_s), as_of)
    ann_hi = as_of if ann_s is None or ann_e is None else min(ann_e + timedelta(1), as_of)
    rows = (await session.execute(text(_sql()), _params(as_of, win_s, lb_s, ann_lo, ann_hi))).all()
    _f = lambda v: None if v is None else float(v)  # noqa: E731
    ks = (
        "signals",
        "days",
        "per_day",
        "t1_excess_med",
        "t5_excess_med",
        "t20_excess_med",
        "t5_p05",
    )
    by_rule = {
        str(r): dict(zip(ks, (int(s), int(d), float(p), _f(t1), _f(t5), _f(t20), _f(p05))))
        for r, s, d, p, t1, t5, t20, p05 in rows
    }
    rules: dict[str, Any] = {}
    for spec in td.TRIAGE_DETECTORS:
        n0 = next(
            (n for t in spec.source_tables if (n := _cov_note(t, spans[t][0], win_s, as_of))), None
        )
        note, stats = n0 or UNCALIBRATED.get(spec.key), by_rule.get(spec.key)
        if note is None and not stats:
            note = NO_SIGNAL_NOTE
        if note is None and stats and stats["t5_p05"] is None:
            note, stats = "窗口内没有可用的 T+5 收益，样本不足", None
        if note is not None:
            stats = None
        elif "sw_industry_members" in spec.source_tables:
            note = SNAPSHOT_NOTE
        rules[spec.key] = {"stats": stats, "stats_note": note}
    return {
        "as_of": as_of.isoformat(),
        "window_months": WINDOW_MONTHS,
        "basis": BASIS,
        "rules": rules,
    }


def write_document(doc: dict[str, Any], path: Path = OUT_PATH) -> Path:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


async def main() -> int:
    doc = await c.run_readonly_build(build)
    write_document(doc)
    print(f"as_of={doc['as_of']}（{WINDOW_MONTHS} 个月）→ {OUT_PATH}")
    for spec in td.TRIAGE_DETECTORS:
        e = doc["rules"][spec.key]
        print(f"  {spec.key:<18} {e['stats'] or e['stats_note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
