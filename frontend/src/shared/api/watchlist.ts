import { apiDelete, apiGet, apiPost, apiPut } from "./client";

export interface WatchlistItem {
  id: string;
  watchlist_id: string;
  symbol: string;
  exchange?: string | null;
  sort_order: number;
  notes?: string | null;
  created_at: string;
  updated_at: string;
}

export interface Watchlist {
  id: string;
  user_id: string;
  name: string;
  is_default: boolean;
  items: WatchlistItem[];
  created_at: string;
  updated_at: string;
}

export interface AddWatchlistItemPayload {
  symbol: string;
  exchange?: string | null;
  notes?: string | null;
  sort_order?: number | null;
}

const wlOpts = (watchlistId?: string) => ({ params: watchlistId ? { watchlist_id: watchlistId } : undefined });

export const fetchWatchlists = (): Promise<Watchlist[]> => apiGet<Watchlist[]>("/api/v1/watchlists");

export const addWatchlistItem = (
  payload: AddWatchlistItemPayload,
  watchlistId?: string
): Promise<WatchlistItem> => apiPost<WatchlistItem>("/api/v1/watchlists/items", payload, wlOpts(watchlistId));

export const removeWatchlistItem = (
  symbol: string,
  watchlistId?: string
): Promise<{ deleted: boolean; symbol: string }> =>
  apiDelete<{ deleted: boolean; symbol: string }>(
    `/api/v1/watchlists/items/${encodeURIComponent(symbol)}`,
    wlOpts(watchlistId)
  );

export const reorderWatchlistItems = (
  symbols: string[],
  watchlistId?: string
): Promise<{ success: boolean }> =>
  apiPut<{ success: boolean }>("/api/v1/watchlists/items/reorder", { symbols }, wlOpts(watchlistId));
