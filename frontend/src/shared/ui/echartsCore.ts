/** Tree-shaken ECharts core registration shared by EChart & KlineChart. */
import * as echarts from "echarts/core";
import {
  BarChart,
  CandlestickChart,
  LineChart,
  ScatterChart,
  TreeChart,
  TreemapChart,
} from "echarts/charts";
import {
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TitleComponent,
  ToolboxComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([
  LineChart,
  BarChart,
  ScatterChart,
  CandlestickChart,
  TreemapChart,
  TreeChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  DataZoomComponent,
  MarkLineComponent,
  MarkAreaComponent,
  MarkPointComponent,
  TitleComponent,
  VisualMapComponent,
  AxisPointerComponent,
  ToolboxComponent,
  CanvasRenderer,
]);

export { echarts };
