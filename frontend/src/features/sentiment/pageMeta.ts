import { formatCnDate } from "@/shared/ui";
import type { SentimentComposite } from "./api";
import { fmtNum } from "./metricFormat";

export const SENTIMENT_PILLAR_TO_GROUP: Record<string, string> = {
  breadth_momentum: "internal",
  activity_leverage: "internal",
  volatility_derivatives: "beyond-price",
  valuation_anchor: "beyond-price",
};

export const SENTIMENT_PAGE_TITLES: Record<string, { title: string; subtitle: string }> = {
  "market:overview": {
    title: "全市场情绪 · 综合驾驶舱",
    subtitle: "历史分位光谱、周期时钟、四大支柱归因与六维核心仪表（点击任意指标看连续折线图）",
  },
  "market:quant": {
    title: "全市场情绪 · 量化预警与回测",
    subtitle: "极端分位条件收益回测、领先指标 Rank IC 筛选与多因子共振雷达",
  },
  "market:metrics": {
    title: "全市场情绪 · 全维指标明细",
    subtitle: "37 项情绪指标原始读数、历史分位与口径审计；点击任意行追踪历史折线",
  },
  sector: {
    title: "行业板块情绪",
    subtitle: "申万一级 31 行业热度全景、动量轮动轨迹与龙头个股下钻",
  },
  stock: {
    title: "个股情绪博弈",
    subtitle: "大盘 → 行业 → 个股三层联动穿透、量价筹码与连续情绪折线跟踪",
  },
};

const fmtWeight = (v: number | null) => (v == null ? "--" : fmtNum(v, 2));

export function compactSentimentStateNote(
  c: SentimentComposite | undefined,
  isLoading: boolean,
  isError: boolean,
): string {
  if (isLoading) return "正在加载市场情绪快照…";
  if (isError || !c) return "综合指数暂不可得，下方仅展示已取到的数据，绝不填 0 占位。";
  const dateStr = c.asOf ? formatCnDate(c.asOf) : "未知口径日";
  const lagStr = c.stale === true ? ` · 滞后 ${c.lagTradingDays ?? "--"} 交易日` : "";
  const wStr = c.latestWithheld
    ? `（期望日仅 ${c.latestWithheld.legCount}/${c.latestWithheld.totalLegs} 条腿 / 权重 ${fmtWeight(c.latestWithheld.effectiveWeight)} 未达发布阈值）`
    : "";
  const provStr = c.provisional === true ? " · 临时值（缺T+1两融）" : "";
  return `口径日 ${dateStr}${lagStr}${provStr}${wStr}`;
}
