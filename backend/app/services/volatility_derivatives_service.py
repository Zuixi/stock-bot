"""§S1.10 volatility (QVIX) and index futures basis/discount rate metrics -> industry_metrics."""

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
    MetricCoverage,
    MetricTally,
    MetricValue,
    OptDate,
    OptFloat,
    Row,
    Rows,
    kv,
)
from app.services.market_activity_service import upsert_metric_rows

logger = logging.getLogger(__name__)
_CN_TZ, _parse_day = mc.CN_TZ, mc.parse_day
QVIX_PUBLISH, FUTURES_SETTLE_PUBLISH = dtime(15, 0), dtime(16, 0)
MISSING_SOURCE_NOT_UPDATED, MISSING_QVIX_BEFORE_LISTING = (
    "source_not_updated",
    "qvix_before_option_listing",
)
MISSING_SPOT_INDEX, MISSING_FUTURES_LEG = "spot_index_missing", "futures_leg_missing"
MISSING_BASIS_SPOT_ZERO = "basis_spot_zero"
FUT_DAILY_ROW_CAP, FUT_DAILY_CHUNK_DAYS, SPOT_INDEX_CHUNK_DAYS = 2000, 3 * 365, 5 * 365
MAX_ABS_BASIS_RATIO, DAYS_PER_YEAR = 0.20, 365.0

UNITS: dict[str, str | None] = {
    **{k: "%" for _s, k, _n, _l in reg.QVIX_SPECS},
    **{k: "点" for _p, _c, k, _sc, _sn in reg.FUTURES_BASIS_SPECS},
    **{k: "%" for _p, k, _n, _bk in reg.DISCOUNT_RATE_SPECS},
}
INGEST_METRIC_KEYS = ALL_METRIC_KEYS = tuple(UNITS)
QVIX_KEYS: tuple[str, ...] = tuple(k for _s, k, _n, _d in reg.QVIX_SPECS)
BASIS_KEYS: tuple[str, ...] = tuple(k for _p, _c, k, _sc, _sn in reg.FUTURES_BASIS_SPECS)
DISCOUNT_RATE_KEYS: dict[str, tuple[str, str]] = {
    k: (p, bk) for p, k, _n, bk in reg.DISCOUNT_RATE_SPECS
}
DISCOUNT_KEY_BY_PRODUCT: dict[str, str] = {p: k for k, (p, _b) in DISCOUNT_RATE_KEYS.items()}
QVIX_SERIES_TO_KEY: dict[str, str] = {s: k for s, k, _n, _d in reg.QVIX_SPECS}
QVIX_OPTION_LISTED: dict[str, date] = {s: date.fromisoformat(d) for s, _k, _n, d in reg.QVIX_SPECS}
FUTURES_PRODUCTS: dict[str, tuple[str, str, str]] = {
    p: (c, sc, sn) for p, c, _k, sc, sn in reg.FUTURES_BASIS_SPECS
}
BASIS_KEY_BY_PRODUCT: dict[str, str] = {p: k for p, _c, k, _sc, _sn in reg.FUTURES_BASIS_SPECS}
_TIERS = {
    **dict.fromkeys(QVIX_KEYS, "highfreq"),
    **dict.fromkeys((*BASIS_KEYS, *DISCOUNT_RATE_KEYS), "derived"),
}

mc.assert_key_sets_match(
    "volatility_derivatives_service", ALL_METRIC_KEYS, reg.VOLATILITY_DERIVATIVES_ALL_KEYS
)
mc.assert_key_sets_match(
    "volatility_derivatives_service", INGEST_METRIC_KEYS, reg.VOLATILITY_DERIVATIVES_METRIC_KEYS
)
_SIGN_HINT = "正=升水（期货高于现货）负=贴水（期货低于现货）"


def _publish_time(k: str) -> dtime:
    return FUTURES_SETTLE_PUBLISH if (k in BASIS_KEYS or k in DISCOUNT_RATE_KEYS) else QVIX_PUBLISH


