import type { HeatmapStockItem } from "@/shared/api/heatmap";

export type HeatmapGroupKey = "all" | "sw_l1" | "concept" | "watchlist";
export type HeatmapAreaKey = "total_mv" | "amount";

export const HEATMAP_GROUPS: { key: HeatmapGroupKey; label: string }[] = [
  { key: "all", label: "全市场" },
  { key: "sw_l1", label: "申万一级" },
  { key: "concept", label: "概念板块" },
  { key: "watchlist", label: "自选" },
];

export const HEATMAP_AREA_OPTIONS: { key: HeatmapAreaKey; label: string; unit: string }[] = [
  { key: "total_mv", label: "市值", unit: "万元" },
  { key: "amount", label: "成交额", unit: "千元" },
];

export interface HeatmapLeaf { name: string; value: number | null; pct_chg: number; symbol: string }

export function toLeaf(item: HeatmapStockItem, area: HeatmapAreaKey): HeatmapLeaf | null {
  const raw = area === "total_mv" ? item.total_mv : item.amount;
  return raw != null && raw > 0 ? { name: item.name || item.symbol, value: raw, pct_chg: item.pct_chg, symbol: item.symbol } : null;
}

export function buildTree(
  items: HeatmapStockItem[], group: HeatmapGroupKey, area: HeatmapAreaKey,
  swNames: Map<string, string>, conceptNames: Map<string, string>,
): (HeatmapLeaf | { name: string; children: HeatmapLeaf[] })[] {
  const leavesOf = (rows: HeatmapStockItem[]) => rows.map((r) => toLeaf(r, area)).filter((l): l is HeatmapLeaf => l !== null);
  if (group === "all" || group === "watchlist") return leavesOf(items);

  const keyField = group === "sw_l1" ? "sw_l1_code" : "concept_code";
  const names = group === "sw_l1" ? swNames : conceptNames;
  const buckets = new Map<string, HeatmapStockItem[]>();
  for (const row of items) {
    const key = row[keyField] ?? "";
    const list = buckets.get(key);
    if (list) list.push(row); else buckets.set(key, [row]);
  }
  return [...buckets.keys()]
    .sort((a, b) => (a ? (names.get(a) ?? a) : "").localeCompare(b ? (names.get(b) ?? b) : "", "zh-Hans-CN"))
    .map((key) => ({ name: key ? (names.get(key) ?? key) : "未分类", children: leavesOf(buckets.get(key) ?? []) }));
}

export const filterWatchlist = (items: HeatmapStockItem[], symbols: ReadonlySet<string>) =>
  items.filter((it) => symbols.has(it.symbol));
