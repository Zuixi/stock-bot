/** 市场列表端点的统一信封（MarketListOut / 快照 envelope）与口径元数据 */

export type AsOfQuality = "complete" | "partial" | "fallback";
export type SourceStatus = "live" | "discontinued";
export type NorthboundAmountKind = "net_buy" | "turnover" | "unknown";
export type NorthboundWindowKind = "net_buy" | "turnover" | "mixed" | "unknown";
export type HotBoardSource = "eastmoney_boards" | "local_grouping";

export interface BackendMarketListOut<Raw> { as_of?: string | null; as_of_quality?: AsOfQuality; as_of_reason?: string | null; items?: Raw[]; }
export interface BackendSnapshotEnvelope<Raw> { as_of?: string | null; stale_days?: number | null; items?: Raw[]; }
export interface BackendHotBoardsOut<Raw> extends BackendMarketListOut<Raw> { source?: HotBoardSource | null; degraded_reason?: string | null; }
export interface BackendBoardStockOut { symbol: string; name?: string | null; pct_change?: number | null; main_net_inflow?: number | null; }
export interface BackendNorthboundEnvelope<Raw> extends BackendSnapshotEnvelope<Raw> { source_status?: SourceStatus; amount_kind?: string | null; }

export interface MarketListEnvelope<T> { items: T[]; asOf: string | null; asOfQuality: AsOfQuality; asOfReason: string | null; }
export interface StaleEnvelope<T> { items: T[]; asOf: string | null; staleDays: number | null; }
export interface NorthboundEnvelope<T> extends StaleEnvelope<T> { sourceStatus: SourceStatus; amountKind: NorthboundWindowKind; }
export interface HotBoardsEnvelope<T> extends MarketListEnvelope<T> { source: HotBoardSource; degradedReason: string | null; }
export interface BoardStockRow { symbol: string; name: string | null; pctChange: number | null; mainNetInflow: number | null; }

export function hotBoardDegradedText(source: HotBoardSource, degradedReason: string | null): string | null {
  if (source !== "local_grouping") return null;
  return degradedReason === "eastmoney_unavailable" ? "本地分组（上游板块不可用）" : "本地分组（降级）";
}

const mapItems = <Raw, T>(items: Raw[] | undefined, map?: (raw: Raw) => T): T[] =>
  (items ?? []).map((raw) => (map ? map(raw) : (raw as unknown as T)));

export const mapMarketList = <Raw, T = Raw>(b: BackendMarketListOut<Raw>, map?: (raw: Raw) => T): MarketListEnvelope<T> => ({
  items: mapItems(b.items, map),
  asOf: b.as_of ?? null,
  asOfQuality: b.as_of_quality ?? "partial",
  asOfReason: b.as_of_reason ?? null,
});

export const mapHotBoards = <Raw, T = Raw>(b: BackendHotBoardsOut<Raw>, map?: (raw: Raw) => T): HotBoardsEnvelope<T> => ({
  ...mapMarketList(b, map),
  source: b.source === "eastmoney_boards" ? "eastmoney_boards" : "local_grouping",
  degradedReason: b.degraded_reason ?? null,
});

export const mapBoardStocks = (rows: BackendBoardStockOut[] | null | undefined): BoardStockRow[] =>
  (rows ?? []).map((raw) => ({
    symbol: raw.symbol,
    name: raw.name ?? null,
    pctChange: raw.pct_change ?? null,
    mainNetInflow: raw.main_net_inflow ?? null,
  }));

export const mapStaleList = <Raw, T = Raw>(b: BackendSnapshotEnvelope<Raw>, map?: (raw: Raw) => T): StaleEnvelope<T> => ({
  items: mapItems(b.items, map),
  asOf: b.as_of ?? null,
  staleDays: b.stale_days ?? null,
});

export const mapNorthboundList = <Raw, T = Raw>(b: BackendNorthboundEnvelope<Raw>, map?: (raw: Raw) => T): NorthboundEnvelope<T> => ({
  ...mapStaleList(b, map),
  sourceStatus: b.source_status ?? "discontinued",
  amountKind: b.amount_kind === "net_buy" || b.amount_kind === "turnover" || b.amount_kind === "mixed" ? b.amount_kind : "unknown",
});
