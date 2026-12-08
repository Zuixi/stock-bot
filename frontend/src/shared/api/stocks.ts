import { ApiError, apiGet } from "./client";
import { exchangeOrder } from "@/shared/config/exchange";
import type { Exchange, StockRecord, SwChainNode } from "@/shared/types";

interface BackendPagedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

interface BackendCategory {
  exchange: Exchange;
  category: string;
  count: number;
}

export interface BackendStock {
  exchange: Exchange;
  symbol: string;
  name: string;
  full_name?: string | null;
  category: string;
  list_date?: string | null;
  area?: string | null;
  act_name?: string | null;
  csrc_code?: string | null;
  csrc_desc?: string | null;
  province?: string | null;
  status?: string | null;
  detail?: Record<string, unknown> | null;
  asof: string;
}

export function mapBackendStock(item: BackendStock): StockRecord {
  return {
    exchange: item.exchange,
    symbol: item.symbol,
    name: item.name,
    category: item.category,
    industry: item.csrc_desc ?? undefined,
    fullName: item.full_name ?? undefined,
    listDate: item.list_date ?? undefined,
    area: item.area ?? undefined,
    actName: item.act_name ?? undefined,
    asof: item.asof,
    latestPrice: undefined,
    change: undefined,
    changePercent: undefined,
    volume: undefined,
    turnover: undefined,
    marketCap: undefined,
    circulatingCap: undefined,
    pe: undefined,
    pb: undefined,
    detail: item.detail ?? undefined,
  };
}

export interface BackendStockEnriched extends BackendStock {
  latest_price?: number | null;
  prev_close?: number | null;
  open?: number | null;
  high?: number | null;
  low?: number | null;
  change?: number | null;
  change_percent?: number | null;
  volume?: number | null;
  amount?: number | null;
  pe_ttm?: number | null;
  pb?: number | null;
  total_mv?: number | null;
  circ_mv?: number | null;
  turnover_rate?: number | null;
  latest_quote_date?: string | null;
  sw_chain?: SwChainNode[];
}

export function mapBackendStockEnriched(item: BackendStockEnriched): StockRecord {
  const base = mapBackendStock(item as BackendStock);
  return {
    ...base,
    latestPrice: item.latest_price ?? undefined,
    change: item.change ?? undefined,
    changePercent: item.change_percent ?? undefined,
    volume: item.volume ?? undefined,
    turnover: item.amount == null ? undefined : item.amount * 1e3,
    marketCap: item.total_mv == null ? undefined : item.total_mv * 1e4,
    circulatingCap: item.circ_mv == null ? undefined : item.circ_mv * 1e4,
    pe: item.pe_ttm ?? undefined,
    pb: item.pb ?? undefined,
    open: item.open ?? undefined,
    high: item.high ?? undefined,
    low: item.low ?? undefined,
    prevClose: item.prev_close ?? undefined,
    turnoverRate: item.turnover_rate ?? undefined,
    latestQuoteDate: item.latest_quote_date ?? undefined,
    swChain: item.sw_chain ?? [],
  };
}

async function fetchByExchangeFallback<Raw>(
  symbol: string,
  suffix: string,
  map: (item: Raw) => StockRecord
): Promise<StockRecord | null> {
  for (const exchange of exchangeOrder(symbol)) {
    try {
      const item = await apiGet<Raw>(`/api/v1/exchanges/${exchange}/stocks/${symbol}${suffix}`);
      return map(item);
    } catch (err) {
      if (err instanceof ApiError && err.status !== 404) throw err;
    }
  }
  return null;
}

export async function fetchStocksByExchange(params: {
  exchange: Exchange;
  category?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}): Promise<BackendPagedResponse<StockRecord>> {
  const response = await apiGet<BackendPagedResponse<BackendStock>>(
    `/api/v1/exchanges/${params.exchange}/stocks`,
    { category: params.category, keyword: params.keyword, page: params.page ?? 1, page_size: params.page_size ?? 200 }
  );
  return { ...response, items: response.items.map(mapBackendStock) };
}

export async function fetchStocksMerged(params: {
  exchange?: Exchange;
  category?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}): Promise<BackendPagedResponse<StockRecord>> {
  const response = await apiGet<BackendPagedResponse<BackendStock>>("/api/v1/exchanges/stocks", {
    exchange: params.exchange,
    category: params.category,
    keyword: params.keyword,
    page: params.page ?? 1,
    page_size: params.page_size ?? 100,
  });
  return { ...response, items: response.items.map(mapBackendStock) };
}

export async function fetchStocksMergedEnriched(params: {
  exchange?: Exchange;
  category?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
  sort_by?: string;
  sort_order?: string;
}): Promise<BackendPagedResponse<StockRecord>> {
  const response = await apiGet<BackendPagedResponse<BackendStockEnriched>>("/api/v1/exchanges/stocks/enriched", {
    exchange: params.exchange,
    category: params.category,
    keyword: params.keyword,
    page: params.page ?? 1,
    page_size: params.page_size ?? 100,
    sort_by: params.sort_by,
    sort_order: params.sort_order,
  });
  return { ...response, items: response.items.map(mapBackendStockEnriched) };
}

export const fetchStockBySymbol = (symbol: string): Promise<StockRecord | null> =>
  fetchByExchangeFallback<BackendStock>(symbol, "", mapBackendStock);

export const fetchStockEnrichedBySymbol = (symbol: string): Promise<StockRecord | null> =>
  fetchByExchangeFallback<BackendStockEnriched>(symbol, "/enriched", mapBackendStockEnriched);

export function fetchCategories(exchange?: Exchange): Promise<BackendCategory[]> {
  return apiGet<BackendCategory[]>("/api/v1/exchanges/categories", { exchange });
}
