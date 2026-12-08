"""财务报表与派生指标采集入库服务（TuShare 三表 + fina_indicator）。"""

from __future__ import annotations

import hashlib
import json
import logging
import math
from datetime import UTC, date, datetime
from typing import Any

import pandas as pd

from app.core.providers.tushare_client import TuShareClient, get_tushare_client
from app.models.financial import FinancialReportVersion
from app.models.stock import Stock
from app.repositories import financial_repo, stock_repo
from app.services import universe_ingest as ui
from app.services.data_saver import DataSaver

logger = logging.getLogger(__name__)
_INCOME_FIELDS = (
    "revenue operate_cost operate_profit total_profit n_income n_income_attr_p "
    "deduct_n_income sell_exp admin_exp fin_exp rd_exp basic_eps diluted_eps"
).split()
_BALANCE_FIELDS = (
    "total_assets total_liab total_hldr_eqy_exc_min_int total_hldr_eqy_inc_min_int "
    "money_cap accounts_receiv inventories fix_assets intan_assets "
    "st_borrow lt_borrow st_note_payable bond_payable"
).split()
_CASHFLOW_FIELDS = (
    "n_cashflow_act n_cashflow_inv_act n_cashflow_fin_act c_cash_equ_end_period "
    "c_paid_goods_s c_paid_to_for_empl c_paid_for_taxes c_recp_from_release_sale_sg"
).split()
_PM_SPEC = (
    "roe:roe:% roe_dt:roe_dt:% gross_margin:grossprofit_margin:% net_margin:netprofit_margin:% "
    "debt_to_asset:debt_to_assets:% current_ratio:current_ratio:ratio "
    "quick_ratio:quick_ratio:ratio eps:eps:CNY bps:bps:CNY "
    "revenue_yoy:or_yoy:% profit_yoy:netprofit_yoy:%"
)
_PROVIDER_METRICS = [tuple(s.split(":")) for s in _PM_SPEC.split()]
_FETCHERS = (
    ("income", "fetch_income"),
    ("balancesheet", "fetch_balance_sheet"),
    ("cashflow", "fetch_cash_flow"),
    ("fina_indicator", "fetch_financial_indicator"),
)
_parse_date = ui.parse_listing_date


def _pct(base: float | None, part: float | None) -> float | None:
    return None if base is None or part is None or base == 0 else (part / base) * 100.0


_Rows = list[ui.AnyDict]


def _num(v: Any) -> float | None:
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _index_by_end_date(df: pd.DataFrame) -> dict[date, _Rows]:
    out: dict[date, _Rows] = {}
    if df is not None and not df.empty:
        for rec in df.to_dict("records"):
            if (ed := _parse_date(rec.get("end_date"))) is not None:
                out.setdefault(ed, []).append({k: ui._to_builtin(v) for k, v in rec.items()})
    return out