def _source_for(k: str) -> str:
    return "akshare_optbbs_qvix" if k in QVIX_KEYS else "tushare_fut_daily+index_daily"


async def fetch_trade_days(client: Any, day_lo: date, day_hi: date) -> list[date]:
    lo, hi = day_lo.strftime("%Y%m%d"), day_hi.strftime("%Y%m%d")
    df = await client.fetch_trade_cal(exchange="SSE", start_date=lo, end_date=hi)
    if df is None or not len(df):
        raise RuntimeError(f"trade_cal(SSE, {day_lo}..{day_hi}) 返回 0 行")
    return [
        d for d in sorted({_parse_day(v) for v in df["cal_date"].tolist()}) if day_lo <= d <= day_hi
    ]


@dataclass(frozen=True)
class QvixSeries:
    series: str
    metric_key: str
    listed: date
    raw_days: frozenset[date]
    value_days: dict[date, float]
    non_trading_rows: int


async def fetch_qvix_series(
    akshare: Any, day_lo: date, day_hi: date, *, trade_days: set[date]
) -> dict[str, QvixSeries]:
    out: dict[str, QvixSeries] = {}
    for series, metric_key, _name, _listed_raw in reg.QVIX_SPECS:
        df = await akshare.fetch_qvix(series)
        if df is None or not len(df):
            raise RuntimeError(f"QVIX series={series}（{metric_key}）返回 0 行")
        for col in ("date", "close"):
            if col not in df.columns:
                raise RuntimeError(f"QVIX series={series} 缺列 {col!r}（{list(df.columns)}）")
        fr = df.copy()
        fr["period"] = [_parse_day(v) for v in fr["date"].tolist()]
        fr["value"] = pd.to_numeric(fr["close"], errors="coerce")
        nn = fr[fr["value"].notna()]
        if not len(nn):
            raise RuntimeError(f"QVIX series={series} close 整列为空")
        first_nn, listed = min(nn["period"].tolist()), QVIX_OPTION_LISTED[series]
        if first_nn != listed:
            raise RuntimeError(f"QVIX series={series} 首个非空日={first_nn} != 上市日={listed}")
        win = fr[(fr["period"] >= day_lo) & (fr["period"] <= day_hi)]
        if not len(win):
            raise RuntimeError(f"QVIX series={series} 在窗口 {day_lo}..{day_hi} 内 0 行")
        raw_days = frozenset(win["period"].tolist())
        val_days = {
            _parse_day(r["period"]): float(r["value"])
            for _, r in win[win["value"].notna()].iterrows()
        }
        non_tr = sorted(d for d in raw_days if d not in trade_days)
        if non_tr:
            logger.warning(
                "QVIX %s 非交易日 %d 行不落库: %s",
                series,
                len(non_tr),
                [d.isoformat() for d in non_tr],
            )
        out[series] = QvixSeries(series, metric_key, listed, raw_days, val_days, len(non_tr))
    return out


_QVIX_STATIC = {
    "caliber": "close",
    "upstream": "akshare.index_option_*_qvix ← optbbs.com 静态 CSV",
    "source_tier_note": "第三方编制（官方 iVIX 自 2018-02-22 暂停发布）",
}


def qvix_metrics_for_day(
    day: date, *, series_frames: dict[str, QvixSeries]
) -> dict[str, MetricValue]:
    out: dict[str, MetricValue] = {}
    for series, f in series_frames.items():
        if day < f.listed:
            continue
        iso, val = f.listed.isoformat(), f.value_days.get(day)
        ex = {**_QVIX_STATIC, "series": series, "option_listed_from": iso, "expected_from": iso}
        rsn = None if val is not None else MISSING_SOURCE_NOT_UPDATED
        out[f.metric_key] = MetricValue(f.metric_key, val, rsn, ex)
    return out


