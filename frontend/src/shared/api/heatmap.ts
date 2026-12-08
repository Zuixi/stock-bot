import { apiGet } from "./client";

export interface HeatmapStockItem {
  symbol: string;
  name: string | null;
  pct_chg: number;
  amount: number | null;
  total_mv: number | null;
  sw_l1_code: string | null;
  concept_code: string | null;
}

export type AsOfQuality = "complete" | "partial" | "fallback";

export interface HeatmapTreemapEnvelope {
  as_of: string | null;
  as_of_quality: AsOfQuality;
  count: number;
  amount_unit: "千元";
  mv_unit: "万元";
  items: HeatmapStockItem[];
}

export interface HeatmapNameRef {
  code: string;
  name: string;
}

export const fetchHeatmapTreemap = (): Promise<HeatmapTreemapEnvelope> =>
  apiGet<HeatmapTreemapEnvelope>("/api/v1/market/heatmap/treemap");

export const fetchHeatmapSwL1 = (): Promise<HeatmapNameRef[]> =>
  apiGet<HeatmapNameRef[]>("/api/v1/market/heatmap/sw-l1");

export const fetchHeatmapConceptBoards = (): Promise<HeatmapNameRef[]> =>
  apiGet<{ boardCode: string; name: string }[]>("/api/v1/market/heatmap/concept-boards").then((rows) =>
    rows.map((r) => ({ code: r.boardCode, name: r.name }))
  );
