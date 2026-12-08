"""AKShare client — throttled async wrapper around optional akshare SDK."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pandas as pd

from app.core.providers._http import singleton
from app.core.providers.rate_limited import RateLimitedSyncProvider

QVIX_SERIES = {k: f"index_option_{k}_qvix" for k in ("50etf", "300etf", "500etf", "cyb", "kcb")}


def _ak(fn_name: str, arg_map: str = "", **fixed: Any) -> Callable[..., Awaitable[pd.DataFrame]]:
    keys = arg_map.split()

    async def _m(self: AkShareClient, *args: Any, **kwargs: Any) -> pd.DataFrame:
        kw = {**fixed, **dict(zip(keys, args, strict=False)), **kwargs}
        return await self._call(fn_name, **kw)

    return _m


class AkShareClient(RateLimitedSyncProvider):
    """Async-friendly wrapper around the optional ``akshare`` package."""

    request_interval, max_retries = 1.0, 2

    def __init__(self) -> None:
        super().__init__()
        try:
            import akshare as ak  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("akshare is not installed. Run `uv add akshare`.") from exc
        self._ak = ak

    async def _call(self, fn_name: str, **kwargs: Any) -> pd.DataFrame:
        return await self.invoke_async(fn_name, lambda: getattr(self._ak, fn_name)(**kwargs))

    fetch_hog_price_trend = _ak("spot_hog_year_trend_soozhu")
    fetch_corn_price = _ak("spot_corn_price_soozhu")
    fetch_soybean_meal_price = _ak("spot_soybean_price_soozhu")
    fetch_lh_future_daily = _ak("futures_zh_daily_sina", symbol="LH0")
    fetch_china_bond_yield = _ak("bond_china_yield", "start_date end_date")
    fetch_fund_new_found = _ak("fund_new_found_em")
    fetch_fund_stock_position = _ak("fund_stock_position_lg")
    fetch_etf_share_sse = _ak("fund_etf_scale_sse", "date")
    fetch_etf_share_szse = _ak("fund_scale_daily_szse", "start_date end_date", symbol="ETF")
    fetch_sse_margin_summary = _ak("stock_margin_sse", "start_date end_date")
    fetch_index_valuation_csindex = _ak("stock_zh_index_value_csindex", "symbol")

    async def fetch_qvix(self, series: str) -> pd.DataFrame:
        if (fn := QVIX_SERIES.get(series)) is None:
            raise ValueError(f"未知的 QVIX series={series!r}；可用={sorted(QVIX_SERIES)}")
        if (func := getattr(self._ak, fn, None)) is None:
            raise RuntimeError(f"akshare 无 {fn}() —— QVIX 序列 {series} 不可得")
        return await self.invoke_async(fn, func)


get_akshare_client = singleton(AkShareClient)