class FinancialIngestService:
    """Ingest one stock's financial statements/metrics from TuShare."""

    def __init__(self, client: TuShareClient | None = None, saver: DataSaver | None = None) -> None:
        self.client, self.saver = client or get_tushare_client(), saver or DataSaver()

    async def ingest_stock_financials(
        self, db: ui.Sess, *, exchange: str, symbol: str, start_date: str = "", end_date: str = ""
    ) -> ui.AnyDict:
        if (stock := await stock_repo.get_stock_by_symbol(db, exchange, symbol)) is None:
            raise ValueError(f"Stock not found: {exchange}/{symbol}")
        ts_code, now = f"{symbol}.{ui.EXCHANGE_TO_TS_SUFFIX.get(exchange, '')}", datetime.now(UTC)
        kw = {"ts_code": ts_code, "start_date": start_date, "end_date": end_date}
        maps: dict[str, dict[date, _Rows]] = {}
        for ds, fn_name in _FETCHERS:
            df = await getattr(self.client, fn_name)(**kw)
            await self.save_raw_dataset(db, stock, ds, df, now)
            maps[ds] = _index_by_end_date(df)
        end_dates = sorted({d for m in maps.values() for d in m})
        for pe in end_dates:
            await self._ingest_period(
                db, stock, ts_code, pe, now, *(maps[k].get(pe, []) for k, _ in _FETCHERS)
            )
        return {"stock_id": stock.id, "ts_code": ts_code, "periods_processed": len(end_dates)}

    async def save_raw_dataset(
        self, db: ui.Sess, stock: Stock, dataset: str, df: pd.DataFrame, now: datetime
    ) -> None:
        if df is None or df.empty:
            return
        await self.saver.save_dataframe(dataset, df, {"ts_code": stock.id}, exchange=stock.exchange)
        for rec in df.to_dict("records"):
            payload = {k: ui._to_builtin(v) for k, v in rec.items()}
            ph = hashlib.sha256(
                json.dumps(payload, sort_keys=True, default=str).encode()
            ).hexdigest()
            k1: ui.AnyDict = {"source": "tushare", "dataset": dataset, "stock_id": stock.id}
            k2: ui.AnyDict = {
                "ts_code": rec.get("ts_code"),
                "request_params": {},
                "payload": payload,
            }
            k3: ui.AnyDict = {
                "source_record_key": str(rec.get("ts_code", "")),
                "payload_hash": ph,
                "fetched_at": now,
            }
            await financial_repo.save_raw_record(db, **k1, **k2, **k3)

    async def _ingest_period(
        self,
        db: ui.Sess,
        stock: Stock,
        ts_code: str,
        end_date: date,
        now: datetime,
        inc_r: _Rows,
        bal_r: _Rows,
        cf_r: _Rows,
        ind_r: _Rows,
    ) -> FinancialReportVersion:
        inc, bal, cf, ind = (r[0] if r else {} for r in (inc_r, bal_r, cf_r, ind_r))
        rtype = {3: "Q1", 6: "H1", 9: "Q3"}.get(end_date.month, "FY")
        ann = _parse_date(
            next((d.get("ann_date") for d in (inc, bal, cf, ind) if d.get("ann_date")), None)
        )
        f_ann = _parse_date(
            next((d.get("f_ann_date") for d in (inc, bal, cf) if d.get("f_ann_date")), None)
        )
        uf = str(inc.get("update_flag") or bal.get("update_flag") or "") or None
        v1: ui.AnyDict = {
            "stock_id": stock.id,
            "ts_code": ts_code,
            "end_date": end_date,
            "report_type": rtype,
        }
        v2: ui.AnyDict = {
            "ann_date": ann,
            "f_ann_date": f_ann,
            "comp_type": "1",
            "source": "tushare",
        }
        v3: ui.AnyDict = {
            "currency": "CNY",
            "source_record_key": f"{ts_code}:{end_date}:{rtype}",
            "update_flag": uf,
        }
        v4: ui.AnyDict = {"quality_status": "reported", "as_of": now, "raw_record_id": None}
        ver = await financial_repo.upsert_report_version(db, **v1, **v2, **v3, **v4)
        for fn, row, cols in (
            (financial_repo.upsert_income_facts, inc, _INCOME_FIELDS),
            (financial_repo.upsert_balance_facts, bal, _BALANCE_FIELDS),
            (financial_repo.upsert_cashflow_facts, cf, _CASHFLOW_FIELDS),
        ):
            await fn(db, ver.id, {k: _num(row.get(k)) for k in cols})
        rev, cost, ni = (_num(inc.get(k)) for k in ("revenue", "operate_cost", "n_income_attr_p"))
        assets, liab, eq = (
            _num(bal.get(k)) for k in ("total_assets", "total_liab", "total_hldr_eqy_exc_min_int")
        )
        ocf = _num(cf.get("n_cashflow_act"))
        gm = _pct(rev, rev - cost) if (rev is not None and cost is not None) else None
        derived: list[tuple[str, float | None, str]] = [
            ("gross_margin", gm, "%"),
            ("net_margin", _pct(rev, ni), "%"),
            ("debt_to_asset", _pct(assets, liab), "%"),
            ("roe_calc", _pct(eq, ni) if eq else None, "%"),
            ("ocf_to_net_profit", (ocf / ni) if (ocf is not None and ni) else None, "ratio"),
            ("equity_multiplier", (assets / eq) if (assets and eq) else None, "ratio"),
        ]
        items = [
            (k, v, u, "calculated_from_statement", "derived")
            for k, v, u in derived
            if v is not None and math.isfinite(v) and -999 <= v <= 999
        ] + [
            (k, v, u, "reported_by_provider", "reported")
            for k, src, u in _PROVIDER_METRICS
            if (v := _num(ind.get(src))) is not None
        ]
        b1: ui.AnyDict = {
            "stock_id": stock.id,
            "report_version_id": ver.id,
            "period_type": "report",
        }
        base: ui.AnyDict = {**b1, "source": "tushare", "as_of": now}
        for k, v, u, m, q in items:
            await financial_repo.upsert_metric(
                db, metric_key=k, value=v, unit=u, calc_method=m, quality_status=q, **base
            )
        return ver
