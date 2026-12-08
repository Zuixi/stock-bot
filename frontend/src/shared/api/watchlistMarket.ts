import { apiGet } from "./client";

// ---------------------------------------------------------------------------
// 我的关注 × 今日涨停状态（`GET /api/v1/watchlists/market-status`）。
//
// 复用既有自选表（`watchlists`），这里只加**行情叠加**：每只自选的最新状态、
// 是否异动（晋级/首板/回归/炸板/断板）、所属 episode 的年龄。
// 需登录；未登录时调用方不要请求（交给 Query 的 `enabled`）。
// ---------------------------------------------------------------------------

export type WatchMarketStatus = "limit_up" | "broken" | "dropped" | "none";
export type WatchChange = "promoted" | "new" | "revived" | "broken" | "dropped";

interface BackendWatchEpisode {
  start_date: string;
  days: number;
  boards: number;
  max_streak: number;
  age: number;
  stage: string;
}

interface BackendWatchMarketItem {
  symbol: string;
  name: string;
  note: string | null;
  watchlist_id: string | null;
  status: WatchMarketStatus;
  streak: number;
  seal_time: string | null;
  seal_ratio: number | null;
  changed: WatchChange | null;
  last_limit_up: string | null;
  episode: BackendWatchEpisode | null;
}

interface BackendWatchMarket {
  as_of: string | null;
  source: "local_calc" | "eastmoney_intraday";
  items: BackendWatchMarketItem[];
  changed_count: number;
  degraded_reason: "no_fact_rows" | "no_watchlist" | "intraday_partial" | null;
  intraday_fallback: boolean;
}

export interface WatchEpisode {
  startDate: string;
  days: number;
  boards: number;
  maxStreak: number;
  age: number;
  stage: string;
}

export interface WatchMarketItem {
  symbol: string;
  name: string;
  note: string | null;
  watchlistId: string | null;
  status: WatchMarketStatus;
  streak: number;
  sealTime: string | null;
  sealRatio: number | null;
  changed: WatchChange | null;
  lastLimitUp: string | null;
  episode: WatchEpisode | null;
}

export interface WatchMarket {
  asOf: string | null;
  source: "local_calc" | "eastmoney_intraday";
  items: WatchMarketItem[];
  changedCount: number;
  degradedReason: "no_fact_rows" | "no_watchlist" | "intraday_partial" | null;
  /** 盘中池不可用 → 响应是收盘口径（必须提示"已回落收盘"）。 */
  intradayFallback: boolean;
}

/** 异动/状态的中文文案（一处定义，面板与徽标共用）。 */
export const WATCH_CHANGE_LABEL: Record<WatchChange, string> = {
  promoted: "晋级",
  new: "首板",
  revived: "回归",
  broken: "炸板",
  dropped: "断板",
};

export const WATCH_STATUS_LABEL: Record<WatchMarketStatus, string> = {
  limit_up: "封板",
  broken: "炸板",
  dropped: "断板",
  none: "未上榜",
};

export function fetchWatchlistMarketStatus(
  days = 20,
  mode: "close" | "intraday" = "close",
): Promise<WatchMarket> {
  return apiGet<BackendWatchMarket>("/api/v1/watchlists/market-status", { days, mode }).then(
    (b) => ({
    asOf: b.as_of,
    source: b.source,
    items: b.items.map((item) => ({
      symbol: item.symbol,
      name: item.name,
      note: item.note,
      watchlistId: item.watchlist_id,
      status: item.status,
      streak: item.streak,
      sealTime: item.seal_time,
      sealRatio: item.seal_ratio,
      changed: item.changed,
      lastLimitUp: item.last_limit_up,
      episode: item.episode
        ? {
            startDate: item.episode.start_date,
            days: item.episode.days,
            boards: item.episode.boards,
            maxStreak: item.episode.max_streak,
            age: item.episode.age,
            stage: item.episode.stage,
          }
        : null,
    })),
    changedCount: b.changed_count,
    degradedReason: b.degraded_reason,
    intradayFallback: b.intraday_fallback,
  }));
}
