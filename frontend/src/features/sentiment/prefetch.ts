import type { QueryClient } from "@tanstack/react-query";
import { fetchSectorSentiments } from "./api";

export const loadMetricTrackDrawer = () =>
  import("./components/MetricTrackDrawer").then((m) => ({ default: m.MetricTrackDrawer }));

export const loadSectorWorkspace = () =>
  import("./components/SectorSentimentWorkspace").then((m) => ({ default: m.SectorSentimentWorkspace }));

export const loadStockWorkspace = () =>
  import("./components/StockSentimentWorkspace").then((m) => ({ default: m.StockSentimentWorkspace }));

/**
 * Sidebar hover-intent prefetch for /sentiment sub-scopes.
 * Preloads the async workspace chunk and (for sector scope) the 31-sector list.
 */
export function prefetchSentimentNavPath(path: string, queryClient: QueryClient): void {
  const queryIndex = path.indexOf("?");
  if (queryIndex < 0) return;
  const scope = new URLSearchParams(path.slice(queryIndex + 1)).get("scope");

  if (scope === "sector") {
    void loadSectorWorkspace();
    void queryClient.prefetchQuery({
      queryKey: ["sentiment", "sectors", 120],
      queryFn: () => fetchSectorSentiments(120),
      staleTime: 15 * 60_000,
    });
  } else if (scope === "stock") {
    void loadStockWorkspace();
  }
}
