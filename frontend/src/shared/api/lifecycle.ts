import { apiGet } from "./client";

// ---------------------------------------------------------------------------
// 涨停/跌停**生命周期**读面（`/api/v1/market/limit-up/{lifecycle,movers,premium-stats}`）。
//
// 与 `limitUp.ts`（当日快照矩阵）分工：
// - `limitUp.ts` 的 `fetchLimitUpStockHistory` = 逐日格子矩阵（股票 × 交易日）；
// - 本文件 = **episode**（一轮热门期）+ 今日异动 + 次日溢价统计。短线选手默认看这个。
//
// 后端 payload 是 snake_case，映射只在本文件做一次；消费端一律 camelCase。
// 纪律：后端给 `null` 就是"缺失"，前端**绝不**回落 0 / `--` 之外的值。
// ---------------------------------------------------------------------------

export type LifecycleDirection = "up" | "down";
export type LifecycleStage = "first" | "board" | "broken" | "dropped" | "silent";
export type LifecycleSort = "hot" | "space" | "fade" | "new";
export type MoverGroup = "space" | "promoted" | "first" | "revived" | "broken" | "dropped";

interface BackendLifecycleEpisode {
  episode_id: string;
  symbol: string;
  name: string;
  start_date: string;
  end_date: string;
  days: number;
  boards: number;
  broken_days: number;
  dropped_days: number;
  max_streak: number;
  stage: LifecycleStage;
  still_hot: boolean;
  age: number;
  seal_time_first: string | null;
  seal_fund_latest: number | null;
  seal_ratio_latest: number | null;
  break_count_total: number | null;
}

interface BackendLifecycle {
  as_of: string | null;
  direction: LifecycleDirection;
  window: { days: number; start: string | null; end: string | null; samples: number };
  total: number;
  buckets: Array<{ key: string; label: string; count: number }>;
  episodes: BackendLifecycleEpisode[];
  degraded_reason: "no_fact_rows" | "facts_gap" | null;
}

interface BackendMoverItem {
  symbol: string;
  name: string;
  streak: number;
  seal_time: string | null;
  seal_ratio: number | null;
  prev_streak: number | null;
}

interface BackendMovers {
  as_of: string | null;
  as_of_prev: string | null;
  direction: LifecycleDirection;
  source: "local_calc" | "eastmoney_intraday";
  counts: Record<MoverGroup, number>;
  groups: Record<MoverGroup, BackendMoverItem[]>;
  missing_dates: string[];
  degraded_reason: "no_fact_rows" | "facts_gap" | "date_not_found" | "intraday_partial" | null;
  intraday_fallback: boolean;
}

interface BackendPremiumAggregate {
  n: number;
  open_win_rate: number | null;
  avg_open_premium: number | null;
  avg_next_pct: number | null;
  promotion_rate: number | null;
  low_sample: boolean;
}

interface BackendPremiumStats {
  as_of: string | null;
  window: { days: number; start: string | null; end: string | null; samples: number };
  seal_buckets: Array<{ key: string; label: string }>;
  board_buckets: Array<{ key: string; label: string }>;
  overall: BackendPremiumAggregate;
  cells: Array<BackendPremiumAggregate & { seal_bucket: string; board_bucket: string }>;
  samples: number;
  degraded_reason: "no_fact_rows" | "no_samples" | "facts_gap" | null;
}

// ---- 前端 camelCase 契约 ----

export interface LifecycleEpisode {
  episodeId: string;
  symbol: string;
  name: string;
  startDate: string;
  endDate: string;
  days: number;
  boards: number;
  brokenDays: number;
  droppedDays: number;
  maxStreak: number;
  stage: LifecycleStage;
  stillHot: boolean;
  age: number;
  sealTimeFirst: string | null;
  sealFundLatest: number | null;
  sealRatioLatest: number | null;
  breakCountTotal: number | null;
}

export interface LifecycleAgeBucket {
  key: string;
  label: string;
  count: number;
}

export interface LifecycleSnapshot {
  asOf: string | null;
  direction: LifecycleDirection;
  window: { days: number; start: string | null; end: string | null; samples: number };
  total: number;
  buckets: LifecycleAgeBucket[];
  episodes: LifecycleEpisode[];
  degradedReason: "no_fact_rows" | "facts_gap" | null;
}

export interface MoverItem {
  symbol: string;
  name: string;
  streak: number;
  sealTime: string | null;
  sealRatio: number | null;
  prevStreak: number | null;
}

export interface Movers {
  asOf: string | null;
  asOfPrev: string | null;
  direction: LifecycleDirection;
  source: "local_calc" | "eastmoney_intraday";
  counts: Record<MoverGroup, number>;
  groups: Record<MoverGroup, MoverItem[]>;
  missingDates: string[];
  degradedReason: "no_fact_rows" | "facts_gap" | "date_not_found" | "intraday_partial" | null;
  /** 盘中池不可用 → 响应是收盘口径（必须提示"已回落收盘"）。 */
  intradayFallback: boolean;
}

export interface PremiumAggregate {
  n: number;
  openWinRate: number | null;
  avgOpenPremium: number | null;
  avgNextPct: number | null;
  promotionRate: number | null;
  lowSample: boolean;
}

export interface PremiumCell extends PremiumAggregate {
  sealBucket: string;
  boardBucket: string;
}

