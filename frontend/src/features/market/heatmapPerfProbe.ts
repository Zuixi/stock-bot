import { echarts } from "@/shared/ui/echartsCore";

export interface HeatmapPhaseRecord { name: string; ms: number; leaves: number }
export interface AggregateTileRect { name: string; aggCount: number; areaShare: number; x: number; y: number; w: number; h: number }

interface ProbeWindow {
  __heatmapEchartsNS?: typeof echarts;
  __heatmapPhases?: HeatmapPhaseRecord[];
  __heatmapFindAggregateTile?: typeof findAggregateTile;
}
interface TreeNode { children?: TreeNode[]; dataIndex?: number; getLayout?: () => { x: number; y: number; width: number; height: number } | undefined }
interface RawLeaf { name?: string; isAgg?: boolean; aggCount?: number; aggAreaShare?: number }

const devWindow = (typeof window === "undefined" ? {} : window) as unknown as ProbeWindow;

export function timeHeatmapPhase<T>(name: string, leaves: number, fn: () => T): T {
  if (!import.meta.env.DEV) return fn();
  const t0 = performance.now();
  const out = fn();
  const list = devWindow.__heatmapPhases;
  if (list) {
    list.push({ name, ms: performance.now() - t0, leaves });
    if (list.length > 16) list.splice(0, list.length - 16);
  }
  return out;
}

function findAggNode(node: TreeNode, raw: RawLeaf[]): TreeNode | null {
  if ((node.dataIndex ?? -1) >= 0 && raw[node.dataIndex!]?.isAgg) return node;
  let best: TreeNode | null = null, bestArea = -1;
  for (const child of node.children ?? []) {
    const hit = findAggNode(child, raw);
    const area = hit?.getLayout?.()?.width ?? -1;
    if (hit && area > bestArea) { best = hit; bestArea = area; }
  }
  return best;
}

export function findAggregateTile(): AggregateTileRect | null {
  if (!import.meta.env.DEV) return null;
  const root = document.querySelector<HTMLElement>("div[_echarts_instance_]");
  const canvas = root?.querySelector("canvas");
  if (!root || !canvas) return null;
  const inst = echarts.getInstanceByDom(root) as unknown as {
    getModel?: () => { getSeriesByIndex?: (i: number) => { getData?: () => { tree?: { root?: TreeNode } } } | null };
    getOption?: () => { series?: { data?: unknown }[] };
  } | null;
  const rootNode = inst?.getModel?.()?.getSeriesByIndex?.(0)?.getData?.()?.tree?.root;
  if (!rootNode) return null;
  const raw = inst?.getOption?.()?.series?.[0]?.data;
  const list = Array.isArray(raw) ? (raw as RawLeaf[]) : [];
  const found = findAggNode(rootNode, list);
  const layout = found?.getLayout?.();
  if (!found || !layout?.width || !layout?.height) return null;
  const box = canvas.getBoundingClientRect();
  const rec = list[found.dataIndex ?? -1];
  return {
    name: rec?.name ?? "其他", aggCount: rec?.aggCount ?? 0, areaShare: rec?.aggAreaShare ?? 0,
    x: box.left + layout.x + layout.width / 2, y: box.top + layout.y + layout.height / 2,
    w: layout.width, h: layout.height,
  };
}

if (import.meta.env.DEV) {
  devWindow.__heatmapEchartsNS = echarts;
  devWindow.__heatmapPhases = devWindow.__heatmapPhases ?? [];
  devWindow.__heatmapFindAggregateTile = findAggregateTile;
}
