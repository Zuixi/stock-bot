import { useEffect, useState } from "react";
import { marketStatus, type MarketStatus } from "./marketStatus";

export const OPEN_POLL_INTERVAL_MS = 30_000;
export const INDEX_POLL_INTERVAL_MS = 300_000;
export type MarketPollMode = "session" | "global-index";

export function useMarketPolling(mode: MarketPollMode = "session"): { refetchInterval: number | false } {
  const [status, setStatus] = useState<MarketStatus>(() => marketStatus());

  useEffect(() => {
    if (mode !== "session") return;
    const id = window.setInterval(() => {
      setStatus((prev) => { const next = marketStatus(); return next === prev ? prev : next; });
    }, 60_000);
    return () => window.clearInterval(id);
  }, [mode]);

  if (mode === "global-index") return { refetchInterval: INDEX_POLL_INTERVAL_MS };
  return { refetchInterval: status === "open" ? OPEN_POLL_INTERVAL_MS : false };
}
