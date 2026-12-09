import type { QueryClient } from "@tanstack/react-query";

export const QUERY_KEYS = {
  swIndustryTree: ["market", "sw-industry-tree"] as const,
  watchlists: ["watchlists"] as const,
  triage: ["watchlist-triage"] as const,
  strategies: ["strategies"] as const,
  strategyEvaluate: ["strategies", "evaluate"] as const,
  journal: ["journal"] as const,
  riskDashboard: ["risk-dashboard"] as const,
  riskStressTest: ["risk-stress-test"] as const,
} as const;

export function invalidateWatchlistRelated(qc: QueryClient): Promise<void[]> {
  return Promise.all([
    qc.invalidateQueries({ queryKey: QUERY_KEYS.watchlists }),
    qc.invalidateQueries({ queryKey: QUERY_KEYS.triage }),
    qc.invalidateQueries({ queryKey: ["triage"] }),
    qc.invalidateQueries({ queryKey: QUERY_KEYS.strategyEvaluate }),
    qc.invalidateQueries({ queryKey: QUERY_KEYS.riskDashboard }),
    qc.invalidateQueries({ queryKey: QUERY_KEYS.riskStressTest }),
  ]);
}

export function invalidateStrategyRelated(qc: QueryClient): Promise<void[]> {
  return Promise.all([
    qc.invalidateQueries({ queryKey: QUERY_KEYS.strategies }),
    qc.invalidateQueries({ queryKey: QUERY_KEYS.strategyEvaluate }),
  ]);
}

export function invalidateJournalRelated(qc: QueryClient): Promise<void[]> {
  return Promise.all([
    qc.invalidateQueries({ queryKey: QUERY_KEYS.journal }),
    qc.invalidateQueries({ queryKey: QUERY_KEYS.triage }),
    qc.invalidateQueries({ queryKey: ["triage"] }),
  ]);
}
