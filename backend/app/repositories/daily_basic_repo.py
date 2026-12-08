"""Repository for DailyBasicIndicator — daily fundamental indicators."""

from __future__ import annotations

from app.models.daily_basic import DailyBasicIndicator as Dbi
from app.repositories._pg import date_exists_fn, latest_by_fn, series_by_fn, upsert_orm_fn

_DB_COLS = (
    "stock_id trade_date close turnover_rate turnover_rate_f volume_ratio pe pe_ttm pb ps ps_ttm "
    "dv_ratio dv_ttm total_share float_share free_share total_mv circ_mv source"
).split()

get_daily_basic = series_by_fn(Dbi, Dbi.stock_id, Dbi.trade_date)
get_latest_daily_basic = latest_by_fn(Dbi, Dbi.stock_id, Dbi.trade_date)
trade_date_exists = date_exists_fn(Dbi.trade_date)
upsert_daily_basics = upsert_orm_fn(Dbi, _DB_COLS, "uq_daily_basic_stock_date", _DB_COLS[2:-1])
