"""指标血缘注册表（P7 · 6 个共享指标的口径、来源表与消费者端点）。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SourceRef:
    table: str
    domain: str
    date_column: str = "trade_date"


@dataclass(frozen=True)
class MetricLineage:
    key: str
    label: str
    unit: str
    caliber_version: str
    definition: str
    value_sql: str
    sources: tuple[SourceRef, ...]
    consumers: tuple[str, ...]
    scope_required: bool = False


_SR = {
    k: SourceRef(t, d)
    for k, t, d in (
        ("s", "market_sentiment_daily", "sentiment"),
        ("q", "daily_quotes", "daily_quotes"),
        ("p", "stock_price_limits", "price_limits"),
        ("lu", "market_limit_up_stock_daily", "limit_up_stock_daily"),
        ("b", "market_breadth_daily", "market_breadth"),
        ("i", "market_industry_daily", "market_industry"),
    )
}
# key|label|unit|ver|tbl|col|extra|srcs|consumers|scope|definition
_ROWS = (
    "zt_count|涨停家数|家|limit-up-v3|market_sentiment_daily|zt_count||s,q,p|"
    "limit-up/calendar,sentiment/metrics/zt_count||"
    "收盘价 ≥ 交易所涨停价且非停牌的股票数；口径见 limit_up_calculator",
    "broken_rate|炸板率|%|limit-up-v3|market_sentiment_daily|broken_rate||s,lu|"
    "sentiment/metrics/broken_rate,sentiment/trends||"
    "炸板家数 / (涨停家数 + 炸板家数)；仅样本 n≥5 时给 Wilson 区间",
    "promo_1to2|1进2 晋级率|%|limit-up-v3|market_sentiment_daily|promo_1to2||s,lu|"
    "sentiment/metrics/promo_1to2,sentiment/trends||"
    "昨日涨停今日继续涨停的家数 / 昨日涨停家数（样本 n 随日披露）",
    "total_amount|全市场成交额|千元|panorama-v1|market_breadth_daily|amount||b,q|panorama||"
    "当日 daily_quotes.amount 求和（本地派生，B 类可回算）",
    "up_count|上涨家数|家|panorama-v1|market_breadth_daily|up_count||b,q|panorama,distribution||"
    "当日 pct_chg > 0 的股票数（本地派生，B 类可回算）",
    "sw_l1_pct_chg|申万一级涨跌幅|%|sw-l1-v1|market_industry_daily|pct_chg|"
    " AND industry_code = :scope_key|i,q|panorama|1|"
    "该申万一级行业成分股当日涨跌幅中位数；归属按当前申万快照回溯",
)
METRICS: dict[str, MetricLineage] = {}
for _r in _ROWS:
    _k, _lbl, _u, _ver, _tbl, _col, _ext, _srcs, _cons, _sc, _defn = _r.split("|")
    _sql = f"SELECT {_col}::float FROM {_tbl} WHERE trade_date = :day{_ext}"
    _srefs = tuple(_SR[s] for s in _srcs.split(","))
    _cpaths = tuple(f"/api/v1/market/{c}" for c in _cons.split(","))
    METRICS[_k] = MetricLineage(_k, _lbl, _u, _ver, _defn, _sql, _srefs, _cpaths, bool(_sc))


def get(metric_key: str) -> MetricLineage | None:
    return METRICS.get(metric_key)
