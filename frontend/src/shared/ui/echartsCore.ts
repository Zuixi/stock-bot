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
  GraphicComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TitleComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([
  LineChart,
  BarChart,
  CandlestickChart,
  ScatterChart,
  TreemapChart,
  TreeChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  TitleComponent,
  DataZoomComponent,
  MarkLineComponent,
  MarkAreaComponent,
  MarkPointComponent,
  VisualMapComponent,
  AxisPointerComponent,
  GraphicComponent,
  CanvasRenderer,
]);

export { echarts };
