import type { HeatmapLeaf } from "./heatmapTree";

export const MIN_AREA_SHARE = 1e-4;
export const MAX_TOTAL_RECTS = 900;

function tune(defaultValue: number, param: string): number {
  if (!import.meta.env.DEV || typeof window === "undefined") return defaultValue;
  const raw = new URLSearchParams(window.location.search).get(param);
  const parsed = raw == null ? NaN : Number(raw);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : defaultValue;
}

export const effectiveMinAreaShare = () => tune(MIN_AREA_SHARE, "min-share");
export const effectiveMaxTotalRects = () => tune(MAX_TOTAL_RECTS, "max-total");

const areaOf = (leaf: HeatmapLeaf) => (leaf.value != null && leaf.value > 0 ? leaf.value : 0);

export interface AggregateLeaf extends HeatmapLeaf {
  isAgg: true; aggCount: number; aggAreaShare: number; aggKey: string;
}
export interface HeatmapGroupInput { aggKey: string; children: HeatmapLeaf[] }
export interface HeatmapGroupOutput { aggKey: string; children: (HeatmapLeaf | AggregateLeaf)[] }
export interface AggregateBudget { minShare: number; maxTotal: number }

export function isAggregateLeaf(node: HeatmapLeaf | AggregateLeaf): node is AggregateLeaf {
  return (node as AggregateLeaf).isAgg === true;
}

function makeAggregate(fold: HeatmapLeaf[], groupTotal: number, aggKey: string): AggregateLeaf | null {
  if (!fold.length) return null;
  const area = fold.reduce((a, l) => a + areaOf(l), 0);
  const wsum = fold.reduce((a, l) => a + areaOf(l) * l.pct_chg, 0);
  return {
    pct_chg: area > 0 ? wsum / area : fold.reduce((a, l) => a + l.pct_chg, 0) / fold.length,
    value: area > 0 ? area : null,
    name: `其他 ${fold.length} 只`,
    symbol: "", isAgg: true, aggCount: fold.length,
    aggAreaShare: groupTotal > 0 ? area / groupTotal : 0, aggKey,
  };
}

export function aggregateGroups(
  groups: HeatmapGroupInput[],
  expandedKeys: ReadonlySet<string> = new Set(),
  budgetOverride?: AggregateBudget,
): HeatmapGroupOutput[] {
  return aggregateWithBudget(
    groups, expandedKeys,
    budgetOverride ?? { minShare: effectiveMinAreaShare(), maxTotal: effectiveMaxTotalRects() },
  );
}

export function rectBudgetForWidth(width: number): AggregateBudget {
  return {
    minShare: effectiveMinAreaShare(),
    maxTotal: Math.max(90, Math.min(effectiveMaxTotalRects(), Math.round(width / 1.8))),
  };
}

function selectKept(children: HeatmapLeaf[], totalArea: number, minShare: number, limit: number): Set<HeatmapLeaf> {
  const sorted = [...children].sort((a, b) => areaOf(b) - areaOf(a));
  const keep = new Set<HeatmapLeaf>();
  for (let r = 0; r < sorted.length && keep.size < limit; r++) {
    if ((totalArea > 0 ? areaOf(sorted[r]) / totalArea : 0) >= minShare) keep.add(sorted[r]);
  }
  return keep;
}

export function aggregateWithBudget(
  groups: HeatmapGroupInput[],
  expandedKeys: ReadonlySet<string>,
  budget: AggregateBudget,
): HeatmapGroupOutput[] {
  const { minShare, maxTotal } = budget;
  const areas = groups.map((g) => g.children.reduce((a, l) => a + areaOf(l), 0));
  const totalArea = areas.reduce((a, b) => a + b, 0);
  const keptSets = groups.map((g) =>
    expandedKeys.has(g.aggKey) ? null : selectKept(g.children, totalArea, minShare, g.children.length),
  );
  const rawTotal = keptSets.reduce((a, s) => a + (s ? s.size : 0), 0);
  if (maxTotal > 0 && rawTotal > maxTotal) {
    const ratio = maxTotal / rawTotal;
    for (let i = 0; i < groups.length; i++) {
      if (!keptSets[i]) continue;
      const limit = Math.max(24, Math.floor(keptSets[i]!.size * ratio));
      keptSets[i] = selectKept(groups[i].children, totalArea, minShare, limit);
    }
  }
  return groups.map((group, i) => {
    if (expandedKeys.has(group.aggKey)) return { aggKey: group.aggKey, children: group.children };
    const keep = keptSets[i] as Set<HeatmapLeaf>;
    const kept: HeatmapLeaf[] = [], fold: HeatmapLeaf[] = [];
    for (const leaf of group.children) (areaOf(leaf) > 0 && keep.has(leaf) ? kept : fold).push(leaf);
    const agg = makeAggregate(fold, areas[i], group.aggKey);
    return { aggKey: group.aggKey, children: agg ? [...kept, agg] : kept };
  });
}

export const areaTotal = (nodes: (HeatmapLeaf | AggregateLeaf)[]) => nodes.reduce((a, n) => a + areaOf(n), 0);
export const rectCount = (outputs: HeatmapGroupOutput[]) => outputs.reduce((a, g) => a + g.children.length, 0);
