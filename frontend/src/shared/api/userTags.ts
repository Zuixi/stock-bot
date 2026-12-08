import { apiDelete, apiGet, apiPost } from "./client";
import { mapBackendStock, type BackendStock } from "./stocks";
import type { StockRecord, TagSummary, UserTag } from "@/shared/types";

export const fetchStockUserTags = (exchange: string, symbol: string): Promise<UserTag[]> =>
  apiGet<UserTag[]>(`/api/v1/exchanges/${exchange}/stocks/${symbol}/user-tags`);

export const addStockUserTag = (exchange: string, symbol: string, tagName: string): Promise<UserTag> =>
  apiPost<UserTag>(`/api/v1/exchanges/${exchange}/stocks/${symbol}/user-tags`, { tag_name: tagName });

export const removeStockUserTag = (
  exchange: string,
  symbol: string,
  tagName: string
): Promise<{ deleted: boolean }> =>
  apiDelete<{ deleted: boolean }>(
    `/api/v1/exchanges/${exchange}/stocks/${symbol}/user-tags/${encodeURIComponent(tagName)}`
  );

export const fetchAllTags = (): Promise<TagSummary[]> => apiGet<TagSummary[]>("/api/v1/tags");

export const fetchStocksByTag = (tagName: string): Promise<StockRecord[]> =>
  apiGet<BackendStock[]>(`/api/v1/tags/${encodeURIComponent(tagName)}/stocks`).then((rows) =>
    rows.map(mapBackendStock)
  );
