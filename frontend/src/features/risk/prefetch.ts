import type { QueryClient } from "@tanstack/react-query";
import {
  fetchRiskAudit,
  fetchRiskDashboard,
  fetchRiskRules,
  fetchStressTests,
  fetchSystemicRisk,
} from "@/shared/api/risk";

export function prefetchRiskEntry(queryClient: QueryClient): void {
  void import("@/pages/risk");
  void queryClient.prefetchQuery({
    queryKey: ["risk-dashboard", "portfolio", 250],
    queryFn: () => fetchRiskDashboard({ source: "portfolio", window: 250 }),
    staleTime: 60_000,
  });
}

/**
 * Sidebar hover-intent prefetch for /risk sub-routes.
 * Preloads the matching React Query cache entries and lazy view chunks.
 */
export function prefetchRiskNavPath(path: string, queryClient: QueryClient): void {
  const cleanPath = path.split("?")[0];

  if (cleanPath === "/risk" || cleanPath === "/risk/positions" || cleanPath === "/risk/portfolio") {
    void queryClient.prefetchQuery({
      queryKey: ["risk-dashboard", "portfolio", 250],
      queryFn: () => fetchRiskDashboard({ source: "portfolio", window: 250 }),
      staleTime: 60_000,
    });
    if (cleanPath === "/risk/positions") {
      void import("./components/RiskPositionsView");
    } else if (cleanPath === "/risk/portfolio") {
      void import("./components/RiskPortfolioView");
      void queryClient.prefetchQuery({
        queryKey: ["risk-stress-test", "portfolio"],
        queryFn: () => fetchStressTests("portfolio"),
        staleTime: 60_000,
      });
    }
    return;
  }

  if (cleanPath === "/risk/systemic") {
    void import("./components/RiskSystemicView");
    void queryClient.prefetchQuery({
      queryKey: ["risk-systemic"],
      queryFn: fetchSystemicRisk,
      staleTime: 60_000,
    });
    return;
  }

  if (cleanPath === "/risk/rules") {
    void import("./components/RiskRulesAuditView");
    void queryClient.prefetchQuery({
      queryKey: ["risk-rules"],
      queryFn: fetchRiskRules,
      staleTime: 60_000,
    });
    void queryClient.prefetchQuery({
      queryKey: ["risk-audit"],
      queryFn: () => fetchRiskAudit(50),
      staleTime: 30_000,
    });
  }
}
