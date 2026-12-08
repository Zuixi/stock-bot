"""决策日志：自动快照 + 到期结果 + 归因统计（spec §S9.3/§S9.4/§S9.7/§S11.3）。"""

from __future__ import annotations

import csv
import io
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from math import sqrt
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.daily_basic import DailyBasicIndicator
from app.models.industry_research import IndustryMetric
from app.models.journal import (
    BET_TYPES,
    CONFIDENCE_VALUES,
    ENTRY_KINDS,
    OBSERVABLE_INVALIDATION_KINDS,
    POSITION_SIZES,
    VERDICTS,
    DecisionJournalEntry,
    DecisionJournalReview,
)
from app.models.market_data import Announcement, DragonTigerEntry, StockPriceLimit
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.schemas.journal import JournalEntryCreate
from app.services import peer_history_service as peer_history
from app.services import triage_detectors as td
from app.services.industry_registry import (
    COMPOSITE_METRIC_KEY,
    COMPOSITE_PERCENTILE_MIN_SAMPLES,
    COMPOSITE_PERCENTILE_WINDOW,
)
from app.services.market_sentiment_composite_service import composite_percentile
from app.services.triage_service import (
    _SECTOR_SQL as SECTOR_SQL,
)
from app.services.triage_service import ANNOUNCEMENT_DAYS, DRAGON_TIGER_NATURAL_DAYS

_SH = ZoneInfo("Asia/Shanghai")

SNAPSHOT_VERSION = "s9.r3"
SNAPSHOT_FIELDS: tuple[str, ...] = tuple(
    "price pct_chg ma20_dist_pct sentiment_percentile sector_flow_state "
    "events valuation_pct".split()
)
SNAPSHOT_META_FIELDS: tuple[str, ...] = tuple(
    "version as_of quote_as_of symbol missing_reason bench_spec "
    "bench_basis_note peer_history".split()
)
QUOTE_WINDOW_NATURAL_DAYS, MA_DAYS, VALUATION_DAYS, EVENT_LIMIT = 200, 20, 120, 3
HS300_TS_CODE, MIN_REVIEWED_FOR_SHARE, LIST_LIMIT = "000300.SH", 5, 200
STATUSES: tuple[str, ...] = ("open", "due", "reviewed")

# 2026-10-19 保守估计：佣金 5bp + 印花税 5bp + 过户费+滑点 2bp
COST_ROUND_TRIP_BPS = 12
COST_ROUND_TRIP_PCT = round(COST_ROUND_TRIP_BPS / 100.0, 4)
JOURNAL_STATS_VERSION = "s97.b3"

BENCH_KIND_INDUSTRY, BENCH_KIND_HS300 = "industry_equal_weight", "hs300"
BENCH_NOTE_HS300 = "基准=沪深300"
BENCH_NOTE_INDUSTRY = "基准=所属申万一级成分股等权平均收益（非指数行情）"
BENCH_NOTE_FALLBACK = "基准=沪深300（无申万一级归属，已退化为市场基准）"

WILSON_Z = 1.96
MULTIPLE_COMPARISON_NOTE = "未做多重比较校正：按 45 个桶检索时总会有桶看起来显著"

# 固定先验概率（spec §S9.7.5，不可优化）
CALIBRATION_P: dict[int, float] = {1: 0.2, 2: 0.35, 3: 0.5, 4: 0.65, 5: 0.8}
MIN_CALIBRATION_SAMPLE, MIN_CALIBRATION_BIN_SAMPLE = 20, 10
CALIBRATION_INSUFFICIENT_NOTE = "样本不足（<20 条已复盘且填了信心）"

SIZE_WEIGHTS: dict[str, float] = {"none": 0.0, "light": 0.5, "normal": 1.0, "heavy": 2.0}
EXCLUSION_NOTE = "「我决定不动」不计入均值；「只观察」计入判断均值、不计入按仓位加权的收益均值"

CONSISTENCY_NEGATIVE_VERDICTS: tuple[str, ...] = ("thesis_wrong", "timing_wrong")
CONSISTENCY_POSITIVE_VERDICTS: tuple[str, ...] = ("right_for_wrong_reason", "luck")
CONSISTENCY_ALWAYS_VERDICTS: tuple[str, ...] = ("discipline_break",)
CONSISTENCY_NOTE = '不自洽不代表你说谎：按过程评价自己（如"赚了但理由错"）本来就会与收益符号不一致'

EARNINGS_IN_WINDOW_NOTE = "窗口内含 {n} 次财报披露（{days}），结果可能被财报事件主导"
UNLOCK_IN_WINDOW_NOTE = "窗口内含 {n} 次解禁（{days}），结果可能被解禁冲击主导"
UNLOCK_RISK_RATIO = 3.0

EXPORT_HINT = "/api/v1/journal/export?format=csv"
EXPORT_CSV_COLUMNS: tuple[str, ...] = tuple(
    "id symbol kind bet_type position_size confidence thesis invalidation horizon_days "
    "created_at due_on status outcome_pct bench_pct excess_pct net_excess_pct verdict".split()
)


class JournalError(Exception):
    pass


class EntryNotFound(JournalError):
    pass


class AlreadyReviewed(JournalError):
    pass


class NotDueYet(JournalError):
    pass


class EvaluationNotReady(JournalError):
    pass


class NotReviewable(JournalError):
    pass


def _to_uuid(uid: uuid.UUID | str) -> uuid.UUID:
    return uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))


def today_sh() -> date:
    return datetime.now(_SH).date()


def _pct(end: float, start: float) -> float | None:
    return None if start == 0 else round((end / start - 1.0) * 100.0, 4)


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def entry_status(entry: DecisionJournalEntry, reviewed: bool, today: date) -> str:
    return "reviewed" if reviewed else ("due" if entry.due_on <= today else "open")


def wilson_interval(successes: int, n: int, *, z: float = WILSON_Z) -> dict[str, Any] | None:
    """Wilson 95% 区间（spec §S9.7.7）；n=0 返回 None。"""
    if n <= 0:
        return None
    k, z2 = min(max(int(successes), 0), int(n)), z * z
    p, denom = k / n, 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = z * sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n)) / denom
    return {
        "n": int(n),
        "successes": k,
        "ci_low": round(max(0.0, center - half), 4),
        "ci_high": round(min(1.0, center + half), 4),
    }


def consistency_summary(consistent: int, n: int) -> dict[str, Any]:
    """归因自洽率（契约 §2）；n < 5 时 share/ci 为 None。"""
    denom = max(int(n), 0)
    num = min(max(int(consistent), 0), denom)
    iv = wilson_interval(num, denom) if denom >= MIN_REVIEWED_FOR_SHARE else None
    return {
        "n": denom,
        "consistent": num,
        "share": None if iv is None else round(num / denom, 4),
        "ci_low": None if iv is None else iv["ci_low"],
        "ci_high": None if iv is None else iv["ci_high"],
        "note": CONSISTENCY_NOTE,
    }


