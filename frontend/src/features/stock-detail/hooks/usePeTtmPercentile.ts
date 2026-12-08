import { useQuery } from "@tanstack/react-query";
import { fetchValuationHistory } from "@/shared/api/financial";
import type { Exchange } from "@/shared/types";

export const peTtm3yQueryKey = (exchange: Exchange | undefined, symbol: string | undefined) =>
  ["valuation-history", exchange, symbol, "pe_ttm", "3y"] as const;

export interface PeTtmPercentileState {
  value: number | null;
  isError: boolean;
  retry: () => void;
}

export function usePeTtmPercentile(exchange: Exchange | undefined, symbol: string | undefined): PeTtmPercentileState {
  const query = useQuery({
    queryKey: peTtm3yQueryKey(exchange, symbol),
    queryFn: () => fetchValuationHistory(exchange as Exchange, symbol as string, "pe_ttm", "3y"),
    enabled: Boolean(exchange && symbol),
  });
  return {
    value: query.data?.percentiles?.["3y"] ?? null,
    isError: query.isError,
    retry: () => void query.refetch(),
  };
}
