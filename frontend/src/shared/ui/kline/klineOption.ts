import { THEME_COLORS, type ThemePalette } from "@/app/theme";
import type { KLinePoint } from "@/shared/types";
import {
  DEFAULT_TAIL_BARS, MA_DEFS, NARROW_TAIL_BARS,
  fmtAmount, fmtChangePct, fmtSignedDiff, fmtVolume, type MaKey,
} from "./klineMath";

export interface KlineEventMarker { date: string; label: string; color: string; }
export interface KlineFocusRequest { index: number; nonce: number; }
export interface KlineOptionInput {
  points: KLinePoint[];
  maSeries: Partial<Record<MaKey, (number | null)[]>>;
  visibleMas: MaKey[];
  colors?: ThemePalette;
  eventMarkers?: KlineEventMarker[];
  narrow?: boolean;
}

const row = (label: string, value: string, flat: string, color?: string) =>
  `<div style="display:flex;justify-content:space-between;gap:16px"><span style="color:${flat}">${label}</span>` +
  `<span class="num"${color ? ` style="color:${color};font-weight:600"` : ""}>${value}</span></div>`;

const AXIS_POINTER_PER_AXIS = { type: "line", snap: true, triggerOn: "mousemove|click" } as const;
const narrowVolumeLabel = (v: number) => (v >= 10000 ? `${Math.round(v / 10000)}万手` : fmtVolume(v));

export function buildKlineOption({ points, maSeries, visibleMas, colors, narrow = false, eventMarkers }: KlineOptionInput) {
  const c = colors ?? THEME_COLORS.light;
  const dates = points.map((p) => p.date);
  const lastClose = points.length ? points[points.length - 1].close : 0;
  const tailStart = Math.max(0, points.length - (narrow ? NARROW_TAIL_BARS : DEFAULT_TAIL_BARS));
  const axisLeft = narrow ? 46 : 60;
  const axisRight = narrow ? 12 : 20;

  const markPointData = (eventMarkers ?? []).flatMap((m) => {
    const idx = dates.indexOf(m.date);
    if (idx < 0) return [];
    const p = points[idx];
    const y = Number.isFinite(p.high) ? p.high : Math.max(p.open, p.close);
    return [{ name: m.label, coord: [m.date, y] as [string, number], value: m.label, itemStyle: { color: m.color, borderColor: c.bgPanel, borderWidth: 1 }, label: { show: false } }];
  });

  const tooltipFormatter = (params: unknown): string => {
    const i = (params as Array<{ dataIndex: number }>)[0]?.dataIndex;
    const p = i != null ? points[i] : undefined;
    if (!p) return "";
    const prev = i > 0 ? points[i - 1].close : undefined;
    const color = prev == null ? c.flat : p.close >= prev ? c.up : c.down;
    const maRows = visibleMas.map((k) => {
      const v = maSeries[k]?.[i];
      return v == null ? "" : row(k, v.toFixed(2), c.flat, MA_DEFS.find((d) => d.key === k)?.color);
    }).join("");
    return `<div style="font-size:12px;line-height:1.8;min-width:150px">
      <div class="kline-tooltip__date" style="font-weight:600;margin-bottom:2px">${p.date}</div>
      ${row("开盘", p.open.toFixed(2), c.flat, color)}
      ${row("收盘", p.close.toFixed(2), c.flat, color)}
      ${row("最高", p.high.toFixed(2), c.flat, color)}
      ${row("最低", p.low.toFixed(2), c.flat, color)}
      ${row("涨跌额", fmtSignedDiff(p.close, prev), c.flat, color)}
      ${row("涨跌幅", fmtChangePct(p.close, prev), c.flat, color)}
      ${row("成交量", fmtVolume(p.volume), c.flat)}
      ${row("成交额", fmtAmount(p.amount), c.flat)}
      ${maRows}
    </div>`;
  };

  const makeXAxis = (gridIndex: number) => ({
    type: "category", data: dates, boundaryGap: true,
    axisLine: { ...(gridIndex === 0 && { onZero: false }), lineStyle: { color: c.border } },
    axisLabel: { show: false }, gridIndex, axisPointer: AXIS_POINTER_PER_AXIS,
  });

  return {
    textStyle: { color: c.textSecondary },
    axisPointer: {
      link: [{ xAxisIndex: "all" as const }],
      lineStyle: { color: c.flat, type: "dashed" as const, width: 1 },
      label: { backgroundColor: c.textPrimary, color: c.bgPage, fontSize: 10 },
      triggerOn: "mousemove|click" as const,
    },
    tooltip: { trigger: "axis", axisPointer: { type: "cross" as const }, formatter: tooltipFormatter, className: "kline-tooltip", ...(narrow ? { confine: true } : {}) },
    legend: { show: false },
    grid: [{ left: axisLeft, right: axisRight, top: 28, height: "50%" }, { left: axisLeft, right: axisRight, top: "68%", height: "16%" }],
    xAxis: [makeXAxis(0), makeXAxis(1)],
    yAxis: [
      { scale: true, gridIndex: 0, axisLabel: { color: c.textSecondary }, splitLine: { lineStyle: { type: "dashed", color: c.border } } },
      {
        scale: true, gridIndex: 1, splitNumber: 2, splitLine: { show: false },
        axisLabel: { show: true, color: c.textSecondary, fontSize: narrow ? 9 : 10, margin: narrow ? 2 : 4, formatter: narrow ? narrowVolumeLabel : fmtVolume },
      },
    ],
    dataZoom: [
      { type: "inside", xAxisIndex: [0, 1], startValue: tailStart, endValue: points.length - 1 },
      { type: "slider", xAxisIndex: [0, 1], height: 16, bottom: 6, startValue: tailStart, endValue: points.length - 1, borderColor: c.border, textStyle: { color: c.textSecondary }, labelFormatter: (v: unknown) => String(v) },
    ],
    series: [
      {
        name: "K线", type: "candlestick", data: points.map((p) => [p.open, p.close, p.low, p.high]), xAxisIndex: 0, yAxisIndex: 0,
        itemStyle: { color: c.up, color0: c.down, borderColor: c.up, borderColor0: c.down },
        markPoint: {
          symbol: "circle", symbolSize: 6, animation: false, data: markPointData, label: { show: false },
          emphasis: {
            label: { show: true, formatter: "{b}", position: "top", fontSize: 10, color: c.textPrimary, backgroundColor: c.bgPanel, padding: [2, 4], borderRadius: 2 },
            itemStyle: { borderColor: c.textPrimary, borderWidth: 1 },
          },
        },
        markLine: {
          symbol: "none", silent: true, lineStyle: { type: "dashed", color: c.flat, width: 1 },
          label: { formatter: () => lastClose.toFixed(2), position: "insideEndTop", fontSize: 10, color: c.flat },
          data: [{ yAxis: lastClose }],
        },
      },
      ...MA_DEFS.filter((d) => visibleMas.includes(d.key)).map((d) => ({
        name: d.key, type: "line", data: maSeries[d.key] ?? [], xAxisIndex: 0, yAxisIndex: 0,
        symbol: "none", smooth: false, lineStyle: { width: 1, color: d.color }, itemStyle: { color: d.color }, emphasis: { disabled: true },
      })),
      {
        name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, barMaxWidth: 8,
        data: points.map((p) => ({ value: p.volume, itemStyle: { color: p.close >= p.open ? c.up : c.down } })),
      },
    ],
  };
}