def calibration_summary(
    samples: dict[int, tuple[int, int]],
) -> tuple[dict[str, Any] | None, str | None]:
    """按每档 `(n, hits)` 装配校准曲线与 Brier 分数（spec §S9.7.5）。"""
    bins: list[dict[str, Any]] = []
    total, sq_err = 0, 0.0
    for conf in CONFIDENCE_VALUES:
        cnt, hits = samples.get(conf, (0, 0))
        if cnt <= 0:
            continue
        p = CALIBRATION_P[conf]
        total += cnt
        sq_err += (cnt - hits) * p * p + hits * (1.0 - p) ** 2
        bins.append(
            {
                "confidence": conf,
                "p": p,
                "n": cnt,
                "hit_rate": round(hits / cnt, 4),
                "sufficient": cnt >= MIN_CALIBRATION_BIN_SAMPLE,
            }
        )
    if total < MIN_CALIBRATION_SAMPLE:
        return None, f"{CALIBRATION_INSUFFICIENT_NOTE[:-1]}，当前 {total} 条）"
    return {"n": total, "bins": bins, "brier": round(sq_err / total, 4)}, None


def invalidation_observable(invalidation: dict[str, Any] | None) -> bool:
    if not isinstance(invalidation, dict):
        return False
    kind, val = invalidation.get("kind"), invalidation.get("value")
    if kind not in OBSERVABLE_INVALIDATION_KINDS or val is None:
        return False
    if isinstance(val, str) and not val.strip():
        return False
    if kind == "date_only":
        return _as_date(val) is not None
    try:
        return float(val) > 0
    except (TypeError, ValueError):
        return False


def reviewable(entry: DecisionJournalEntry) -> bool:
    return invalidation_observable(entry.invalidation)


def bench_spec(
    *, symbol: str | None, bet_type: str, sector: dict[str, Any] | None = None
) -> dict[str, Any]:
    kind = bet_type if bet_type in BET_TYPES else "direction"
    sec = sector if (symbol is not None and isinstance(sector, dict)) else None
    code = sec.get("code") if sec else None
    is_ind = bool(kind == "relative" and code)
    return {
        "bet_type": kind,
        "kind": BENCH_KIND_INDUSTRY if is_ind else BENCH_KIND_HS300,
        "industry_code": str(code) if is_ind else None,
        "industry_name": str(sec.get("name") or code) if (is_ind and sec) else None,
        "fallback": kind == "relative" and not is_ind,
    }


def bench_note(spec: dict[str, Any] | None) -> str:
    spec = spec or {}
    if spec.get("kind") == BENCH_KIND_INDUSTRY:
        return BENCH_NOTE_INDUSTRY
    return BENCH_NOTE_FALLBACK if spec.get("fallback") else BENCH_NOTE_HS300


@dataclass(frozen=True)
class JournalRow:
    entry: DecisionJournalEntry
    review: DecisionJournalReview | None
    status: str


# ── §S9.3 快照（只读 + ≤5 条查询） ──────────────────────────────────────────
async def _quote_rows(db: AsyncSession, symbol: str, as_of: date) -> list[Any]:
    q, sp, bi = DailyQuote, StockPriceLimit, DailyBasicIndicator
    since = as_of - timedelta(days=QUOTE_WINDOW_NATURAL_DAYS)
    stmt = (
        select(
            q.trade_date,
            q.close,
            q.pre_close,
            q.high,
            q.low,
            q.amount,
            Stock.name,
            sp.up_limit,
            bi.pe_ttm,
        )
        .select_from(q)
        .join(Stock, Stock.id == q.stock_id)
        .outerjoin(sp, (sp.stock_id == q.stock_id) & (sp.trade_date == q.trade_date))
        .outerjoin(bi, (bi.stock_id == q.stock_id) & (bi.trade_date == q.trade_date))
        .where(Stock.symbol == symbol, q.trade_date <= as_of, q.trade_date >= since)
        .order_by(q.trade_date)
    )
    by_date: dict[date, Any] = {}
    for row in (await db.execute(stmt)).all():
        by_date.setdefault(row.trade_date, row)
    return [by_date[d] for d in sorted(by_date)]


async def _sentiment_percentile(db: AsyncSession, as_of: date) -> tuple[float | None, str | None]:
    im = IndustryMetric
    stmt = select(im.period, im.value).where(
        im.industry_key == "market",
        im.stock_id == 0,
        im.metric_key == COMPOSITE_METRIC_KEY,
        im.period <= as_of,
        im.value.is_not(None),
    )
    rows = (
        await db.execute(stmt.order_by(im.period.desc()).limit(COMPOSITE_PERCENTILE_WINDOW))
    ).all()
    vals = [float(v) for _, v in reversed(rows) if v is not None]
    if not vals:
        return None, "no_market_sentiment_row"
    _, pct = composite_percentile(
        vals, COMPOSITE_PERCENTILE_WINDOW, min_samples=COMPOSITE_PERCENTILE_MIN_SAMPLES
    )
    return (pct, None) if pct is not None else (None, "percentile_below_min_samples")


async def _sector_state(
    db: AsyncSession, symbol: str, as_of: date
) -> tuple[dict[str, Any] | None, str | None]:
    row = (await db.execute(SECTOR_SQL, {"as_of": as_of, "symbols": [symbol]})).mappings().first()
    if row is None:
        return None, "no_sector_data"
    return {
        "code": str(row["l1_code"]),
        "name": str(row["l1_name"] or row["l1_code"]),
        "pct": round(float(row["pct"]), 4),
        "rank": round(float(row["pr"]), 4),
    }, None


async def _announcements(db: AsyncSession, symbol: str, as_of: date) -> list[td.AnnRow]:
    cutoff, a = datetime.combine(as_of - timedelta(days=ANNOUNCEMENT_DAYS), time.min), Announcement
    q = select(a.announcement_id, a.title, a.category, a.announce_time).where(
        a.sec_code == symbol, a.announce_time >= cutoff
    )
    rows = (await db.execute(q.order_by(a.announce_time.desc()).limit(20))).all()
    return [td.AnnRow(str(i), str(t or ""), str(c or ""), at) for i, t, c, at in rows]


