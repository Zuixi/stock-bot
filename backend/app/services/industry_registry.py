"""Industry & market metric registry — 投研工作台的单一事实源."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

TIER_OFFICIAL, TIER_HIGHFREQ, TIER_CALC = "official", "highfreq", "calc"
TIER_MANUAL, TIER_DERIVED = "manual", "derived"
TIER_LABELS: dict[str, str] = {
    TIER_OFFICIAL: "官方基准",
    TIER_HIGHFREQ: "高频参考",
    TIER_CALC: "测算",
    TIER_MANUAL: "人工录入",
    TIER_DERIVED: "派生",
}
FREQ_LABELS: dict[str, str] = {
    "daily": "日度",
    "event": "事件驱动",
    "weekly": "周度",
    "monthly": "月度",
    "quarterly": "季度",
    "yearly": "年度",
}


@dataclass(frozen=True)
class WarnBand:
    """预警阈值带：value <= upper 属于该档（upper=None 表示最后开放档）。"""

    upper: float | None
    label: str
    severity: str = "warn"


@dataclass(frozen=True)
class MetricDef:
    key: str
    name: str
    unit: str
    freq: str
    tier: str
    sources: list[str]
    group: str = "quick"
    strip: bool = False
    spark: bool = False
    higher_is_better: bool | None = None
    rollup_monthly: bool = False
    warn_bands: list[WarnBand] = field(default_factory=list)
    mock_base: float | None = None
    caliber_version: str | None = None
    description: str = ""

    def band_label(self, value: float) -> str | None:
        for b in sorted(self.warn_bands, key=lambda x: (x.upper is None, x.upper or 0)):
            if b.upper is None or value <= b.upper:
                return b.label
        return None


@dataclass(frozen=True)
class PhaseDef:
    key: str
    label: str
    desc: str


@dataclass(frozen=True)
class PositionSlice:
    name: str
    role: str
    desc: str
    pct: int
    color: str


@dataclass(frozen=True)
class ReferencePointDef:
    metric_key: str
    label: str
    value: float
    effective_from: date
    note: str = ""


@dataclass(frozen=True)
class IndustryConfig:
    """一个 scope 的登记项（行业或全市场共用，`is_industry` 唯一判据为 `sw_l3_codes` 非空）。"""

    key: str
    name: str
    description: str
    sw_l3_codes: list[str]
    metrics: list[MetricDef]
    phases: list[PhaseDef]
    position_templates: dict[str, list[PositionSlice]]
    reference_points: list[ReferencePointDef] = field(default_factory=list)
    etf_codes: list[str] = field(default_factory=list)
    cb_codes: list[str] = field(default_factory=list)
    securities_names: dict[str, str] = field(default_factory=dict)

    def metric(self, key: str) -> MetricDef | None:
        return next((m for m in self.metrics if m.key == key), None)

    @property
    def is_industry(self) -> bool:
        return bool(self.sw_l3_codes)

    @property
    def strip_metrics(self) -> list[MetricDef]:
        return [m for m in self.metrics if m.strip]

    @property
    def quick_metrics(self) -> list[MetricDef]:
        return [m for m in self.metrics if m.group == "quick"]

    def position_template(self, signal_type: str) -> list[PositionSlice]:
        return self.position_templates.get(signal_type, self.position_templates.get("关注", []))


# ── 因子层（spec §S2.1） ─────────────────────────────────────────────────
GROUP_MOMENTUM, GROUP_TREND = "momentum", "trend"
GROUP_RISK, GROUP_VALUATION = "risk", "valuation"
FACTOR_GROUPS: dict[str, str] = {
    GROUP_MOMENTUM: "动量与变化",
    GROUP_TREND: "趋势与均线",
    GROUP_RISK: "风险与波动",
    GROUP_VALUATION: "分位与估值位",
}
FACTOR_STORAGE_READ_TIME, FACTOR_STORAGE_MATERIALIZED = "read_time", "materialized"


@dataclass(frozen=True)
class FactorDef:
    key: str
    name: str
    unit: str
    func: str
    input_metrics: tuple[str, ...] = ()
    window: int | None = None
    window_param: str | None = "window"
    params: tuple[tuple[str, Any], ...] = ()
    group: str = GROUP_TREND
    freq: str = "daily"
    storage: str = FACTOR_STORAGE_READ_TIME
    materialized_column: str | None = None
    higher_is_better: bool | None = None
    description: str = ""

    def param_dict(self) -> dict[str, Any]:
        return dict(self.params)


_FACTOR_DESC: dict[str, str] = {
    "pct_rank": "窗口内当前值的历史分位（0–1，nearest-rank 无插值，只用有效样本）；低成本读时算",
    "zscore_20d": "偏离 20 日均值多少个总体标准差；窗口内无波动 → NULL（不是 0）",
    "yoy": "与 12 期前比，返回比值（0.05 = +5%），窗口落在 periods_per_year 上",
    "mom": "与上期比，返回比值（0.05 = +5%）；基期为 0 → NULL，不算 inf",
    "ma_20d": "简单移动平均；要求窗口内无缺失，单位随输入序列（登记为无量纲）",
    "volatility_60d": "窗口内一阶收益率的总体标准差 × sqrt(252)，返回比值（0.28 = 28%）",
    "drawdown": "(x − 历史最高) / 历史最高，范围 [-1, 0]，逐位对齐输入序列",
    "trend_slope_60d": "窗口内 OLS 斜率 ÷ 窗口均值（无量纲）；对应 stock_features.trend_slope",
    "ma_bullish": "MA(short) > MA(long) 的布尔序列（严格大于；等于不算多头）",
    "consecutive_negative": "尾部连续严格为负的期数，复用 cycle_engine.count_consecutive_negative",
    "return_percentile": "逐标的每日物化，复用 stock_features.return_percentile 列",
    "max_drawdown": "窗口内最大回撤（负数），复用 stock_features.max_drawdown 列",
    "trend_slope": "窗口内归一化 OLS 斜率，复用 stock_features.trend_slope 列",
    "annual_volatility": "窗口内一阶收益率年化标准差，复用 stock_features.annual_volatility 列",
}
_GM, _GT, _GR, _GV = GROUP_MOMENTUM, GROUP_TREND, GROUP_RISK, GROUP_VALUATION
_FACTOR_OPTS: dict[str, dict[str, Any]] = {
    "yoy": {"window_param": "periods_per_year", "freq": "monthly"},
    "mom": {"window_param": "lag", "freq": "monthly"},
    "volatility_60d": {"params": (("periods_per_year", 252),)},
    "drawdown": {"window_param": None},
    "ma_bullish": {"window_param": "long_window"},
    "consecutive_negative": {"unit": "期", "window_param": None},
    "max_drawdown": {"window_param": None, "mat": True},
    **dict.fromkeys(("return_percentile", "trend_slope", "annual_volatility"), {"mat": True}),
}
_FACTOR_SPECS: list[tuple[str, str, str, str, int | None, bool | None]] = [
    ("pct_rank", "滚动分位", "percentile_rank", _GV, 252, False),
    ("zscore_20d", "20 日 z-score", "zscore", _GV, 20, None),
    ("yoy", "同比", "yoy", _GM, 12, True),
    ("mom", "环比", "mom", _GM, 1, True),
    ("ma_20d", "20 日均线", "moving_average", _GT, 20, None),
    ("volatility_60d", "60 日年化波动率", "annualized_volatility", _GR, 60, False),
    ("drawdown", "逐点回撤", "drawdown", _GR, None, False),
    ("trend_slope_60d", "60 日趋势斜率", "trend_slope", _GT, 60, True),
    ("ma_bullish", "均线多头排列", "ma_bullish", _GT, 60, True),
    ("consecutive_negative", "连续为负期数", "count_consecutive_negative", _GM, None, False),
    ("return_percentile", "收益分位", "percentile_rank", _GV, 60, False),
    ("max_drawdown", "最大回撤", "max_drawdown", _GR, None, False),
    ("trend_slope", "趋势斜率", "trend_slope", _GT, 60, True),
    ("annual_volatility", "年化波动率", "annualized_volatility", _GR, 60, False),
]


def _make_factor(row: tuple[str, str, str, str, int | None, bool | None]) -> FactorDef:
    k, n, fn, g, win, hib = row
    kw = dict(_FACTOR_OPTS.get(k, {}))
    if kw.pop("mat", False):
        kw.update(storage=FACTOR_STORAGE_MATERIALIZED, materialized_column=k)
    u = kw.pop("unit", "")
    return FactorDef(
        k, n, u, fn, window=win, group=g, higher_is_better=hib, description=_FACTOR_DESC[k], **kw
    )


FACTORS: dict[str, FactorDef] = {r[0]: _make_factor(r) for r in _FACTOR_SPECS}


def get_factor(factor_key: str) -> FactorDef | None:
    return FACTORS.get(factor_key)


def _chk(cond: bool, msg: str, exc: type[Exception] = ValueError) -> None:
    if not cond:
        raise exc(msg)


def validate_factors() -> None:
    """登记自洽性校验（纯函数，无 IO）。"""
    mkeys = {m.key for cfg in INDUSTRIES.values() for m in cfg.metrics}
    for k, f in FACTORS.items():
        _chk(k == f.key, f"FACTORS 键 {k!r} 与 FactorDef.key {f.key!r} 不一致")
        _chk(k not in mkeys, f"factor_key {k!r} 与已注册 metric_key 撞名（命名空间冲突）")
        for mk in f.input_metrics:
            _chk(mk in mkeys, f"因子 {k!r} 引用了未注册指标 {mk!r}")
        _chk(f.group in FACTOR_GROUPS, f"因子 {k!r} 的展示分组 {f.group!r} 未登记")
        _chk(
            f.storage in (FACTOR_STORAGE_READ_TIME, FACTOR_STORAGE_MATERIALIZED),
            f"因子 {k!r} storage 非法",
        )
        _chk(
            (f.storage == FACTOR_STORAGE_MATERIALIZED) == bool(f.materialized_column),
            f"因子 {k!r}：storage=materialized 必须给 materialized_column，反之亦然",
        )
        pnames = [name for name, _ in f.params]
        _chk(len(pnames) == len(set(pnames)), f"因子 {k!r} 的 params 里有重名参数: {pnames}")
        _chk(
            f.window_param is None or f.window_param not in pnames,
            f"因子 {k!r}：{f.window_param!r} 同时出现在 window_param 与 params 里",
        )


# ── 信号类型与仓位模板 ───────────────────────────────────────────────────
SIGNAL_EMPTY, SIGNAL_WATCH, SIGNAL_BUY, SIGNAL_SELL = "空仓", "关注", "买入", "卖出"
SIGNAL_COLORS: dict[str, str] = {
    SIGNAL_BUY: "#ef4444",
    SIGNAL_SELL: "#22c55e",
    SIGNAL_WATCH: "#faad14",
    SIGNAL_EMPTY: "#8c8c8c",
}


def _ps(core: int, band: int, cash: int) -> list[PositionSlice]:
    return [
        PositionSlice(
            "核心底仓", "做周期 · 长持", "成本与现金流领先的头部企业，穿越周期持有", core, "#1677ff"
        ),
        PositionSlice(
            "波段仓位", "做波动 · 择时", "畜牧 ETF / 高 β 龙头，跟随信号加减", band, "#faad14"
        ),
        PositionSlice(
            "现金储备", "底部加仓弹药", "货基 / 国债逆回购，预留极端行情", cash, "#94a3b8"
        ),
    ]


_DEFAULT_POSITIONS: dict[str, list[PositionSlice]] = {
    SIGNAL_EMPTY: _ps(0, 10, 90),
    SIGNAL_WATCH: _ps(50, 30, 20),
    SIGNAL_BUY: _ps(60, 30, 10),
    SIGNAL_SELL: _ps(20, 30, 50),
}


def _phases(p: str, r: str, d: str, rec: str) -> list[PhaseDef]:
    return [
        PhaseDef("prosperity", "繁荣", p),
        PhaseDef("recession", "衰退", r),
        PhaseDef("depression", "萧条", d),
        PhaseDef("recovery", "复苏", rec),
    ]


# ── 通用指标构建辅助 ─────────────────────────────────────────────────────
_O, _H, _C, _M, _D = TIER_OFFICIAL, TIER_HIGHFREQ, TIER_CALC, TIER_MANUAL, TIER_DERIVED
_SOOZHU, _MANUAL_MOCK, _XUANTIAN = (
    ["akshare_soozhu", "mock"],
    ["manual", "mock"],
    ["xuantian", "mock"],
)
_S_DRV, _S_MAN, _S_SINA = ["derived"], ["manual"], ["akshare_sina", "mock"]
_S_SOW = ["stats_gov", "caaa", "xuantian", "mock"]
_PIG_BANDS = [
    WarnBand(5.0, "一级预警", "danger"),
    WarnBand(6.0, "二级预警", "warn"),
    WarnBand(9.0, "正常", "info"),
    WarnBand(None, "过度上涨", "danger"),
]

_DESC: dict[str, str] = {
    "hog_price": "全国生猪出栏均价；官方批发价为基准，本值用于跟踪边际变化",
    "corn_price": "饲料成本端主要原料",
    "soybean_meal_price": "饲料成本端蛋白原料",
    "pork_wholesale": "农业农村部全国农产品批发市场猪肉均价",
    "piglet_price_15kg": "补栏情绪的先行指标",
    "lh_future_main": "DCE 生猪期货主力连续，远月价格反映市场对未来供需的预期",
    "hog_corn_ratio": "生猪价格/玉米价格，行业盈亏核心指标（自算口径，与发改委周度口径略有差异）",
    "sow_inventory": "农业农村部月度环比 + 统计局季度末绝对数，产能最终基准（10 个月生产时滞）",
    "pork_output": "统计局季度/年度猪肉产量，供给端总量基准（玄田镜像）",
    "hog_inventory": "统计局季度末生猪存栏绝对数，产能存量基准（玄田镜像）",
    "hog_slaughter_quarterly": "统计局季度生猪出栏量，供给流量指标（玄田镜像）",
    "sow_inventory_mom": "由能繁存栏序列计算，连续为负即产能去化",
    "industry_cost_avg": "协会调研/研报口径，季度更新后线性插值为月度",
    "msy": "每头能繁母猪年提供出栏肥猪数",
    "psy": "每头能繁母猪年提供断奶仔猪数",
    "feed_meat_ratio": "消耗饲料/增重，越低效率越高",
    "company.hogs_sold_monthly": "公司月度商品猪出栏量（销售简报/月度经营公告）",
    "company.cost_complete": "公司养殖完全成本（季报/调研纪要口径）",
    "mcap_per_head": "最新总市值 / 年化出栏量（测算）——生猪股跨周期估值锚",
    "chick_price": "白羽肉鸡苗出厂价，补栏情绪先行指标（演示数据源，未接真实源）",
    "broiler_price": "白羽肉鸡毛鸡收购价，养殖盈亏核心指标（演示数据源，未接真实源）",
    "market_advance_count": (
        "上涨桶家数（含 0~1% 桶 pct_chg == 0，见 flat_in_positive_bucket）；"
        "pct_chg IS NULL 记 unavailable_pct_chg，覆盖率不足落 NULL（partial_pct_chg）"
    ),
    "market_decline_count": (
        "下跌桶家数（pct_chg < 0）；pct_chg IS NULL 既不计涨也不计跌"
        "（unavailable_pct_chg），覆盖率不足落 NULL（partial_pct_chg）"
    ),
    "advance_decline_ratio": (
        "上涨家数 / 下跌家数；分母为 0 落 NULL，extra 带 unavailable_pct_chg，"
        "覆盖率不足落 NULL（partial_pct_chg）"
    ),
    "limit_up_down_ratio": "涨停家数 / 跌停家数（zt_count / dt_count）；跌停为 0 落 NULL",
    "above_ma20_ratio": "收盘价 > 20 日均线标的占比（剔除不足 20 行；extra 记录窗口跨度）",
    "limit_up_break_ratio": "炸板家数 / 触板家数，读 market_sentiment_daily.broken_rate × 100",
    "max_consecutive_limit_up": "当日最高连板数（首日为 1 板，标的见 extra.max_streak_symbol）",
    "first_board_promotion_ratio": "昨日首板晋级率（promo_1to2×100；promo_1to2_n=0 落 NULL）",
    "market_turnover_amount": "当日 daily_quotes.amount（千元）全市场求和换算亿元",
    "margin_financing_balance": "TuShare margin.rzye 三所求和换算亿元（拆分落 extra）",
    "margin_financing_buy_ratio": "融资买入额 / 全市场成交额 × 100；分母缺失或为 0 落 NULL",
    "margin_short_balance": "TuShare margin.rqye 三所求和换算亿元；缺数落 NULL + missing_reason",
    "cn_treasury_yield_10y": "中债国债收益率曲线 10 年期限值（官方口径，备源东财镜像）",
    "erp_10y": "`erp_10y = 1/PE × 100 − 10Y 国债收益率`。PE 口径 = 整体法，沪深300（000300.SH）",
    "pe_csi300": "沪深300 整体法市盈率（TuShare index_dailybasic.pe），erp_10y 分子底座",
    "industrial_capital_net_change": "待接：cninfo equity_change 原料已可采，缺金额抽取（S3.4）",
    "northbound_holding_quarterly": (
        "hk_hold 沪深股通持股明细（HKSCC 为名义持有人汇总，仅称「陆股通持仓」）。"
        "2024-08-19 起按季度披露，滞后最多约一个季度。"
    ),
    "insider_net_change_daily": (
        "董监高及关联人净变动（万股）；沪用 FORM_DATE 填 published_at，"
        "深无披露日故 published_at=NULL 且不得进回测。"
    ),
    "new_fund_share": (
        "频率：月频，发布滞后约 4 日。口径 = 新成立基金募集份额之和（亿元）；"
        "部分缺失时为有值成员之和即真实规模下界，使用者不得当作全月完整总额。"
    ),
    "public_fund_equity_position": (
        "仅作背景展示，不得进任何信号链路；频率：weekly（周度），发布滞后约 15 个工作日。"
        "乐咕乐股股票型基金总仓位，缺数恒 NULL。"
    ),
}


def _md(
    key: str,
    name: str,
    unit: str,
    freq: str = "daily",
    tier: str = _D,
    sources: list[str] | None = None,
    group: str = "quick",
    *,
    desc: str | None = None,
    **kw: Any,
) -> MetricDef:
    srcs = ["derived"] if sources is None else sources
    d = _DESC[key] if desc is None else desc
    return MetricDef(key, name, unit, freq, tier, srcs, group=group, description=d, **kw)


# ── 生猪养殖（猪智投） ───────────────────────────────────────────────────
_PIG_STRIP = {"hog_price", "lh_future_main", "hog_corn_ratio", "sow_inventory"}
_PIG_HIB_T = set(
    "hog_price corn_price soybean_meal_price pork_wholesale "
    "piglet_price_15kg lh_future_main msy psy".split()
)
_PIG_HIB_F = {"feed_meat_ratio", "company.cost_complete", "mcap_per_head"}
_PIG_ROLLUP = {"hog_price", "corn_price"}
_PIG_ROWS: list[tuple[str, str, str, str, str, list[str], str]] = [
    ("hog_price", "生猪均价", "元/kg", "daily", _H, _SOOZHU, "quick"),
    ("corn_price", "玉米价格", "元/kg", "daily", _H, _SOOZHU, "quick"),
    ("soybean_meal_price", "豆粕价格", "元/kg", "daily", _H, _SOOZHU, "quick"),
    ("pork_wholesale", "猪肉批发价", "元/kg", "daily", _O, _MANUAL_MOCK, "quick"),
    ("piglet_price_15kg", "仔猪价格（15kg）", "元/kg", "weekly", _H, _MANUAL_MOCK, "quick"),
    ("lh_future_main", "生猪期货主力", "元/吨", "daily", _O, _S_SINA, "quick"),
    ("hog_corn_ratio", "猪粮比", "", "daily", _D, _S_DRV, "quick"),
    ("sow_inventory", "能繁母猪存栏", "万头", "monthly", _O, _S_SOW, "supply"),
    ("pork_output", "猪肉产量", "万吨", "quarterly", _O, _XUANTIAN, "supply"),
    ("hog_inventory", "生猪存栏", "万头", "quarterly", _O, _XUANTIAN, "supply"),
    ("hog_slaughter_quarterly", "生猪出栏量", "万头", "quarterly", _O, _XUANTIAN, "supply"),
    ("sow_inventory_mom", "能繁存栏环比", "%", "monthly", _D, _S_DRV, "supply"),
    ("industry_cost_avg", "行业平均完全成本", "元/kg", "monthly", _M, _MANUAL_MOCK, "cost"),
    ("msy", "MSY（行业均值）", "头/年", "yearly", _M, _MANUAL_MOCK, "quick"),
    ("psy", "PSY（行业均值）", "头", "yearly", _M, _MANUAL_MOCK, "quick"),
    ("feed_meat_ratio", "料肉比", "", "yearly", _M, _MANUAL_MOCK, "quick"),
    ("company.hogs_sold_monthly", "月度出栏量", "万头", "monthly", _M, _S_MAN, "company"),
    ("company.cost_complete", "完全成本", "元/kg", "quarterly", _M, _S_MAN, "company"),
    ("mcap_per_head", "头均市值", "元/头", "monthly", _C, _S_DRV, "company"),
]


def _pig_md(row: tuple[str, str, str, str, str, list[str], str]) -> MetricDef:
    k = row[0]
    hib = True if k in _PIG_HIB_T else (False if k in _PIG_HIB_F else None)
    wb = _PIG_BANDS if k == "hog_corn_ratio" else []
    st = k in _PIG_STRIP
    return _md(
        *row,
        strip=st,
        spark=st,
        higher_is_better=hib,
        rollup_monthly=k in _PIG_ROLLUP,
        warn_bands=wb,
    )


PIG_METRICS: list[MetricDef] = [_pig_md(r) for r in _PIG_ROWS]

PIG_INDUSTRY = IndustryConfig(
    key="pig",
    name="生猪养殖",
    description="猪智投 · 农林牧渔-养殖业-生猪养殖（申万Ⅲ级）",
    sw_l3_codes=["110702"],
    metrics=PIG_METRICS,
    phases=_phases(
        "猪价高位 · 产能扩张 · 二育活跃",
        "猪价下行 · 利润收窄 · 产能惯性增长",
        "全行业亏损 · 产能去化 · 政策托底",
        "供给收缩 · 猪价回升 · 盈利修复",
    ),
    position_templates=_DEFAULT_POSITIONS,
    reference_points=[
        ReferencePointDef("sow_inventory", "正常保有量", v, d, f"《{n}》")
        for v, d, n in [
            (4100, date(2021, 1, 1), "生猪产能调控实施方案（2021）"),
            (3900, date(2024, 3, 1), "生猪产能调控实施方案（2024年修订）"),
            (3750, date(2026, 1, 1), "生猪产能综合调控实施方案（2026年修订）"),
        ]
    ],
    etf_codes=["159865.SZ"],
    cb_codes=["127045.SZ", "123107.SZ", "127049.SZ"],
    securities_names={
        "159865.SZ": "国泰中证畜牧养殖ETF",
        "127045.SZ": "牧原转债",
        "123107.SZ": "温氏转债",
        "127049.SZ": "希望转2",
    },
)

# ── 白羽肉鸡（泛化验证演示行业） ─────────────────────────────────────────
BROILER_METRICS: list[MetricDef] = [
    _md(k, n, u, "daily", _H, ["mock"], strip=True, spark=True, higher_is_better=True, mock_base=b)
    for k, n, u, b in [
        ("chick_price", "鸡苗价格", "元/羽", 2.9),
        ("broiler_price", "毛鸡价格", "元/kg", 7.4),
    ]
]
BROILER_INDUSTRY = IndustryConfig(
    key="broiler",
    name="白羽肉鸡",
    description="肉鸡投研 · 农林牧渔-养殖业-肉鸡养殖（申万Ⅲ级）· 泛化验证演示行业（mock 数据源）",
    sw_l3_codes=["110703"],
    metrics=BROILER_METRICS,
    phases=_phases(
        "鸡价高位 · 补栏积极 · 苗价强势",
        "鸡价下行 · 养殖利润收窄 · 出栏惯性增加",
        "全行业亏损 · 种蛋转商 · 产能去化",
        "供给收缩 · 鸡价回升 · 盈利修复",
    ),
    position_templates=_DEFAULT_POSITIONS,
)

# ── 全市场情绪（spec §S1.8） ─────────────────────────────────────────────
MARKET_SENTIMENT_SOURCE = "local_calc"
MARKET_CALIBER_VERSION = "s1.8-v2"
MARKET_METRIC_MISSING_REASONS: dict[str, str] = {
    "no_sentiment_day": "该交易日 market_sentiment_daily 无行",
    "source_null": "底座该字段为 NULL（上游口径不可得）",
    "no_quote_rows": "该交易日 daily_quotes 无行（行情底座缺失）",
    "no_ma20_window": "无任何标的具备完整的 20 日窗口",
    "partial_pct_chg": "当日可算 pct_chg 覆盖率低于门槛，涨跌家数与涨跌比整组落 NULL",
}
_MKT_ROWS: list[tuple[str, str, str, bool]] = [
    ("market_advance_count", "上涨家数", "家", True),
    ("market_decline_count", "下跌家数", "家", False),
    ("advance_decline_ratio", "涨跌比", "", True),
    ("limit_up_down_ratio", "涨跌停比", "", True),
    ("above_ma20_ratio", "站上 20 日均线占比", "%", True),
    ("limit_up_break_ratio", "炸板率", "%", False),
    ("max_consecutive_limit_up", "连板高度", "板", True),
    ("first_board_promotion_ratio", "首板晋级率", "%", True),
]
_MS, _MV = MARKET_SENTIMENT_SOURCE, MARKET_CALIBER_VERSION
MARKET_METRICS: list[MetricDef] = [
    _md(k, n, u, sources=[_MS], group="breadth", higher_is_better=hib, caliber_version=_MV)
    for k, n, u, hib in _MKT_ROWS
]

# ── 全市场交易活跃度 / 杠杆 / 估值（spec §S1.9 + §S1.11） ─────────────────
MARKET_ACTIVITY_CALIBER_VERSION = "s1.9s1.11-v2"
MARGIN_SOURCE = "tushare_margin"
MARKET_TURNOVER_AMOUNT_SOURCE = "local_calc"
TREASURY_YIELD_SOURCE = "chinabond_yield_curve"
INDEX_DAILYBASIC_SOURCE = "tushare_index_dailybasic"
SELF_BUILT_TURNOVER_SOURCE = "self_built_index_turnover"
ERP_PE_SOURCE = "tushare_index_dailybasic"

MARKET_ACTIVITY_MISSING_REASONS: dict[str, str] = {
    "no_quote_rows": "该交易日 daily_quotes 无行（行情底座缺失）",
    "source_empty": "上游当日/该区间无值（未发布或本地无行情）",
    "index_not_in_source": "该指数不在 index_dailybasic 覆盖范围",
    "no_weight_snapshot": "该交易日之前无 index_weight 月度快照",
    "partial_weight_coverage": "自建指数权重覆盖率低于门槛（< 0.95）",
    "partial_member_coverage": "自建指数当日成分行情覆盖率不足",
    "treasury_yield_missing": "该交易日 10Y 国债收益率缺数",
    "pe_missing": "该交易日沪深300 整体法 PE 缺数",
    "zero_turnover_denominator": "该交易日全市场成交额为 0，占比无定义落 NULL",
}
TURNOVER_CALIBER_NOTE = (
    "换手率口径 = **自由流通股本**：直取 5 指数取 index_dailybasic.turnover_rate_f；"
    "自建 2 指数（北证50/科创综指）取成分股按 index_weight 权重加权平均。"
)
_TURNOVER_SPECS: tuple[tuple[str, str, str, bool, str], ...] = (
    ("idx_turnover_ratio_sse", "上证指数换手率", "000001.SH", False, "直取 index_dailybasic"),
    ("idx_turnover_ratio_szse", "深证成指换手率", "399001.SZ", False, "直取 index_dailybasic"),
    ("idx_turnover_ratio_bse50", "北证50换手率", "899050.BJ", True, "成分股按权重加权平均"),
    ("idx_turnover_ratio_star", "科创综指换手率", "000680.SH", True, "成分股按权重加权平均"),
    ("idx_turnover_ratio_chinext", "创业板指换手率", "399006.SZ", False, "直取 index_dailybasic"),
    ("idx_turnover_ratio_sse50", "上证50换手率", "000016.SH", False, "直取 index_dailybasic"),
    ("idx_turnover_ratio_csi300", "沪深300换手率", "000300.SH", False, "直取 index_dailybasic"),
)
_AV, _SA, _SM, _SY, _SP = (
    MARKET_ACTIVITY_CALIBER_VERSION,
    MARKET_TURNOVER_AMOUNT_SOURCE,
    MARGIN_SOURCE,
    TREASURY_YIELD_SOURCE,
    ERP_PE_SOURCE,
)
_ACT_EXTRA: list[tuple[str, str, str, str, str, str, bool | None]] = [
    ("market_turnover_amount", "全市场成交额", "亿元", _D, _SA, "activity", True),
    ("margin_financing_balance", "融资余额", "亿元", _O, _SM, "leverage", None),
    ("margin_financing_buy_ratio", "融资买入额占比", "%", _D, _SM, "leverage", None),
    ("margin_short_balance", "融券余额", "亿元", _O, _SM, "leverage", None),
    ("cn_treasury_yield_10y", "10年期国债收益率", "%", _O, _SY, "valuation", None),
    ("erp_10y", "股债收益差（10年期）", "%", _D, _SA, "valuation", True),
    ("pe_csi300", "沪深300市盈率（整体法）", "倍", _O, _SP, "valuation", False),
]


def _act_md(row: tuple[str, str, str, str, str, str, bool | None]) -> MetricDef:
    k, n, u, t, src, g, hib = row
    return _md(k, n, u, tier=t, sources=[src], group=g, higher_is_better=hib, caliber_version=_AV)


def _to_md(row: tuple[str, str, str, bool, str]) -> MetricDef:
    k, n, c, sb, note = row
    src = SELF_BUILT_TURNOVER_SOURCE if sb else INDEX_DAILYBASIC_SOURCE
    d = f"{n}（{c}）自由流通股本换手率，{note}。{TURNOVER_CALIBER_NOTE}"
    return _md(
        k,
        n,
        "%",
        tier=_D if sb else _O,
        sources=[src],
        group="activity",
        desc=d,
        caliber_version=_AV,
    )


MARKET_ACTIVITY_METRICS: list[MetricDef] = [
    _act_md(_ACT_EXTRA[0]),
    *(_to_md(r) for r in _TURNOVER_SPECS),
    *(_act_md(r) for r in _ACT_EXTRA[1:]),
]
MARKET_ACTIVITY_ALL_KEYS: tuple[str, ...] = tuple(m.key for m in MARKET_ACTIVITY_METRICS)
MARKET_ACTIVITY_METRIC_KEYS: tuple[str, ...] = tuple(
    k for k in MARKET_ACTIVITY_ALL_KEYS if k != "pe_csi300"
)

# ── 全市场波动率与衍生品（spec §S1.10） ──────────────────────────────────
VOLATILITY_DERIVATIVES_CALIBER_VERSION = "s1.10-v1"
QVIX_SOURCE = "akshare_optbbs_qvix"
FUTURES_BASIS_SOURCE = "tushare_fut_daily+index_daily"
SPOT_INDEX_SOURCE = "tushare_index_daily"

VOLATILITY_DERIVATIVES_MISSING_REASONS: dict[str, str] = {
    "source_not_updated": "上游当日尚无值（发布滞后），非波动率为 0",
    "qvix_before_option_listing": "该交易日在对应 ETF 期权上市日之前，落 NULL",
    "spot_index_missing": "该交易日现货指数腿无收盘价",
    "futures_leg_missing": "该交易日期货腿（主力连续）无结算价",
    "basis_spot_zero": "现货指数收盘价为 0，基差率无定义落 NULL",
}
BASIS_SIGN_CONVENTION = (
    "**升贴水符号约定（唯一口径）**：`基差 = 期货 − 现货`，"
    "**正值 = 升水（期货高于现货）、负值 = 贴水（期货低于现货）**。"
    "机器可读标记：`sign_convention=futures_minus_spot`，前端不得自行翻转符号。"
)
BASIS_CALIBER_NOTE = (
    "`value = 期货结算价 − 现货指数收盘价`（fut_daily.settle − index_daily.close）；"
    "收盘价口径落 extra.basis_close，逐日主力连续未复权无前视。"
)
DISCOUNT_RATE_CALIBER_NOTE = (
    "`value = 基差 / 现货指数收盘价 × 100`，符号与基差一致（负值 = 贴水、正值 = 升水），"
    "不年化（年化落 extra.annualized_pct），作对冲成本代理。"
)
QVIX_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("50etf", "qvix_50etf", "50ETF期权隐含波动率", "2015-02-09"),
    ("300etf", "qvix_300etf", "300ETF期权隐含波动率", "2019-12-23"),
    ("500etf", "qvix_500etf", "500ETF期权隐含波动率", "2022-09-19"),
    ("cyb", "qvix_cyb_etf", "创业板ETF期权隐含波动率", "2022-09-19"),
    ("kcb", "qvix_kcb_etf", "科创50ETF期权隐含波动率", "2023-06-05"),
)
FUTURES_BASIS_SPECS: tuple[tuple[str, str, str, str, str], ...] = (
    ("IF", "IF.CFX", "if_basis", "000300.SH", "沪深300"),
    ("IC", "IC.CFX", "ic_basis", "000905.SH", "中证500"),
    ("IH", "IH.CFX", "ih_basis", "000016.SH", "上证50"),
    ("IM", "IM.CFX", "im_basis", "000852.SH", "中证1000"),
)
DISCOUNT_RATE_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("IC", "ic_discount_rate", "IC贴水率", "ic_basis"),
    ("IM", "im_discount_rate", "IM贴水率", "im_basis"),
)
_VD, _QV, _FB = VOLATILITY_DERIVATIVES_CALIBER_VERSION, [QVIX_SOURCE], [FUTURES_BASIS_SOURCE]


def _vd_q(s: str, k: str, n: str, ld: str) -> MetricDef:
    d = f"{n} QVIX（上市 {ld}，optbbs，iVIX 自 2018-02-22 暂停，series='{s}'）"
    return _md(
        k,
        n,
        "%",
        tier=_H,
        sources=_QV,
        group="volatility",
        higher_is_better=False,
        caliber_version=_VD,
        desc=d,
    )


def _vd_b(p: str, c: str, k: str, sc: str, sn: str) -> MetricDef:
    d = f"{p} 升贴水（{c}←{sn} {sc}）。{BASIS_SIGN_CONVENTION}{BASIS_CALIBER_NOTE}"
    return _md(
        k, f"{p}股指期货基差", "点", sources=_FB, group="derivatives", caliber_version=_VD, desc=d
    )


def _vd_d(p: str, k: str, n: str, bk: str) -> MetricDef:
    d = f"{p} 贴水率（{bk}）。{DISCOUNT_RATE_CALIBER_NOTE}{BASIS_SIGN_CONVENTION}"
    return _md(k, n, "%", sources=_FB, group="derivatives", caliber_version=_VD, desc=d)


VOLATILITY_DERIVATIVES_METRICS: list[MetricDef] = [
    *(_vd_q(*r) for r in QVIX_SPECS),
    *(_vd_b(*r) for r in FUTURES_BASIS_SPECS),
    *(_vd_d(*r) for r in DISCOUNT_RATE_SPECS),
]
VOLATILITY_DERIVATIVES_ALL_KEYS: tuple[str, ...] = tuple(
    m.key for m in VOLATILITY_DERIVATIVES_METRICS
)
VOLATILITY_DERIVATIVES_METRIC_KEYS = VOLATILITY_DERIVATIVES_ALL_KEYS

# ── 全市场资金流（spec §S1.7） ───────────────────────────────────────────
CAPITAL_FLOWS_CALIBER_VERSION = "s1.7-v2"
ETF_SHARE_CALIBER_VERSION = "s1.7-etf-v3"
NORTHBOUND_HOLDING_CALIBER_VERSION = "s1.7-northbound-quarterly-v1"
SOUTHBOUND_CUMULATIVE_FROM = date(2023, 11, 24)
ETF_SHARE_SOURCE = "tushare_fund_share"
SOUTHBOUND_SOURCE = "tushare_moneyflow_hsgt"
INDUSTRIAL_CAPITAL_SOURCE = "cninfo_announcement_equity_change"
NORTHBOUND_HOLDING_SOURCE = "tushare_hk_hold"

CAPITAL_FLOWS_MISSING_REASONS: dict[str, str] = {
    "source_empty": "上游当日无值（或输入缺当日值）",
    "partial_basket_coverage": "宽基 ETF 篮子成员当日或前一日无份额行，整日落 NULL",
    "prev_value_missing": "上一交易日累计值缺失，差分不跨缺口",
    "no_prev_fund_day": "取数窗口内无前一个份额日（序列起点）",
    "prev_connect_day_missing": "无前一个累计口径交易日的值可相减",
    "upstream_dependency_pending": "待接：cninfo equity_change 缺正文金额抽取（S3.4）",
    "not_ingested_page_pending": "只登记口径：陆股通持仓（季度）页面待后续批次",
}
ETF_BASKET_CALIBER = (
    "口径 = 八只宽基 ETF（沪深300族 510300/510310/159919；上证50 510050；中证500 510500；"
    "中证1000 512100；科创50 588000；创业板指 159915）fd_share 日变化之和，单位亿份（÷1e4）。"
    "任一成员缺当日或前一日份额 → 整日 NULL + missing_reason='partial_basket_coverage'。"
)
_DESC["etf_share_change"] = ETF_BASKET_CALIBER
_DESC["southbound_net_buy"] = (
    f"口径 = south_money(T) − south_money(前一港股通交易日)，亿元。"
    f"断点 {SOUTHBOUND_CUMULATIVE_FROM.isoformat()} 起落库，断点日无前值 → NULL。"
)
_CFV, _ETFV = CAPITAL_FLOWS_CALIBER_VERSION, ETF_SHARE_CALIBER_VERSION
_SE, _SB, _SI, _SN = (
    ETF_SHARE_SOURCE,
    SOUTHBOUND_SOURCE,
    INDUSTRIAL_CAPITAL_SOURCE,
    NORTHBOUND_HOLDING_SOURCE,
)
_CF_ROWS: list[tuple[str, str, str, str, str, str, bool | None, str]] = [
    ("etf_share_change", "宽基 ETF 份额变化", "亿份", "daily", _D, _SE, True, _ETFV),
    ("southbound_net_buy", "南向资金净买入", "亿元", "daily", _D, _SB, True, _CFV),
    ("industrial_capital_net_change", "产业资本净增减持", "亿元", "event", _M, _SI, None, _CFV),
    (
        "northbound_holding_quarterly",
        "陆股通持仓（季度）",
        "万股",
        "quarterly",
        _O,
        _SN,
        None,
        _CFV,
    ),
]
CAPITAL_FLOWS_METRICS: list[MetricDef] = [
    _md(k, n, u, f, t, [s], "capital_flow", higher_is_better=hib, caliber_version=cv)
    for k, n, u, f, t, s, hib, cv in _CF_ROWS
]
CAPITAL_FLOWS_METRIC_KEYS: tuple[str, ...] = ("etf_share_change", "southbound_net_buy")
CAPITAL_FLOWS_REUSED_KEYS: tuple[str, ...] = ("margin_financing_balance", "margin_short_balance")
CAPITAL_FLOWS_PENDING_KEYS: tuple[str, ...] = ("industrial_capital_net_change",)
CAPITAL_FLOWS_ALL_KEYS: tuple[str, ...] = tuple(m.key for m in CAPITAL_FLOWS_METRICS)

# ── §S1.7 董监高及关联人持股变动 ─────────────────────────────────────────
INSIDER_CALIBER_VERSION = "s1.7-insider-v1"
INSIDER_SOURCE = "sse_szse_insider_change"
INSIDER_MISSING_REASONS: dict[str, str] = {
    "no_event_in_window": "该窗口内该股无董监高持股变动行",
    "unresolved_symbol": "交易所证券代码在 stocks 里解析不到，不落库",
}
_IV, _IS = INSIDER_CALIBER_VERSION, [INSIDER_SOURCE]
INSIDER_METRICS: list[MetricDef] = [
    _md(
        "insider_net_change_daily",
        "董监高及关联人净增减持",
        "万股",
        tier=_O,
        sources=_IS,
        group="capital_flow",
        higher_is_better=True,
        caliber_version=_IV,
    )
]
INSIDER_METRIC_KEYS: tuple[str, ...] = ("insider_net_change_daily",)

# ── §S1.12 投资者行为 ────────────────────────────────────────────────────
INVESTOR_BEHAVIOR_CALIBER_VERSION = "s1.12-v1"
NEW_FUND_SHARE_SOURCE = "akshare_fund_new_found_em"
PUBLIC_FUND_POSITION_SOURCE = "akshare_legulegu_fund_position"
INVESTOR_BEHAVIOR_MISSING_REASONS: dict[str, str] = {
    "source_empty": "上游返回该周期行但值全为空（有行 ≠ 有值）",
    "upstream_no_rows": "该周期上游无任何行（无基金成立 / 序列起点前）",
}
ACCOUNT_STATS_UNAVAILABLE_NOTE = (
    "新增散户开户数 = **不可得**（东财停在 2023-08；中国结算月报无 AKShare 封装）。"
    "按 spec §S1.12「不可得则删除，不用估算值填充」⇒ 不注册 metric_key，UI 无此项。"
)
_IBV = INVESTOR_BEHAVIOR_CALIBER_VERSION
INVESTOR_BEHAVIOR_METRICS: list[MetricDef] = [
    _md(k, n, u, f, t, [s], "capital_flow", caliber_version=_IBV)
    for k, n, u, f, t, s in (
        ("new_fund_share", "新成立基金募集份额", "亿元", "monthly", _D, NEW_FUND_SHARE_SOURCE),
        (
            "public_fund_equity_position",
            "公募基金仓位（股票型基金·总仓位，背景参考）",
            "%",
            "weekly",
            _C,
            PUBLIC_FUND_POSITION_SOURCE,
        ),
    )
]
INVESTOR_BEHAVIOR_METRIC_KEYS: tuple[str, ...] = ("new_fund_share", "public_fund_equity_position")
INVESTOR_BEHAVIOR_REUSED_KEYS: tuple[str, ...] = ("etf_share_change",)
INVESTOR_BEHAVIOR_DROPPED_ITEMS: dict[str, str] = {"新增散户开户数": ACCOUNT_STATS_UNAVAILABLE_NOTE}
INVESTOR_BEHAVIOR_ALL_KEYS: tuple[str, ...] = tuple(m.key for m in INVESTOR_BEHAVIOR_METRICS)

# ── 全市场情绪综合指数（spec §S1.13） ─────────────────────────────────────
COMPOSITE_METRIC_KEY = "market_sentiment_composite"
COMPOSITE_SOURCE = "local_calc"
COMPOSITE_CALIBER_VERSION = "s1.13-v1"
COMPOSITE_PERCENTILE_WINDOW = 252
COMPOSITE_PERCENTILE_MIN_SAMPLES = 126
COMPOSITE_MIN_PARTICIPANTS = 2
COMPOSITE_MIN_EFFECTIVE_WEIGHT = 0.20
COMPOSITE_PUBLISH_MIN_WEIGHT = 0.80
COMPOSITE_RENORMALIZATION = "drop_and_renormalise"
COMPOSITE_MISSING_REASONS: dict[str, str] = {
    "insufficient_participants": "当日有效分位成分数低于下限，落 NULL",
    "insufficient_effective_weight": "当日参与成分权重之和低于方法下限，落 NULL",
    "below_publish_weight": "生效权重之和低于发布闸门，不发布值（value=NULL），明细留痕 extra",
}


@dataclass(frozen=True)
class CompositeConstituent:
    metric_key: str
    weight: float
    direction: int
    group: str
    rationale: str
    late_arrival: bool = False


COMPOSITE_GROUP_WEIGHTS: dict[str, float] = {
    "volatility_derivatives": 0.35,
    "activity_leverage": 0.25,
    "breadth_momentum": 0.40,
}
_CR: dict[str, str] = {
    "qvix_50etf": "50ETF 期权隐波 = 恐慌直接价格；反向，历史最长（2015-02 起）",
    "if_basis": "IF（沪深300）期货基差；升水偏乐观，历史最深（2010-04 起）",
    "ic_basis": "IC（中证500）期货基差；中小盘风险偏好更敏感（2015-04 起）",
    "im_basis": "IM（中证1000）期货基差；小盘投机情绪腿（2022-07 起）",
    "idx_turnover_ratio_csi300": "沪深300 自由流通换手率 = 参与度（较成交额更可比）",
    "margin_financing_balance": "融资余额 = 杠杆多头存量意愿（三所汇总，2023-05 起）",
    "margin_financing_buy_ratio": "融资买入额占成交额比 = 当日杠杆买入强度（快变量）",
    "above_ma20_ratio": "站上 20 日均线占比 = 宽度（历史最长无缺值 §S1.8 腿）",
    "advance_decline_ratio": "涨跌比 = 当日方向性宽度（家数不重复计权）",
    "limit_up_break_ratio": "炸板率 = 涨停接力失败率；越高情绪越差（反向）",
    "max_consecutive_limit_up": "连板高度 = 投机热度（与炸板率互补）",
}
_G_VD, _G_AL, _G_BM = "volatility_derivatives", "activity_leverage", "breadth_momentum"
COMPOSITE_CONSTITUENTS: tuple[CompositeConstituent, ...] = tuple(
    CompositeConstituent(k, w, d, g, _CR[k], la)
    for k, w, d, g, la in (
        ("qvix_50etf", 0.12, -1, _G_VD, False),
        ("if_basis", 0.09, 1, _G_VD, False),
        ("ic_basis", 0.07, 1, _G_VD, False),
        ("im_basis", 0.07, 1, _G_VD, False),
        ("idx_turnover_ratio_csi300", 0.09, 1, _G_AL, False),
        ("margin_financing_balance", 0.08, 1, _G_AL, True),
        ("margin_financing_buy_ratio", 0.08, 1, _G_AL, True),
        ("above_ma20_ratio", 0.12, 1, _G_BM, False),
        ("advance_decline_ratio", 0.10, 1, _G_BM, False),
        ("limit_up_break_ratio", 0.09, -1, _G_BM, False),
        ("max_consecutive_limit_up", 0.09, 1, _G_BM, False),
    )
)
COMPOSITE_FORBIDDEN_CONSTITUENT_KEYS: tuple[str, ...] = ("public_fund_equity_position",)
COMPOSITE_LATE_ARRIVAL_KEYS: frozenset[str] = frozenset(
    c.metric_key for c in COMPOSITE_CONSTITUENTS if c.late_arrival
)
COMPOSITE_EXCLUDED_KEYS: dict[str, str] = {
    "public_fund_equity_position": "spec §S1.12 明令不进信号链路；且实测周度",
    "new_fund_share": "月频；日频合成必须前向填充 = 制造数据",
    "etf_share_change": "方向不唯一（抄底/追涨两读皆通）",
    "insider_net_change_daily": "事件驱动稀疏；日频合成前向填充 = 制造数据",
    "southbound_net_buy": "方向有争议（离开 A 股 / 全球风险偏好上升）",
    "margin_short_balance": "与融资余额同属杠杆存量组且量级极小",
    "market_turnover_amount": "与沪深300换手率同组且含长期抬升趋势",
    "pe_csi300": "估值状态（慢变量），无唯一情绪方向",
    "erp_10y": "估值锚（慢变量），「便宜」与「恐慌」两读皆通",
    "cn_treasury_yield_10y": "无风险利率是宏观状态量，不是情绪",
    "ih_basis": "与 if_basis 同族（大盘）且历史更短",
    **dict.fromkeys(("ic_discount_rate", "im_discount_rate"), "由对应基差确定性派生（同一信号）"),
    **dict.fromkeys(
        "qvix_300etf qvix_500etf qvix_cyb_etf qvix_kcb_etf".split(), "与 qvix_50etf 同族且历史更短"
    ),
    "market_advance_count": "是涨跌比的分子（重复计数）",
    "market_decline_count": "是涨跌比的分母（重复计数）",
    "limit_up_down_ratio": "与连板高度同属涨停族且历史更短",
    "first_board_promotion_ratio": "与炸板率同属接力成败信号",
    **dict.fromkeys(
        "idx_turnover_ratio_sse idx_turnover_ratio_szse idx_turnover_ratio_sse50 "
        "idx_turnover_ratio_bse50 idx_turnover_ratio_chinext".split(),
        "换手率族只取沪深300 一条代表",
    ),
    "idx_turnover_ratio_star": "换手率族只取一条代表；且仅有 244 天有值",
    "industrial_capital_net_change": "事件驱动（一行=一次公告），非等间隔日频序列",
    "northbound_holding_quarterly": "季度；日频合成必然前向填充",
}
MARKET_SENTIMENT_METRICS_ALL: list[MetricDef] = [
    *MARKET_METRICS,
    *MARKET_ACTIVITY_METRICS,
    *VOLATILITY_DERIVATIVES_METRICS,
    *CAPITAL_FLOWS_METRICS,
    *INSIDER_METRICS,
    *INVESTOR_BEHAVIOR_METRICS,
]
COMPOSITE_METRICS: list[MetricDef] = [
    _md(
        COMPOSITE_METRIC_KEY,
        "市场情绪综合指数",
        "分",
        sources=[COMPOSITE_SOURCE],
        group="composite",
        higher_is_better=True,
        caliber_version=COMPOSITE_CALIBER_VERSION,
        desc=(
            f"自建合成指标（§S1.13 {COMPOSITE_CALIBER_VERSION}）：11 成分滚动分位（252/126）"
            "加权归一化（0–100），规则见 docs/design/metric-dictionary.md §4.2，"
            "published_at 取成分最大值。"
        ),
    ),
]


def _assert_registry_invariants() -> None:
    """导入期自洽性校验（覆盖 §S1.7/§S1.9-1.13 登记契约）。"""
    cf_r, cf_m = set(CAPITAL_FLOWS_ALL_KEYS), {m.key: m for m in CAPITAL_FLOWS_METRICS}
    ins, ib_r = INSIDER_METRICS[0], set(INVESTOR_BEHAVIOR_ALL_KEYS)
    cc, gw = COMPOSITE_CONSTITUENTS, COMPOSITE_GROUP_WEIGHTS
    ck, mkt, reg = (
        [c.metric_key for c in cc],
        {m.key: m for m in MARKET_SENTIMENT_METRICS_ALL},
        COMPOSITE_METRICS[0],
    )
    ban_ib = set(
        "new_investor_accounts retail_investor_accounts "
        "investor_account_openings stock_account_statistics".split()
    )
    checks = [
        (
            set(MARKET_ACTIVITY_ALL_KEYS) - set(MARKET_ACTIVITY_METRIC_KEYS) == {"pe_csi300"}
            and len(MARKET_ACTIVITY_METRIC_KEYS) == 13,
            "§S1.9+1.11",
        ),
        (
            set(VOLATILITY_DERIVATIVES_METRIC_KEYS) == set(VOLATILITY_DERIVATIVES_ALL_KEYS)
            and len(VOLATILITY_DERIVATIVES_METRIC_KEYS) == 11,
            "§S1.10",
        ),
        (
            cf_r - set(CAPITAL_FLOWS_METRIC_KEYS) - set(CAPITAL_FLOWS_PENDING_KEYS)
            == {"northbound_holding_quarterly"}
            and cf_m["northbound_holding_quarterly"].freq == "quarterly"
            and all(cf_m[k].freq == "event" for k in CAPITAL_FLOWS_PENDING_KEYS)
            and all(k in MARKET_ACTIVITY_ALL_KEYS for k in CAPITAL_FLOWS_REUSED_KEYS),
            "§S1.7 cf",
        ),
        (
            tuple(m.key for m in INSIDER_METRICS) == INSIDER_METRIC_KEYS
            and (ins.unit, ins.freq, ins.tier) == ("万股", "daily", _O)
            and ins.key not in cf_r
            and all(t in ins.description for t in ("FORM_DATE", "published_at=NULL", "不得进回测")),
            "§S1.7 insider",
        ),
        (
            ib_r == set(INVESTOR_BEHAVIOR_METRIC_KEYS)
            and bool(INVESTOR_BEHAVIOR_DROPPED_ITEMS)
            and not (ban_ib & ib_r)
            and all(k in CAPITAL_FLOWS_ALL_KEYS for k in INVESTOR_BEHAVIOR_REUSED_KEYS)
            and all(
                m.freq in FREQ_LABELS and "频率" in m.description and "滞后" in m.description
                for m in INVESTOR_BEHAVIOR_METRICS
            ),
            "§S1.12",
        ),
        (
            len(set(ck)) == len(ck)
            and abs(sum(c.weight for c in cc) - 1.0) <= 1e-9
            and abs(sum(gw.values()) - 1.0) <= 1e-9
            and all(
                abs(sum(c.weight for c in cc if c.group == g) - d) <= 1e-9 for g, d in gw.items()
            ),
            "§S1.13 weights",
        ),
        (
            all(
                c.weight > 0
                and c.direction in (1, -1)
                and (cm := mkt.get(c.metric_key)) is not None
                and cm.freq == "daily"
                for c in cc
            )
            and 0 < COMPOSITE_PERCENTILE_MIN_SAMPLES <= COMPOSITE_PERCENTILE_WINDOW
            and COMPOSITE_MIN_PARTICIPANTS >= 2
            and 0 < COMPOSITE_MIN_EFFECTIVE_WEIGHT < COMPOSITE_PUBLISH_MIN_WEIGHT <= 1,
            "§S1.13 params",
        ),
        (
            not (set(ck) & set(COMPOSITE_FORBIDDEN_CONSTITUENT_KEYS))
            and COMPOSITE_METRIC_KEY not in ck
            and bool(COMPOSITE_EXCLUDED_KEYS)
            and reg.key == COMPOSITE_METRIC_KEY
            and reg.name == "市场情绪综合指数"
            and reg.caliber_version == COMPOSITE_CALIBER_VERSION
            and all(
                t in reg.description
                for t in ("docs/design/metric-dictionary.md", "分位", "归一化", "published_at")
            ),
            "§S1.13 meta",
        ),
    ]
    for ok, tag in checks:
        _chk(ok, f"{tag} 登记项不满足契约", RuntimeError)


_assert_registry_invariants()

MARKET_SENTIMENT = IndustryConfig(
    key="market",
    name="全市场情绪 · 活跃度 · 估值 · 波动率 · 资金流 · 投资者行为 · 综合指数",
    description=(
        "全市场 scope（非行业）：情绪宽度/动量（§S1.8）+ 活跃度/杠杆/估值（§S1.9/§S1.11）"
        " + 波动率/衍生品（§S1.10）+ 资金流/内部人/陆股通持仓（§S1.7）"
        " + 投资者行为（§S1.12）+ 市场情绪综合指数（§S1.13）。同表同读面。"
    ),
    sw_l3_codes=[],
    metrics=[*MARKET_SENTIMENT_METRICS_ALL, *COMPOSITE_METRICS],
    phases=[],
    position_templates={},
)
INDUSTRIES: dict[str, IndustryConfig] = {
    PIG_INDUSTRY.key: PIG_INDUSTRY,
    BROILER_INDUSTRY.key: BROILER_INDUSTRY,
    MARKET_SENTIMENT.key: MARKET_SENTIMENT,
}


def get_industry(key: str) -> IndustryConfig | None:
    return INDUSTRIES.get(key)


def get_industry_scopes() -> list[IndustryConfig]:
    return [cfg for cfg in INDUSTRIES.values() if cfg.is_industry]


def find_metric(metric_key: str) -> tuple[str, MetricDef] | None:
    for scope_key, cfg in INDUSTRIES.items():
        m = cfg.metric(metric_key)
        if m is not None:
            return scope_key, m
    return None
