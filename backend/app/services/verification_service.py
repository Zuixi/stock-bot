"""独立跨源抽样校验（东财 push2his vs 本地 daily_quotes，只读不写业务表）。"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any
from uuid import uuid4

from sqlalchemy import text

from app.core.providers import eastmoney_client as emc
from app.models.data_quality import DataQualityRun
from app.services.universe_ingest import AnyDict, OptDate, Sess, iso, to_float

logger = logging.getLogger(__name__)
SOURCE, EXPECTATION_KEY, DEFAULT_SAMPLE = (
    "eastmoney_push2his",
    "verify.daily_quotes.independent",
    12,
)
PRICE_TOLERANCE, PCT_TOLERANCE, PASS_RATIO, WARN_RATIO = 0.005, 0.3, 0.95, 0.85
_SECID_PREFIX = {"Shanghai_Stocks": "1", "Shenzen_Stocks": "0"}
_SAMPLE_SQL = text(
    "SELECT s.symbol, s.exchange, q.close, q.pct_chg FROM daily_quotes q "
    "JOIN stocks s ON s.id = q.stock_id WHERE q.trade_date = :day AND q.close > 0 "
    "AND s.exchange IN ('Shanghai_Stocks', 'Shenzen_Stocks') AND s.symbol ~ '^(60|00|30|68)' "
    "ORDER BY md5(s.symbol) LIMIT :lim"
)
_LATEST_SQL = text(
    "SELECT business_date, status, observed, threshold, detail, checked_at "
    "FROM data_quality_runs WHERE expectation_key = :key "
    "AND (CAST(:day AS date) IS NULL OR business_date = CAST(:day AS date)) "
    "ORDER BY checked_at DESC LIMIT 1"
)


@dataclass
class Comparison:
    symbol: str
    local_close: float | None = None
    remote_close: float | None = None
    local_pct: float | None = None
    remote_pct: float | None = None
    matched: bool = False
    reason: str | None = None


@dataclass
class VerificationResult:
    day: date
    status: str
    checked: int
    matched: int
    ratio: float
    comparisons: list[Comparison] = field(default_factory=list)
    source_error: str | None = None

    @property
    def detail(self) -> AnyDict:
        mm = [
            {k: v for k, v in asdict(c).items() if k != "matched"}
            for c in self.comparisons
            if not c.matched
        ]
        d1 = {
            "source": SOURCE,
            "sample_size": self.checked,
            "matched": self.matched,
            "ratio": self.ratio,
        }
        return {**d1, "source_error": self.source_error, "mismatches": mm}


def compare_row(
    *,
    symbol: str,
    local_close: float | None,
    local_pct: float | None,
    remote_close: float | None,
    remote_pct: float | None,
) -> Comparison:
    out = Comparison(symbol, local_close, remote_close, local_pct, remote_pct)
    if local_close is None or remote_close is None:
        out.reason = "missing_value"
    elif remote_close <= 0 or local_close <= 0:
        out.reason = "non_positive_price"
    elif (diff := abs(local_close - remote_close) / remote_close) > PRICE_TOLERANCE:
        out.reason = f"close_diff={diff:.4f}"
    elif (
        local_pct is not None
        and remote_pct is not None
        and abs(local_pct - remote_pct) > PCT_TOLERANCE
    ):
        out.reason = f"pct_diff={abs(local_pct - remote_pct):.4f}"
    else:
        out.matched = True
    return out


def summarize(
    day: date, comparisons: list[Comparison], source_error: str | None
) -> VerificationResult:
    n, m = len(comparisons), sum(c.matched for c in comparisons)
    ratio = m / n if n else 0.0
    st = (
        "error"
        if n == 0
        else ("pass" if ratio >= PASS_RATIO else ("warn" if ratio >= WARN_RATIO else "fail"))
    )
    return VerificationResult(day, st, n, m, ratio, comparisons, source_error)


async def verify_day(
    db: Sess, *, day: date, client: Any | None = None, sample: int = DEFAULT_SAMPLE
) -> VerificationResult:
    res = await db.execute(_SAMPLE_SQL, {"day": day, "lim": sample})
    rows = [dict(r) for r in res.mappings().all()]
    if not rows:
        return summarize(day, [], "no_local_rows")
    client, comps, errs, beg = client or emc.get_eastmoney_client(), [], [], f"{day:%Y%m%d}"
    for r in rows:
        if (prefix := _SECID_PREFIX.get(r["exchange"])) is None:
            continue
        try:
            klines = await client.fetch_stock_daily_kline(f"{prefix}.{r['symbol']}", beg, beg)
        except Exception as exc:
            errs.append(f"{r['symbol']}:{type(exc).__name__}")
            continue
        if (rem := next((k for k in klines if k["trade_date"] == day), None)) is None:
            errs.append(f"{r['symbol']}:no_row")
            continue
        c = compare_row(
            symbol=r["symbol"],
            local_close=to_float(r["close"]),
            local_pct=to_float(r["pct_chg"]),
            remote_close=rem["close"],
            remote_pct=rem.get("pct_chg"),
        )
        comps.append(c)
    err = (
        ("; ".join(errs[:5]) or "no_comparable_rows")
        if not comps
        else (f"partial:{len(errs)}" if errs else None)
    )
    return summarize(day, comps, err)


async def persist(db: Sess, result: VerificationResult, *, severity: str = "warn") -> Any:
    run_id = uuid4()
    det = {"description": "抽样与独立源（东财 push2his）比对当日收盘价/涨跌幅", **result.detail}
    k1: AnyDict = {"run_id": run_id, "expectation_key": EXPECTATION_KEY, "domain": "daily_quotes"}
    k2: AnyDict = {"business_date": result.day, "severity": severity, "status": result.status}
    db.add(DataQualityRun(**k1, **k2, observed=result.ratio, threshold=PASS_RATIO, detail=det))
    await db.commit()
    return run_id


async def latest(db: Sess, day: OptDate = None) -> AnyDict | None:
    if (r := (await db.execute(_LATEST_SQL, {"key": EXPECTATION_KEY, "day": day})).first()) is None:
        return None
    d1 = {"date": iso(r[0]), "status": r[1], "ratio": to_float(r[2]), "threshold": to_float(r[3])}
    return {**d1, "detail": r[4], "checked_at": iso(r[5])}