async def _dragon_tiger(
    db: AsyncSession, symbol: str, recent_days: Sequence[date], as_of: date
) -> list[td.DtRow]:
    dt = DragonTigerEntry
    since = as_of - timedelta(days=DRAGON_TIGER_NATURAL_DAYS)
    cond = dt.trade_date.in_(list(recent_days)) if recent_days else dt.trade_date >= since
    q = select(dt.trade_date, dt.net_amount).where(dt.ts_code.startswith(f"{symbol}."), cond)
    return [td.DtRow(d, float(a or 0)) for d, a in (await db.execute(q)).all()]


def _populate_quote_snapshot(
    snap: dict[str, Any], missing: dict[str, str], rows: list[Any], symbol: str
) -> tuple[date | None, str, list[td.QuoteRow], td.LimitRow | None]:
    if not rows:
        for k in ("price", "pct_chg", "ma20_dist_pct", "valuation_pct"):
            missing[k] = "no_daily_quote"
        return None, symbol, [], None
    last = rows[-1]
    eff, lc = last.trade_date, float(last.close)
    snap["quote_as_of"], snap["price"] = eff.isoformat(), round(lc, 4)
    base = (
        last.pre_close
        if last.pre_close is not None
        else (rows[-2].close if len(rows) > 1 else None)
    )
    if (pct := _pct(lc, float(base)) if base is not None else None) is None:
        missing["pct_chg"] = "no_pre_close"
    else:
        snap["pct_chg"] = pct
    closes = [float(r.close) for r in rows[-MA_DAYS:]]
    if len(closes) < MA_DAYS:
        missing["ma20_dist_pct"] = "insufficient_history"
    elif (dist := _pct(lc, sum(closes) / len(closes))) is None:
        missing["ma20_dist_pct"] = "ma20_is_zero"
    else:
        snap["ma20_dist_pct"] = dist
    pes = [float(r.pe_ttm) for r in rows if r.pe_ttm is not None][-VALUATION_DAYS:]
    if len(pes) < 2:
        missing["valuation_pct"] = "no_pe_ttm"
    elif (hi := max(pes)) > (lo := min(pes)):
        snap["valuation_pct"] = round((pes[-1] - lo) / (hi - lo) * 100.0, 2)
    else:
        missing["valuation_pct"] = "flat_pe_range"
    quotes: list[td.QuoteRow] = []
    prev_c: float | None = None
    for r in rows:
        c = float(r.close)
        pc = float(r.pre_close) if r.pre_close is not None else (c if prev_c is None else prev_c)
        quotes.append(td.QuoteRow(r.trade_date, c, pc, float(r.amount or 0)))
        prev_c = c
    ul = last.up_limit
    lim = (
        td.LimitRow(float(ul), float(last.high or 0), lc, float(last.pre_close or 0))
        if ul is not None
        else None
    )
    return eff, str(last.name or symbol), quotes, lim


async def build_snapshot(
    db: AsyncSession, *, symbol: str | None, as_of: date, bet_type: str = "direction"
) -> dict[str, Any]:
    """抓一次创建时的市场状态（只读 + ≤5 条查询，spec §S9.3）。"""
    miss: dict[str, str] = {}
    snap: dict[str, Any] = {
        "version": SNAPSHOT_VERSION,
        "as_of": as_of.isoformat(),
        "quote_as_of": None,
        "symbol": symbol,
        **{k: ([] if k == "events" else None) for k in SNAPSHOT_FIELDS},
        "peer_history": None,
        "missing_reason": miss,
    }
    if symbol is None:
        for k in ("price", "pct_chg", "ma20_dist_pct", "sector_flow_state", "valuation_pct"):
            miss[k] = "market_level_no_symbol"
    else:
        rows = await _quote_rows(db, symbol, as_of)
        eff_opt, name, quotes, lim = _populate_quote_snapshot(snap, miss, rows, symbol)
        eff = eff_opt or as_of
        sec, sec_err = await _sector_state(db, symbol, eff)
        if sec is None:
            miss["sector_flow_state"] = sec_err or "no_sector_data"
        snap["sector_flow_state"] = sec
        anns = await _announcements(db, symbol, eff)
        dt = await _dragon_tiger(db, symbol, [q.trade_date for q in quotes[-3:]], eff)
        ctx = td.TriageContext(
            eff,
            {symbol: name},
            [symbol],
            quotes={symbol: quotes} if quotes else {},
            limits={symbol: lim} if lim is not None else {},
            announcements={symbol: anns} if anns else {},
            dragon_tiger={symbol: dt} if dt else {},
        )
        if sec is not None:
            c = sec["code"]
            ctx.sector_of[symbol], ctx.sector_name[c] = c, sec["name"]
            ctx.sector_pct[c], ctx.sector_rank[c] = float(sec["pct"]), float(sec["rank"])
        items = [it for s in td.TRIAGE_DETECTORS if (it := td.detect(s, ctx, symbol)) is not None]
        items.sort(key=lambda it: (td.SEVERITY_RANK[it.severity], -abs(it.day_pct or 0.0)))
        snap["events"] = [
            {"detector": i.detector, "headline": i.headline} for i in items[:EVENT_LIMIT]
        ]
    pct, reason = await _sentiment_percentile(db, as_of)
    if pct is None:
        miss["sentiment_percentile"] = reason or "no_market_sentiment_row"
    snap["sentiment_percentile"] = pct
    sec_d = snap["sector_flow_state"] if isinstance(snap["sector_flow_state"], dict) else None
    spec = bench_spec(symbol=symbol, bet_type=bet_type, sector=sec_d)
    snap["bench_spec"], snap["bench_basis_note"] = spec, bench_note(spec)
    return snap


