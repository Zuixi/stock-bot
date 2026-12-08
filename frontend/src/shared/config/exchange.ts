import type { Exchange } from "@/shared/types";

export const EXCHANGES: Exchange[] = ["Shanghai_Stocks", "Shenzen_Stocks", "Beijing_Stocks"];

export function exchangeCandidates(symbol: string): Exchange[] {
  const s = symbol.padStart(6, "0");
  if (s[0] === "6") return ["Shanghai_Stocks"];
  if (s[0] === "0" || s[0] === "3") return ["Shenzen_Stocks"];
  if (s[0] === "4" || s[0] === "8" || s.startsWith("92")) return ["Beijing_Stocks"];
  return [...EXCHANGES];
}

export function exchangeOrder(symbol: string): Exchange[] {
  const candidates = exchangeCandidates(symbol);
  return [...candidates, ...EXCHANGES.filter((e) => !candidates.includes(e))];
}
