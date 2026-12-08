#!/usr/bin/env python3
"""生成「同类历史（peer history）」全市场同桶统计（spec §S9.6，只读、可复跑）。"""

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
from app.services import industry_registry as reg  # noqa: E402
from app.services import peer_history_service as ph  # noqa: E402
from app.services.market_sentiment_composite_service import composite_percentile  # noqa: E402

WINDOW_MONTHS, LOOKBACK_NATURAL_DAYS = 12, 130
OUT_PATH = Path(__file__).resolve().parents[1] / "app" / "services" / "peer_history_stats.json"
PCT, DIGITS, MIN_SAMPLES = 100.0, 3, ph.MIN_MARKET_SAMPLE
BASIS = (
    "收益 = close/pre_close 按交易日连乘（T 与 T+N 均为市场交易日，停牌无 T+N 行情则不计），"
    "winsorize ±50%；超额 = 个股 T+N 收益 − 当日全市场中位 T+N 收益"
    "（中位对中位，与 triage_rule_stats 同口径）；"
    "med 为桶内全部「股票 × 交易日」样本的中位数（%）；桶 = 情绪分位 × 板块当日涨跌 × 距 MA20"
    "（spec §S9.6.1，边界 20/40/60/80、±2、±5；unknown 单列不合并）；"
    "n 为 T+5 样本数，t20_n 为 T+20 样本数"
)


def _bucket_case(col: str, bounds: tuple[float, float], labels: tuple[str, str, str]) -> str:
    lo, hi = bounds
    return (
        f"CASE WHEN {col} IS NULL THEN 'unknown' WHEN {col} <= {lo} THEN '{labels[0]}' "
        f"WHEN {col} < {hi} THEN '{labels[1]}' ELSE '{labels[2]}' END"
    )


def _sql() -> str:
    b, lbl = ph.SENTIMENT_BOUNDS, ph.SENTIMENT_LABELS
    sw = " ".join(f"WHEN j.senti_pct < {b[i]} THEN '{lbl[i]}'" for i in range(len(b)))
    sc = f"CASE WHEN j.senti_pct IS NULL THEN 'unknown' {sw} ELSE '{lbl[-1]}' END"
    sec_c = _bucket_case("j.sector_pct", ph.SECTOR_BOUNDS, ph.SECTOR_LABELS)
    ma_c = _bucket_case("j.ma20_dist", ph.MA20_BOUNDS, ph.MA20_LABELS)
    ms = lambda col, p: ", ".join(f"{c.med_sql(f'{col}{h}')} AS {p}{h}" for h in (5, 20))  # noqa: E731
    return f"""
WITH {c.fwd_return_ctes((5, 20), scale=PCT)},
feat AS (
    SELECT stock_id, trade_date, close, pre_close, avg(close) OVER w21 AS ma20 FROM base
    WINDOW w21 AS (PARTITION BY stock_id ORDER BY trade_date
                   ROWS BETWEEN {ph.MA_DAYS - 1} PRECEDING AND CURRENT ROW)
),
stock_l1 AS (SELECT s.id AS stock_id, l1.l1_code FROM stocks s JOIN sector_l1 l1 USING (symbol)),
sector_day AS (
    SELECT f.trade_date, sl.l1_code, avg((f.close / f.pre_close - 1) * {PCT}) AS pct
    FROM feat f JOIN stock_l1 sl USING (stock_id)
    WHERE f.trade_date >= :window_start GROUP BY f.trade_date, sl.l1_code
),
senti AS (
    SELECT * FROM unnest(CAST(:senti_dates AS date[]), CAST(:senti_pcts AS double precision[]))
        AS t(trade_date, pct)
),
x AS (
    SELECT r.stock_id, r.trade_date, r.r5, r.r20,
           (f.close / NULLIF(f.ma20, 0) - 1) * {PCT} AS ma20_dist, sd.pct AS sector_pct
    FROM ret r JOIN feat f USING (stock_id, trade_date) LEFT JOIN stock_l1 sl USING (stock_id)
    LEFT JOIN sector_day sd ON sd.trade_date = r.trade_date AND sd.l1_code = sl.l1_code
),
bench AS (SELECT trade_date, {ms("r", "m")} FROM x GROUP BY trade_date),
joined AS (
    SELECT se.pct AS senti_pct, x.sector_pct, x.ma20_dist,
           CASE WHEN x.r5 IS NOT NULL THEN x.r5 - b.m5 END AS e5,
           CASE WHEN x.r20 IS NOT NULL THEN x.r20 - b.m20 END AS e20
    FROM x LEFT JOIN bench b USING (trade_date) LEFT JOIN senti se USING (trade_date)
),
bucketed AS (
    SELECT {sc} AS s_bucket, {sec_c} AS sec_bucket, {ma_c} AS ma_bucket, j.e5, j.e20 FROM joined j
)
SELECT s_bucket, sec_bucket, ma_bucket, count(*) FILTER (WHERE e5 IS NOT NULL) AS n,
       count(*) FILTER (WHERE e20 IS NOT NULL) AS t20_n, {ms("e", "med")}
FROM bucketed GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
"""