# ── §S9.4 到期结果（单条 / 批量共用一套口径，查询数 ≤3） ─────────────────────
_SYMBOL_FACE_BATCH_SQL = text("""
WITH raw_req(id, symbol, start_date, end_date, inv_kind, threshold) AS (
  SELECT * FROM unnest(CAST(:ids AS bigint[]), CAST(:symbols AS text[]), CAST(:starts AS date[]),
    CAST(:ends AS date[]), CAST(:inv_kinds AS text[]), CAST(:thresholds AS double precision[]))
    AS t(id, symbol, start_date, end_date, inv_kind, threshold)
), req AS (
  SELECT r.*, s.id AS stock_id,
    s.symbol || CASE s.exchange WHEN 'Shanghai_Stocks' THEN '.SH'
      WHEN 'Shenzen_Stocks' THEN '.SZ' ELSE '.BJ' END AS ts_code
  FROM raw_req r LEFT JOIN stocks s ON s.symbol = r.symbol
)
SELECT req.id, w.window_low, w.window_high, e.close AS end_close, e.trade_date AS end_trade_date,
  CAST(NULL AS double precision) AS start_close, ft.first_touch, d.days_to,
  earn.window_ann_dates, earn.all_rows, unl.unlock_dates, unl.unlock_ratios, unl.unlock_all_rows
FROM req
LEFT JOIN LATERAL (
  SELECT min(q.low) AS window_low, max(q.high) AS window_high FROM daily_quotes q
  WHERE q.stock_id = req.stock_id AND q.trade_date > req.start_date AND q.trade_date <= req.end_date
) w ON true
LEFT JOIN LATERAL (
  SELECT q.close, q.trade_date FROM daily_quotes q
  WHERE q.stock_id=req.stock_id AND q.trade_date <= req.end_date ORDER BY q.trade_date DESC LIMIT 1
) e ON true
LEFT JOIN LATERAL (
  SELECT min(q.trade_date) AS first_touch FROM daily_quotes q
  WHERE q.stock_id = req.stock_id AND q.trade_date > req.start_date AND q.trade_date <= req.end_date
    AND ((req.inv_kind = 'price_below' AND q.low <= req.threshold)
      OR (req.inv_kind = 'price_above' AND q.high >= req.threshold))
) ft ON true
LEFT JOIN LATERAL (
  SELECT count(DISTINCT q.trade_date) AS days_to FROM daily_quotes q
  WHERE ft.first_touch IS NOT NULL AND q.stock_id = req.stock_id
    AND q.trade_date > req.start_date AND q.trade_date <= ft.first_touch
) d ON true
LEFT JOIN LATERAL (
  SELECT array_agg(DISTINCT f.ann_date ORDER BY f.ann_date) FILTER (
    WHERE f.ann_date > req.start_date AND f.ann_date <= req.end_date) AS window_ann_dates,
    count(*) AS all_rows FROM financial_report_versions f
  WHERE f.stock_id = req.stock_id AND f.ann_date IS NOT NULL
) earn ON true
LEFT JOIN LATERAL (
  SELECT array_agg(u.float_date ORDER BY u.float_date) FILTER (
    WHERE u.float_date > req.start_date AND u.float_date <= req.end_date) AS unlock_dates,
    array_agg(u.float_ratio ORDER BY u.float_date) FILTER (
    WHERE u.float_date > req.start_date AND u.float_date <= req.end_date) AS unlock_ratios,
    count(*) AS unlock_all_rows FROM (
    SELECT d.float_date, sum(d.float_ratio) AS float_ratio FROM (
      SELECT DISTINCT ON (sf.float_date, sf.holder_name, sf.share_type) sf.float_date,sf.float_ratio
      FROM share_floats sf
      WHERE sf.ts_code = req.ts_code AND sf.ann_date IS NOT NULL AND sf.ann_date <= req.end_date
      ORDER BY sf.float_date, sf.holder_name, sf.share_type, sf.ann_date DESC
    ) d GROUP BY d.float_date
  ) u
) unl ON true
""")

_INDEX_FACE_BATCH_SQL = text("""
WITH req(id, code, start_date, end_date) AS (
  SELECT * FROM unnest(CAST(:ids AS bigint[]), CAST(:codes AS text[]),
    CAST(:starts AS date[]), CAST(:ends AS date[])) AS t(id, code, start_date, end_date))
SELECT req.id, w.window_low, w.window_high, e.close AS end_close,
  e.trade_date AS end_trade_date, s.close AS start_close FROM req
LEFT JOIN LATERAL (SELECT min(i.low) AS window_low, max(i.high) AS window_high FROM index_dailies i
  WHERE i.ts_code = req.code AND i.trade_date > req.start_date AND i.trade_date <= req.end_date
) w ON true
LEFT JOIN LATERAL (SELECT i.close, i.trade_date FROM index_dailies i
  WHERE i.ts_code = req.code AND i.trade_date <= req.end_date ORDER BY i.trade_date DESC LIMIT 1
) e ON true
LEFT JOIN LATERAL (SELECT i.close FROM index_dailies i
  WHERE i.ts_code = req.code AND i.trade_date <= req.start_date ORDER BY i.trade_date DESC LIMIT 1
) s ON true
""")

_SECTOR_BENCH_BATCH_SQL = text("""
WITH req(id, l1_code, start_date, end_date) AS (
  SELECT * FROM unnest(CAST(:ids AS bigint[]), CAST(:codes AS text[]),
    CAST(:starts AS date[]), CAST(:ends AS date[])) AS t(id, l1_code, start_date, end_date))
SELECT req.id, b.bench_pct FROM req LEFT JOIN LATERAL (
  WITH ids AS (SELECT s.id FROM stocks s JOIN sw_industry_members m ON m.symbol = s.symbol
    JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3
    JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code
    JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code
    WHERE c1.industry_code = req.l1_code),
  start_px AS (SELECT DISTINCT ON (q.stock_id) q.stock_id, q.close FROM daily_quotes q
    JOIN ids ON ids.id = q.stock_id WHERE q.trade_date <= req.start_date
    ORDER BY q.stock_id, q.trade_date DESC),
  end_px AS (SELECT DISTINCT ON (q.stock_id) q.stock_id, q.close FROM daily_quotes q
    JOIN ids ON ids.id = q.stock_id WHERE q.trade_date <= req.end_date
    ORDER BY q.stock_id, q.trade_date DESC)
  SELECT avg((e.close / NULLIF(s.close, 0) - 1) * 100) AS bench_pct
  FROM start_px s JOIN end_px e USING (stock_id) WHERE s.close > 0
) b ON true
""")


@dataclass(frozen=True)
class _Plan:
    entry: DecisionJournalEntry
    start_date: date
    start_price: float | None
    kind: str
    threshold: float | None
    sector_code: str | None
    bet_type: str
    bench_kind: str
    bench_fallback: bool
    observable: bool


def _plan(entry: DecisionJournalEntry) -> _Plan:
    snap: dict[str, Any] = entry.snapshot or {}
    start_date = (
        _as_date(snap.get("quote_as_of"))
        or _as_date(snap.get("as_of"))
        or (entry.created_at.date() if entry.created_at else entry.due_on)
    )
    inv: dict[str, Any] = entry.invalidation or {}
    kind, threshold = str(inv.get("kind") or ""), None
    if kind in {"price_below", "price_above"} and inv.get("value") is not None:
        try:
            threshold = float(inv["value"])
        except (TypeError, ValueError):
            pass
    sec, sp = snap.get("sector_flow_state"), snap.get("bench_spec")
    code = sec.get("code") if isinstance(sec, dict) else None
    spec: dict[str, Any] = sp if isinstance(sp, dict) else {}
    bt = str(spec.get("bet_type") or getattr(entry, "bet_type", None) or "direction")
    bt = bt if bt in BET_TYPES else "direction"
    sk, sf = spec.get("kind"), spec.get("fallback")
    bk = (
        str(sk)
        if sk in (BENCH_KIND_HS300, BENCH_KIND_INDUSTRY)
        else (BENCH_KIND_INDUSTRY if bt == "relative" else BENCH_KIND_HS300)
    )
    px = None if snap.get("price") is None else float(snap["price"])
    fb = sf if isinstance(sf, bool) else (bt == "relative" and code is None)
    return _Plan(
        entry,
        start_date,
        px,
        kind,
        threshold,
        str(code) if code else None,
        bt,
        bk,
        fb,
        invalidation_observable(inv),
    )


