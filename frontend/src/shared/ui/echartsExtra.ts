/** Idempotent lazy registration for heavy ECharts chart types & components. */
import { echarts } from "./echartsCore";
import { CandlestickChart, TreeChart, TreemapChart } from "echarts/charts";
import { ToolboxComponent, VisualMapComponent } from "echarts/components";

let klineRegistered = false;
let treemapRegistered = false;
let treeRegistered = false;

export function ensureKlineCharts(): void {
  if (klineRegistered) return;
  echarts.use([CandlestickChart, ToolboxComponent]);
  klineRegistered = true;
}

export function ensureTreemapCharts(): void {
  if (treemapRegistered) return;
  echarts.use([TreemapChart, VisualMapComponent]);
  treemapRegistered = true;
}

export function ensureTreeCharts(): void {
  if (treeRegistered) return;
  echarts.use([TreeChart]);
  treeRegistered = true;
}
