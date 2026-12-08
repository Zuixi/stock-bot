"""声明式数据质量期望（P5 · 11 条 SQL 断言）。"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, Literal, cast
from uuid import uuid4

from sqlalchemy import select, text

from app.models.data_quality import DataQualityRun
from app.services.universe_ingest import AnyDict, OptDate, Sess, iso, to_float

logger = logging.getLogger(__name__)
Compare = Literal["gte", "lte", "eq"]
Severity = Literal["block", "warn"]
Status = Literal["pass", "warn", "fail", "error"]


@dataclass(frozen=True)
class Expectation:
    key: str
    domain: str
    severity: Severity
    compare: Compare
    description: str
    sql: str
    requires_domain: str | None = None


@dataclass(frozen=True)
class ExpectationResult:
    key: str
    domain: str
    severity: Severity
    status: Status
    observed: float | None
    threshold: float | None
    business_date: OptDate
    description: str
    detail: str | None = None

    def as_dict(self) -> AnyDict:
        return {**asdict(self), "business_date": iso(self.business_date)}


def _c(tbl: str, where: str, thr: str = "0::numeric") -> str:
    return f"SELECT count(*)::numeric AS observed, {thr} AS threshold FROM {tbl} WHERE {where}"


_D, _C90 = "trade_date = :day", "0.9 * (SELECT count(*) FROM stocks)::numeric"
_QC = "(SELECT count(*) AS cnt FROM daily_quotes WHERE trade_date = :day)"
_SQLS = (
    _c("daily_quotes", _D, _C90),
    "SELECT (count(pct_chg)::numeric / NULLIF(count(*), 0)) AS observed, "
    f"0.99::numeric AS threshold FROM daily_quotes WHERE {_D}",
    _c("daily_quotes", f"{_D} AND (high < low OR close <= 0)"),
    "SELECT (count(*) FILTER (WHERE pre_close > 0 AND pct_chg IS NOT NULL "
    "AND abs((close / pre_close - 1) * 100 - pct_chg) > 0.05)::numeric / NULLIF(count(*), 0)) "
    f"AS observed, 0.001::numeric AS threshold FROM daily_quotes WHERE {_D}",
    _c("daily_quotes", f"{_D} AND (pct_chg < -44 OR pct_chg > 44)"),
    _c("stock_price_limits", _D, _C90),
    "SELECT s.zt_count::numeric AS observed, q.cnt::numeric AS threshold "
    f"FROM market_sentiment_daily s CROSS JOIN {_QC} q WHERE s.{_D}",
    _c("market_sentiment_daily", f"{_D} AND (broken_rate < 0 OR broken_rate > 1)"),
    _c("sw_industry_classes", "level = 1", "31::numeric"),
    _c("sector_moneyflow_snapshots", f"{_D} AND capture_kind = 'eod_full'", "1::numeric"),
    "SELECT (COALESCE(b.total, 0) - COALESCE(q.cnt, 0))::numeric AS observed, "
    "0::numeric AS threshold FROM (SELECT up_count + down_count + flat_count AS total "
    f"FROM market_breadth_daily WHERE {_D}) b CROSS JOIN {_QC} q",
)
_META = (
    "dq.daily_quotes.rows_ratio|daily_quotes|block|gte|日线行数 ≥ 90% 在市标的数|",
    "dq.daily_quotes.pct_chg_nonnull|daily_quotes|block|gte|pct_chg 非空率 ≥ 99%|",
    "dq.daily_quotes.ohlc_sane|daily_quotes|block|lte|high ≥ low 且 close > 0（违规行数 = 0）|",
    "dq.daily_quotes.price_identity|daily_quotes|block|lte|"
    "close / pre_close 与 pct_chg 的算术恒等式（违规率 ≤ 0.1%）|",
    "dq.daily_quotes.pct_chg_bounds|daily_quotes|warn|lte|"
    "pct_chg 超出 ±44%（违规行数 = 0；停牌/新股/ST 允许 warn）|",
    "dq.price_limits.coverage|price_limits|block|gte|涨跌停价行数 ≥ 90% 在市标的数|",
    "dq.sentiment.zt_le_total|sentiment|block|lte|涨停家数 ≤ 当日行情行数（不可能有更多涨停）|",
    "dq.sentiment.broken_rate_range|sentiment|block|lte|炸板率 ∈ [0,1]（越界行数 = 0）|",
    "dq.sw.level1_count|sw_industry|warn|eq|申万一级行业数 = 31|",
    "dq.sector_moneyflow.eod_full_present|sector_moneyflow|block|gte|"
    "当日存在收盘全量板块快照（eod_full 行数 ≥ 1）|sector_moneyflow",
    "dq.market_breadth.partition_invariant|market_breadth|warn|eq|"
    "广度表 up+down+flat 与当日行情行数的差 = 0|market_breadth",
)
EXPECTATIONS: tuple[Expectation, ...] = tuple(
    Expectation(k, d, cast(Severity, sev), cast(Compare, cmp), desc, sql, req or None)
    for meta, sql in zip(_META, _SQLS, strict=True)
    for k, d, sev, cmp, desc, req in (meta.split("|"),)
)


def _status_for(e: Expectation, obs: float | None, thr: float | None) -> Status:
    bad: Status = "fail" if e.severity == "block" else "warn"
    if obs is None or thr is None:
        return bad
    ok = obs >= thr if e.compare == "gte" else (obs <= thr if e.compare == "lte" else obs == thr)
    return "pass" if ok else bad


async def evaluate(
    db: Sess, *, day: date, only: Sequence[str] | None = None
) -> list[ExpectationResult]:
    wanted, out = (set(only) if only is not None else None), []
    for e in EXPECTATIONS:
        if wanted is not None and e.key not in wanted:
            continue
        try:
            row = (await db.execute(text(e.sql), {"day": day})).first()
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            err = f"{type(exc).__name__}: {exc}"
            er = ExpectationResult(
                e.key, e.domain, e.severity, "error", None, None, day, e.description, err
            )
            out.append(er)
            continue
        obs, thr = (to_float(row[0]), to_float(row[1])) if row is not None else (None, None)
        st, det = _status_for(e, obs, thr), (None if row is not None else "no_row")
        out.append(
            ExpectationResult(e.key, e.domain, e.severity, st, obs, thr, day, e.description, det)
        )
    return out


async def persist(
    db: Sess, results: Sequence[ExpectationResult], *, run_id: Any | None = None
) -> Any:
    run, rows = run_id or uuid4(), []
    for r in results:
        k1: AnyDict = {"run_id": run, "expectation_key": r.key, "domain": r.domain}
        k2: AnyDict = {"business_date": r.business_date, "severity": r.severity, "status": r.status}
        det = {"description": r.description, "detail": r.detail}
        rows.append(
            DataQualityRun(**k1, **k2, observed=r.observed, threshold=r.threshold, detail=det)
        )
    db.add_all(rows)
    await db.commit()
    return run


async def run_for_day(db: Sess, *, day: date) -> list[ExpectationResult]:
    res = await evaluate(db, day=day)
    if failed := [r.key for r in res if r.status in ("fail", "error")]:
        logger.warning(f"DATA QUALITY day={day} failed={failed}")
    else:
        logger.info(f"DATA QUALITY day={day} all expectations pass")
    await persist(db, res)
    return res


async def latest_for_day(db: Sess, *, day: date) -> list[ExpectationResult]:
    dq = DataQualityRun
    q = (
        select(dq)
        .where(dq.business_date == day)
        .order_by(dq.id.desc())
        .limit(len(EXPECTATIONS) * 4)
    )
    seen, out = set[str](), []
    for r in (await db.execute(q)).scalars().all():
        if r.expectation_key not in seen:
            seen.add(r.expectation_key)
            d = r.detail or {}
            sev, st = cast(Severity, r.severity), cast(Status, r.status)
            obs, thr = to_float(r.observed), to_float(r.threshold)
            desc, det = str(d.get("description", "")), d.get("detail")
            er = ExpectationResult(
                r.expectation_key, r.domain, sev, st, obs, thr, r.business_date, desc, det
            )
            out.append(er)
    return out


def has_blocking_failure(results: Sequence[ExpectationResult]) -> bool:
    return any(r.severity == "block" and r.status in ("fail", "error") for r in results)