async def _sentiment_series(session: AsyncSession, as_of: date) -> dict[date, float | None]:
    q = text(
        "SELECT period, value FROM industry_metrics WHERE industry_key = 'market' AND stock_id = 0 "
        "AND metric_key = :k AND period <= :as_of AND value IS NOT NULL ORDER BY period"
    )
    out, vals = {}, []
    for p, v in (await session.execute(q, {"k": reg.COMPOSITE_METRIC_KEY, "as_of": as_of})).all():
        vals.append(float(v))
        _, out[p] = composite_percentile(
            vals, reg.COMPOSITE_PERCENTILE_WINDOW, min_samples=reg.COMPOSITE_PERCENTILE_MIN_SAMPLES
        )
    return out


async def build(session: AsyncSession) -> dict[str, Any]:
    as_of = await c.latest_quote_day(session)
    doc: dict[str, Any] = {
        "version": ph.PEER_HISTORY_VERSION,
        "as_of": as_of.isoformat() if as_of else None,
        "window_months": WINDOW_MONTHS,
        "min_sample": MIN_SAMPLES,
        "basis": BASIS,
        "buckets": {},
    }
    if as_of is None:
        return {**doc, "note": "daily_quotes 为空：无法生成同类历史统计"}
    ws, senti = c.shift_months(as_of, -WINDOW_MONTHS), await _sentiment_series(session, as_of)
    sd = sorted(senti)
    params = {
        "as_of": as_of,
        "window_start": ws,
        "lookback_start": ws - timedelta(days=LOOKBACK_NATURAL_DAYS),
        "senti_dates": sd,
        "senti_pcts": [senti[d] for d in sd],
    }
    _r = lambda v: None if v is None else round(float(v), DIGITS)  # noqa: E731
    bk = lambda r: ph.bucket_key(  # noqa: E731
        {"sentiment": r["s_bucket"], "sector": r["sec_bucket"], "ma20": r["ma_bucket"]}
    )
    buckets = {
        bk(r): {
            "n": int(r["n"] or 0),
            "t20_n": int(r["t20_n"] or 0),
            "t5_excess_med": _r(r["med5"]),
            "t20_excess_med": _r(r["med20"]),
        }
        for r in (await session.execute(text(_sql()), params)).mappings().all()
    }
    return {**doc, "buckets": dict(sorted(buckets.items()))}


def write_document(doc: dict[str, Any], path: Path = OUT_PATH) -> Path:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n", "utf-8")
    return path


def main() -> int:
    doc = asyncio.run(c.run_readonly_build(build))
    path, b = write_document(doc), doc["buckets"]
    n_tot = sum(int(v["n"] or 0) for v in b.values())
    print(f"as_of={doc['as_of']} 桶={len(b)} 样本={n_tot} → {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
