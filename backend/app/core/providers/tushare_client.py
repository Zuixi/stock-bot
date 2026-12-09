"""TuShare Pro API client (throttled + retried via RateLimitedSyncProvider)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import pandas as pd

from app.core.providers._http import singleton
from app.core.providers.rate_limited import RateLimitedSyncProvider

logger = logging.getLogger(__name__)
EXCHANGE_TO_TUSHARE = {"Shanghai_Stocks": "SSE", "Shenzen_Stocks": "SZSE", "Beijing_Stocks": "BSE"}
TUSHARE_TO_EXCHANGE = {v: k for k, v in EXCHANGE_TO_TUSHARE.items()}

_FIN_HEAD = "ts_code,ann_date,f_ann_date,end_date,report_type,comp_type,"
_F: dict[str, str] = {
    "stock_basic": "ts_code,symbol,name,area,industry,fullname,enname,cnspell,market,exchange,list_status,list_date,delist_date,is_hs,act_name,act_ent_type",  # noqa: E501
    "stock_company": "ts_code,com_name,com_id,exchange,chairman,manager,secretary,reg_capital,setup_date,province,city,introduction,website,email,employees,main_business,business_scope",  # noqa: E501
    "daily_basic": "ts_code,trade_date,close,turnover_rate,volume_ratio,pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,total_share,float_share,free_share,total_mv,circ_mv",  # noqa: E501
    "daily_basic_turn": "ts_code,trade_date,turnover_rate,turnover_rate_f,total_share,free_share",
    "margin": "trade_date,exchange_id,rzye,rzmre,rzche,rqye,rqmcl,rzrqye,rqyl",
    "index_dailybasic": "ts_code,trade_date,total_mv,float_mv,total_share,float_share,free_share,turnover_rate,turnover_rate_f,pe,pe_ttm,pb",  # noqa: E501
    "fut_basic": "ts_code,symbol,exchange,name,fut_code,multiplier,trade_unit,per_unit,quote_unit,quote_unit_desc,d_mode_desc,list_date,delist_date,d_month,last_ddate",  # noqa: E501
    "fut_daily": "ts_code,trade_date,pre_close,pre_settle,open,high,low,close,settle,change1,change2,vol,amount,oi,oi_chg",  # noqa: E501
    "stk_limit": "trade_date,ts_code,pre_close,up_limit,down_limit",
    "income": f"{_FIN_HEAD}total_revenue,revenue,operate_cost,operate_profit,total_profit,n_income,n_income_attr_p,deduct_n_income,basic_eps,diluted_eps,sell_exp,admin_exp,fin_exp,rd_exp",  # noqa: E501
    "balancesheet": f"{_FIN_HEAD}total_assets,total_liab,total_hldr_eqy_exc_min_int,total_hldr_eqy_inc_min_int,money_cap,accounts_receiv,inventories,fix_assets,intan_assets,goodwill,st_borrow,lt_borrow,st_note_payable,bond_payable",  # noqa: E501
    "cashflow": f"{_FIN_HEAD}n_cashflow_act,n_cashflow_inv_act,n_cashflow_fin_act,c_cash_equ_end_period,c_paid_goods_s,c_paid_to_for_empl,c_paid_for_taxes,c_recp_from_release_sale_sg",  # noqa: E501
    "fina_indicator": "ts_code,ann_date,end_date,roe,roe_dt,grossprofit_margin,netprofit_margin,debt_to_assets,current_ratio,quick_ratio,bps,ocfps,eps,or_yoy,netprofit_yoy,dt_netprofit_yoy,ar_turn,ca_turn,fa_turn,assets_turn,equity_multi",  # noqa: E501
}

_DfMethod = Callable[..., Awaitable[pd.DataFrame]]
_TSE = "ts_code trade_date start_date end_date"
_TSEF, _SE, _TSSE = f"{_TSE} fields", "start_date end_date", "ts_code start_date end_date"
_CAL_DEF = {"exchange": "SSE", "is_open": "1"}


def _mk(
    api: str, pos: str = "", f: str = "", req: str = "", d: dict[str, str] | None = None
) -> _DfMethod:
    keys, rkeys = pos.split(), req.split()

    async def _m(self: TuShareClient, *args: Any, **kwargs: Any) -> pd.DataFrame:
        p: dict[str, Any] = {**(d or {}), **dict(zip(keys, args, strict=False)), **kwargs}
        flds = str(p.pop("fields", f))
        rq = {k: p.pop(k) for k in rkeys if k in p}
        return await self._q(api, flds, rq, **p)

    return _m


class TuShareClient(RateLimitedSyncProvider):
    """Async-friendly wrapper around ``tushare.pro_api``."""

    request_interval = 0.2
    max_retries = 3

    def __init__(self, token: str, max_retries: int = 3) -> None:
        super().__init__()
        import tushare as ts

        if not token:
            logger.error("[TOKEN ERROR]: NEED VALID TOKEN.")
            raise ValueError("TuShare token is required. Set TUSHARE_TOKEN in .env")
        self._pro, self.max_retries = ts.pro_api(token), max(1, max_retries)

    def handle_error(self, api_name: str, exc: Exception) -> None:
        if "权限" in str(exc) or "40203" in str(exc):
            raise RuntimeError(f"TuShare API '{api_name}' permission denied.") from exc

    def normalize_result(self, result: Any) -> Any:
        return pd.DataFrame() if result is None else result

    def _query_sync(self, api_name: str, fields: str = "", **kwargs: Any) -> pd.DataFrame:
        kw = {**kwargs, "fields": fields} if fields else kwargs
        return self.invoke_sync(api_name, lambda: self._pro.query(api_name, **kw))

    async def _query(self, api_name: str, fields: str = "", **kwargs: Any) -> pd.DataFrame:
        return await asyncio.to_thread(self._query_sync, api_name, fields=fields, **kwargs)

    async def _q(
        self, api: str, fields: str = "", req: dict[str, Any] | None = None, **opt: Any
    ) -> pd.DataFrame:
        kw = {**(req or {}), **{k: v for k, v in opt.items() if v}}
        return await self._query(api, fields=fields, **kw)

    fetch_new_share = _mk("new_share", _SE)
    fetch_stk_managers = _mk("stk_managers", "ts_code", req="ts_code")
    fetch_daily = _mk("daily", "trade_date ts_code start_date end_date")
    fetch_adj_factor = _mk("adj_factor", _TSSE, req="ts_code", d={"ts_code": ""})
    fetch_trade_cal = _mk(
        "trade_cal",
        "exchange start_date end_date is_open",
        "cal_date",
        "exchange is_open",
        _CAL_DEF,
    )  # noqa: E501
    fetch_index_daily = _mk("index_daily", _TSE)
    fetch_daily_basic = _mk("daily_basic", _TSEF, _F["daily_basic"])
    fetch_fund_daily = _mk("fund_daily", _TSE)
    fetch_fund_share = _mk("fund_share", _TSE)
    fetch_cb_daily = _mk("cb_daily", _TSE)
    fetch_cb_basic = _mk("cb_basic")
    fetch_margin = _mk("margin", "trade_date start_date end_date fields", _F["margin"])
    fetch_margin_detail = _mk("margin_detail", "trade_date ts_code start_date end_date")
    fetch_index_dailybasic = _mk("index_dailybasic", _TSEF, _F["index_dailybasic"])
    fetch_index_weight = _mk(
        "index_weight", "index_code trade_date start_date end_date", req="index_code"
    )  # noqa: E501
    fetch_fut_basic = _mk("fut_basic", "exchange fut_type fields", _F["fut_basic"])
    fetch_fut_daily = _mk("fut_daily", _TSEF, _F["fut_daily"])
    fetch_fut_mapping = _mk("fut_mapping", _TSSE, req="ts_code")
    fetch_index_classify = _mk("index_classify", "level src", req="src", d={"src": "SW"})
    fetch_index_member = _mk("index_member", "index_code ts_code")
    fetch_stk_limit = _mk("stk_limit", "trade_date ts_code fields", _F["stk_limit"])
    fetch_index_global = _mk("index_global", _TSSE, req=_TSSE)
    fetch_moneyflow_hsgt = _mk("moneyflow_hsgt", _SE)
    fetch_top_list = _mk("top_list", "trade_date", req="trade_date")
    fetch_block_trade = _mk("block_trade", "trade_date", req="trade_date")
    fetch_share_float = _mk("share_float", _SE)
    fetch_repurchase = _mk("repurchase", _SE)
    fetch_income = _mk("income", f=_F["income"])
    fetch_balance_sheet = _mk("balancesheet", f=_F["balancesheet"])
    fetch_cash_flow = _mk("cashflow", f=_F["cashflow"])
    fetch_financial_indicator = _mk("fina_indicator", f=_F["fina_indicator"])
    fetch_fina_mainbz = _mk("fina_mainbz", "ts_code type start_date end_date")
    fetch_stk_managers = _mk("stk_managers", "ts_code ann_date start_date end_date")
    fetch_stk_rewards = _mk("stk_rewards", "ts_code end_date")
    fetch_dividend = _mk("dividend", "ts_code ann_date record_date ex_date imp_ann_date")
    fetch_stk_holdertrade = _mk("stk_holdertrade", "ts_code ann_date start_date end_date")
    fetch_top10_holders = _mk("top10_holders", "ts_code period ann_date start_date end_date")
    fetch_top10_floatholders = _mk(
        "top10_floatholders", "ts_code period ann_date start_date end_date"
    )
    fetch_stk_holdernumber = _mk("stk_holdernumber", "ts_code enddate start_date end_date")
    fetch_pledge_stat = _mk("pledge_stat", "ts_code end_date")
    fetch_fina_audit = _mk("fina_audit", "ts_code ann_date start_date end_date period")
    fetch_forecast = _mk("forecast", "ts_code ann_date start_date end_date period")
    fetch_express = _mk("express", "ts_code ann_date start_date end_date period")

    async def fetch_stock_basic(
        self, exchange: str, list_status: str = "L", fields: str = _F["stock_basic"]
    ) -> pd.DataFrame:
        ex = EXCHANGE_TO_TUSHARE.get(exchange, exchange)
        return await self._query("stock_basic", fields=fields, exchange=ex, list_status=list_status)

    async def fetch_stock_company(
        self, exchange: str, fields: str = _F["stock_company"]
    ) -> pd.DataFrame:
        ex = EXCHANGE_TO_TUSHARE.get(exchange, exchange)
        return await self._query("stock_company", fields=fields, exchange=ex)

    async def fetch_daily_basic_by_trade_date(
        self,
        trade_date: str,
        *,
        fields: str = _F["daily_basic_turn"],
        page_size: int = 6000,
        max_pages: int = 4,
    ) -> pd.DataFrame:
        frames: list[pd.DataFrame] = []
        for page in range(max_pages):
            df = await self._query(
                "daily_basic",
                fields=fields,
                trade_date=trade_date,
                offset=page * page_size,
                limit=page_size,
            )
            if df is None or not len(df):
                break
            frames.append(df)
            if len(df) < page_size:
                break
        else:  # pragma: no cover
            raise RuntimeError(f"daily_basic({trade_date}) 超过 {max_pages} 页仍未取完")
        if not frames:
            raise RuntimeError(f"daily_basic({trade_date}) 返回 0 行（上游异常/限频/超时）")
        return pd.concat(frames, ignore_index=True)

    async def fetch_hk_hold(
        self, trade_date: str, *, exchange: str | None = None, ts_code: str | None = None
    ) -> pd.DataFrame:
        kw = {"trade_date": trade_date, **({"exchange": exchange} if exchange is not None else {})}
        df = await self._query("hk_hold", **kw)
        if exchange is not None:
            df = df[df["exchange"] == exchange]
        if ts_code is not None:
            df = df[df["ts_code"] == ts_code]
        return df


def _build_default() -> TuShareClient:
    from app.config import settings

    return TuShareClient(settings.tushare_token)


get_tushare_client = singleton(_build_default)
