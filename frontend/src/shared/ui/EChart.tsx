import { memo, useCallback, useEffect, useMemo, useRef } from "react";
import ReactEChartsCore from "echarts-for-react/lib/core";
import { echarts } from "./echartsCore";
import { useTheme } from "@/app/theme-context";
import type { ThemePalette } from "@/app/theme";

interface Props {
  option: Record<string, unknown>;
  height?: number;
  silent?: boolean;
  onEvents?: Record<string, (params: unknown) => void>;
  group?: string;
  replaceMerge?: string | string[];
  onChartReady?: (instance: unknown) => void;
}

const isObj = (v: unknown): v is Record<string, unknown> => v != null && typeof v === "object" && !Array.isArray(v);

function deepMerge(defaults: Record<string, unknown>, option: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { ...defaults };
  for (const [k, v] of Object.entries(option)) {
    const p = out[k];
    if (Array.isArray(p) && Array.isArray(v)) {
      out[k] = v.map((item, i) => (isObj(p[i]) && isObj(item) ? deepMerge(p[i], item) : item));
    } else if (isObj(p) && isObj(v)) {
      out[k] = deepMerge(p, v);
    } else {
      out[k] = v;
    }
  }
  return out;
}

function withChartTheme(option: Record<string, unknown>, c: ThemePalette): Record<string, unknown> {
  const axisDef = { axisLabel: { color: c.textSecondary }, axisLine: { lineStyle: { color: c.border } }, splitLine: { lineStyle: { color: c.border } } };
  const defaults: Record<string, unknown> = {
    backgroundColor: "transparent",
    textStyle: { color: c.textSecondary },
    legend: { textStyle: { color: c.textSecondary } },
    tooltip: { confine: true },
  };
  const norm: Record<string, unknown> = { ...option };
  for (const axisKey of ["xAxis", "yAxis"] as const) {
    if (option[axisKey] != null) {
      const arr = Array.isArray(option[axisKey]) ? option[axisKey] : [option[axisKey]];
      defaults[axisKey] = arr.map(() => axisDef);
      norm[axisKey] = arr;
    }
  }
  return deepMerge(defaults, norm);
}

const CANVAS_OPTS = { renderer: "canvas" as const };

export const EChart = memo(function EChart({
  option,
  height = 300,
  silent = false,
  onEvents,
  group,
  replaceMerge,
  onChartReady,
}: Props) {
  const { colors } = useTheme();
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<{
    resize?: (opts?: { width?: number; height?: number }) => void;
    isDisposed?: () => boolean;
  } | null>(null);
  const heightRef = useRef(height);
  heightRef.current = height;
  const readyRafRef = useRef<number | null>(null);

  const themed = useMemo(() => withChartTheme(option, colors), [option, colors]);
  const finalOption = useMemo(
    () => (silent ? { ...themed, animation: false, tooltip: { show: false } } : themed),
    [themed, silent],
  );
  const wrapperStyle = useMemo(
    () => ({
      height,
      width: "100%",
      minWidth: 0,
      maxWidth: "100%",
      overflow: "hidden" as const,
      position: "relative" as const,
    }),
    [height],
  );
  const chartStyle = useMemo(() => ({ height, width: "100%" }), [height]);

  const syncSize = useCallback(() => {
    const el = wrapperRef.current;
    const inst = instanceRef.current;
    if (!el || !inst?.resize || inst.isDisposed?.()) return;
    const w = Math.floor(el.clientWidth);
    if (w > 0) {
      inst.resize({ width: w, height: heightRef.current });
    }
  }, []);

  useEffect(() => {
    const el = wrapperRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    let rafId: number | null = null;
    const observer = new ResizeObserver(() => {
      if (rafId != null) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        syncSize();
      });
    });
    observer.observe(el);
    return () => {
      observer.disconnect();
      if (rafId != null) window.cancelAnimationFrame(rafId);
      if (readyRafRef.current != null) {
        window.cancelAnimationFrame(readyRafRef.current);
        readyRafRef.current = null;
      }
      instanceRef.current = null;
    };
  }, [syncSize]);

  useEffect(() => {
    syncSize();
  }, [height, syncSize]);

  const handleChartReady = useCallback(
    (instance: unknown) => {
      instanceRef.current = instance as {
        resize?: (opts?: { width?: number; height?: number }) => void;
        isDisposed?: () => boolean;
      };
      if (group) {
        (instance as { group?: string }).group = group;
        echarts.connect(group);
      }
      syncSize();
      if (readyRafRef.current != null) window.cancelAnimationFrame(readyRafRef.current);
      readyRafRef.current = window.requestAnimationFrame(() => {
        readyRafRef.current = null;
        syncSize();
      });
      onChartReady?.(instance);
    },
    [group, onChartReady, syncSize],
  );

  return (
    <div ref={wrapperRef} style={wrapperStyle}>
      <ReactEChartsCore
        echarts={echarts}
        option={finalOption}
        notMerge={replaceMerge === undefined}
        replaceMerge={replaceMerge}
        lazyUpdate
        onEvents={onEvents}
        onChartReady={handleChartReady}
        style={chartStyle}
        opts={CANVAS_OPTS}
      />
    </div>
  );
});

function downsample<T>(data: T[], maxPoints: number): T[] {
  if (maxPoints <= 0 || data.length <= maxPoints) return data;
  const n = data.length, step = (n - 1) / (maxPoints - 1);
  const picked = new Set<number>([n - 1]);
  for (let i = 0; i < maxPoints - 1; i++) picked.add(Math.round(i * step));
  return [...picked].sort((a, b) => a - b).map((i) => data[i]);
}

export function sparkOption(data: number[], color: string, maxPoints?: number): Record<string, unknown> {
  return {
    animation: false,
    grid: { left: 0, right: 0, top: 2, bottom: 0 },
    xAxis: { type: "category", show: false },
    yAxis: { type: "value", show: false },
    series: [{
      type: "line", data: maxPoints == null ? data : downsample(data, maxPoints),
      symbol: "none", smooth: 0.35, lineStyle: { width: 1.5, color },
      areaStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: `${color}2e` }, { offset: 1, color: `${color}00` }] } },
    }],
  };
}
