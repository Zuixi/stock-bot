"""§S1.9 market activity & leverage + §S1.11 valuation & ERP metrics -> industry_metrics."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Any

import pandas as pd
from sqlalchemy import func, text

from app.models.industry_research import IndustryMetric
from app.repositories import industry_metric_repo as metric_repo
from app.services import _market_common as mc
from app.services import industry_registry as reg
from app.services._market_common import (
    Db,
    MetricCoverage,
    MetricTally,
    MetricValue,
    OptDate,
    OptFloat,
    Row,
    Rows,
    kv,
)

logger = logging.getLogger(__name__)
_CN_TZ, published_at_for, _quote_days = mc.CN_TZ, mc.published_at_for, mc.query_quote_days
MARKET_CLOSE, MARGIN_PUBLISH, TREASURY_PUBLISH = dtime(15, 0), dtime(18, 0), dtime(19, 0)
SRC_INDEX_DAILYBASIC, SRC_SELF_BUILT = "index_dailybasic", "self_built_weighted"
METRIC_SOURCE_DERIVED, ERP_PE_METRIC_KEY = "local_calc", "pe_csi300"
ERP_PE_INDEX_CODE, ERP_PE_INDEX_NAME = "000300.SH", "沪深300"
ERP_PE_CALIBER = "aggregate_total_mv_over_net_profit"


@dataclass(frozen=True)
class IndexTurnoverSpec:
    label: str
    ts_code: str
    metric_key: str
    source: str
    column: str = "turnover_rate_f"


_D, _S = SRC_INDEX_DAILYBASIC, SRC_SELF_BUILT
_SPEC_ROWS = (
    ("上证指数", "000001.SH", "idx_turnover_ratio_sse", _D),
    ("深证成指", "399001.SZ", "idx_turnover_ratio_szse", _D),
    ("北证50", "899050.BJ", "idx_turnover_ratio_bse50", _S),
    ("科创综指", "000680.SH", "idx_turnover_ratio_star", _S),
    ("创业板指", "399006.SZ", "idx_turnover_ratio_chinext", _D),
    ("上证50", "000016.SH", "idx_turnover_ratio_sse50", _D),
    ("沪深300", "000300.SH", "idx_turnover_ratio_csi300", _D),
)
INDEX_TURNOVER_SPECS = tuple(IndexTurnoverSpec(*r) for r in _SPEC_ROWS)

MISSING_NO_QUOTE_ROWS, MISSING_SOURCE_EMPTY = "no_quote_rows", "source_empty"
MISSING_INDEX_NOT_IN_SOURCE, MISSING_NO_WEIGHT_SNAPSHOT = (
    "index_not_in_source",
    "no_weight_snapshot",
)
MISSING_PARTIAL_WEIGHT_COVERAGE, MISSING_PARTIAL_MEMBER_COVERAGE = (
    "partial_weight_coverage",
    "partial_member_coverage",
)
MISSING_TREASURY_MISSING, MISSING_PE_MISSING = "treasury_yield_missing", "pe_missing"
MISSING_OUT_OF_INDEX_HISTORY, MISSING_ZERO_TURNOVER_DENOMINATOR = (
    "out_of_index_history",
    "zero_turnover_denominator",
)
MIN_WEIGHT_COVERAGE = MIN_MEMBER_COVERAGE = 0.95
YUAN_PER_YI, MARGIN_CHUNK_DAYS = 1e8, 730

_BASE_META = (
    ("market_turnover_amount", "亿元", "derived"),
    ("margin_financing_balance", "亿元", "official"),
    ("margin_financing_buy_ratio", "%", "derived"),
    ("margin_short_balance", "亿元", "official"),
    ("cn_treasury_yield_10y", "%", "official"),
    ("erp_10y", "%", "derived"),
    (ERP_PE_METRIC_KEY, "倍", "official"),
)
UNITS: dict[str, str | None] = {
    **{k: u for k, u, _ in _BASE_META},
    **{s.metric_key: "%" for s in INDEX_TURNOVER_SPECS},
}
_TIERS: dict[str, str] = {
    **{k: t for k, _, t in _BASE_META},
    **{s.metric_key: ("official" if s.source == _D else "derived") for s in INDEX_TURNOVER_SPECS},
}
INGEST_METRIC_KEYS: tuple[str, ...] = tuple(k for k in UNITS if k != "pe_csi300")
ALL_METRIC_KEYS: tuple[str, ...] = tuple(UNITS)
ERP_EXTENSION_KEYS: tuple[str, ...] = ("cn_treasury_yield_10y", "erp_10y")
MARGIN_KEYS = ("margin_financing_balance", "margin_financing_buy_ratio", "margin_short_balance")
TURNOVER_RATIO_KEYS: tuple[str, ...] = tuple(s.metric_key for s in INDEX_TURNOVER_SPECS)

mc.assert_key_sets_match("market_activity_service", ALL_METRIC_KEYS, reg.MARKET_ACTIVITY_ALL_KEYS)
mc.assert_key_sets_match(
    "market_activity_service", INGEST_METRIC_KEYS, reg.MARKET_ACTIVITY_METRIC_KEYS
)


def _publish_time(k: str) -> dtime:
    if k in MARGIN_KEYS:
        return MARGIN_PUBLISH
    return TREASURY_PUBLISH if k == "cn_treasury_yield_10y" else MARKET_CLOSE


def _source_for(k: str) -> str:
    if k in MARGIN_KEYS:
        return reg.MARGIN_SOURCE
    if k == "cn_treasury_yield_10y":
        return reg.TREASURY_YIELD_SOURCE
    return (
        reg.MARKET_TURNOVER_AMOUNT_SOURCE
        if k == "market_turnover_amount"
        else METRIC_SOURCE_DERIVED
    )


async def turnover_amount_by_day(
    db: Db, day_lo: date, day_hi: date
) -> dict[date, tuple[float, int]]:
    sql = text(
        "SELECT trade_date, sum(amount) / 100000.0 AS amount_yi, count(*) AS n_rows "
        "FROM daily_quotes WHERE trade_date BETWEEN CAST(:day_lo AS date) "
        "AND CAST(:day_hi AS date) AND amount IS NOT NULL GROUP BY trade_date ORDER BY trade_date"
    )
    rows = (await db.execute(sql, {"day_lo": day_lo, "day_hi": day_hi})).all()
    return {r.trade_date: (float(r.amount_yi), int(r.n_rows)) for r in rows}


async def fetch_margin_frame(client: Any, day_lo: date, day_hi: date) -> pd.DataFrame:
    return await mc.fetch_chunked_frames(
        lambda s, e: client.fetch_margin(start_date=s, end_date=e),
        day_lo,
        day_hi,
        MARGIN_CHUNK_DAYS,
    )


def margin_by_day(frame: pd.DataFrame) -> dict[date, Row]:
    if frame is None or not len(frame):
        return {}
    out: dict[date, Row] = {}
    for td, grp in frame.groupby("trade_date"):
        by_ex: dict[str, dict[str, OptFloat]] = {}
        totals = {"rzye": 0.0, "rzmre": 0.0, "rqye": 0.0}
        for _, row in grp.iterrows():
            vals = {k: (None if pd.isna(row.get(k)) else float(row[k])) for k in totals}
            by_ex[str(row.get("exchange_id") or "?")] = vals
            for k, v in vals.items():
                if v is not None:
                    totals[k] += v
        d = datetime.strptime(str(td), "%Y%m%d").date()
        out[d] = {"totals": totals, "by_exchange": by_ex, "n_exchanges": int(len(grp))}
    return out


async def fetch_direct_turnover(
    client: Any, specs: tuple[IndexTurnoverSpec, ...], day_lo: date, day_hi: date
) -> dict[str, dict[date, tuple[float, OptFloat]]]:
    out: dict[str, dict[date, tuple[float, OptFloat]]] = {}
    for s in specs:
        if s.source != SRC_INDEX_DAILYBASIC:
            continue
        code = s.ts_code
        df = await mc.fetch_chunked_frames(
            lambda lo, hi: client.fetch_index_dailybasic(ts_code=code, start_date=lo, end_date=hi),
            day_lo,
            day_hi,
            5 * 365,
        )
        res: dict[date, tuple[float, OptFloat]] = {}
        for _, r in df.iterrows() if len(df) else []:
            if not pd.isna(r.get(s.column)):
                d = datetime.strptime(str(r["trade_date"]), "%Y%m%d").date()
                tr = None if pd.isna(r.get("turnover_rate")) else float(r["turnover_rate"])
                res[d] = (float(r[s.column]), tr)
        out[code] = res
    return out


async def fetch_index_weight_frame(client: Any, index_code: str) -> pd.DataFrame:
    df = await client.fetch_index_weight(index_code=index_code, start_date="19900101")
    if df is None or not len(df):
        return pd.DataFrame()
    df = df.copy()
    df["period_date"] = [
        datetime.strptime(str(v), "%Y%m%d").date() for v in df["trade_date"].tolist()
    ]
    return df


async def self_built_turnover(
    db: Db,
    frames: dict[str, pd.DataFrame],
    day_lo: date,
    day_hi: date,
    *,
    tushare: Any = None,
    skip_days: dict[str, set[date]] | None = None,
) -> dict[str, dict[date, MetricValue]]:
    out: dict[str, dict[date, MetricValue]] = {}
    for s in INDEX_TURNOVER_SPECS:
        if s.source != SRC_SELF_BUILT:
            continue
        fr, cd = frames.get(s.ts_code), (skip_days or {}).get(s.metric_key, set())
        out[s.ts_code] = (
            await _self_built_rows(db, fr, day_lo, day_hi, tushare=tushare, cached_days=cd)
            if fr is not None and len(fr)
            else {}
        )
    return out


async def self_built_cached_days(db: Db, day_lo: date, day_hi: date) -> dict[str, set[date]]:
    keys = [s.metric_key for s in INDEX_TURNOVER_SPECS if s.source == SRC_SELF_BUILT]
    m = IndustryMetric
    q = mc.market_metric_stmt(m.metric_key, m.period, keys=keys, day_lo=day_lo, day_hi=day_hi)
    q = q.where(m.value.is_not(None), m.caliber_version == reg.MARKET_ACTIVITY_CALIBER_VERSION)
    out: dict[str, set[date]] = {k: set() for k in keys}
    for k, p in (await db.execute(q)).all():
        out.setdefault(k, set()).add(p)
    return out


_SB_EX_KEYS = (
    "caliber weight_source attribution weight_period n_members "
    "n_members_with_quote member_coverage weight_coverage min_coverage"
)


async def _self_built_rows(
    db: Db,
    weight_frame: pd.DataFrame,
    day_lo: date,
    day_hi: date,
    *,
    tushare: Any = None,
    cached_days: set[date] | None = None,
) -> dict[date, MetricValue]:
    if tushare is None:
        raise ValueError("self-built turnover 需要注入 tushare client")
    cached, periods = cached_days or set(), sorted(set(weight_frame["period_date"]))
    wf = weight_frame.copy()
    wf["symbol"] = [str(c).strip().upper() for c in wf["con_code"].tolist()]
    out, evaluable, first_p = {}, [], mc.iso_or_none(periods[0] if periods else None)
    for day in await _quote_days(db, day_lo, day_hi):
        if day in cached:
            continue
        if not any(p <= day for p in periods):
            out[day] = MetricValue(
                "", None, MISSING_NO_WEIGHT_SNAPSHOT, {"weight_period_from": first_p}
            )
        else:
            evaluable.append(day)
    if not evaluable:
        return out

    by_day: dict[date, dict[str, float]] = {}
    empty_days: list[date] = []
    for day in evaluable:
        df = await tushare.fetch_daily_basic_by_trade_date(day.strftime("%Y%m%d"), page_size=6000)
        q = {
            str(r["ts_code"]).strip().upper(): float(v)
            for _, r in (df.iterrows() if df is not None and len(df) else [])
            if (v := r.get("turnover_rate_f")) is not None and not pd.isna(v)
        }
        (by_day.__setitem__(day, q) if q else empty_days.append(day))
    if empty_days:
        s5 = [d.isoformat() for d in empty_days[:5]]
        raise RuntimeError(f"daily_basic.turnover_rate_f 在 {len(empty_days)} 个交易日为空（{s5}）")

    by_p = {p: g for p, g in wf.groupby("period_date")}
    covs = sorted(
        len(m & set(q)) / len(m)
        for day, q in by_day.items()
        if (m := set(by_p[max(p for p in periods if p <= day)]["symbol"]))
    )
    if not covs:
        raise RuntimeError(f"自建换手率 {len(by_day)} 个可评估日无可用成分")
    if (med := covs[len(covs) // 2]) < MIN_MEMBER_COVERAGE:
        raise RuntimeError(f"自建换手率的成分匹配率中位数={med:.3f} < {MIN_MEMBER_COVERAGE}")

    v0 = (
        "free_float_weighted",
        "tu_share_index_weight_monthly_snapshot",
        "current_index_weight_snapshot",
    )
    for day in sorted(by_day):
        period, quotes = max(p for p in periods if p <= day), by_day[day]
        total_w = avail_w = weighted = 0.0
        n_m = n_w = 0
        for _, wr in by_p[period].iterrows():
            w = float(wr["weight"])
            total_w, n_m = total_w + w, n_m + 1
            if (v := quotes.get(wr["symbol"])) is not None:
                n_w, avail_w, weighted = n_w + 1, avail_w + w, weighted + w * v
        wc, mc_r = (avail_w / total_w if total_w else 0.0), (n_w / n_m if n_m else 0.0)
        ex = kv(
            _SB_EX_KEYS,
            (*v0, period.isoformat(), n_m, n_w, round(mc_r, 6), round(wc, 6), MIN_WEIGHT_COVERAGE),
        )
        if mc_r < MIN_MEMBER_COVERAGE:
            out[day] = MetricValue("", None, MISSING_PARTIAL_MEMBER_COVERAGE, ex)
        elif total_w == 0 or wc < MIN_WEIGHT_COVERAGE:
            out[day] = MetricValue("", None, MISSING_PARTIAL_WEIGHT_COVERAGE, ex)
        else:
            out[day] = MetricValue("", weighted / avail_w, None, ex)
    return out


async def fetch_treasury_10y(client: Any, day_lo: date, day_hi: date) -> dict[date, float]:
    out: dict[date, float] = {}
    for yr in range(day_lo.year, day_hi.year + 1):
        df = await client.fetch_china_bond_yield(start_date=f"{yr}0101", end_date=f"{yr}1231")
        if df is None or not len(df):
            logger.warning("bond_china_yield(%d) 返回空", yr)
            continue
        for _, r in df[df["曲线名称"].astype(str).str.contains("中债国债收益率曲线")].iterrows():
            if (raw := r.get("10年")) is None or pd.isna(raw):
                continue
            d = r["日期"]
            day = d if isinstance(d, date) else pd.to_datetime(d).date()
            if day_lo <= day <= day_hi:
                out[day] = float(raw)
    return out


async def pe_by_day_index(db: Db, index_code: str, day_lo: date, day_hi: date) -> dict[date, float]:
    if index_code != ERP_PE_INDEX_CODE:
        raise ValueError(f"ERP 的 PE 底座只登记 {ERP_PE_INDEX_CODE}，收到 {index_code}")
    m = IndustryMetric
    q = mc.market_metric_stmt(
        m.period, m.value, keys=(ERP_PE_METRIC_KEY,), day_lo=day_lo, day_hi=day_hi
    )
    rows = (await db.execute(q.where(m.value.is_not(None)).order_by(m.period))).all()
    return {r.period: float(r.value) for r in rows}


def _row(day: date, metric: MetricValue) -> Row:
    k = metric.metric_key
    pub = published_at_for(day, _publish_time(k))
    return mc.metric_row(
        day, metric, _source_for(k), _TIERS[k], UNITS[k], pub, reg.MARKET_ACTIVITY_CALIBER_VERSION
    )


def _assert_seven_indices() -> None:
    if len(INDEX_TURNOVER_SPECS) != 7:
        raise RuntimeError(f"spec §S1.9 要求 7 个指数换手率，登记了 {len(INDEX_TURNOVER_SPECS)} 个")


def compute_day_metrics(
    day: date,
    *,
    turnover: tuple[float, int] | None,
    margin: Row | None,
    direct: dict[str, tuple[float, OptFloat]],
    self_built: dict[str, MetricValue],
    treasury: OptFloat,
    pe: OptFloat,
) -> dict[str, MetricValue]:
    _assert_seven_indices()
    out, mv = {}, MetricValue
    t_ex: Row = {"source": "daily_quotes.amount"}
    if turnover is not None:
        t_ex.update(n_rows=turnover[1], unit_native="千元")
    t_v, t_r = (turnover[0], None) if turnover else (None, MISSING_NO_QUOTE_ROWS)
    out["market_turnover_amount"] = mv("market_turnover_amount", t_v, t_r, t_ex)

    for s in INDEX_TURNOVER_SPECS:
        k = s.metric_key
        if s.source == SRC_INDEX_DAILYBASIC:
            base = kv(
                "ts_code caliber source_column upstream",
                (s.ts_code, "free_float", s.column, "tushare.index_dailybasic"),
            )
            if (pair := direct.get(s.ts_code)) is None:
                out[k] = mv(k, None, MISSING_INDEX_NOT_IN_SOURCE, base)
            else:
                out[k] = mv(
                    k,
                    pair[0],
                    None,
                    {**base, "index_name": s.label, "turnover_rate_total": pair[1]},
                )
        else:
            sb = kv(
                "ts_code index_name upstream",
                (s.ts_code, s.label, "self_built(index_weight × daily_basic)"),
            )
            if (val := self_built.get(s.ts_code)) is None:
                out[k] = mv(k, None, MISSING_SOURCE_EMPTY, {**sb, "caliber": "free_float_weighted"})
            else:
                out[k] = mv(k, val.value, val.missing_reason, {**sb, **val.extra})

    if margin is None:
        m_vals = {k: mv(k, None, MISSING_SOURCE_EMPTY) for k in MARGIN_KEYS}
    else:
        t, by_ex = margin["totals"], margin.get("by_exchange", {})
        ex = {
            "basis": "sum_of_exchanges",
            "n_exchanges": margin.get("n_exchanges", len(by_ex)),
            "by_exchange_yuan": by_ex,
        }
        m_vals = {
            k: mv(k, t[f] / d, None, dict(ex))
            for k, f, d in (
                ("margin_financing_balance", "rzye", YUAN_PER_YI),
                ("margin_short_balance", "rqye", YUAN_PER_YI),
                ("margin_financing_buy_ratio", "rzmre", 1.0),
            )
        }
    buy, denom = m_vals["margin_financing_buy_ratio"], (None if turnover is None else turnover[0])
    b_ex = {**buy.extra, "numerator_yuan": buy.value, "denominator_yi": denom}
    if buy.value is None or not denom:
        rsn = (
            (buy.missing_reason or MISSING_SOURCE_EMPTY)
            if buy.value is None
            else (MISSING_NO_QUOTE_ROWS if turnover is None else MISSING_ZERO_TURNOVER_DENOMINATOR)
        )
        m_vals["margin_financing_buy_ratio"] = mv("margin_financing_buy_ratio", None, rsn, b_ex)
    else:
        b_ex["formula"] = "融资买入额 / 全市场成交额 × 100"
        m_vals["margin_financing_buy_ratio"] = mv(
            "margin_financing_buy_ratio", buy.value / YUAN_PER_YI / denom * 100.0, None, b_ex
        )
    out.update(m_vals)

    if treasury is None:
        out["cn_treasury_yield_10y"] = mv(
            "cn_treasury_yield_10y",
            None,
            MISSING_SOURCE_EMPTY,
            {"upstream": "bond_china_yield(中债国债收益率曲线, 10年)"},
        )
    else:
        tr_ex = {
            "upstream": "yield.chinabond.com.cn (中债国债收益率曲线)",
            "curve": "中债国债收益率曲线",
            "term": "10年",
        }
        out["cn_treasury_yield_10y"] = mv("cn_treasury_yield_10y", treasury, None, tr_ex)

    ev = (ERP_PE_INDEX_NAME, ERP_PE_INDEX_CODE, ERP_PE_CALIBER, pe, treasury)
    erp_ex = kv("pe_index pe_index_code pe_caliber pe treasury_yield", ev)
    if not pe or treasury is None:
        out["erp_10y"] = mv(
            "erp_10y", None, MISSING_PE_MISSING if not pe else MISSING_TREASURY_MISSING, erp_ex
        )
    else:
        ey = 100.0 / pe
        out["erp_10y"] = mv(
            "erp_10y",
            ey - treasury,
            None,
            {**erp_ex, "formula": "1/PE × 100 − 10Y 国债收益率", "earnings_yield_pct": ey},
        )
    return out


@dataclass(frozen=True)
class BackfillStats:
    day_lo: date
    day_hi: date
    quote_days: int
    rows_upserted: int
    days_written: int
    per_metric_covered: dict[str, int]
    per_metric_null: dict[str, int]
    missing_reasons: dict[str, dict[str, int]]
    sources: dict[str, str]

    def as_dict(self) -> Row:
        return mc.dc_dict(self)


async def upsert_metric_range(
    db: Db, day_lo: date, day_hi: date, *, tushare: Any = None, akshare: Any = None
) -> BackfillStats:
    ts_c, ak_c = mc.tushare_client(tushare), mc.akshare_client(akshare)
    days = await _quote_days(db, day_lo, day_hi)
    turnover = await turnover_amount_by_day(db, day_lo, day_hi)
    margin = margin_by_day(await fetch_margin_frame(ts_c, day_lo, day_hi))
    direct = await fetch_direct_turnover(ts_c, INDEX_TURNOVER_SPECS, day_lo, day_hi)
    wf = {
        s.ts_code: await fetch_index_weight_frame(ts_c, s.ts_code)
        for s in INDEX_TURNOVER_SPECS
        if s.source == SRC_SELF_BUILT
    }
    cached_sb = await self_built_cached_days(db, day_lo, day_hi)
    sb = await self_built_turnover(db, wf, day_lo, day_hi, tushare=ts_c, skip_days=cached_sb)
    treasury, pe = (
        await fetch_treasury_10y(ak_c, day_lo, day_hi),
        await pe_by_day_index(db, ERP_PE_INDEX_CODE, day_lo, day_hi),
    )

    rows, tally = [], MetricTally(ALL_METRIC_KEYS)
    for day in days:
        d_d = {c: m[day] for c, m in direct.items() if day in m}
        s_d = {c: m[day] for c, m in sb.items() if day in m}
        kw: Row = dict(
            turnover=turnover.get(day), margin=margin.get(day), direct=d_d, self_built=s_d
        )
        vals = compute_day_metrics(day, **kw, treasury=treasury.get(day), pe=pe.get(day))
        for k in INGEST_METRIC_KEYS:
            if day in cached_sb.get(k, ()):
                tally.cov[k] += 1
            else:
                tally.add(vals[k])
                rows.append(_row(day, vals[k]))
        (tally.nulls if pe.get(day) is None else tally.cov)[ERP_PE_METRIC_KEY] += 1
    for day in sorted(set(treasury) - set(days)):
        kw0: Row = dict(turnover=None, margin=None, direct={}, self_built={})
        vals = compute_day_metrics(day, **kw0, treasury=treasury[day], pe=pe.get(day))
        for k in ERP_EXTENSION_KEYS:
            tally.add(vals[k])
            rows.append(_row(day, vals[k]))

    up, srcs = await upsert_metric_rows(db, rows), {k: _source_for(k) for k in ALL_METRIC_KEYS}
    sr = tally.sorted_reasons()
    return BackfillStats(day_lo, day_hi, len(days), up, len(days), tally.cov, tally.nulls, sr, srcs)


async def ingest_erp_pe(db: Db, day_lo: date, day_hi: date, *, tushare: Any = None) -> int:
    c, flds = mc.tushare_client(tushare), "ts_code,trade_date,close,pe,pe_ttm,pb,total_mv"

    def _f(s: str, e: str) -> Any:
        return c.fetch_index_dailybasic(
            ts_code=ERP_PE_INDEX_CODE, start_date=s, end_date=e, fields=flds
        )

    df = await mc.fetch_chunked_frames(_f, day_lo, day_hi, 5 * 365)
    rows: Rows = []
    bv = (ERP_PE_INDEX_CODE, ERP_PE_INDEX_NAME, ERP_PE_CALIBER, "tushare.index_dailybasic")
    base = kv("index_code index_name caliber upstream", bv)
    for _, r in df.iterrows() if len(df) else []:
        pe, day = r.get("pe"), datetime.strptime(str(r["trade_date"]), "%Y%m%d").date()
        ec = {
            d: float(r[s])
            for s, d in (("pe_ttm", "pe_ttm"), ("pb", "pb"), ("total_mv", "total_mv_wan"))
            if not pd.isna(r.get(s))
        }
        mv = MetricValue(
            ERP_PE_METRIC_KEY, None if pd.isna(pe) else float(pe), None, {**base, **ec}
        )
        pub, cal = published_at_for(day, MARKET_CLOSE), reg.MARKET_ACTIVITY_CALIBER_VERSION
        rows.append(mc.metric_row(day, mv, "tushare_index_dailybasic", "official", "倍", pub, cal))
    return await upsert_metric_rows(db, rows)


async def upsert_metric_rows(db: Db, rows: Rows) -> int:
    return await mc.upsert_metric_rows_batched(db, rows, upsert_fn=metric_repo.upsert_metrics)


_upsert_batched = upsert_metric_rows


async def backfill_market_activity(
    db: Db, *, day_hi: OptDate = None, lookback_days: int = 1900
) -> BackfillStats:
    day_hi = day_hi or await mc.max_quote_date(db)
    day_lo = day_hi - timedelta(days=lookback_days)
    await ingest_erp_pe(db, day_lo, day_hi)
    stats = await upsert_metric_range(db, day_lo, day_hi)
    await db.commit()
    return stats


async def metric_coverage(
    db: Db, *, day_lo: OptDate = None, day_hi: OptDate = None
) -> list[MetricCoverage]:
    ks = INGEST_METRIC_KEYS
    return await mc.quote_day_metric_coverage(
        db, ks, filter_keys=ks, day_lo=day_lo, day_hi=day_hi, quote_days_fn=_quote_days
    )


@dataclass(frozen=True)
class PitAuditRow:
    metric_key: str
    rows: int
    with_published_at: int
    with_caliber: int
    calibers: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return self.rows == self.with_published_at == self.with_caliber

    def as_dict(self) -> Row:
        return mc.dc_dict(self, ok=self.ok)


async def pit_audit(db: Db, day_lo: OptDate = None, day_hi: OptDate = None) -> list[PitAuditRow]:
    m = IndustryMetric
    cols = (
        m.metric_key,
        func.count().label("rows"),
        func.count(m.published_at).label("with_published_at"),
        func.count(m.caliber_version).label("with_caliber"),
        func.array_agg(func.distinct(m.caliber_version)).label("calibers"),
    )
    q = (
        mc.market_metric_stmt(*cols, day_lo=day_lo, day_hi=day_hi)
        .group_by(m.metric_key)
        .order_by(m.metric_key)
    )
    out: list[PitAuditRow] = []
    for r in (await db.execute(q)).all():
        cs = tuple(sorted(str(c) for c in (r.calibers or []) if c))
        out.append(
            PitAuditRow(
                str(r.metric_key), int(r.rows), int(r.with_published_at), int(r.with_caliber), cs
            )
        )
    return out