_FACE_KEYS = tuple(
    "window_low window_high end_close end_trade_date start_close first_touch days_to "
    "window_ann_dates all_rows unlock_dates unlock_ratios unlock_all_rows".split()
)
_FACE_INT_KEYS = {"all_rows", "unlock_all_rows"}


def _face_from_row(row: Any) -> dict[str, Any]:
    out: dict[str, Any] = {k: (0 if k in _FACE_INT_KEYS else None) for k in _FACE_KEYS}
    if row is not None:
        for i, k in enumerate(_FACE_KEYS, 1):
            if i < len(row):
                out[k] = int(row[i] or 0) if k in _FACE_INT_KEYS else row[i]
    return out


async def _batch_query(
    db: AsyncSession, sql: Any, plans: Sequence[_Plan], **extra: Any
) -> list[Any]:
    if not plans:
        return []
    params = {
        "ids": [int(p.entry.id) for p in plans],
        "starts": [p.start_date for p in plans],
        "ends": [p.entry.due_on for p in plans],
        **extra,
    }
    return list((await db.execute(sql, params)).all())


@dataclass(frozen=True)
class _Bench:
    pct: float | None
    reason: str | None
    fallback: bool
    note: str


def _path_metrics(
    plan: _Plan, face: dict[str, Any], *, market_level: bool
) -> tuple[dict[str, Any], dict[str, str]]:
    vals: dict[str, Any] = {
        "mae_pct": None,
        "first_touch_invalidation": None,
        "touched_then_reversed": False,
        "days_to_invalidation": None,
    }
    if market_level:
        return vals, {"mae_pct": "market_level_no_symbol"}
    miss: dict[str, str] = {}
    if plan.start_price is None:
        miss["mae_pct"] = "snapshot_price_missing"
    elif face.get("window_low") is None:
        miss["mae_pct"] = "no_quote_window"
    else:
        vals["mae_pct"] = round(
            min(0.0, (float(face["window_low"]) / plan.start_price - 1.0) * 100.0), 4
        )
    if plan.kind in {"price_below", "price_above"}:
        if plan.threshold is None:
            miss["first_touch_invalidation"] = "invalidation_value_missing"
        elif (ft := face.get("first_touch")) is not None:
            vals["first_touch_invalidation"] = ft.isoformat() if isinstance(ft, date) else str(ft)
            if face.get("days_to") is not None:
                vals["days_to_invalidation"] = int(face["days_to"])
    return vals, miss


def _window_event(
    face: dict[str, Any], mkt: bool, key: str, count_k: str, no_row_err: str
) -> tuple[dict[str, Any], dict[str, str]]:
    vals: dict[str, Any] = {f"{key}_in_window": None, f"{key}_note": ""}
    if mkt:
        return vals, {key: "market_level_no_symbol"}
    if int(face.get(count_k) or 0) == 0:
        return vals, {key: no_row_err}
    if key == "earnings":
        days = sorted({d for x in (face.get("window_ann_dates") or []) if (d := _as_date(x))})
        vals["earnings_in_window"] = bool(days)
        if days:
            dstr = "、".join(d.strftime("%m-%d") for d in days)
            vals["earnings_note"] = EARNINGS_IN_WINDOW_NOTE.format(n=len(days), days=dstr)
    else:
        big = [
            (d, float(r))
            for raw, r in zip(face.get("unlock_dates") or [], face.get("unlock_ratios") or [])
            if (d := _as_date(raw)) and r is not None and float(r) >= UNLOCK_RISK_RATIO
        ]
        vals["unlock_in_window"] = bool(big)
        if big:
            dstr = "；".join(f"{d:%m-%d}，占总股本 {r:.1f}%" for d, r in big)
            vals["unlock_note"] = UNLOCK_IN_WINDOW_NOTE.format(n=len(big), days=dstr)
    return vals, {}


def _assemble(
    plan: _Plan, face: dict[str, Any], *, bench: _Bench, market_level: bool, as_of: date | None
) -> dict[str, Any]:
    entry = plan.entry
    missing: dict[str, str] = {}
    res: dict[str, Any] = {
        "due_on": entry.due_on.isoformat(),
        "price_as_of": (face.get("end_trade_date") or entry.due_on).isoformat(),
        **dict.fromkeys(
            "outcome_pct bench_pct excess_pct "
            "net_outcome_pct net_excess_pct invalidation_hit".split()
        ),
        "bench_basis_note": bench.note,
        "bench_fallback": bench.fallback,
        "invalidation_observable": plan.observable,
        "missing_reason": missing,
    }
    if market_level:
        if bench.pct is None:
            missing["outcome_pct"] = missing["bench_pct"] = (
                bench.reason or "index_bench_unavailable"
            )
        else:
            res["outcome_pct"] = res["bench_pct"] = bench.pct
    else:
        ec = face.get("end_close")
        if plan.start_price is None:
            missing["outcome_pct"] = "snapshot_price_missing"
        elif ec is None:
            missing["outcome_pct"] = "no_close_on_or_before_due_on"
        elif (pct := _pct(float(ec), plan.start_price)) is None:
            missing["outcome_pct"] = "start_price_is_zero"
        else:
            res["outcome_pct"] = pct
        if bench.pct is None:
            missing["bench_pct"] = bench.reason or "bench_unavailable"
        else:
            res["bench_pct"] = bench.pct

    if plan.kind == "date_only":
        res["invalidation_hit"] = (as_of or today_sh()) >= entry.due_on
    elif plan.kind in {"price_below", "price_above"}:
        if plan.threshold is None:
            missing["invalidation_hit"] = "invalidation_value_missing"
        elif face.get("window_low") is None or face.get("window_high") is None:
            missing["invalidation_hit"] = "no_quote_window"
        else:
            v = float(face["window_low" if plan.kind == "price_below" else "window_high"])
            res["invalidation_hit"] = (
                v <= plan.threshold if plan.kind == "price_below" else v >= plan.threshold
            )
    else:
        missing["invalidation_hit"] = "invalidation_kind_unknown"

    for vals, miss in (
        _path_metrics(plan, face, market_level=market_level),
        _window_event(face, market_level, "earnings", "all_rows", "no_financial_reports"),
        _window_event(face, market_level, "unlock", "unlock_all_rows", "no_share_float_rows"),
    ):
        res.update(vals)
        missing.update(miss)

    gross, bp = res["outcome_pct"], res["bench_pct"]
    if gross is not None:
        res["net_outcome_pct"] = round(gross - COST_ROUND_TRIP_PCT, 4)
        if bp is not None:
            res["excess_pct"] = round(gross - bp, 4)
            res["net_excess_pct"] = round(res["net_outcome_pct"] - bp, 4)
        else:
            missing["net_excess_pct"] = missing.get("bench_pct") or "net_excess_unavailable"
    else:
        missing["net_outcome_pct"] = missing.get("outcome_pct") or "outcome_pct_unavailable"
        missing["net_excess_pct"] = missing["net_outcome_pct"]
    if res["first_touch_invalidation"] is not None and res["net_outcome_pct"] is not None:
        res["touched_then_reversed"] = res["net_outcome_pct"] > 0
    return res


