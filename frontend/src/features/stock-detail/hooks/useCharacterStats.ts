import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchKlineBySymbol } from "@/shared/api/quotes";
import { RANGE_FETCH_DAYS } from "./rangeStats";
import { characterStats, type CharacterStats } from "../lib/characterStats";

export interface CharacterStatsState {
  stats: CharacterStats | null;
  isLoading: boolean;
  isError: boolean;
  retry: () => void;
}

export function useCharacterStats(symbol: string | undefined): CharacterStatsState {
  const query = useQuery({
    queryKey: ["kline", `stock-kline-${symbol ?? ""}`, "qfq"] as const,
    queryFn: () => fetchKlineBySymbol(symbol as string, RANGE_FETCH_DAYS, "qfq"),
    enabled: Boolean(symbol),
    staleTime: 5 * 60_000,
  });
  const stats = useMemo(() => characterStats(query.data?.points ?? []), [query.data]);
  return { stats, isLoading: query.isLoading, isError: query.isError, retry: () => void query.refetch() };
}
