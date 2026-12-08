import { useMemo } from "react";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import {
  fetchAnnouncements, fetchBlockTrades, fetchDragonTiger, fetchRepurchases, fetchShareFloats,
  type AnnouncementItem, type BlockTradeItem, type DragonTigerItem, type RepurchaseItem, type ShareFloatItem,
} from "@/shared/api/marketData";
import type { StockEvent } from "../lib/eventMarkers";

export const STALE_TIME = 5 * 60_000;
export type EventTab = "announcements" | "dragon-tiger" | "block-trades" | "share-floats" | "repurchases";

export class UnfilteredResultError extends Error {
  constructor() {
    super("返回结果未按本股过滤");
    this.name = "UnfilteredResultError";
  }
}

export interface StockEventsResult {
  announcement: UseQueryResult<AnnouncementItem[]>;
  dragon: UseQueryResult<DragonTigerItem[]>;
  block: UseQueryResult<BlockTradeItem[]>;
  floats: UseQueryResult<ShareFloatItem[]>;
  repo: UseQueryResult<RepurchaseItem[]>;
  events: StockEvent[];
}

const isoDate = (raw: string | null | undefined) => {
  const d = raw?.slice(0, 10) ?? "";
  return /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : null;
};

export function useStockEvents(symbol: string | undefined, activeKind: EventTab | null): StockEventsResult {
  const on = Boolean(symbol);
  const announcement = useQuery({
    queryKey: ["related-events", symbol, "announcements"],
    queryFn: () => fetchAnnouncements(symbol as string, 10),
    staleTime: STALE_TIME, enabled: on && activeKind === "announcements",
  });
  const dragon = useQuery({
    queryKey: ["related-events", symbol, "dragon-tiger"],
    queryFn: async () => {
      const rows = await fetchDragonTiger(50, symbol);
      const mine = rows.filter((r) => r.symbol === symbol);
      if (rows.length > 0 && mine.length === 0) throw new UnfilteredResultError();
      return mine;
    },
    staleTime: STALE_TIME, enabled: on && activeKind === "dragon-tiger",
  });
  const block = useQuery({
    queryKey: ["related-events", symbol, "block-trades"],
    queryFn: () => fetchBlockTrades(symbol as string, 15),
    staleTime: STALE_TIME, enabled: on && activeKind === "block-trades",
  });
  const floats = useQuery({
    queryKey: ["related-events", symbol, "share-floats"],
    queryFn: () => fetchShareFloats(symbol as string, 15),
    staleTime: STALE_TIME, enabled: on && activeKind === "share-floats",
  });
  const repo = useQuery({
    queryKey: ["related-events", symbol, "repurchases"],
    queryFn: () => fetchRepurchases(symbol as string, 15),
    staleTime: STALE_TIME, enabled: on && activeKind === "repurchases",
  });

  const events = useMemo<StockEvent[]>(() => {
    const out: StockEvent[] = [];
    const push = (kind: StockEvent["kind"], raw: string | null | undefined) => {
      const date = isoDate(raw);
      if (date) out.push({ kind, date });
    };
    for (const r of announcement.data ?? []) push("announcement", r.announceTime);
    for (const r of dragon.data ?? []) push("dragon-tiger", r.tradeDate);
    for (const r of block.data ?? []) push("block-trade", r.tradeDate);
    for (const r of floats.data ?? []) push("share-float", r.floatDate);
    for (const r of repo.data ?? []) push("repurchase", r.annDate);
    return out;
  }, [announcement.data, dragon.data, block.data, floats.data, repo.data]);

  return { announcement, dragon, block, floats, repo, events };
}