async def evaluate_entries(
    db: AsyncSession, entries: Sequence[DecisionJournalEntry], *, as_of: date | None = None
) -> dict[int, dict[str, Any]]:
    """批量算到期结果（查询数 ≤3，与条目数无关）。"""
    plans = [_plan(e) for e in entries]
    if not plans:
        return {}
    sym_p, mkt_p = [p for p in plans if p.entry.symbol], [p for p in plans if not p.entry.symbol]
    ind_p = [p for p in sym_p if p.bench_kind == BENCH_KIND_INDUSTRY and p.sector_code]
    ind_ids, px = {int(p.entry.id) for p in ind_p}, {"price_below", "price_above"}
    sym_rows = await _batch_query(
        db,
        _SYMBOL_FACE_BATCH_SQL,
        sym_p,
        symbols=[str(p.entry.symbol) for p in sym_p],
        inv_kinds=[p.kind if p.kind in px else None for p in sym_p],
        thresholds=[p.threshold if p.kind in px else None for p in sym_p],
    )
    faces = {int(r[0]): _face_from_row(r) for r in sym_rows}
    sec_rows = await _batch_query(
        db, _SECTOR_BENCH_BATCH_SQL, ind_p, codes=[str(p.sector_code) for p in ind_p]
    )
    sec_b = {int(r[0]): (None if r[1] is None else round(float(r[1]), 4)) for r in sec_rows}
    idx_p = [
        *mkt_p,
        *(p for p in sym_p if int(p.entry.id) not in ind_ids),
        *(p for p in ind_p if sec_b.get(int(p.entry.id)) is None),
    ]
    idx_rows = await _batch_query(
        db, _INDEX_FACE_BATCH_SQL, idx_p, codes=[HS300_TS_CODE] * len(idx_p)
    )
    idx_f = {int(r[0]): _face_from_row(r) for r in idx_rows}

    def _ib(f: dict[str, Any], fb: bool) -> _Bench:
        sc, ec = f.get("start_close"), f.get("end_close")
        pct = None if sc is None or ec is None else _pct(float(ec), float(sc))
        err = None if pct is not None else "index_bench_unavailable"
        return _Bench(pct, err, fb, BENCH_NOTE_FALLBACK if fb else BENCH_NOTE_HS300)

    out: dict[int, dict[str, Any]] = {}
    for p in plans:
        eid, is_mkt = int(p.entry.id), not p.entry.symbol
        if is_mkt:
            face = idx_f.get(eid) or _face_from_row(None)
            bench = _ib(face, p.bench_fallback)
        else:
            face = faces.get(eid) or _face_from_row(None)
            if p.bench_kind == BENCH_KIND_INDUSTRY and sec_b.get(eid) is not None:
                bench = _Bench(sec_b[eid], None, False, BENCH_NOTE_INDUSTRY)
            else:
                fb = p.bench_kind == BENCH_KIND_INDUSTRY or p.bench_fallback
                bench = _ib(idx_f.get(eid) or _face_from_row(None), fb)
        out[eid] = _assemble(p, face, bench=bench, market_level=is_mkt, as_of=as_of)
    return out


async def evaluate_entry(
    db: AsyncSession, entry: DecisionJournalEntry, *, as_of: date | None = None
) -> dict[str, Any]:
    return (await evaluate_entries(db, [entry], as_of=as_of))[int(entry.id)]


# ── 创建 / 读取 / 复盘 / 统计 / 导出 ────────────────────────────────────────
def snapshot_line(snapshot: dict[str, Any] | None) -> str:
    snap = snapshot or {}
    parts: list[str] = []
    if snap.get("price") is not None:
        parts.append(f"价格 {float(snap['price']):.2f} 元")
    if snap.get("pct_chg") is not None:
        parts.append(f"当日 {float(snap['pct_chg']):+.2f}%")
    if snap.get("sentiment_percentile") is not None:
        parts.append(f"情绪分位 {round(float(snap['sentiment_percentile']))}")
    if events := (snap.get("events") or []):
        parts.append(f"当日事件 {len(events)} 条")
    return " · ".join(parts) if parts else "创建时没有取到快照"


def _entry_review_stmt(uid: uuid.UUID) -> Any:
    e, r = DecisionJournalEntry, DecisionJournalReview
    return select(e, r).outerjoin(r, r.entry_id == e.id).where(e.user_id == uid)


def _to_row(e: DecisionJournalEntry, r: DecisionJournalReview | None, today: date) -> JournalRow:
    return JournalRow(e, r, entry_status(e, r is not None, today))


_CREATE_FIELDS = set("symbol kind bet_type position_size confidence thesis horizon_days".split())


async def create_entry(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    payload: JournalEntryCreate,
    *,
    now: datetime | None = None,
) -> DecisionJournalEntry:
    uid, created_at = _to_uuid(user_id), now or datetime.now(_SH)
    as_of = created_at.date()
    snap = await build_snapshot(db, symbol=payload.symbol, as_of=as_of, bet_type=payload.bet_type)
    try:
        snap["peer_history"] = await peer_history.peer_history(
            db, uid, snapshot=snap, symbol=payload.symbol, computed_at=created_at
        )
    except Exception:  # noqa: BLE001
        snap["peer_history"] = peer_history.failure()
    entry = DecisionJournalEntry(
        user_id=uid,
        **payload.model_dump(include=_CREATE_FIELDS),
        invalidation=payload.invalidation.to_json(),
        snapshot=snap,
        created_at=created_at,
        due_on=as_of + timedelta(days=payload.horizon_days),
    )
    db.add(entry)
    await db.flush()
    return entry


