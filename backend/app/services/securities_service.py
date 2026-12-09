"""ETF / 可转债日线采集（TuShare）与行业序列查询服务。"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from app.core.providers import tushare_client as tc
from app.models.securities import CbDaily, FundEtfDaily
from app.repositories import securities_repo as repo
from app.schemas.industry import IndustrySecuritiesOut, SecurityDailyPointOut, SecuritySeriesOut
from app.services.industry_metric_service import UnknownIndustryError
from app.services.industry_registry import IndustryConfig, get_industry
from app.services.universe_ingest import AnyDict, Sess, to_float

if TYPE_CHECKING:
    from app.core.providers.tushare_client import TuShareClient

logger = logging.getLogger(__name__)
SEC_TYPE_ETF, SEC_TYPE_CB = "etf", "cb"
SEC_TYPES, SCHEDULED_BACKFILL_DAYS = (SEC_TYPE_ETF, SEC_TYPE_CB), 10
_OHLCV = "open high low close pre_close volume amount".split()


def _require_industry(key: str) -> IndustryConfig:
    cfg = get_industry(key)
    if cfg is None or not cfg.is_industry:
        raise UnknownIndustryError(f"Industry '{key}' is not configured in registry")
    return cfg


def map_daily_rows(records: Sequence[Mapping[str, Any]]) -> list[AnyDict]:
    rows: list[AnyDict] = []
    dcache: dict[str, date] = {}
    append, fromiso = rows.append, date.fromisoformat
    for r in records:
        try:
            td = str(r["trade_date"])
            if (d := dcache.get(td)) is None:
                d = dcache[td] = fromiso(f"{td[:4]}-{td[4:6]}-{td[6:8]}")
            close = float(r["close"])
            if close <= 0:
                raise ValueError(f"non-positive close {close}")
            g = r.get
            append(
                {
                    "ts_code": str(r["ts_code"]),
                    "trade_date": d,
                    "close": close,
                    "open": float(v) if (v := g("open")) is not None else None,
                    "high": float(v) if (v := g("high")) is not None else None,
                    "low": float(v) if (v := g("low")) is not None else None,
                    "pre_close": float(v) if (v := g("pre_close")) is not None else None,
                    "volume": float(v) if (v := g("vol")) is not None else None,
                    "amount": float(v) if (v := g("amount")) is not None else None,
                }
            )
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning(f"Skip malformed securities daily row ({exc}): {r!r}")
    return rows


def build_code_series(ts_code: str, name: str | None, rows: list[Any]) -> SecuritySeriesOut:
    pts = [
        SecurityDailyPointOut(
            trade_date=r.trade_date, **{a: to_float(getattr(r, a)) for a in _OHLCV}
        )
        for r in rows
    ]
    latest = pts[-1] if pts else None
    has_px = latest is not None and latest.close is not None and bool(latest.pre_close)
    pct = (
        round((latest.close - latest.pre_close) / latest.pre_close * 100, 2)
        if (has_px and latest and latest.close is not None and latest.pre_close)
        else None
    )
    return SecuritySeriesOut(ts_code=ts_code, name=name, latest=latest, change_pct=pct, series=pts)


async def ingest_industry_securities(
    db: Sess,
    industry_key: str = "pig",
    backfill_days: int = 365,
    client: TuShareClient | None = None,
) -> AnyDict:
    cfg, client = _require_industry(industry_key), client or tc.get_tushare_client()
    end, start = (e := date.today()), e - timedelta(days=backfill_days)
    s_s, e_s, counts, errs = f"{start:%Y%m%d}", f"{end:%Y%m%d}", {"etf": 0, "cb": 0}, []
    for k, codes, fetch, upsert, lbl in (
        ("etf", cfg.etf_codes, client.fetch_fund_daily, repo.upsert_fund_etf_daily, "fund_daily"),
        ("cb", cfg.cb_codes, client.fetch_cb_daily, repo.upsert_cb_daily, "cb_daily"),
    ):
        for code in codes:
            try:
                df = await fetch(ts_code=code, start_date=s_s, end_date=e_s)
                counts[k] += await upsert(db, map_daily_rows(df.to_dict("records")))
            except Exception as exc:
                logger.warning(f"{lbl} {code} fetch failed (skipped): {exc}")
                errs.append(f"{lbl} {code}: {exc}")
    win = {"start": start.isoformat(), "end": end.isoformat()}
    r1: AnyDict = {"industry_key": cfg.key, "backfill_days": backfill_days, "window": win}
    r2: AnyDict = {
        "etf_codes": cfg.etf_codes,
        "cb_codes": cfg.cb_codes,
        "etf_upserted": counts["etf"],
    }
    return {**r1, **r2, "cb_upserted": counts["cb"], "errors": errs}


async def get_industry_securities(
    db: Sess, industry_key: str, sec_type: str, limit: int = 90
) -> IndustrySecuritiesOut:
    if sec_type not in SEC_TYPES:
        raise ValueError(f"Unknown securities type: {sec_type} (expected one of {SEC_TYPES})")
    cfg = _require_industry(industry_key)
    model, codes = (
        (FundEtfDaily, cfg.etf_codes) if sec_type == SEC_TYPE_ETF else (CbDaily, cfg.cb_codes)
    )
    series = []
    for c in codes:
        rows = await repo.get_daily_series(db, model, c, limit=limit)
        series.append(build_code_series(c, cfg.securities_names.get(c), rows))
    return IndustrySecuritiesOut(type=sec_type, codes=series)
