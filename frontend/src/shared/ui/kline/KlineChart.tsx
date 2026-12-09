import ReactEChartsCore from "echarts-for-react/lib/core";
import { echarts } from "../echartsCore";
import { ensureKlineCharts } from "../echartsExtra";
import { AimOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Empty, Segmented, Space, Spin, Tooltip as AntTooltip } from "antd";
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTheme } from "@/app/theme-context";
import { useIsNarrowViewport } from "@/shared/ui";
import type { AdjustMode, KLinePoint } from "@/shared/types";
import { buildKlineOption, type KlineEventMarker, type KlineFocusRequest } from "./klineOption";
import { maValuesAt, ribbonRow } from "./ribbon";
import { MA_DEFS, aggregateDaily, movingAverage, type KlineFreq, type MaKey } from "./klineMath";

const DEFAULT_VISIBLE_MAS: MaKey[] = ["MA5", "MA10", "MA20"];
const FOCUS_HALF_WINDOW = 20;
const RIBBON_HEIGHT = 19;
const ADJUST_OPTIONS = [{ label: "不复权", value: "raw" }, { label: "前复权", value: "qfq" }];
const FREQ_OPTIONS = [{ label: "日K", value: "day" }, { label: "周K", value: "week" }, { label: "月K", value: "month" }];
const KLINE_CHART_STYLE = { height: 400 } as const;

interface AxisPointerEvent { axesInfo?: Array<{ axisDim?: string; axisIndex?: number; value?: unknown }>; }

export interface KlineChartProps {
  title: string;
  queryKey: string;
  fetcher: (days: number, adjust: AdjustMode) => Promise<{ points: KLinePoint[]; adjustAvailable: boolean }>;
  showAdjust?: boolean;
  eventMarkers?: KlineEventMarker[];
  focusRequest?: KlineFocusRequest;
}

