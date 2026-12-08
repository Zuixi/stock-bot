import type { GlobalIndexCard } from "@/shared/api/marketData";

/**
 * A 股主要指数清单（按信息流设计：9 大宽基）。
 *
 * 注意：宣传页指数条与市场页主要指数卡共用 `pickCoreIndices`；
 * 市场页传入全量 9 个，宣传页指数条仍可按需传入截断计数（如 6）。
 */
export const CORE_TS_CODES = [
  "000001.SH", // 上证指数
  "399001.SZ", // 深证成指
  "399006.SZ", // 创业板指
  "000680.SH", // 科创综指
  "899050.BJ", // 北证50
  "000016.SH", // 上证50
  "000300.SH", // 沪深300
  "000905.SH", // 中证500
  "000852.SH", // 中证1000
] as const;

/**
 * 优先按 {@link CORE_TS_CODES} 顺序取核心指数，缺谁用「其余」顺位补齐，恒定截断到
 * `count` 格。
 */
export function pickCoreIndices(
  list: GlobalIndexCard[],
  count: number,
  isEligibleRest: (index: GlobalIndexCard) => boolean = () => true,
): GlobalIndexCard[] {
  const coreSet: ReadonlySet<string> = new Set(CORE_TS_CODES);
  const core = CORE_TS_CODES.map((code) => list.find((i) => i.tsCode === code)).filter(
    (i): i is GlobalIndexCard => !!i,
  );
  const rest = list.filter((i) => !coreSet.has(i.tsCode) && isEligibleRest(i));
  return [...core, ...rest].slice(0, count);
}