async def fetch_futures_continuous(
    client: Any, contract: str, day_lo: date, day_hi: date
) -> pd.DataFrame:
    fn = lambda s, e: client.fetch_fut_daily(ts_code=contract, start_date=s, end_date=e)  # noqa: E731
    return await mc.fetch_chunked_frames(
        fn,
        day_lo,
        day_hi,
        FUT_DAILY_CHUNK_DAYS,
        row_cap=FUT_DAILY_ROW_CAP,
        label=f"fut_daily({contract})",
    )


async def fetch_spot_index(client: Any, spot_code: str, day_lo: date, day_hi: date) -> pd.DataFrame:
    fn = lambda s, e: client.fetch_index_daily(ts_code=spot_code, start_date=s, end_date=e)  # noqa: E731
    return await mc.fetch_chunked_frames(fn, day_lo, day_hi, SPOT_INDEX_CHUNK_DAYS)


@dataclass(frozen=True)
class FuturesLeg:
    product: str
    contract: str | None
    fut_settle: OptFloat
    fut_close: OptFloat
    spot_close: OptFloat
    expected_from: date
    delist_date: OptDate = None
    multiplier: OptFloat = None


_BASIS_K = "product contract spot_index spot_index_name sign_convention sign_hint expected_from"
_DISC_STATIC = {
    "formula": "基差 / 现货指数收盘 × 100（符号与基差一致：负=贴水）",
    "annualized_note": "本值为**不年化**（非年化）口径；年化口径见 annualized_pct",
}


def basis_metrics_for_day(day: date, *, legs: dict[str, FuturesLeg]) -> dict[str, MetricValue]:
    out: dict[str, MetricValue] = {}
    for prod, leg in legs.items():
        _, sc, sn = FUTURES_PRODUCTS[prod]
        bk, dk = BASIS_KEY_BY_PRODUCT[prod], DISCOUNT_KEY_BY_PRODUCT.get(prod)
        ef = leg.expected_from.isoformat()
        shared = kv(_BASIS_K, (prod, leg.contract, sc, sn, "futures_minus_spot", _SIGN_HINT, ef))
        mult = {"multiplier": leg.multiplier} if leg.multiplier is not None else {}
        src = {
            "futures_source": "tushare.fut_daily(主力连续)",
            "spot_source": reg.SPOT_INDEX_SOURCE,
        }
        base = {**shared, **src, **mult}
        px = kv("fut_settle fut_close spot_close", (leg.fut_settle, leg.fut_close, leg.spot_close))
        miss = (
            MISSING_FUTURES_LEG
            if leg.fut_settle is None
            else (
                MISSING_SPOT_INDEX
                if leg.spot_close is None
                else (MISSING_BASIS_SPOT_ZERO if leg.spot_close == 0 else None)
            )
        )
        if miss is not None:
            out[bk] = MetricValue(bk, None, miss, {**base, **px})
            if dk:
                d_m = kv(
                    "basis_metric_key fut_settle spot_close", (bk, leg.fut_settle, leg.spot_close)
                )
                out[dk] = MetricValue(dk, None, miss, {**base, **d_m})
            continue

        assert leg.spot_close is not None and leg.fut_settle is not None
        basis = leg.fut_settle - leg.spot_close
        if abs(basis) / leg.spot_close > MAX_ABS_BASIS_RATIO:
            raise RuntimeError(
                f"{prod}@{day} 基差/现货 = {basis / leg.spot_close:+.2%} 超出合理上界 "
                f"{MAX_ABS_BASIS_RATIO:.0%}（结算价={leg.fut_settle} 现货={leg.spot_close}）"
            )
        dtd = (leg.delist_date - day).days if leg.delist_date is not None else 0
        bc = {"basis_close": leg.fut_close - leg.spot_close} if leg.fut_close is not None else {}
        dl = {"days_to_delivery": dtd} if dtd > 0 else {}
        out[bk] = MetricValue(
            bk, basis, None, {**base, **px, "formula": "fut_settle - spot_close", **bc, **dl}
        )
        if dk:
            rate = basis / leg.spot_close * 100.0
            ann = (
                {"days_to_delivery": dtd, "annualized_pct": rate * DAYS_PER_YEAR / float(dtd)}
                if dtd > 0
                else {}
            )
            d0 = {"basis_metric_key": bk, "basis": basis, "spot_close": leg.spot_close, **ann}
            out[dk] = MetricValue(dk, rate, None, {**shared, **_DISC_STATIC, **d0})
    return out


