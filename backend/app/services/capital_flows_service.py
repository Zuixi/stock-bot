"""§S1.7 capital flows metrics (ETF share creation + southbound net buy) -> industry_metrics."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from datetime import time as dtime
from typing import Any

import pandas as pd

from app.services import _market_common as mc
from app.services import industry_registry as reg
from app.services._market_common import (
    Db,
    MetricTally,
    MetricValue,
    OptDate,
    OptFloat,
    OptStr,
    Row,
    Rows,
    kv,
)
from app.services.market_activity_service import upsert_metric_rows

logger = logging.getLogger(__name__)
_CN_TZ, _parse_day, published_at_for = mc.CN_TZ, mc.parse_day, mc.published_at_for
ETF_SHARE_PUBLISH = CONNECT_FLOW_PUBLISH = dtime(21, 0)
WAN_PER_YI, FUND_SHARE_ROW_CAP, HSGT_ROW_CAP = 1e4, 2000, 300
HSGT_CHUNK_DAYS, PREV_LOOKBACK_DAYS, SOUTHBOUND_CUMULATIVE_FLOOR = 200, 20, 10000.0

MISSING_SOURCE_EMPTY, MISSING_PARTIAL_BASKET_COVERAGE = "source_empty", "partial_basket_coverage"
MISSING_PREV_CONNECT_DAY, MISSING_PREV_VALUE = "prev_connect_day_missing", "prev_value_missing"
MISSING_NO_PREV_FUND_DAY, MISSING_UPSTREAM_PENDING = (
    "no_prev_fund_day",
    "upstream_dependency_pending",
)
MISSING_NOT_INGESTED = "not_ingested_page_pending"


@dataclass(frozen=True)
class EtfBasketMember:
    family: str
    ts_code: str
    name: str


_BASKET_ROWS = (
    ("沪深300", "510300.SH", "华泰柏瑞沪深300ETF"),
    ("沪深300", "510310.SH", "易方达沪深300ETF发起式"),
    ("沪深300", "159919.SZ", "嘉实沪深300ETF"),
    ("上证50", "510050.SH", "华夏上证50ETF"),
    ("中证500", "510500.SH", "南方中证500ETF"),
    ("中证1000", "512100.SH", "南方中证1000ETF"),
    ("科创50", "588000.SH", "华夏上证科创板50成份ETF"),
    ("创业板指", "159915.SZ", "易方达创业板ETF"),
)
ETF_BASKET = tuple(EtfBasketMember(*r) for r in _BASKET_ROWS)

UNITS: dict[str, OptStr] = {"etf_share_change": "亿份", "southbound_net_buy": "亿元"}
INGEST_METRIC_KEYS: tuple[str, ...] = tuple(UNITS)
ALL_METRIC_KEYS = tuple(UNITS) + reg.CAPITAL_FLOWS_PENDING_KEYS + ("northbound_holding_quarterly",)
_META = (
    ("etf_share_change", reg.ETF_SHARE_SOURCE, reg.ETF_SHARE_CALIBER_VERSION, "derived"),
    ("southbound_net_buy", reg.SOUTHBOUND_SOURCE, reg.CAPITAL_FLOWS_CALIBER_VERSION, "derived"),
    (
        "industrial_capital_net_change",
        reg.INDUSTRIAL_CAPITAL_SOURCE,
        reg.CAPITAL_FLOWS_CALIBER_VERSION,
        "manual",
    ),
    (
        "northbound_holding_quarterly",
        reg.NORTHBOUND_HOLDING_SOURCE,
        reg.CAPITAL_FLOWS_CALIBER_VERSION,
        "official",
    ),
)
_SOURCES = {k: s for k, s, _, _ in _META}
CALIBER_VERSIONS = {k: c for k, _, c, _ in _META}
_TIERS = {k: t for k, _, _, t in _META}

mc.assert_key_sets_match("capital_flows_service", ALL_METRIC_KEYS, reg.CAPITAL_FLOWS_ALL_KEYS)
mc.assert_key_sets_match("capital_flows_service", INGEST_METRIC_KEYS, reg.CAPITAL_FLOWS_METRIC_KEYS)


async def fetch_basket_shares(
    client: Any, day_lo: date, day_hi: date
) -> dict[str, dict[date, float]]:
    out: dict[str, dict[date, float]] = {}
    s_lo, s_hi = day_lo.strftime("%Y%m%d"), day_hi.strftime("%Y%m%d")
    for m in ETF_BASKET:
        df = await client.fetch_fund_share(ts_code=m.ts_code, start_date=s_lo, end_date=s_hi)
        per_day = mc.frame_col_by_day(df, "fd_share")
        if len(per_day) > FUND_SHARE_ROW_CAP:
            raise RuntimeError(
                f"fund_share({m.ts_code}) 回了 {len(per_day)} 行 > 上限 {FUND_SHARE_ROW_CAP}"
            )
        out[m.ts_code] = per_day
    if not sum(len(v) for v in out.values()):
        raise RuntimeError("fund_share 对篮子全部成员返回 0 行")
    return out


_DET_KEYS = "ts_code family name fd_share_wan prev_fd_share_wan prev_trade_date delta_wan"
_ETF_EX_KEYS = (
    "caliber unit_native basket n_members n_with_share "
    "member_coverage total_share_wan delta_wan by_member upstream"
)


def etf_share_change_by_day(
    shares: dict[str, dict[date, float]], day_lo: date, day_hi: date
) -> dict[date, MetricValue]:
    per_prev: dict[str, dict[date, date]] = {}
    all_days: set[date] = set()
    for code, pd_map in shares.items():
        days = sorted(pd_map)
        per_prev[code] = {days[i]: days[i - 1] for i in range(1, len(days))}
        all_days.update(days)

    out: dict[date, MetricValue] = {}
    n_m, b_codes = len(ETF_BASKET), [m.ts_code for m in ETF_BASKET]
    for day in sorted(d for d in all_days if day_lo <= d <= day_hi):
        det: Rows = []
        total_wan, missing, no_prev = 0.0, [], []
        for m in ETF_BASKET:
            pd_map = shares[m.ts_code]
            cur, pday = pd_map.get(day), per_prev[m.ts_code].get(day)
            prev = pd_map[pday] if pday is not None else None
            if cur is not None and pday is None:
                no_prev.append(m.ts_code)
            delta = None if (cur is None or prev is None) else cur - prev
            if delta is None:
                missing.append(m.ts_code)
            else:
                total_wan += delta
            det.append(
                kv(_DET_KEYS, (m.ts_code, m.family, m.name, cur, prev, mc.iso_or_none(pday), delta))
            )
        n_with = n_m - len(missing)
        tot_sh = round(sum(d["fd_share_wan"] or 0.0 for d in det), 4)
        v1 = ("sum_of_daily_net_share_creation", "万份", b_codes, n_m, n_with)
        v2 = (round(n_with / n_m, 6), tot_sh, round(total_wan, 4), det, "tushare.fund_share")
        extra = kv(_ETF_EX_KEYS, (*v1, *v2))
        if no_prev:
            out[day] = MetricValue(
                "",
                None,
                MISSING_NO_PREV_FUND_DAY,
                {**extra, "missing_members": missing, "members_without_prev_day": no_prev},
            )
        elif missing:
            out[day] = MetricValue(
                "", None, MISSING_PARTIAL_BASKET_COVERAGE, {**extra, "missing_members": missing}
            )
        else:
            out[day] = MetricValue("", total_wan / WAN_PER_YI, None, extra)
    return out


async def fetch_hsgt_frame(client: Any, day_lo: date, day_hi: date) -> pd.DataFrame:
    fn = lambda s, e: client.fetch_moneyflow_hsgt(start_date=s, end_date=e)  # noqa: E731
    return await mc.fetch_chunked_frames(
        fn, day_lo, day_hi, HSGT_CHUNK_DAYS, row_cap=HSGT_ROW_CAP, label="moneyflow_hsgt"
    )


_SB_KEYS = "caliber cumulative_yi prev_trade_date prev_cumulative_yi upstream"


def southbound_net_buy_by_day(
    frame: pd.DataFrame, day_lo: date, day_hi: date
) -> dict[date, MetricValue]:
    if frame is None or not len(frame):
        return {}
    rows: list[tuple[date, OptFloat]] = []
    dropped = 0
    for _, row in frame.iterrows():
        day, raw = _parse_day(row["trade_date"]), row.get("south_money")
        if day < reg.SOUTHBOUND_CUMULATIVE_FROM:
            dropped += 1
            continue
        rows.append((day, None if raw is None or pd.isna(raw) else float(raw)))
    if dropped:
        logger.warning(
            "south_money 丢弃 %d 行旧口径（< %s）", dropped, reg.SOUTHBOUND_CUMULATIVE_FROM
        )
    if bad := [(d, v) for d, v in rows if v is not None and v <= SOUTHBOUND_CUMULATIVE_FLOOR]:
        raise RuntimeError(
            f"南向口径回退守卫触发：{len(bad)} 行 south_money <= "
            f"{SOUTHBOUND_CUMULATIVE_FLOOR}（{bad[:3]}）"
        )
    rows.sort(key=lambda r: r[0])

    out: dict[date, MetricValue] = {}
    prev_day: OptDate = None
    prev_val: OptFloat = None
    up_str = "tushare.moneyflow_hsgt(south_money, 历史累计净买额/亿元)"
    for day, val in rows:
        if day_lo <= day <= day_hi:
            base = kv(
                _SB_KEYS,
                (
                    "first_difference_of_cumulative_net_buy",
                    val,
                    mc.iso_or_none(prev_day),
                    prev_val,
                    up_str,
                ),
            )
            if val is None:
                out[day] = MetricValue("", None, MISSING_SOURCE_EMPTY, base)
            elif prev_day is None:
                out[day] = MetricValue("", None, MISSING_PREV_CONNECT_DAY, base)
            elif prev_val is None:
                out[day] = MetricValue("", None, MISSING_PREV_VALUE, base)
            else:
                out[day] = MetricValue("", val - prev_val, None, base)
        prev_day, prev_val = day, val
    return out


def _publish_time(metric_key: str) -> dtime:
    return ETF_SHARE_PUBLISH if metric_key == "etf_share_change" else CONNECT_FLOW_PUBLISH


def _row(day: date, m: MetricValue) -> Row:
    k = m.metric_key
    pub, cv = (
        published_at_for(day, _publish_time(k)),
        CALIBER_VERSIONS.get(k, reg.CAPITAL_FLOWS_CALIBER_VERSION),
    )
    return mc.metric_row(day, m, _SOURCES[k], _TIERS[k], UNITS[k], pub, cv)


def _pending_map() -> dict[str, str]:
    return {
        **dict.fromkeys(reg.CAPITAL_FLOWS_PENDING_KEYS, MISSING_UPSTREAM_PENDING),
        "northbound_holding_quarterly": MISSING_NOT_INGESTED,
    }


@dataclass(frozen=True)
class BackfillStats:
    day_lo: date
    day_hi: date
    input_days: int
    rows_upserted: int
    per_metric_covered: dict[str, int]
    per_metric_null: dict[str, int]
    missing_reasons: dict[str, dict[str, int]]
    pending: dict[str, str]
    clamped: dict[str, str]
    sources: dict[str, str]

    def as_dict(self) -> Row:
        return mc.dc_dict(self)


async def upsert_capital_flows_range(
    db: Db, day_lo: date, day_hi: date, *, tushare: Any = None
) -> BackfillStats:
    client = mc.tushare_client(tushare)
    sh = await fetch_basket_shares(client, day_lo - timedelta(days=PREV_LOOKBACK_DAYS), day_hi)
    etf = etf_share_change_by_day(sh, day_lo, day_hi)
    s_lo = max(day_lo, reg.SOUTHBOUND_CUMULATIVE_FROM) - timedelta(days=PREV_LOOKBACK_DAYS)
    south = southbound_net_buy_by_day(await fetch_hsgt_frame(client, s_lo, day_hi), day_lo, day_hi)
    clamped: dict[str, str] = {}
    if day_lo < reg.SOUTHBOUND_CUMULATIVE_FROM:
        clamped["southbound_net_buy"] = (
            f"落库窗口下界被口径断点抬到 {reg.SOUTHBOUND_CUMULATIVE_FROM.isoformat()}"
        )
    rows: Rows = []
    tally = MetricTally(ALL_METRIC_KEYS)
    for key, series in (("etf_share_change", etf), ("southbound_net_buy", south)):
        for day, m in sorted(series.items()):
            tally.add(m, key=key)
            rows.append(_row(day, MetricValue(key, m.value, m.missing_reason, m.extra)))
    if not rows:
        raise RuntimeError(f"{day_lo}..{day_hi} 两个可落库指标一条行都没产出 —— 不得静默成功")
    up, srcs = await upsert_metric_rows(db, rows), {k: _SOURCES[k] for k in ALL_METRIC_KEYS}
    nd, sr = len({r["period"] for r in rows}), tally.sorted_reasons()
    return BackfillStats(
        day_lo, day_hi, nd, up, tally.cov, tally.nulls, sr, _pending_map(), clamped, srcs
    )


async def latest_etf_share_day(*, tushare: Any = None) -> date:
    df = await mc.tushare_client(tushare).fetch_fund_share(
        ts_code=ETF_BASKET[0].ts_code, start_date="20200101"
    )
    if df is None or not len(df):
        raise RuntimeError(f"fund_share({ETF_BASKET[0].ts_code}) 返回 0 行 —— 无法确定回补上界")
    return max(_parse_day(d) for d in df["trade_date"].tolist())


async def backfill_capital_flows(
    db: Db, *, day_hi: OptDate = None, lookback_days: int = 1400
) -> BackfillStats:
    day_hi = day_hi or await latest_etf_share_day()
    stats = await upsert_capital_flows_range(db, day_hi - timedelta(days=lookback_days), day_hi)
    await db.commit()
    return stats


@dataclass(frozen=True)
class MetricCoverage:
    metric_key: str
    period_from: OptDate
    period_to: OptDate
    rows: int
    covered_days: int
    null_days: int
    missing_reasons: dict[str, int]
    pending_reason: OptStr = None

    def as_dict(self) -> Row:
        return mc.dc_dict(self)


async def capital_flows_coverage(
    db: Db, *, day_lo: OptDate = None, day_hi: OptDate = None
) -> list[MetricCoverage]:
    _, by_m = await mc.coverage_buckets(db, ALL_METRIC_KEYS, day_lo=day_lo, day_hi=day_hi)
    pending = _pending_map()
    return [
        MetricCoverage(k, pf, pt, cnt, cov, nul, rsn, None if by_m.get(k) else pending.get(k))
        for k in ALL_METRIC_KEYS
        for pf, pt, cnt, cov, nul, rsn, _ in (mc.summarize_coverage_bucket(by_m.get(k, [])),)
    ]


async def count_rows(db: Db) -> int:
    return await mc.count_market_metrics(db, INGEST_METRIC_KEYS)
