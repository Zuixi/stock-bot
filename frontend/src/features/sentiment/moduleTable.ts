import type { SentimentPercentileField } from "@/shared/api/limitUp";

export interface SentimentCaliberNote { id: string; source: string; text: string }
export interface SentimentMetricRow {
  kind: "metric"; metricKey: string; label: string;
  percentileField?: SentimentPercentileField; caliber?: SentimentCaliberNote;
}
export interface SentimentPercentileRow {
  kind: "percentile"; field: SentimentPercentileField; label: string; note: string;
}
export interface SentimentUnbuiltRow {
  kind: "unbuilt"; ruling: string; headline: string; detail: string;
}
export type SentimentRow = SentimentMetricRow | SentimentPercentileRow | SentimentUnbuiltRow;
export interface SentimentModule {
  key: string; title: string; question: string; note?: string; hero?: boolean; rows: SentimentRow[];
}
export interface SentimentGroup { key: string; label: string; modules: SentimentModule[] }

const note = (id: string, source: string, text: string): SentimentCaliberNote => ({ id, source, text });
const m = (metricKey: string, label: string, extra?: Partial<Pick<SentimentMetricRow, "percentileField" | "caliber">>): SentimentMetricRow =>
  ({ kind: "metric", metricKey, label, ...extra });

const NOTE_TURNOVER = note("turnover", "S1.9 · metric-dictionary §4.2",
  "7 个换手率一律自由流通股本口径。直取指数的 5 条取 TuShare index_dailybasic.turnover_rate_f（上游自身定义 = 成交量 / 自由流通股本 free_share，不做二次换算）；北证50 与科创综指因 index_dailybasic 不覆盖（实测返回 0 行且不报错）改自建 = 成分股 daily_basic.turnover_rate_f 按 index_weight.weight 的权重加权平均。总股本口径 turnover_rate 不落库，只在 extra.turnover_rate_total 留痕供对账。");
const NOTE_BASIS_SIGN = note("basis-sign", "S1.10 · metric-dictionary §4.2",
  "升贴水的符号约定（唯一口径，前端不得自行翻转符号）：基差 = 期货 − 现货；正值 = 升水（期货高于现货），负值 = 贴水（期货低于现货）。机器可读标记 sign_convention=futures_minus_spot。贴水率 = 基差 / 现货指数收盘价 × 100，符号与基差一致（负 = 贴水、正 = 升水）。");
const NOTE_QVIX_LAG = note("qvix-lag", "S1.10 · data-source 附.8",
  "QVIX 中国波指是第三方编制、不是交易所官方口径（官方的上证50ETF波动率指数 iVIX 已于 2018-02-22 起暂停发布），且源侧有 1–3 个交易日的发布滞后。这些日子落 NULL + missing_reason='source_not_updated'，不是落 0、也不是落最近值。");
const NOTE_PE = note("pe-caliber", "S1.11 · metric-dictionary §4.2",
  "PE 口径与所指数：整体法（指数总市值 / 指数口径净利润，不是成分中位数）、指数 = 沪深300（000300.SH），取 TuShare index_dailybasic.pe。erp_10y = 1/PE × 100 − cn_treasury_yield_10y（单位：百分点）；PE 单独落 pe_csi300，1/PE 这一半可从库里独立复原。");
const NOTE_FUND_LAG = note("fund-lag", "S1.12 · metric-dictionary §4.2 / data-source 附.10",
  "公募基金仓位（public_fund_equity_position）：频率 = weekly（周度，按产地实测登记：455 行 / 2017-12-04…2026-09-30，相邻观测间隔 6–8 天占 90.3%）；发布滞后 = 约 15 个工作日（推算值，上游无发布字段）。产地 akshare.fund_stock_position_lg（乐咕乐股 type=pos_stock）是第三方编制（source_tier='calc'），不是官方口径；上游 JSON 只有 date / close / position，无报告期、无发布日期、无编制方法 ⇒ 口径不可复算，该观测日也不是报告期。仅背景展示，不进任何信号链路。");
const NOTE_LOWER_BOUND = note("lower-bound", "S1.12 · metric-dictionary §4.2（Ruling 64）",
  "new_fund_share 在有成员缺值的月份只是「有值成员之和」= 该月真实规模的**下界**，不是完整总额（实测 45 个月中有 42 个月如此，只有 3 个月成员齐全）；机读标记 extra.is_lower_bound=true 是必要非充分条件 —— 前端必须把「下界」标出来，不得让使用者读成完整口径。");
