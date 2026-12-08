import type { ContentItem, ContentStateStatus } from "@/shared/api/content";

export const TIER_META: Record<string, { label: string; tone: "legal" | "official" | "sellside" | "media" }> = {
  legal: { label: "法定披露", tone: "legal" },
  official: { label: "官方政策", tone: "official" },
  sellside: { label: "研究资讯", tone: "sellside" },
  media: { label: "市场资讯", tone: "media" },
};

export const FINE_SUBTYPE_LABEL: Record<string, string> = {
  periodic: "定期报告",
  adhoc: "临时公告",
  forecast: "业绩预告/快报",
  inquiry: "问询函与回复",
  central: "国务院及中央政策",
  ministry: "部委政策",
  local: "地方政府政策",
  regulatory: "监管动态与处罚",
  broker: "券商研报",
  association: "行业协会公告",
  third_party: "第三方研究机构",
  flash: "财经快讯",
  report: "定期报告",
  event: "重大事项",
  equity_change: "股本变动",
};

export const RATING_CHANGE_LABEL: Record<string, { text: string; tone: "up" | "down" | "accent" | "muted" }> = {
  "0": { text: "上调", tone: "up" },
  "1": { text: "下调", tone: "down" },
  "2": { text: "首次覆盖", tone: "accent" },
  "3": { text: "维持", tone: "muted" },
  "4": { text: "无变动", tone: "muted" },
  上调: { text: "上调", tone: "up" },
  下调: { text: "下调", tone: "down" },
  首次覆盖: { text: "首次覆盖", tone: "accent" },
  维持: { text: "维持", tone: "muted" },
};

export const SOURCE_LABEL: Record<string, string> = {
  cninfo: "巨潮资讯",
  eastmoney_report: "东财研报",
  sse: "上交所",
  szse: "深交所",
  gov_cn: "国务院",
};

export const STATE_LABEL: Record<ContentStateStatus, string> = {
  read: "已读",
  processed: "待深入",
  archived: "已归档",
  ignored: "已忽略",
};

export interface SubtypeChip {
  value: string;
  label: string;
}

export const CHANNEL_SUBTYPES: Record<string, SubtypeChip[]> = {
  announcements: [
    { value: "", label: "全部公告" },
    { value: "periodic", label: "定期报告" },
    { value: "adhoc", label: "临时公告" },
    { value: "forecast", label: "业绩预告与快报" },
    { value: "inquiry", label: "问询函与回复" },
  ],
  policy: [
    { value: "", label: "全部政策" },
    { value: "central", label: "国务院及中央政策" },
    { value: "ministry", label: "部委政策" },
    { value: "local", label: "地方政府政策" },
    { value: "regulatory", label: "监管动态与处罚" },
  ],
  research: [
    { value: "", label: "全部研究" },
    { value: "broker", label: "券商研报" },
    { value: "association", label: "行业协会公告" },
    { value: "third_party", label: "第三方研究机构" },
  ],
};

export function formatNewsTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

export function formatShortDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(5, 10);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function formatRelativeFreshness(iso: string | null | undefined): string {
  if (!iso) return "暂无数据";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const diffMin = Math.max(0, Math.floor((Date.now() - d.getTime()) / 60_000));
  if (diffMin < 1) return "刚刚";
  if (diffMin < 60) return `${diffMin}分钟前`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}小时前`;
  return `${Math.floor(diffHr / 24)}天前`;
}

export function formatWanAmount(wan: number | null | undefined): string {
  if (wan == null || Number.isNaN(wan)) return "—";
  const abs = Math.abs(wan);
  const nf = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
  if (abs >= 10_000) return `${nf.format(wan / 10_000)} 亿`;
  return `${nf.format(wan)} 万`;
}

export function formatYuanAmount(yuan: number | null | undefined): string {
  if (yuan == null || Number.isNaN(yuan)) return "—";
  return formatWanAmount(yuan / 10_000);
}

export function resolveRatingChange(item: ContentItem): { text: string; tone: "up" | "down" | "accent" | "muted" } | null {
  const m = item.metrics.find((x) => x.metric_key === "rating_change");
  const raw = m?.value_text ?? (m?.value != null ? String(Math.trunc(m.value)) : item.extracted?.rating_change != null ? String(item.extracted.rating_change) : null);
  if (!raw) return null;
  return RATING_CHANGE_LABEL[raw] ?? { text: raw, tone: "muted" };
}

export function primaryStock(item: ContentItem): { symbol: string; name: string | null } | null {
  if (item.stock_quote?.symbol) {
    return { symbol: item.stock_quote.symbol, name: item.stock_quote.name };
  }
  const ent = item.entities.find((e) => e.entity_type === "stock");
  const sym = ent?.entity_id
    ?? (typeof item.extracted?.stock_code === "string" ? item.extracted.stock_code : null)
    ?? (typeof item.extracted?.sec_code === "string" ? item.extracted.sec_code : null);
  if (!sym) return null;
  const name = (typeof item.extracted?.stock_name === "string" && item.extracted.stock_name)
    || (typeof item.extracted?.sec_name === "string" && item.extracted.sec_name)
    || null;
  return { symbol: sym, name };
}