def _row(day: date, m: MetricValue) -> Row:
    k, pub = m.metric_key, mc.published_at_for(day, _publish_time(m.metric_key))
    cal = reg.VOLATILITY_DERIVATIVES_CALIBER_VERSION
    return mc.metric_row(day, m, _source_for(k), _TIERS[k], UNITS[k], pub, cal)


@dataclass(frozen=True)
class BackfillStats:
    day_lo: date
    day_hi: date
    trade_days: int
    rows_upserted: int
    per_metric_covered: dict[str, int]
    per_metric_null: dict[str, int]
    missing_reasons: dict[str, dict[str, int]]
    sources: dict[str, str]
    qvix_non_trading_rows_dropped: int

    def as_dict(self) -> Row:
        return mc.dc_dict(self)


async def upsert_metric_range(
    db: Db, day_lo: date, day_hi: date, *, tushare: Any = None, akshare: Any = None
) -> BackfillStats:
    ts_c, ak_c = mc.tushare_client(tushare), mc.akshare_client(akshare)
    trade_days = await fetch_trade_days(ts_c, day_lo, day_hi)
    qvix_frames = await fetch_qvix_series(ak_c, day_lo, day_hi, trade_days=set(trade_days))
    basic = await ts_c.fetch_fut_basic(exchange="CFFEX")
    if basic is None or not len(basic):
        raise RuntimeError("fut_basic(exchange='CFFEX') 返回 0 行")
    dl_m: dict[str, date] = {}
    ml_m: dict[str, float] = {}
    fl_m: dict[str, date] = {}
    for _, r in basic.iterrows():
        code = str(r["ts_code"])
        if not pd.isna(r.get("delist_date")):
            dl_m[code] = _parse_day(r["delist_date"])
        if not pd.isna(r.get("multiplier")):
            ml_m[code] = float(r["multiplier"])
        if not pd.isna(r.get("list_date")):
            fc, ld = str(r.get("fut_code") or ""), _parse_day(r["list_date"])
            fl_m[fc] = min(fl_m.get(fc, ld), ld)

    legs_by_day: dict[date, dict[str, FuturesLeg]] = {d: {} for d in trade_days}
    lo_s, hi_s = day_lo.strftime("%Y%m%d"), day_hi.strftime("%Y%m%d")
    for prod, (contract, spot_code, _) in FUTURES_PRODUCTS.items():
        fut_df = await fetch_futures_continuous(ts_c, contract, day_lo, day_hi)
        if not len(fut_df):
            logger.warning("fut_daily(%s) %s..%s 返回 0 行", contract, day_lo, day_hi)
            continue
        spot_df = await fetch_spot_index(ts_c, spot_code, day_lo, day_hi)
        if not len(spot_df):
            raise RuntimeError(f"index_daily({spot_code}) 在 {day_lo}..{day_hi} 返回 0 行")
        mp = await ts_c.fetch_fut_mapping(contract, start_date=lo_s, end_date=hi_s)
        c_by = (
            {_parse_day(r["trade_date"]): str(r["mapping_ts_code"]) for _, r in mp.iterrows()}
            if mp is not None and len(mp)
            else {}
        )
        s_m, cl_m, sp_m = (
            mc.frame_col_by_day(fut_df, "settle"),
            mc.frame_col_by_day(fut_df, "close"),
            mc.frame_col_by_day(spot_df, "close"),
        )
        exp_from = fl_m.get(prod, min(_parse_day(v) for v in fut_df["trade_date"].tolist()))
        for day in trade_days:
            if day >= exp_from:
                m = c_by.get(day)
                dl, ml = (dl_m.get(m), ml_m.get(m)) if m else (None, None)
                legs_by_day[day][prod] = FuturesLeg(
                    prod, m, s_m.get(day), cl_m.get(day), sp_m.get(day), exp_from, dl, ml
                )

    rows: Rows = []
    tally, produced = MetricTally(ALL_METRIC_KEYS), set()
    for day in trade_days:
        qv = qvix_metrics_for_day(day, series_frames=qvix_frames)
        bv = basis_metrics_for_day(day, legs=legs_by_day.get(day, {}))
        for key, metric in {**qv, **bv}.items():
            produced.add(key)
            tally.add(metric)
            rows.append(_row(day, metric))
    if produced != set(INGEST_METRIC_KEYS):
        raise RuntimeError(
            f"窗口内未产出全部 11 个指标：缺={sorted(set(INGEST_METRIC_KEYS) - produced)}"
        )
    up, srcs = await upsert_metric_rows(db, rows), {k: _source_for(k) for k in ALL_METRIC_KEYS}
    dropped, sr = sum(f.non_trading_rows for f in qvix_frames.values()), tally.sorted_reasons()
    return BackfillStats(
        day_lo, day_hi, len(trade_days), up, tally.cov, tally.nulls, sr, srcs, dropped
    )


