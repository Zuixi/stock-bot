import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchKlineBySymbol } from "@/shared/api/quotes";
import { RANGE_FETCH_DAYS, RANGE_WINDOW, computeStockRangeStats, type StockRangeStats } from "./rangeStats";

export { RANGE_FETCH_DAYS, RANGE_WINDOW, computeStockRangeStats };
export type { StockRangeStats };

export interface StockRangeStatsState {
  stats: StockRangeStats | null;
  isError: boolean;
  retry: () => void;
}

export function useStockRangeStats(symbol: string | undefined): StockRangeStatsState {
  const query = useQuery({
    queryKey: ["kline", `stock-kline-${symbol ?? ""}`, "qfq"] as const,
    queryFn: () => fetchKlineBySymbol(symbol as string, RANGE_FETCH_DAYS, "qfq"),
    enabled: Boolean(symbol),
    staleTime: 5 * 60_000,
  });
  const stats = useMemo(() => computeStockRangeStats(query.data?.points ?? []), [query.data]);
  return { stats, isError: query.isError, retry: () => void query.refetch() };
}