async def list_entries(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    *,
    status: str | None = None,
    today: date | None = None,
) -> list[JournalRow]:
    today = today or today_sh()
    e, r = DecisionJournalEntry, DecisionJournalReview
    stmt = _entry_review_stmt(_to_uuid(user_id))
    conds: dict[str, tuple[Any, ...]] = {
        "reviewed": (r.id.is_not(None),),
        "due": (r.id.is_(None), e.due_on <= today),
        "open": (r.id.is_(None), e.due_on > today),
    }
    if status is not None:
        if status not in conds:
            raise ValueError(f"未知 status：{status}（只接受 {list(STATUSES)}）")
        stmt = stmt.where(*conds[status])
    stmt = stmt.order_by(e.created_at.desc(), e.id.desc()).limit(LIST_LIMIT)
    return [_to_row(en, rv, today) for en, rv in (await db.execute(stmt)).all()]


async def _user_agg(db: AsyncSession, user_id: uuid.UUID | str, *cols: Any) -> Any:
    e, r = DecisionJournalEntry, DecisionJournalReview
    stmt = (
        select(*cols)
        .select_from(e)
        .outerjoin(r, r.entry_id == e.id)
        .where(e.user_id == _to_uuid(user_id))
    )
    return (await db.execute(stmt)).one()


async def status_counts(
    db: AsyncSession, user_id: uuid.UUID | str, *, today: date | None = None
) -> dict[str, int]:
    today = today or today_sh()
    e, r = DecisionJournalEntry, DecisionJournalReview
    row = await _user_agg(
        db,
        user_id,
        func.count(e.id),
        func.count(r.id),
        func.count(e.id).filter(r.id.is_(None), e.due_on <= today),
        func.count(e.id).filter(r.id.is_(None), e.due_on > today),
    )
    total, rev, due, opn = (int(v or 0) for v in row)
    return {"total": total, "open": opn, "due": due, "reviewed": rev}


async def summary(
    db: AsyncSession, user_id: uuid.UUID | str, *, today: date | None = None
) -> dict[str, int]:
    today, e, r = today or today_sh(), DecisionJournalEntry, DecisionJournalReview
    due_inv = func.coalesce(
        func.json_agg(e.invalidation).filter(r.id.is_(None), e.due_on <= today), text("'[]'::json")
    )
    row = await _user_agg(
        db,
        user_id,
        func.count(e.id).filter(r.id.is_(None), e.due_on > today),
        func.count(r.id),
        due_inv,
    )
    raw = row[2]
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = []
    due_n = sum(1 for v in (raw if isinstance(raw, list) else []) if invalidation_observable(v))
    return {"open": int(row[0] or 0), "due": due_n, "reviewed": int(row[1] or 0)}


async def get_entry(
    db: AsyncSession, user_id: uuid.UUID | str, entry_id: int, *, today: date | None = None
) -> JournalRow:
    row = (
        await db.execute(
            _entry_review_stmt(_to_uuid(user_id)).where(DecisionJournalEntry.id == entry_id)
        )
    ).first()
    if row is None:
        raise EntryNotFound(f"决策日志条目不存在：{entry_id}")
    return _to_row(row[0], row[1], today or today_sh())


async def review_entry(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    entry_id: int,
    *,
    verdict: str,
    note: str | None = None,
    now: datetime | None = None,
) -> DecisionJournalReview:
    if verdict not in VERDICTS:
        raise ValueError(f"verdict 越界：{verdict}（只接受 {list(VERDICTS)}）")
    ts = now or datetime.now(_SH)
    row = await get_entry(db, user_id, entry_id, today=ts.date())
    if row.review is not None:
        raise AlreadyReviewed(f"条目 {entry_id} 已复盘，不可再评")
    if not reviewable(row.entry):
        ks = " / ".join(OBSERVABLE_INVALIDATION_KINDS)
        raise NotReviewable(f"条目 {entry_id} 不可复盘：失效条件不可观测（需为 {ks}）。")
    if ts.date() < row.entry.due_on:
        raise NotDueYet(f"条目 {entry_id} 尚未到期（due_on={row.entry.due_on}）")
    ev = await evaluate_entry(db, row.entry, as_of=ts.date())
    outcome, bench, hit = ev["outcome_pct"], ev["bench_pct"], ev["invalidation_hit"]
    if outcome is None or bench is None or hit is None:
        raise EvaluationNotReady(f"自动结果未就绪（缺行情/基准）：{ev['missing_reason']}")
    rev = DecisionJournalReview(
        entry_id=row.entry.id,
        outcome_pct=outcome,
        bench_pct=bench,
        excess_pct=round(outcome - bench, 4),
        invalidation_hit=bool(hit),
        verdict=verdict,
        note=note,
        reviewed_at=ts,
    )
    db.add(rev)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise AlreadyReviewed(f"条目 {entry_id} 已复盘，不可再评") from exc
    return rev