const NOTE_MISSING = note("missing-none", "S0.4 / ADR 0014 · metric-dictionary §4.2",
  "缺数不静默为 0：缺失一律 value = NULL + extra.missing_reason + 覆盖率对账，绝不落 0（0 是「市场毫无波动 / 没有净申购」这类事实断言，与「没有数据」相反）。参与成分指标配置权重之和 < 0.20（insufficient_effective_weight）同样落 NULL。");

export const NOTE_COMPOSITE = note("composite-weights", "S1.13 · metric-dictionary §4.2（Ruling 65/66）",
  "综合指数口径：11 个日频情绪成分指标各自做滚动分位标准化（窗口 252 行、最小有效样本 126；反向的成分指标先取相反数），再按公开权重表加权求和 × 100：value = 100 × Σ w'_i × p_i，w'_i = w_i / Σ_(当日参与集) w_j。权重表与方法公开可查（唯一事实源 industry_registry.COMPOSITE_*，转录见 docs/design/metric-dictionary.md §4.2）；换权重 / 换窗口 / 换缺失规则 = bump caliber_version。各成分指标最新日不同 ⇒ 最新交易日的参与成分指标数会显著变少（实测 2026-10-12 仅 3/11 个成分指标、生效权重 0.23），不得把 3 个成分指标合成的值读成与 10 个等权。");

export const COMPOSITE_MODULE: SentimentModule = {
  key: "composite", title: "市场情绪综合指数",
  question: "今天的情绪整体处在历史的什么位置？这个值有多薄？", hero: true, rows: [],
};

const MODULES: Record<string, SentimentModule> = {
  alert: {
    key: "alert", title: "情绪预警与预判", question: "情绪什么时候会越界？越界之后有没有信号与提醒？",
    rows: [{
      kind: "unbuilt", ruling: "S2.2", headline: "本模块未落地：依赖 S2.2 信号引擎",
      detail: "spec 的验收路径是「情绪历史分位 >90% / <10% → 规则 → 信号 → 提醒 → 站内可查」，其中规则引擎与信号表（signals / alerts）属于 S2.2，尚未建成。本页不画没有数据来源的预警线，也不做假占位。",
    }],
  },
  breadth: {
    key: "breadth", title: "市场宽度与动量", question: "赚钱效应是扩散还是收缩？涨停接力还接得住吗？",
    rows: [
      m("market_advance_count", "上涨家数"),
      m("market_decline_count", "下跌家数"),
      m("advance_decline_ratio", "涨跌比"),
      m("limit_up_down_ratio", "涨跌停比"),
      m("above_ma20_ratio", "站上 20 日均线占比"),
      m("limit_up_break_ratio", "炸板率", { percentileField: "broken_rate" }),
      m("max_consecutive_limit_up", "连板高度"),
      m("first_board_promotion_ratio", "首板晋级率", { percentileField: "promo_1to2" }),
      {
        kind: "percentile", field: "zt_count", label: "涨停家数",
        note: "该值住在 market_sentiment_daily、不是 industry_metrics 的注册 metric_key，故这里只给它的历史分位（值随分位窗口内的末点给出），不为它捏一个 key。",
      },
    ],
  },
  activity: {
    key: "activity", title: "交易活跃度", question: "钱有没有进场？7 个指数的参与度谁高谁低？",
    rows: [
      m("market_turnover_amount", "全市场成交额"),
      m("idx_turnover_ratio_sse", "上证指数换手率"),
      m("idx_turnover_ratio_szse", "深证成指换手率"),
      m("idx_turnover_ratio_bse50", "北证50换手率"),
      m("idx_turnover_ratio_star", "科创综指换手率"),
      m("idx_turnover_ratio_chinext", "创业板指换手率"),
      m("idx_turnover_ratio_sse50", "上证50换手率"),
      m("idx_turnover_ratio_csi300", "沪深300换手率", { caliber: NOTE_TURNOVER }),
    ],
  },
  leverage: {
    key: "leverage", title: "杠杆资金", question: "杠杆多头在加还是在撤？",
    rows: [
      m("margin_financing_balance", "融资余额"),
      m("margin_financing_buy_ratio", "融资买入额占比"),
      m("margin_short_balance", "融券余额"),
    ],
  },
  volatility: {
    key: "volatility", title: "波动率与衍生品", question: "期权市场在给多高的恐慌定价？期指是升水还是贴水？",
    rows: [
      m("qvix_50etf", "50ETF期权隐含波动率", { caliber: NOTE_QVIX_LAG }),
      m("qvix_300etf", "300ETF期权隐含波动率"),
      m("qvix_500etf", "500ETF期权隐含波动率"),
      m("qvix_cyb_etf", "创业板ETF期权隐含波动率"),
      m("qvix_kcb_etf", "科创50ETF期权隐含波动率"),
      m("if_basis", "IF股指期货基差", { caliber: NOTE_BASIS_SIGN }),
      m("ic_basis", "IC股指期货基差"),
      m("ih_basis", "IH股指期货基差"),
      m("im_basis", "IM股指期货基差"),
      m("ic_discount_rate", "IC贴水率"),
      m("im_discount_rate", "IM贴水率"),
    ],
  },
  capitalFlow: {
    key: "capital-flow", title: "资金流向", question: "增量资金从哪个成分指标进来？哪几个成分指标今天根本没有数字？",
    rows: [
      m("etf_share_change", "宽基 ETF 份额变化"),
      m("southbound_net_buy", "南向资金净买入"),
      m("industrial_capital_net_change", "产业资本净增减持", { caliber: NOTE_MISSING }),
      m("northbound_holding_quarterly", "陆股通持仓（季度）"),
    ],
  },
  valuation: {
    key: "valuation", title: "估值与风险溢价", question: "股票相对债券便宜到什么程度？",
    rows: [
      m("erp_10y", "股债收益差（10年期）", { caliber: NOTE_PE }),
      m("pe_csi300", "沪深300市盈率（整体法）"),
      m("cn_treasury_yield_10y", "10年期国债收益率"),
    ],
  },
  investor: {
    key: "investor", title: "投资者行为", question: "增量资金的入场行为：新基金发了多少？公募仓位在哪一档？",
    note: "ETF 份额变化复用「资金流向」模块的同一个 metric_key（etf_share_change），此处不重复列示。",
    rows: [
      m("new_fund_share", "新成立基金募集份额", { caliber: NOTE_LOWER_BOUND }),
      m("public_fund_equity_position", "公募基金仓位（股票型基金·总仓位，背景参考）", { caliber: NOTE_FUND_LAG }),
    ],
  },
  retail: {
    key: "retail", title: "散户舆情", question: "散户在关注什么？",
    rows: [{
      kind: "unbuilt", ruling: "S1.14", headline: "本模块按 spec 标 superseded：无稳定数据源",
      detail: "媒体平台股市搜索热度没有稳定 API，需要爬虫 + 反爬。spec §S1.14 的判据写明「若源不可得 → 本 spec 直接标 superseded，不在 UI 留占位」，故这里只保留结论：没有占位图表，也没有空态数字。",
    }],
  },
};

