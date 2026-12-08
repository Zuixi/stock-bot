import { apiGet, apiPut } from "./client";
import {
  mapBackendStock,
  mapBackendStockEnriched,
  type BackendStock,
  type BackendStockEnriched,
} from "./stocks";
import type { StockRecord, StockSwTag, SwTagOption } from "@/shared/types";

interface SwIndustryNode<Child> {
  code: string;
  name: string;
  stockCount: number;
  officialCount: number;
  customCount: number;
  children: Child[];
}

export interface SwIndustryLevel3 extends SwIndustryNode<SwIndustryLevel3> {}
export interface SwIndustryLevel2 extends SwIndustryNode<SwIndustryLevel3> {}
export interface SwIndustryLevel1 extends SwIndustryNode<SwIndustryLevel2> {}

export function customTagSuffix(node: { customCount?: number }): string {
  const n = node.customCount ?? 0;
  return n > 0 ? `+${n} 自定义` : "";
}

export const fetchSwIndustryTree = (): Promise<SwIndustryLevel1[]> =>
  apiGet<SwIndustryLevel1[]>("/api/v1/market/sw-industry/tree");

const fetchSwStocks = (path: string) =>
  apiGet<BackendStock[]>(`/api/v1/market/sw-industry/${path}/stocks`).then((r) => r.map(mapBackendStock));

const fetchSwStocksEnriched = (path: string) =>
  apiGet<BackendStockEnriched[]>(`/api/v1/market/sw-industry/${path}/stocks/enriched`).then((r) =>
    r.map(mapBackendStockEnriched)
  );

export const fetchSwLevel1Stocks = (l1: string): Promise<StockRecord[]> => fetchSwStocks(l1);
export const fetchSwLevel2Stocks = (l1: string, l2: string): Promise<StockRecord[]> => fetchSwStocks(`${l1}/${l2}`);
export const fetchSwLevel3Stocks = (l1: string, l2: string, l3: string): Promise<StockRecord[]> =>
  fetchSwStocks(`${l1}/${l2}/${l3}`);

export const fetchSwLevel1StocksEnriched = (l1: string): Promise<StockRecord[]> => fetchSwStocksEnriched(l1);
export const fetchSwLevel2StocksEnriched = (l1: string, l2: string): Promise<StockRecord[]> =>
  fetchSwStocksEnriched(`${l1}/${l2}`);
export const fetchSwLevel3StocksEnriched = (l1: string, l2: string, l3: string): Promise<StockRecord[]> =>
  fetchSwStocksEnriched(`${l1}/${l2}/${l3}`);

export const fetchSwOptions = (level: 2 | 3): Promise<SwTagOption[]> =>
  apiGet<SwTagOption[]>("/api/v1/market/sw-industry/options", { level });

export const fetchStockSwTags = (exchange: string, symbol: string): Promise<StockSwTag[]> =>
  apiGet<StockSwTag[]>(`/api/v1/exchanges/${exchange}/stocks/${symbol}/sw-tags`);

export const updateStockSwTags = (
  exchange: string,
  symbol: string,
  industryCodes: string[]
): Promise<StockSwTag[]> =>
  apiPut<StockSwTag[]>(`/api/v1/exchanges/${exchange}/stocks/${symbol}/sw-tags`, {
    industry_codes: industryCodes,
  });
