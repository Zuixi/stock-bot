"""财务报表、派生指标、估值分位与修订快照查询服务。"""

from __future__ import annotations

import logging
import statistics
from datetime import date, datetime, timedelta

from app.models.stock import Stock
from app.repositories import daily_basic_repo, financial_repo, stock_repo
from app.schemas import financial as fs
from app.services.universe_ingest import AnyDict, Sess, iso, pick_attrs, to_float

logger = logging.getLogger(__name__)
_RANGE_DAYS = {"1y": 365, "3y": 1095, "5y": 1825}
_VAL_METRICS = {
    "pe_ttm": "pe_ttm",
    "pe": "pe",
    "pb": "pb",
    "ps_ttm": "ps_ttm",
    "ps": "ps",
    "dividend_yield": "dv_ratio",
}
SUMMARY_KEYS = (
    "roe gross_margin net_margin debt_to_asset current_ratio "
    "ocf_to_net_profit revenue_yoy profit_yoy eps bps"
).split()
_INC_COLS = (
    "revenue operate_cost operate_profit total_profit n_income n_income_attr_p "
    "deduct_n_income sell_exp admin_exp fin_exp rd_exp basic_eps diluted_eps"
).split()
_BAL_COLS = (
    "total_assets total_liab total_hldr_eqy_exc_min_int total_hldr_eqy_inc_min_int "
    "money_cap accounts_receiv inventories fix_assets intan_assets st_borrow lt_borrow"
).split()
_CF_COLS = "n_cashflow_act n_cashflow_inv_act n_cashflow_fin_act c_cash_equ_end_period".split()


async def _resolve_stock(db: Sess, exchange: str, symbol: str) -> Stock:
    if (stock := await stock_repo.get_stock_by_symbol(db, exchange, symbol)) is None:
        raise LookupError(f"Stock not found: {exchange}/{symbol}")
    return stock


async def get_financial_summary(db: Sess, exchange: str, symbol: str) -> fs.FinancialSummaryOut:
    stock = await _resolve_stock(db, exchange, symbol)
    if (v := await financial_repo.get_latest_report_version(db, stock.id)) is None:
        return fs.FinancialSummaryOut(exchange=exchange, symbol=symbol, name=stock.name)
    all_m = await financial_repo.list_metrics(db, stock.id)
    vm = {m.metric_key: m for m in all_m if m.report_version_id == v.id}
    mout = {
        k: fs.MetricValueOut(
            value=to_float(m.value),
            quality=m.quality_status,
            **pick_attrs(m, "unit period_type calc_method source"),
        )
        for k in SUMMARY_KEYS
        if (m := vm.get(k)) is not None
    }
    vmeta = {"latest_period": v.end_date, **pick_attrs(v, "report_type ann_date as_of source")}
    return fs.FinancialSummaryOut(
        exchange=exchange, symbol=symbol, name=stock.name, **vmeta, metrics=mout
    )


async def get_financial_statements(
    db: Sess, exchange: str, symbol: str, period_count: int = 8
) -> fs.FinancialStatementsOut:
    stock = await _resolve_stock(db, exchange, symbol)
    versions = list(
        reversed(await financial_repo.list_report_versions(db, stock.id, limit=period_count))
    )
    out = fs.FinancialStatementsOut(exchange=exchange, symbol=symbol, name=stock.name)
    for v in versions:
        inc, bal, cf = await financial_repo.get_statement_facts(db, v.id)
        pmeta = pick_attrs(v, "report_type ann_date source")
        out.periods.append(fs.ReportPeriodOut(period=v.end_date, quality=v.quality_status, **pmeta))
        for fact, target, cls, cols in (
            (inc, out.income_statement, fs.IncomeStatementOut, _INC_COLS),
            (bal, out.balance_sheet, fs.BalanceSheetOut, _BAL_COLS),
            (cf, out.cash_flow, fs.CashFlowOut, _CF_COLS),
        ):
            if fact is not None:
                vals = {c: to_float(getattr(fact, c, None)) for c in cols}
                target.append(cls(period=v.end_date, **vals))  # type: ignore[arg-type]
    return out


async def get_metrics_history(
    db: Sess, exchange: str, symbol: str, metric_keys: list[str]
) -> list[fs.MetricHistoryOut]:
    stock = await _resolve_stock(db, exchange, symbol)
    by_key: dict[str, fs.MetricHistoryOut] = {}
    rows = await financial_repo.list_metrics_series(db, stock.id, metric_keys=metric_keys)
    for m, end_date in rows:
        if m.value is not None:
            o = by_key.setdefault(
                m.metric_key,
                fs.MetricHistoryOut(
                    exchange=exchange, symbol=symbol, metric_key=m.metric_key, unit=m.unit
                ),
            )
            pt = fs.MetricHistoryPoint(
                period=end_date, value=float(m.value), unit=m.unit, quality=m.quality_status
            )
            o.points.append(pt)
    return list(by_key.values())


async def get_valuation_history(
    db: Sess, exchange: str, symbol: str, metric: str, range_: str = "3y"
) -> fs.ValuationHistoryOut:
    if (attr := _VAL_METRICS.get(metric)) is None:
        raise ValueError(f"Unsupported valuation metric: {metric}")
    stock, end = await _resolve_stock(db, exchange, symbol), date.today()
    start = end - timedelta(days=_RANGE_DAYS.get(range_, 1095))
    rows = await daily_basic_repo.get_daily_basic(db, stock.id, start_date=start, end_date=end)
    valid = [
        (r.trade_date, fv)
        for r in rows
        if (v := getattr(r, attr, None)) is not None and (fv := float(v)) > 0
    ]
    vals = [v for _, v in valid]
    pcts: dict[str, float | None] = {}
    for r, d_win in _RANGE_DAYS.items():
        wv = [v for d, v in valid if d >= end - timedelta(days=d_win)]
        pcts[r] = round(sum(v <= wv[-1] for v in wv) / len(wv) * 100.0, 1) if wv else None
    stats = (
        fs.ValuationStatsOut(
            min=min(vals), median=statistics.median(vals), max=max(vals), sample_count=len(vals)
        )
        if vals
        else fs.ValuationStatsOut()
    )
    series = [{"trade_date": d.isoformat(), "value": v} for d, v in valid]
    return fs.ValuationHistoryOut(
        exchange=exchange,
        symbol=symbol,
        metric=metric,
        range=range_,
        as_of=datetime.now(),
        current=valid[-1][1] if valid else None,
        percentiles=pcts,
        stats=stats,
        series=series,
    )


async def get_report_revisions(
    db: Sess, exchange: str, symbol: str, end_date: date
) -> list[AnyDict]:
    stock = await _resolve_stock(db, exchange, symbol)
    dcols = ("end_date", "ann_date", "f_ann_date", "as_of", "superseded_at")
    return [
        {
            **pick_attrs(r, "report_version_id update_flag quality_status"),
            **{k: iso(getattr(r, k)) for k in dcols},
        }
        for r in await financial_repo.list_report_revisions(db, stock.id, end_date)
    ]
