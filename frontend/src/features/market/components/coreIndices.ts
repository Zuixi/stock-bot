import type { GlobalIndexCard } from "@/shared/api/marketData";

export const CORE_TS_CODES = [
  "000001.SH", "399001.SZ", "399006.SZ", "000300.SH", "000905.SH", "000688.SH",
] as const;

export function pickCoreIndices(
  list: GlobalIndexCard[],
  count: number,
  isEligibleRest: (index: GlobalIndexCard) => boolean = () => true,
): GlobalIndexCard[] {
  const coreSet: ReadonlySet<string> = new Set(CORE_TS_CODES);
  const core = CORE_TS_CODES.map((code) => list.find((i) => i.tsCode === code)).filter((i): i is GlobalIndexCard => !!i);
  const rest = list.filter((i) => !coreSet.has(i.tsCode) && isEligibleRest(i));
  return [...core, ...rest].slice(0, count);
}