export interface PremiumStats {
  asOf: string | null;
  window: { days: number; start: string | null; end: string | null; samples: number };
  sealBuckets: Array<{ key: string; label: string }>;
  boardBuckets: Array<{ key: string; label: string }>;
  overall: PremiumAggregate;
  cells: PremiumCell[];
  samples: number;
  degradedReason: "no_fact_rows" | "no_samples" | "facts_gap" | null;
}

/** 异动分组的中文名与展示顺序（`space` 最先：空间板定情绪高度）。 */
export const MOVER_GROUPS: Array<{ key: MoverGroup; label: string; hint: string }> = [
  { key: "space", label: "空间板", hint: "≥4 连板，定情绪高度" },
  { key: "promoted", label: "晋级", hint: "2-3 连板" },
  { key: "first", label: "首板", hint: "窗口内首次上板" },
  { key: "revived", label: "回归", hint: "曾上板后再度首板" },
  { key: "broken", label: "炸板", hint: "盘中封住后打开" },
  { key: "dropped", label: "断板", hint: "昨日涨停今日未封" },
];

function mapEpisode(b: BackendLifecycleEpisode): LifecycleEpisode {
  return {
    episodeId: b.episode_id,
    symbol: b.symbol,
    name: b.name,
    startDate: b.start_date,
    endDate: b.end_date,
    days: b.days,
    boards: b.boards,
    brokenDays: b.broken_days,
    droppedDays: b.dropped_days,
    maxStreak: b.max_streak,
    stage: b.stage,
    stillHot: b.still_hot,
    age: b.age,
    sealTimeFirst: b.seal_time_first,
    sealFundLatest: b.seal_fund_latest,
    sealRatioLatest: b.seal_ratio_latest,
    breakCountTotal: b.break_count_total,
  };
}

function mapMoverItem(b: BackendMoverItem): MoverItem {
  return {
    symbol: b.symbol,
    name: b.name,
    streak: b.streak,
    sealTime: b.seal_time,
    sealRatio: b.seal_ratio,
    prevStreak: b.prev_streak,
  };
}

function mapAggregate(b: BackendPremiumAggregate): PremiumAggregate {
  return {
    n: b.n,
    openWinRate: b.open_win_rate,
    avgOpenPremium: b.avg_open_premium,
    avgNextPct: b.avg_next_pct,
    promotionRate: b.promotion_rate,
    lowSample: b.low_sample,
  };
}

export interface LifecycleQuery {
  days?: number;
  stage?: LifecycleStage | "all";
  minBoards?: number;
  limit?: number;
  sort?: LifecycleSort;
  direction?: LifecycleDirection;
}

/** 生命周期（episode）列表 + 年龄分布。`total` 是过滤后总数，`episodes` 已截断。 */
export function fetchLifecycle({
  days = 45,
  stage = "all",
  minBoards = 1,
  limit = 200,
  sort = "hot",
  direction = "up",
}: LifecycleQuery = {}): Promise<LifecycleSnapshot> {
  return apiGet<BackendLifecycle>("/api/v1/market/limit-up/lifecycle", {
    days,
    stage,
    min_boards: minBoards,
    limit,
    sort,
    direction,
  }).then((b) => ({
    asOf: b.as_of,
    direction: b.direction,
    window: b.window,
    total: b.total,
    buckets: b.buckets,
    episodes: b.episodes.map(mapEpisode),
    degradedReason: b.degraded_reason,
  }));
}

/** 今日异动分组（每组已按后端口径排序并截断）。`mode=intraday` 仅涨停侧有效。 */
export function fetchMovers(
  direction: LifecycleDirection = "up",
  limit = 40,
  mode: "close" | "intraday" = "close",
): Promise<Movers> {
  return apiGet<BackendMovers>("/api/v1/market/limit-up/movers", {
    direction,
    limit,
    mode,
  }).then((b) => ({
    asOf: b.as_of,
    asOfPrev: b.as_of_prev,
    direction: b.direction,
    source: b.source,
    counts: b.counts,
    groups: {
      space: b.groups.space.map(mapMoverItem),
      promoted: b.groups.promoted.map(mapMoverItem),
      first: b.groups.first.map(mapMoverItem),
      revived: b.groups.revived.map(mapMoverItem),
      broken: b.groups.broken.map(mapMoverItem),
      dropped: b.groups.dropped.map(mapMoverItem),
    },
    missingDates: b.missing_dates,
    degradedReason: b.degraded_reason,
    intradayFallback: b.intraday_fallback,
  }));
}

/** 次日溢价/晋级率统计（封板时间 × 板高）。`lowSample` 的格子必须弱化并标 n。 */
export function fetchPremiumStats(days = 120): Promise<PremiumStats> {
  return apiGet<BackendPremiumStats>("/api/v1/market/limit-up/premium-stats", { days }).then(
    (b) => ({
      asOf: b.as_of,
      window: b.window,
      sealBuckets: b.seal_buckets,
      boardBuckets: b.board_buckets,
      overall: mapAggregate(b.overall),
      cells: b.cells.map((c) => ({
        ...mapAggregate(c),
        sealBucket: c.seal_bucket,
        boardBucket: c.board_bucket,
      })),
      samples: b.samples,
      degradedReason: b.degraded_reason,
    }),
  );
}