export const KlineChart = memo(function KlineChart({ title, queryKey, fetcher, showAdjust = false, eventMarkers, focusRequest }: KlineChartProps) {
  ensureKlineCharts();
  const { colors } = useTheme();
  const narrow = useIsNarrowViewport();
  const [freq, setFreq] = useState<KlineFreq>("day");
  const [adjust, setAdjust] = useState<AdjustMode>(showAdjust ? "qfq" : "raw");
  const [visibleMas, setVisibleMas] = useState<MaKey[]>(DEFAULT_VISIBLE_MAS);
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
  const [chartEpoch, setChartEpoch] = useState(0);
  const [retrying, setRetrying] = useState(false);

  const chartRef = useRef<InstanceType<typeof ReactEChartsCore> | null>(null);
  const hoverRaf = useRef<number | null>(null);
  const pendingHover = useRef<number | null>(null);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["kline", queryKey, adjust],
    queryFn: () => fetcher(3650, adjust),
    staleTime: 5 * 60_000,
    refetchInterval: (q) => (q.state.data?.adjustAvailable === false ? 10_000 : false),
  });

  const handleRetry = useCallback(async () => {
    setRetrying(true);
    try { await refetch(); } finally { setRetrying(false); }
  }, [refetch]);

  const handleChartReady = useCallback(() => setChartEpoch((n) => n + 1), []);
  const handleResetZoom = useCallback(
    () => chartRef.current?.getEchartsInstance()?.dispatchAction({ type: "dataZoom", start: 0, end: 100 }),
    [],
  );
  const handleFreqChange = useCallback((v: string | number) => setFreq(v as KlineFreq), []);
  const handleAdjustChange = useCallback((v: string | number) => setAdjust(v as AdjustMode), []);

  const points = useMemo(() => aggregateDaily(data?.points ?? [], freq), [data, freq]);
  const maSeries = useMemo(() => {
    const closes = points.map((p) => p.close);
    const out: Partial<Record<MaKey, (number | null)[]>> = {};
    for (const d of MA_DEFS) out[d.key] = movingAverage(closes, d.window);
    return out;
  }, [points]);

  const option = useMemo(
    () => buildKlineOption({ points, maSeries, visibleMas, colors, narrow, eventMarkers }),
    [points, maSeries, visibleMas, colors, narrow, eventMarkers],
  );

  useEffect(() => {
    const instance = chartRef.current?.getEchartsInstance();
    if (!instance) return;
    setHoveredIndex(null);
    const dateIndex = new Map(points.map((p, i) => [p.date, i]));

    const readIdx = (event: unknown): number | null => {
      const axes = (event as AxisPointerEvent | undefined)?.axesInfo ?? [];
      const entry = axes.some((a) => a.axisDim !== undefined)
        ? axes.find((a) => a.axisDim === "x" && (a.axisIndex == null || a.axisIndex === 0))
        : axes[0];
      const raw = entry?.value;
      if (typeof raw === "number" && Number.isFinite(raw)) return Math.trunc(raw);
      if (typeof raw === "string" && raw !== "") {
        const n = Number(raw);
        return Number.isFinite(n) ? Math.trunc(n) : (dateIndex.get(raw) ?? null);
      }
      return null;
    };

    const schedule = (idx: number | null) => {
      pendingHover.current = idx;
      if (hoverRaf.current == null) {
        hoverRaf.current = window.requestAnimationFrame(() => {
          hoverRaf.current = null;
          setHoveredIndex(pendingHover.current);
          pendingHover.current = null;
        });
      }
    };

    const onAxisPointer = (e: unknown) => {
      const i = readIdx(e);
      schedule(i == null ? null : Math.min(Math.max(i, 0), points.length - 1));
    };
    const onLeave = () => schedule(null);

    instance.on("updateAxisPointer", onAxisPointer);
    instance.on("globalout", onLeave);
    if (import.meta.env.DEV) (window as unknown as { __klineEchartsInstance?: unknown }).__klineEchartsInstance = instance;

    return () => {
      instance.off("updateAxisPointer", onAxisPointer);
      instance.off("globalout", onLeave);
      if (hoverRaf.current != null) { cancelAnimationFrame(hoverRaf.current); hoverRaf.current = null; }
      pendingHover.current = null;
      if (import.meta.env.DEV) {
        const w = window as unknown as { __klineEchartsInstance?: unknown };
        if (w.__klineEchartsInstance === instance) delete w.__klineEchartsInstance;
      }
    };
  }, [points, chartEpoch]);

  const pointsRef = useRef(points);
  pointsRef.current = points;
  const focusIndex = focusRequest?.index ?? null;
  const focusNonce = focusRequest?.nonce ?? null;

  useEffect(() => {
    if (focusIndex == null || freq !== "day") return;
    const instance = chartRef.current?.getEchartsInstance();
    const total = pointsRef.current.length;
    if (!instance || total === 0) return;
    const idx = Math.min(Math.max(focusIndex, 0), total - 1);
    instance.dispatchAction({ type: "dataZoom", startValue: Math.max(0, idx - FOCUS_HALF_WINDOW), endValue: Math.min(total - 1, idx + FOCUS_HALF_WINDOW) });
    instance.dispatchAction({ type: "showTip", seriesIndex: 0, dataIndex: idx });
    setHoveredIndex(idx);
  }, [focusIndex, focusNonce, chartEpoch]);

  const dataIndex = points.length === 0 ? -1 : hoveredIndex == null ? points.length - 1 : Math.min(Math.max(hoveredIndex, 0), points.length - 1);
  const maValues = useMemo(() => maValuesAt(maSeries, visibleMas, dataIndex), [maSeries, visibleMas, dataIndex]);
  const ribbon = useMemo(() => ribbonRow(points, dataIndex), [points, dataIndex]);
  const changeColor = dataIndex > 0 && points[dataIndex] && points[dataIndex - 1]
    ? (points[dataIndex].close >= points[dataIndex - 1].close ? colors.up : colors.down) : colors.flat;
  const axisLeft = narrow ? 46 : 60;

  return (
    <Card
      title={title} size="small"
      extra={
        <Space size={8} wrap style={{ justifyContent: "flex-end" }}>
          <Segmented size="small" value={freq} onChange={handleFreqChange} options={FREQ_OPTIONS} />
          {showAdjust && (data?.adjustAvailable ? (
            <Segmented size="small" value={adjust} onChange={handleAdjustChange} options={ADJUST_OPTIONS} />
          ) : (
            <AntTooltip title="复权数据后台拉取中，稍后自动可用"><Segmented size="small" disabled value="raw" options={ADJUST_OPTIONS} /></AntTooltip>
          ))}
          <AntTooltip title="重置缩放">
            <Button size="small" type="text" icon={<AimOutlined />} onClick={handleResetZoom} />
          </AntTooltip>
        </Space>
      }
    >
      {isLoading ? (
        <div style={{ height: 400 + (narrow ? 0 : RIBBON_HEIGHT), display: "flex", alignItems: "center", justifyContent: "center" }}><Spin /></div>
      ) : isError || retrying ? (
        <div style={{ height: 400, display: "flex", alignItems: "center", justifyContent: "center", padding: "0 16px" }}>
          <Alert
            type="error" showIcon data-testid="kline-error" style={{ width: "100%" }}
            message="加载失败 · 不代表没有K线数据" description="本次请求未能完成，请重试。"
            action={<Button size="small" loading={retrying} disabled={retrying} data-testid="kline-retry" onClick={() => void handleRetry()}>重试</Button>}
          />
        </div>
      ) : points.length > 0 ? (
        <div>
          {!narrow && ribbon && (
            <div data-testid="kline-ribbon" style={{ display: "flex", flexWrap: "wrap", alignItems: "baseline", gap: 12, paddingLeft: axisLeft, paddingRight: 20, fontSize: 11, lineHeight: "18px", minHeight: RIBBON_HEIGHT, color: colors.flat }}>
              <span data-testid="kline-ribbon-date" style={{ color: colors.textPrimary, fontWeight: 600 }}>{ribbon.date}</span>
              {([["开", ribbon.open], ["高", ribbon.high], ["低", ribbon.low], ["收", ribbon.close], ["涨跌幅", ribbon.changePct, changeColor], ["量", ribbon.volume], ["额", ribbon.amount]] as const).map(([lbl, val, clr]) => (
                <span key={lbl}>{lbl} <span className="num" style={{ color: clr ?? colors.textPrimary }}>{val}</span></span>
              ))}
            </div>
          )}
          <div style={{ position: "relative" }}>
            <div data-testid="kline-ma-legend" style={{ position: "absolute", top: 6, left: axisLeft, right: narrow ? 12 : 20, display: "flex", gap: narrow ? 6 : 12, flexWrap: "wrap", fontSize: narrow ? 10 : 11, zIndex: 5 }}>
              {MA_DEFS.map((d) => {
                const on = visibleMas.includes(d.key);
                return (
                  <span key={d.key} onClick={() => setVisibleMas((p) => (on ? p.filter((k) => k !== d.key) : [...p, d.key]))} style={{ color: on ? d.color : colors.flat, cursor: "pointer", userSelect: "none" }}>
                    {d.key} {on ? (maValues[d.key] ?? "--") : ""}
                  </span>
                );
              })}
            </div>
            <ReactEChartsCore ref={chartRef} echarts={echarts} option={option} notMerge lazyUpdate style={KLINE_CHART_STYLE} onChartReady={handleChartReady} />
          </div>
        </div>
      ) : (
        <div style={{ height: 400, display: "flex", alignItems: "center", justifyContent: "center" }}><Empty description="暂无K线数据" /></div>
      )}
    </Card>
  );
});
