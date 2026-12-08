import { apiGet } from "./client";

/**
 * 板块趋势（`GET /api/v1/market/sector-trends`）的**线协议**类型。
 *
 * 这里刻意保留后端 `SectorTrendsOut` 的 snake_case 原样（不做 camelCase 映射）：
 * 板块详情趋势卡只消费其中少数几个字段，逐字照抄原字段名是「零漂移」最省的做法——
 * 多一层 mapper 只会再造一份可能与后端不一致的字段名真源。
 * 日期一律 `string`（ISO 日期），由调用方走 `shared/ui/date` 统一格式化。
 */

export type SectorTrendDimension = "industry" | "concept" | "region";

export interface SectorTrendPoint {
  trade_date: string;
  main_net_inflow: number | null;
  pct_change: number | null;
  up_count: number | null;
  down_count: number | null;
  /** 板块涨停家数：仅 concept 维度可算；`null` = 不适用/缺数据（**不是 0 家**）。 */
  lu_count: number | null;
}

export interface SectorTrendBoard {
  board_code: string;
  board_name: string | null;
  main_net_inflow: number | null;
  pct_change: number | null;
  up_count: number | null;
  down_count: number | null;
  streak_on_top_n: number;
  max_streak_on_top_n: number;
  streak_inflow: number;
  max_streak_inflow: number;
  streak_outflow: number;
  max_streak_outflow: number;
  series: SectorTrendPoint[];
}

export interface SectorTrendWindow {
  days: number;
  observed_days: number;
  /** 后端字段名 `from_` 带 alias `"from"`，线上就是 `from`（`from` 是 JS 保留字外的普通键）。 */
  from: string | null;
  to: string | null;
  samples: number;
}

export interface SectorLeaderChange {
  trade_date: string;
  board_code: string;
  board_name: string | null;
}

export interface SectorTrendsResponse {
  dimension: string;
  as_of: string | null;
  available_from: string | null;
  attribution: "point_in_time" | "current_sw_snapshot";
  attribution_note: string;
  lu_count_source: "point_in_time_membership" | "unavailable";
  top_n: number;
  missing_days: string[];
  leader_change_count: number;
  leader_changes: SectorLeaderChange[];
  window: SectorTrendWindow;
  boards: SectorTrendBoard[];
}

/**
 * 板块趋势查询。
 *
 * `days` 只统计**完整日**；窗口内缺完整日的交易日进 `missing_days`，后端**绝不**当成 0 流入。
 * `top_n` 是「连续上榜」口径（当日主力净流入前 N），由响应回显，前端不自造默认值。
 * 只拼传入的查询项：未传的参数不出现在 URL 上，由后端按自己的默认值兜底。
 */
export function fetchSectorTrends(params: {
  dimension: SectorTrendDimension;
  days?: number;
  top_n?: number;
}): Promise<SectorTrendsResponse> {
  return apiGet<SectorTrendsResponse>("/api/v1/market/sector-trends", {
    dimension: params.dimension,
    days: params.days,
    top_n: params.top_n,
  });
}