export const SENTIMENT_GROUPS: SentimentGroup[] = [
  { key: "result", label: "结果", modules: [MODULES.alert] },
  { key: "internal", label: "市场内部", modules: [MODULES.breadth, MODULES.activity, MODULES.leverage] },
  { key: "beyond-price", label: "价格之外", modules: [MODULES.volatility, MODULES.capitalFlow, MODULES.valuation] },
  { key: "participants", label: "参与者", modules: [MODULES.investor, MODULES.retail] },
];

export const MODULE_INDEX = SENTIMENT_GROUPS.map((group) => ({
  key: group.key,
  label: group.label,
  items: [
    ...(group.key === "result" ? [{ key: COMPOSITE_MODULE.key, title: COMPOSITE_MODULE.title, anchor: `sentiment-module-${COMPOSITE_MODULE.key}` }] : []),
    ...group.modules.filter((mod) => !mod.hero).map((mod) => ({ key: mod.key, title: mod.title, anchor: `sentiment-module-${mod.key}` })),
  ],
}));

export const PANEL_MODULES: SentimentModule[] = SENTIMENT_GROUPS.flatMap((g) => g.modules.filter((mod) => !mod.hero));

export const SENTIMENT_METRIC_KEYS: string[] = Array.from(
  new Set(PANEL_MODULES.flatMap((mod) => mod.rows.filter((r): r is SentimentMetricRow => r.kind === "metric").map((r) => r.metricKey))),
);

export const SENTIMENT_PERCENTILE_FIELDS: SentimentPercentileField[] = Array.from(
  new Set(PANEL_MODULES.flatMap((mod) => mod.rows.flatMap((r) => (
    r.kind === "metric" && r.percentileField ? [r.percentileField] : r.kind === "percentile" ? [r.field] : []
  )))),
);
