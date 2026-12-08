"""§S1.12 investor behavior metrics (new fund share + public fund position) -> industry_metrics."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from datetime import time as dtime
from pathlib import Path
from typing import Any

import pandas as pd

from app.services import _market_common as mc
from app.services import industry_registry as reg
from app.services._market_common import Db, MetricTally, MetricValue, OptDate, OptStr, Row, Rows
from app.services.market_activity_service import upsert_metric_rows

logger = logging.getLogger(__name__)
INGEST_METRIC_KEYS: tuple[str, ...] = reg.INVESTOR_BEHAVIOR_METRIC_KEYS
ALL_METRIC_KEYS: tuple[str, ...] = reg.INVESTOR_BEHAVIOR_ALL_KEYS
NEW_FUND_SHARE, PUBLIC_FUND_EQUITY_POSITION = "new_fund_share", "public_fund_equity_position"
_SOURCES = {
    NEW_FUND_SHARE: reg.NEW_FUND_SHARE_SOURCE,
    PUBLIC_FUND_EQUITY_POSITION: reg.PUBLIC_FUND_POSITION_SOURCE,
}
_TIERS = {NEW_FUND_SHARE: "derived", PUBLIC_FUND_EQUITY_POSITION: "calc"}
UNITS = {NEW_FUND_SHARE: "亿元", PUBLIC_FUND_EQUITY_POSITION: "%"}
FREQS = {NEW_FUND_SHARE: "monthly", PUBLIC_FUND_EQUITY_POSITION: "weekly"}
_PUBLISH_AT = dtime(21, 0)

NEW_FUND_ESTABLISH_LAG_DAYS, POSITION_PUBLISH_LAG_DAYS = 4, 15
NEW_FUND_COMPLETE_FROM, NEW_FUND_MIN_ROWS = date(2023, 1, 1), 5000
FUND_SHARE_MIN, FUND_SHARE_MAX, POSITION_MIN, POSITION_MAX = 0.01, 500.0, 50.0, 100.0
MISSING_SOURCE_EMPTY, MISSING_UPSTREAM_NO_ROWS = "source_empty", "upstream_no_rows"
OfflineMonths = Rows


class InvestorBehaviorSourceError(RuntimeError):
    """Raised on upstream schema change, silent truncation, or out-of-range values."""


def _check_contract() -> None:
    defs, drift = {m.key: m for m in reg.INDUSTRIES["market"].metrics}, []
    for k in ALL_METRIC_KEYS:
        if (m := defs.get(k)) is None:
            drift.append(f"{k}: registry 未登记")
            continue
        for lbl, sv, rv in (
            ("freq", FREQS[k], m.freq),
            ("unit", UNITS[k], m.unit),
            ("source_tier", _TIERS[k], m.tier),
        ):
            if sv != rv:
                drift.append(f"{k}.{lbl}: 服务={sv!r} registry={rv!r}")
        if _SOURCES[k] not in m.sources:
            drift.append(f"{k}.source: {_SOURCES[k]!r} not in {m.sources}")
    if drift:
        raise RuntimeError("investor_behavior_service 与 registry 的口径漂移：" + "; ".join(drift))


_check_contract()


def _parse_day(value: Any) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise InvestorBehaviorSourceError(f"上游日期无法解析：{value!r}") from exc


def normalize_new_fund_rows(df: pd.DataFrame) -> Rows:
    if df is None or not len(df):
        raise InvestorBehaviorSourceError("fund_new_found_em 返回 0 行")
    if miss := [c for c in ("基金代码", "成立日期", "募集份额") if c not in df.columns]:
        raise InvestorBehaviorSourceError(f"fund_new_found_em 缺列 {miss}")
    if len(df) < NEW_FUND_MIN_ROWS:
        raise InvestorBehaviorSourceError(
            f"fund_new_found_em 只回 {len(df)} 行（< {NEW_FUND_MIN_ROWS}）—— 疑似静默截断"
        )
    out: Rows = []
    bad: list[tuple[str, float]] = []
    for _, row in df.iterrows():
        raw = row["募集份额"]
        val = None if raw is None or raw != raw else float(raw)
        if val is not None and not FUND_SHARE_MIN <= val <= FUND_SHARE_MAX:
            bad.append((str(row["基金代码"]), val))
        else:
            out.append(
                {
                    "fund_code": str(row["基金代码"]),
                    "established": _parse_day(row["成立日期"]),
                    "share_yi": val,
                }
            )
    if bad:
        raise InvestorBehaviorSourceError(
            f"fund_new_found_em {len(bad)} 行 募集份额 越界"
            f"（∉[{FUND_SHARE_MIN}, {FUND_SHARE_MAX}]）：{bad[:5]}"
        )
    return out


def normalize_position_rows(df: pd.DataFrame) -> Rows:
    if df is None or not len(df):
        raise InvestorBehaviorSourceError("fund_stock_position_lg 返回 0 行")
    if list(df.columns) != ["date", "close", "position"]:
        raise InvestorBehaviorSourceError(
            f"fund_stock_position_lg 列集合变了（{list(df.columns)}）"
        )
    out: Rows = []
    bad: list[float] = []
    for _, row in df.iterrows():
        v = row["position"]
        if v is None or v != v:
            out.append({"day": _parse_day(row["date"]), "position_pct": None})
        elif not POSITION_MIN <= (num := float(v)) <= POSITION_MAX:
            bad.append(num)
        else:
            out.append({"day": _parse_day(row["date"]), "position_pct": num})
    if bad:
        raise InvestorBehaviorSourceError(
            f"fund_stock_position_lg {len(bad)} 行 position 越界"
            f"（∉[{POSITION_MIN}, {POSITION_MAX}]%）：{bad[:5]}"
        )
    return out


def month_start(day: date) -> date:
    return day.replace(day=1)


def add_working_days(day: date, working_days: int) -> date:
    cur, rem = day, working_days
    while rem > 0:
        cur += timedelta(days=1)
        if cur.weekday() < 5:
            rem -= 1
    return cur


_NF_STATIC = {
    "unit_note": "亿元；募集份额 = 成立时的募集份额（含 A/C 双计）",
    "source": reg.NEW_FUND_SHARE_SOURCE,
}


def _new_fund_metric(
    n_funds: int, n_null: int, total: float, anchor_iso: str, *, offline: bool = False
) -> MetricValue:
    tail: Row = {"offline_replay": True} if offline else {"published_anchor": anchor_iso}
    ex: Row = {
        **_NF_STATIC,
        "n_funds": n_funds,
        "n_missing_share": n_null,
        "anchor_established": anchor_iso,
        **tail,
    }
    if not n_funds:
        ex["missing_note"] = "该月全部新成立基金的 募集份额 均为空 —— 是缺数，不是 0 亿元"
        return MetricValue(NEW_FUND_SHARE, None, MISSING_SOURCE_EMPTY, ex)
    if n_null:
        ex.update(
            is_lower_bound=True,
            missing_note=f"该月有 {n_null} 只新成立基金募集份额为空 ⇒ 本值是**下界**",
        )
    return MetricValue(NEW_FUND_SHARE, round(total, 4), None, ex)


def new_fund_share_by_month(
    rows: Rows, *, month_lo: OptDate = None, month_hi: OptDate = None
) -> dict[date, MetricValue]:
    buckets: dict[date, Row] = {}
    for row in rows:
        day: date = row["established"]
        if (month_lo is not None and day < month_lo) or (month_hi is not None and day > month_hi):
            continue
        s = buckets.setdefault(month_start(day), {"sum": 0.0, "n": 0, "n_null": 0, "last": day})
        if row["share_yi"] is None:
            s["n_null"] += 1
        else:
            s["sum"], s["n"] = s["sum"] + float(row["share_yi"]), s["n"] + 1
        if day > s["last"]:
            s["last"] = day
    return {
        m: _new_fund_metric(s["n"], s["n_null"], s["sum"], s["last"].isoformat())
        for m, s in buckets.items()
    }


_POS_BASE = {
    "upstream": "akshare.fund_stock_position_lg ← legulegu.com fund-position",
    "source_tier_note": "第三方编制（乐咕乐股），**不是**交易所官方口径；口径不可复算",
    "frequency_note": "产地实测为周度观测；本 key 的 freq 登记为 weekly（仅背景展示）",
    "publish_lag_note": f"published_at = 观测日 + {POSITION_PUBLISH_LAG_DAYS} 个工作日（推算值）",
    "signal_chain": "forbidden",
}


def public_fund_position_by_day(
    rows: Rows, *, day_lo: OptDate = None, day_hi: OptDate = None
) -> dict[date, MetricValue]:
    out: dict[date, MetricValue] = {}
    for r in rows:
        d, v = r["day"], r["position_pct"]
        if (day_lo is None or d >= day_lo) and (day_hi is None or d <= day_hi):
            nv, rsn = (None, MISSING_SOURCE_EMPTY) if v is None else (float(v), None)
            out[d] = MetricValue(PUBLIC_FUND_EQUITY_POSITION, nv, rsn, dict(_POS_BASE))
    return out


def _row(period: date, metric: MetricValue) -> Row:
    k, ex = metric.metric_key, metric.extra or {}
    if k == NEW_FUND_SHARE:
        anc = _parse_day(ex["anchor_established"]) if ex.get("anchor_established") else period
        pub_day = anc + timedelta(days=NEW_FUND_ESTABLISH_LAG_DAYS)
    else:
        pub_day = (
            add_working_days(period, POSITION_PUBLISH_LAG_DAYS)
            if k == PUBLIC_FUND_EQUITY_POSITION
            else period
        )
    pub, cal = mc.published_at_for(pub_day, _PUBLISH_AT), reg.INVESTOR_BEHAVIOR_CALIBER_VERSION
    return mc.metric_row(period, metric, _SOURCES[k], _TIERS[k], UNITS[k], pub, cal, FREQS[k])


@dataclass(frozen=True)
class BackfillStats:
    period_lo: OptDate
    period_hi: OptDate
    rows_upserted: int
    per_metric_covered: dict[str, int]
    per_metric_null: dict[str, int]
    missing_reasons: dict[str, dict[str, int]]
    reused: dict[str, str]
    sources: dict[str, str]

    def as_dict(self) -> Row:
        return mc.dc_dict(self)


async def fetch_position_series(client: Any) -> dict[date, MetricValue]:
    return public_fund_position_by_day(
        normalize_position_rows(await client.fetch_fund_stock_position())
    )


async def fetch_investor_behavior_rows(
    *, client: Any = None, offline_months: OfflineMonths | None = None
) -> tuple[dict[date, MetricValue], dict[date, MetricValue]]:
    c = mc.akshare_client(client)
    if offline_months:
        months: dict[date, MetricValue] = {}
        for r in offline_months:
            m = _parse_day(r["period"])
            anc = str(r.get("last_day") or m.isoformat())[:10]
            months[m] = _new_fund_metric(
                int(r.get("n") or 0),
                int(r.get("n_null") or 0),
                float(r.get("sum") or 0.0),
                anc,
                offline=True,
            )
    else:
        months = new_fund_share_by_month(normalize_new_fund_rows(await c.fetch_fund_new_found()))
    return months, await fetch_position_series(c)


async def upsert_investor_behavior_range(
    db: Db,
    *,
    month_lo: OptDate = None,
    month_hi: OptDate = None,
    client: Any = None,
    offline_months: OfflineMonths | None = None,
) -> BackfillStats:
    monthly, positions = await fetch_investor_behavior_rows(
        client=client, offline_months=offline_months
    )
    if month_lo is not None:
        monthly = {d: v for d, v in monthly.items() if d >= month_start(month_lo)}
    if month_hi is not None:
        monthly = {d: v for d, v in monthly.items() if d <= month_hi}
    rows: Rows = []
    tally = MetricTally(ALL_METRIC_KEYS)
    for bucket in (monthly, positions):
        for period, m in sorted(bucket.items()):
            tally.add(m)
            rows.append(_row(period, m))
    if not rows:
        raise InvestorBehaviorSourceError("§S1.12 两个可落库指标一条行都没产出")
    periods, up = sorted(r["period"] for r in rows), await upsert_metric_rows(db, rows)
    reused = dict.fromkeys(
        reg.INVESTOR_BEHAVIOR_REUSED_KEYS, "§S1.7 已落（复用 S1.7）—— 本模块不重做"
    )
    srcs, sr = {k: _SOURCES[k] for k in ALL_METRIC_KEYS}, tally.sorted_reasons()
    return BackfillStats(periods[0], periods[-1], up, tally.cov, tally.nulls, sr, reused, srcs)


async def backfill_investor_behavior(
    db: Db,
    *,
    month_hi: OptDate = None,
    lookback_months: int = 60,
    offline_months: OfflineMonths | None = None,
) -> BackfillStats:
    today = month_hi or date.today()
    lo, hi = month_start(today) - timedelta(days=31 * lookback_months), month_start(today)
    stats = await upsert_investor_behavior_range(
        db, month_lo=lo, month_hi=hi, offline_months=offline_months
    )
    await db.commit()
    return stats


async def latest_new_fund_establish_day(*, client: Any = None) -> date:
    rows = normalize_new_fund_rows(await mc.akshare_client(client).fetch_fund_new_found())
    if not rows:
        raise InvestorBehaviorSourceError("fund_new_found_em 规范化后 0 行")
    latest: date = max(r["established"] for r in rows)
    return latest


@dataclass(frozen=True)
class MetricCoverage:
    metric_key: str
    period_from: OptDate
    period_to: OptDate
    rows: int
    covered_periods: int
    null_periods: int
    missing_reasons: dict[str, int]
    pending_reason: OptStr = None

    def as_dict(self) -> Row:
        return mc.dc_dict(self)


async def investor_behavior_coverage(
    db: Db, *, period_lo: OptDate = None, period_hi: OptDate = None
) -> list[MetricCoverage]:
    _, by_m = await mc.coverage_buckets(db, ALL_METRIC_KEYS, day_lo=period_lo, day_hi=period_hi)
    return [
        MetricCoverage(
            k, pf, pt, cnt, cov, nul, rsn, None if by_m.get(k) else MISSING_UPSTREAM_NO_ROWS
        )
        for k in ALL_METRIC_KEYS
        for pf, pt, cnt, cov, nul, rsn, _ in (mc.summarize_coverage_bucket(by_m.get(k, [])),)
    ]


def load_offline_months(path: str | Path) -> OfflineMonths:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not payload:
        raise InvestorBehaviorSourceError(f"{path} 不是非空的月度记录数组")
    return payload