async def stats(db: AsyncSession, user_id: uuid.UUID | str) -> dict[str, Any]:
    """统计（两条聚合查询，spec §S9.4/§S9.7/契约 §2）。"""
    uid, cost = _to_uuid(user_id), Decimal(str(COST_ROUND_TRIP_PCT))
    e, r = DecisionJournalEntry, DecisionJournalReview

    def _flt(agg: Any, *conds: Any, lb: str) -> Any:
        return agg.filter(*conds).label(lb)

    ce, cr, sx, cx = (
        func.count(e.id),
        func.count(r.id),
        func.sum(r.excess_pct),
        func.count(r.excess_pct),
    )
    cons_cond = or_(
        r.verdict.in_(CONSISTENCY_ALWAYS_VERDICTS),
        and_(r.verdict.in_(CONSISTENCY_NEGATIVE_VERDICTS), r.excess_pct < cost),
        and_(r.verdict.in_(CONSISTENCY_POSITIVE_VERDICTS), r.excess_pct > cost),
    )
    cols = [
        ce.label("n"),
        cr.label("reviewed_n"),
        *(_flt(ce, e.kind == k, lb=f"k_{k}") for k in ENTRY_KINDS),
        *(_flt(ce, e.position_size == s, lb=f"sz_{s}") for s in POSITION_SIZES),
        *(_flt(cr, r.verdict == v, lb=f"v_{v}") for v in VERDICTS),
        *(_flt(cr, e.confidence == c, lb=f"c_{c}_n") for c in CONFIDENCE_VALUES),
        *(
            _flt(cr, e.confidence == c, r.excess_pct > cost, lb=f"c_{c}_h")
            for c in CONFIDENCE_VALUES
        ),
        _flt(cr, e.kind != "pass", lb="win_d"),
        _flt(cr, e.kind != "pass", r.excess_pct > cost, lb="win_n"),
        *(
            _flt(sx, e.position_size == s, e.kind != "pass", lb=f"s_{s}_sum")
            for s in POSITION_SIZES
        ),
        *(_flt(cx, e.position_size == s, e.kind != "pass", lb=f"s_{s}_n") for s in POSITION_SIZES),
        _flt(cr, r.excess_pct.is_not(None), lb="cons_n"),
        _flt(cr, cons_cond, lb="cons_ok"),
    ]
    m = (await _user_agg(db, uid, *cols))._mapping
    n, rev_total = int(m["n"] or 0), int(m["reviewed_n"] or 0)
    by_kind = {k: int(m[f"k_{k}"] or 0) for k in ENTRY_KINDS}
    by_size = {s: int(m[f"sz_{s}"] or 0) for s in POSITION_SIZES}
    counts = {v: int(m[f"v_{v}"] or 0) for v in VERDICTS}
    w_sum = w_n = 0.0
    for s in POSITION_SIZES:
        w, ex_s, sn = SIZE_WEIGHTS[s], m[f"s_{s}_sum"], int(m[f"s_{s}_n"] or 0)
        if w and sn > 0 and ex_s is not None:
            w_sum += w * float(ex_s)
            w_n += w * sn
    med_col = func.percentile_cont(0.5).within_group(r.excess_pct)
    grp_stmt = (
        select(e.kind, cr, med_col, sx)
        .join(e, e.id == r.entry_id)
        .where(e.user_id == uid)
        .group_by(e.kind)
    )
    by_kind_med: dict[str, dict[str, Any]] = {
        k: {"count": 0, "median_net_excess_pct": None} for k in ENTRY_KINDS
    }
    rev_n, rev_sum = 0, 0.0
    for kind, cnt, med, krs in (await db.execute(grp_stmt)).all():
        key, g_n = str(kind), int(cnt or 0)
        if key in by_kind_med:
            by_kind_med[key]["count"] = g_n
            if med is not None:
                by_kind_med[key]["median_net_excess_pct"] = round(
                    float(med) - COST_ROUND_TRIP_PCT, 4
                )
        if key != "pass":
            rev_n += g_n
            rev_sum += float(krs) if krs is not None else 0.0

    cal, cal_note = calibration_summary(
        {c: (int(m[f"c_{c}_n"] or 0), int(m[f"c_{c}_h"] or 0)) for c in CONFIDENCE_VALUES}
    )
    share_ok, gross_avg = rev_total >= MIN_REVIEWED_FOR_SHARE, (rev_sum / rev_n if rev_n else None)
    return {
        "n": n,
        "reviewed_n": rev_total,
        "pending_n": n - rev_total,
        "by_verdict": dict(counts),
        "by_attribution": dict(counts),
        "avg_excess_pct": None if gross_avg is None else round(gross_avg, 4),
        "avg_net_excess_pct": None
        if gross_avg is None
        else round(gross_avg - COST_ROUND_TRIP_PCT, 4),
        "discipline_break_share": round(counts["discipline_break"] / rev_total, 4)
        if share_ok
        else None,
        "min_reviewed_for_share": MIN_REVIEWED_FOR_SHARE,
        "sample_sufficient": share_ok,
        "by_kind": by_kind,
        "by_kind_median": by_kind_med,
        "by_size": by_size,
        "avg_weighted_excess_pct": None if w_n == 0.0 else round(w_sum / w_n, 4),
        "calibration": cal,
        "calibration_note": cal_note,
        "share_ci": {
            "discipline_break": wilson_interval(counts["discipline_break"], rev_total),
            "win": wilson_interval(int(m["win_n"] or 0), int(m["win_d"] or 0)),
        },
        "consistency": consistency_summary(int(m["cons_ok"] or 0), int(m["cons_n"] or 0)),
        "net_cost_bps": COST_ROUND_TRIP_BPS,
        "multiple_comparison_note": MULTIPLE_COMPARISON_NOTE,
        "exclusion_note": EXCLUSION_NOTE,
        "export_hint": EXPORT_HINT,
    }


async def export_rows(db: AsyncSession, user_id: uuid.UUID | str) -> list[JournalRow]:
    today, e = today_sh(), DecisionJournalEntry
    stmt = _entry_review_stmt(_to_uuid(user_id)).order_by(e.created_at.asc(), e.id.asc())
    return [_to_row(en, rv, today) for en, rv in (await db.execute(stmt)).all()]


def export_entry(row: JournalRow) -> dict[str, Any]:
    e, r = row.entry, row.review
    rev = (
        None
        if r is None
        else {
            "id": int(r.id),
            "entry_id": int(r.entry_id),
            "reviewed_at": r.reviewed_at.isoformat(),
            **{k: float(getattr(r, k)) for k in ("outcome_pct", "bench_pct", "excess_pct")},
            "net_excess_pct": round(float(r.excess_pct) - COST_ROUND_TRIP_PCT, 4),
            "invalidation_hit": bool(r.invalidation_hit),
            "verdict": r.verdict,
            "note": r.note,
        }
    )
    return {
        "id": int(e.id),
        **{k: getattr(e, k) for k in ("symbol", "kind", "confidence", "thesis", "horizon_days")},
        "bet_type": e.bet_type or "direction",
        "position_size": e.position_size or "none",
        "invalidation": e.invalidation or {},
        "created_at": e.created_at.isoformat(),
        "due_on": e.due_on.isoformat(),
        "status": row.status,
        "snapshot": e.snapshot or {},
        "review": rev,
    }


def export_json(rows: Sequence[JournalRow], *, now: datetime | None = None) -> str:
    payload = {
        "format": "decision_journal.export.v1",
        "exported_at": (now or datetime.now(_SH)).isoformat(),
        "count": len(rows),
        "entries": [export_entry(row) for row in rows],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def export_csv(rows: Sequence[JournalRow]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(EXPORT_CSV_COLUMNS)
    base_k = ("id", "symbol", "kind", "bet_type", "position_size", "confidence", "thesis")
    tail_k = ("horizon_days", "created_at", "due_on", "status")
    num_k = ("outcome_pct", "bench_pct", "excess_pct", "net_excess_pct")
    for row in rows:
        it = export_entry(row)
        rev = it["review"] or {}
        w.writerow(
            [
                *("" if it[k] is None else str(it[k]) for k in base_k),
                json.dumps(it["invalidation"], ensure_ascii=False, sort_keys=True),
                *(str(it[k]) for k in tail_k),
                *("" if rev.get(k) is None else f"{float(rev[k]):.4f}" for k in num_k),
                str(rev.get("verdict") or ""),
            ]
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")
