import { useQuery } from "@tanstack/react-query";
import { fetchFinancialSummary } from "@/shared/api/financial";
import type { Exchange } from "@/shared/types";

export const financialSummaryQueryKey = (exchange: Exchange | undefined, symbol: string | undefined) =>
  ["financial-summary", exchange, symbol] as const;

export function useFinancialSummary(exchange: Exchange | undefined, symbol: string | undefined) {
  return useQuery({
    queryKey: financialSummaryQueryKey(exchange, symbol),
    queryFn: () => fetchFinancialSummary(exchange as Exchange, symbol as string),
    enabled: Boolean(exchange && symbol),
    staleTime: 5 * 60_000,
  });
}
