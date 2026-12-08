import { ApiError, apiGet } from "./client";
import { exchangeOrder } from "@/shared/config/exchange";
import type { AdjustMode, KLinePoint, KlineResult } from "@/shared/types";

interface BackendKlineResponse {
  data: {
    trade_date: string;
    open?: number | null;
    high?: number | null;
    low?: number | null;
    close: number;
    volume?: number | null;
    amount?: number | null;
  }[];
  adjust_available?: boolean;
}

export async function fetchKlineBySymbol(
  symbol: string,
  days: number,
  adjust: AdjustMode = "raw"
): Promise<KlineResult> {
  const end = new Date();
  const start = new Date();
  start.setDate(end.getDate() - days);
  const params = { start: start.toISOString().slice(0, 10), end: end.toISOString().slice(0, 10), adjust };

  for (const exchange of exchangeOrder(symbol)) {
    try {
      const response = await apiGet<BackendKlineResponse>(
        `/api/v1/exchanges/${exchange}/stocks/${symbol}/quotes/daily`,
        params
      );
      if (!response.data.length) continue;
      const points: KLinePoint[] = response.data.map((item) => {
        const open = item.open ?? item.close;
        const high = item.high ?? Math.max(open, item.close);
        const low = item.low ?? Math.min(open, item.close);
        return {
          date: item.trade_date,
          open,
          close: item.close,
          high,
          low,
          volume: item.volume ?? 0,
          amount: item.amount ?? undefined,
        };
      });
      return { points, adjustAvailable: response.adjust_available !== false };
    } catch (err) {
      if (err instanceof ApiError && err.status !== 404) throw err;
    }
  }
  return { points: [], adjustAvailable: true };
}
