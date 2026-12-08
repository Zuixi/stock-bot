import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchKlineBySymbol } from "@/shared/api/quotes";
import { RANGE_FETCH_DAYS } from "./rangeStats";

export function useKlineDates(symbol: string | undefined): string[] {
  const query = useQuery({
    queryKey: ["kline", `stock-kline-${symbol ?? ""}`, "qfq"] as const,
    queryFn: () => fetchKlineBySymbol(symbol as string, RANGE_FETCH_DAYS, "qfq"),
    enabled: Boolean(symbol),
    staleTime: 5 * 60_000,
  });
  return useMemo(() => (query.data?.points ?? []).map((p) => p.date), [query.data]);
}