async def latest_source_day(*, tushare: Any = None) -> OptDate:
    ts_c = mc.tushare_client(tushare)
    lo, hi = (date.today() - timedelta(days=30)).strftime("%Y%m%d"), date.today().strftime("%Y%m%d")
    best: OptDate = None
    for contract, _, _ in FUTURES_PRODUCTS.values():
        fr = await ts_c.fetch_fut_daily(ts_code=contract, start_date=lo, end_date=hi)
        if fr is not None and len(fr):
            lat = max(_parse_day(v) for v in fr["trade_date"].tolist())
            best = lat if best is None else max(best, lat)
    return best


async def backfill_volatility_derivatives(
    db: Db, *, day_hi: OptDate = None, lookback_days: int = 6100
) -> BackfillStats:
    day_hi = day_hi or await latest_source_day()
    if day_hi is None:
        raise RuntimeError("期货腿近 30 天无交易日 —— 无法确定回补右端")
    stats = await upsert_metric_range(db, day_hi - timedelta(days=lookback_days), day_hi)
    await db.commit()
    return stats


async def metric_coverage(
    db: Db, *, day_lo: OptDate = None, day_hi: OptDate = None
) -> list[MetricCoverage]:
    rows, by_m = await mc.coverage_buckets(
        db, INGEST_METRIC_KEYS, day_lo=day_lo, day_hi=day_hi, with_expected_from=True
    )
    uni = {r.period for r in rows}
    out: list[MetricCoverage] = []
    for k in INGEST_METRIC_KEYS:
        mr = by_m.get(k, [])
        pf, pt, cnt, cov, nul, rsn, per = mc.summarize_coverage_bucket(mr)
        if not per:
            out.append(MetricCoverage(k, None, None, 0, 0, 0, [], {}))
            continue
        exp = [date.fromisoformat(str(r.expected_from)) for r in mr if r.expected_from]
        lo, hi = min(exp) if exp else min(per), max(uni) if uni else max(per)
        miss = sorted(d for d in uni if lo <= d <= hi and d not in per)
        out.append(MetricCoverage(k, pf, pt, cnt, cov, nul, miss, rsn))
    return out


async def count_rows(db: Db) -> int:
    return await mc.count_market_metrics(db, INGEST_METRIC_KEYS)
