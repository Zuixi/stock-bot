import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Typography } from "antd";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchMetricLatest, fetchMetricSeries, type MetricLatest } from "@/shared/api/industryResearch";
import { fetchSentimentMetric, fetchSentimentTrends, isSentimentMetricKey } from "@/shared/api/limitUp";
import { fetchIndexKline } from "@/shared/api/market";
import { fetchRegime } from "@/shared/api/regime";
import { formatCnDate } from "@/shared/ui";
import {
  CompositeHero,
  CompositeTrendChart,
  SENTIMENT_GROUPS,
  SENTIMENT_METRIC_KEYS,
  SentimentDimensionCards,
  SentimentExecutiveStrip,
  SentimentModulePanel,
  SentimentQuantLab,
  fetchSectorSentiments,
  fetchSentimentAnalytics,
  fetchSentimentBootstrap,
  fetchSentimentComposite,
  fmtNum,
  readBootstrapSnapshot,
  writeBootstrapSnapshot,
  type BenchmarkOverlay,
  type SentimentComposite,
  type TrackedMetricTarget,
  type TrendRange,
} from "@/features/sentiment";
import "@/features/sentiment/sentiment.css";

const loadMetricTrackDrawer = () =>
  import("@/features/sentiment/components/MetricTrackDrawer").then((m) => ({ default: m.MetricTrackDrawer }));
const loadSectorWorkspace = () =>
  import("@/features/sentiment/components/SectorSentimentWorkspace").then((m) => ({ default: m.SectorSentimentWorkspace }));
const loadStockWorkspace = () =>
  import("@/features/sentiment/components/StockSentimentWorkspace").then((m) => ({ default: m.StockSentimentWorkspace }));

const LazyMetricTrackDrawer = lazy(loadMetricTrackDrawer);
const LazySectorWorkspace = lazy(loadSectorWorkspace);
const LazyStockWorkspace = lazy(loadStockWorkspace);

type ScopeMode = "market" | "sector" | "stock";
type MarketView = "overview" | "quant" | "metrics";

const RANGE_CALENDAR_DAYS: Record<TrendRange, number> = { "60d": 95, "1y": 370, "3y": 1100, all: 2200 };
const BENCHMARK_LABELS: Record<Exclude<BenchmarkOverlay, "none">, string> = {
  "000300.SH": "沪深300",
  "399006.SZ": "创业板指",
  "000001.SH": "上证指数",
};

const PILLAR_TO_GROUP: Record<string, string> = {
  breadth_momentum: "internal",
  activity_leverage: "internal",
  volatility_derivatives: "beyond-price",
  valuation_anchor: "beyond-price",
};

const PAGE_TITLES: Record<string, { title: string; subtitle: string }> = {
  "market:overview": {
    title: "全市场情绪 · 综合驾驶舱",
    subtitle: "历史分位光谱、周期时钟、四大支柱归因与六维核心仪表（点击任意指标看连续折线图）",
  },
  "market:quant": {
    title: "全市场情绪 · 量化预警与回测",
    subtitle: "极端分位条件收益回测、领先指标 Rank IC 筛选与多因子共振雷达",
  },
  "market:metrics": {
    title: "全市场情绪 · 全维指标明细",
    subtitle: "37 项情绪指标原始读数、历史分位与口径审计；点击任意行追踪历史折线",
  },
  sector: {
    title: "行业板块情绪",
    subtitle: "申万一级 31 行业热度全景、动量轮动轨迹与龙头个股下钻",
  },
  stock: {
    title: "个股情绪博弈",
    subtitle: "大盘 → 行业 → 个股三层联动穿透、量价筹码与连续情绪折线跟踪",
  },
};

const fmtWeight = (v: number | null) => (v == null ? "--" : fmtNum(v, 2));

function compactStateNote(c: SentimentComposite | undefined, isLoading: boolean, isError: boolean): string {
  if (isLoading) return "正在加载市场情绪快照…";
  if (isError || !c) return "综合指数暂不可得，下方仅展示已取到的数据，绝不填 0 占位。";
  const dateStr = c.asOf ? formatCnDate(c.asOf) : "未知口径日";
  const lagStr = c.stale === true ? ` · 滞后 ${c.lagTradingDays ?? "--"} 交易日` : "";
  const wStr = c.latestWithheld
    ? `（期望日仅 ${c.latestWithheld.legCount}/${c.latestWithheld.totalLegs} 腿 / 权重 ${fmtWeight(c.latestWithheld.effectiveWeight)} 未达发布阈值）`
    : "";
  const provStr = c.provisional === true ? " · 临时值（缺T+1两融）" : "";
  return `口径日 ${dateStr}${lagStr}${provStr}${wStr}`;
}

export default function SentimentPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const rawScope = searchParams.get("scope");
  const scope: ScopeMode = rawScope === "sector" || rawScope === "stock" ? rawScope : "market";
  const rawView = searchParams.get("view");
  const marketView: MarketView =
    scope === "market" && (rawView === "quant" || rawView === "metrics") ? rawView : "overview";
  const selectedGroup = searchParams.get("group") ?? "all";
  const selectedSector = searchParams.get("sector") ?? "";
  const selectedStock = searchParams.get("stock") ?? "";

  const [trendRange, setTrendRange] = useState<TrendRange>("1y");
  const [benchmark, setBenchmark] = useState<BenchmarkOverlay>("none");
  const [trackedMetric, setTrackedMetric] = useState<TrackedMetricTarget | null>(null);
  const [sectorScanEnabled, setSectorScanEnabled] = useState(false);

  // Instant 0ms local snapshot hydration for repeat visits on the same day.
  const cachedSnap = useMemo(() => readBootstrapSnapshot(), []);

  // 1-RTT BFF bootstrap: fetches all 6 first-paint blocks in one Redis pass-through JSON call.
  const bootstrapQuery = useQuery({
    queryKey: ["sentiment", "bootstrap", "v1"],
    queryFn: fetchSentimentBootstrap,
    placeholderData: cachedSnap ?? undefined,
    staleTime: 10 * 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  });

  useEffect(() => {
    const data = bootstrapQuery.data;
    if (!data || bootstrapQuery.isPlaceholderData) return;
    queryClient.setQueryData(["sentiment", "composite"], data.composite);
    queryClient.setQueryData(["sentiment", "metrics", "market", SENTIMENT_METRIC_KEYS], data.metrics);
    queryClient.setQueryData(["sentiment", "composite-series", "market", "market_sentiment_composite", "1y"], data.compositeSeries);
    queryClient.setQueryData(["sentiment", "trends", 250], data.trends);
    queryClient.setQueryData(["sentiment", "analytics", 250, "000300.SH"], data.analytics);
    queryClient.setQueryData(["sentiment", "regime"], data.regime);
    writeBootstrapSnapshot(data);
  }, [bootstrapQuery.data, bootstrapQuery.isPlaceholderData, queryClient]);

  // Fallback to individual endpoints only if /bootstrap is unavailable (e.g. legacy mocks).
  const fallbackIndividual = bootstrapQuery.isError;

  const setScopeParams = useCallback(
    (nextScope: ScopeMode, extra?: { sector?: string; stock?: string }) => {
      const next = new URLSearchParams();
      if (nextScope !== "market") next.set("scope", nextScope);
      if (extra?.sector) next.set("sector", extra.sector);
      if (extra?.stock) next.set("stock", extra.stock);
      setSearchParams(next, { replace: true });
    },
    [setSearchParams],
  );

  const setViewParams = useCallback(
    (nextView: MarketView, group?: string) => {
      const next = new URLSearchParams();
      if (nextView !== "overview") next.set("view", nextView);
      if (nextView === "metrics" && group && group !== "all") next.set("group", group);
      setSearchParams(next, { replace: true });
    },
    [setSearchParams],
  );

  // Individual queries (hydrated by bootstrap when available, or run directly on fallback).
  const compositeQuery = useQuery({
    queryKey: ["sentiment", "composite"],
    queryFn: fetchSentimentComposite,
    enabled: fallbackIndividual,
    initialData: cachedSnap?.composite,
    staleTime: 5 * 60_000,
    retry: 1,
    refetchInterval: (q) => (q.state.data?.stale === true ? 300_000 : false),
    refetchOnWindowFocus: true,
  });
  const metricsQuery = useQuery({
    queryKey: ["sentiment", "metrics", "market", SENTIMENT_METRIC_KEYS],
    queryFn: () => fetchMetricLatest(["market"], SENTIMENT_METRIC_KEYS),
    enabled: fallbackIndividual,
    initialData: cachedSnap?.metrics,
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: true,
  });
  const trendsQuery = useQuery({
    queryKey: ["sentiment", "trends", 250],
    queryFn: () => fetchSentimentTrends(250),
    enabled: fallbackIndividual,
    initialData: cachedSnap?.trends,
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: true,
  });
  const compositeSeriesQuery = useQuery({
    queryKey: ["sentiment", "composite-series", "market", "market_sentiment_composite", trendRange],
    queryFn: () => fetchMetricSeries("market", "market_sentiment_composite", trendRange),
    enabled: fallbackIndividual || trendRange !== "1y",
    initialData: trendRange === "1y" ? cachedSnap?.compositeSeries : undefined,
    placeholderData: keepPreviousData,
    staleTime: 10 * 60_000,
    refetchOnWindowFocus: true,
  });

  // Lazy benchmark overlay: only fetched when user selects a benchmark index.
  const benchmarkKlineQuery = useQuery({
    queryKey: ["sentiment", "benchmark-kline", benchmark, trendRange],
    queryFn: () => fetchIndexKline(benchmark, RANGE_CALENDAR_DAYS[trendRange]),
    enabled: benchmark !== "none",
    placeholderData: keepPreviousData,
    staleTime: 10 * 60_000,
    retry: false,
  });

  const benchmarkSeries = useMemo(
    () => (benchmarkKlineQuery.data?.points ?? []).map((p) => ({ period: p.date, close: p.close })),
    [benchmarkKlineQuery.data],
  );

  // Analytics & regime: hydrated by bootstrap, or fetched directly on fallback.
  const analyticsQuery = useQuery({
    queryKey: ["sentiment", "analytics", 250, "000300.SH"],
    queryFn: () => fetchSentimentAnalytics(250, "000300.SH"),
    enabled: fallbackIndividual && scope === "market",
    initialData: cachedSnap?.analytics,
    staleTime: 15 * 60_000,
    retry: false,
  });
  const regimeQuery = useQuery({
    queryKey: ["sentiment", "regime"],
    queryFn: fetchRegime,
    enabled: fallbackIndividual && scope === "market",
    initialData: cachedSnap?.regime,
    staleTime: 15 * 60_000,
    retry: false,
  });

  // Strictly lazy 31-sector scan: NEVER fetched on initial /sentiment paint.
  const sectorListQuery = useQuery({
    queryKey: ["sentiment", "sectors", 120],
    queryFn: () => fetchSectorSentiments(120),
    enabled: scope === "sector" || sectorScanEnabled,
    staleTime: 15 * 60_000,
    retry: false,
  });

  // 120ms hover-intent prefetching for instant 0ms metric drawer clicks.
  const handlePrefetchMetric = useCallback(
    (metricKey: string, kind: "industry_metric" | "sentiment_daily") => {
      void loadMetricTrackDrawer();
      if (kind === "sentiment_daily" && isSentimentMetricKey(metricKey)) {
        void queryClient.prefetchQuery({
          queryKey: ["sentiment", "track-daily", metricKey, 250],
          queryFn: () => fetchSentimentMetric(metricKey, 250),
          staleTime: 10 * 60_000,
        });
      } else {
        void queryClient.prefetchQuery({
          queryKey: ["sentiment", "track-series", metricKey, "1y"],
          queryFn: () => fetchMetricSeries("market", metricKey, "1y"),
          staleTime: 10 * 60_000,
        });
      }
    },
    [queryClient],
  );

  const compositeData = compositeQuery.data ?? bootstrapQuery.data?.composite;
  const compositeLoading = !compositeData && (bootstrapQuery.isPending || compositeQuery.isLoading);
  const compositeError = !compositeData && fallbackIndividual && compositeQuery.isError;

  const metricsData = metricsQuery.data ?? bootstrapQuery.data?.metrics;
  const metricsPending = !metricsData && (bootstrapQuery.isPending || metricsQuery.isPending);
  const metricsError = !metricsData && fallbackIndividual && metricsQuery.isError;

  const seriesData = compositeSeriesQuery.data ?? (trendRange === "1y" ? bootstrapQuery.data?.compositeSeries : undefined);
  const seriesLoading = !seriesData && (bootstrapQuery.isPending || compositeSeriesQuery.isPending);
  const seriesError = !seriesData && (fallbackIndividual || trendRange !== "1y") && compositeSeriesQuery.isError;

  const trendsData = trendsQuery.data ?? bootstrapQuery.data?.trends;
  const analyticsData = analyticsQuery.data ?? bootstrapQuery.data?.analytics;
  const regimeData = regimeQuery.data ?? bootstrapQuery.data?.regime;

  const compositeAsOf = compositeData?.asOf ?? null;
  const lastAsOfRef = useRef<string | null>(null);
  useEffect(() => {
    const prev = lastAsOfRef.current;
    lastAsOfRef.current = compositeAsOf;
    if (prev !== null && compositeAsOf !== null && prev !== compositeAsOf) {
      void queryClient.invalidateQueries({ queryKey: ["sentiment", "metrics"] });
      void queryClient.invalidateQueries({ queryKey: ["sentiment", "trends"] });
      void queryClient.invalidateQueries({ queryKey: ["sentiment", "composite-series"] });
      void queryClient.invalidateQueries({ queryKey: ["sentiment", "analytics"] });
    }
  }, [compositeAsOf, queryClient]);

  const metricsByKey = useMemo(
    () => new Map<string, MetricLatest>((metricsData ?? []).map((m) => [m.metricKey, m])),
    [metricsData],
  );

  const handleInspectPillar = useCallback(
    (pillarKey: string) => {
      const targetGroup = PILLAR_TO_GROUP[pillarKey] ?? "all";
      setViewParams("metrics", targetGroup);
    },
    [setViewParams],
  );

  const pageKey = scope === "market" ? `market:${marketView}` : scope;
  const pageHeader = PAGE_TITLES[pageKey] ?? PAGE_TITLES["market:overview"];
  const visibleGroups =
    selectedGroup === "all"
      ? SENTIMENT_GROUPS
      : SENTIMENT_GROUPS.filter((g) => g.key === selectedGroup);

  return (
    <div className="sent-page">
      <div className="sent-column">
        <header className="sent-head">
          <div className="sent-head__row">
            <div>
              <Typography.Title level={4} className="sent-head__title">
                {pageHeader.title}
              </Typography.Title>
              <p className="sent-head__state" data-testid="sentiment-state">
                {scope === "market"
                  ? compactStateNote(compositeData, compositeLoading, compositeError)
                  : pageHeader.subtitle}
              </p>
            </div>
            {scope === "market" ? (
              <div className="sent-head__actions">
                {marketView !== "overview" ? (
                  <button
                    type="button"
                    className="sent-audit-btn"
                    onClick={() => setViewParams("overview")}
                  >
                    ← 返回综合驾驶舱
                  </button>
                ) : (
                  <button
                    type="button"
                    className="sent-audit-btn"
                    data-testid="sentiment-open-quant"
                    onClick={() => setViewParams("quant")}
                  >
                    进入量化预警与回测 →
                  </button>
                )}
              </div>
            ) : null}
          </div>
        </header>

        {scope === "sector" ? (
          <Suspense
            fallback={
              <div className="sent-chart-slot" style={{ minHeight: 360 }}>
                <p className="sent-trend__state num">正在加载行业板块情绪工作台…</p>
              </div>
            }
          >
            <LazySectorWorkspace
              sectorList={sectorListQuery.data}
              listLoading={sectorListQuery.isPending}
              selectedCode={selectedSector}
              onSelectSector={(code) => setScopeParams("sector", { sector: code })}
              onDrillStock={(sym) => setScopeParams("stock", { stock: sym })}
            />
          </Suspense>
        ) : null}

        {scope === "stock" ? (
          <Suspense
            fallback={
              <div className="sent-chart-slot" style={{ minHeight: 360 }}>
                <p className="sent-trend__state num">正在加载个股情绪工作台…</p>
              </div>
            }
          >
            <LazyStockWorkspace
              symbol={selectedStock}
              onSelectSymbol={(sym) => setScopeParams("stock", { stock: sym })}
              onJumpSector={(code) => setScopeParams("sector", { sector: code })}
              onJumpMarket={() => setScopeParams("market")}
            />
          </Suspense>
        ) : null}

        {scope === "market" && marketView === "overview" ? (
          <div className="sent-dashboard" data-testid="sentiment-overview">
            <CompositeHero
              data={compositeData}
              analytics={analyticsData}
              regime={regimeData}
              isLoading={compositeLoading}
              isError={compositeError}
            />
            <CompositeTrendChart
              data={seriesData}
              isLoading={seriesLoading}
              isFetching={compositeSeriesQuery.isFetching || benchmarkKlineQuery.isFetching}
              isError={seriesError}
              range={trendRange}
              onRangeChange={setTrendRange}
              benchmark={benchmark}
              benchmarkName={benchmark === "none" ? undefined : BENCHMARK_LABELS[benchmark]}
              benchmarkSeries={benchmarkSeries}
              onBenchmarkChange={setBenchmark}
            />
            <SentimentExecutiveStrip
              analytics={analyticsData}
              isLoading={!analyticsData && (bootstrapQuery.isPending || (analyticsQuery.isPending && !analyticsQuery.isError))}
              onInspectPillar={handleInspectPillar}
            />
            {metricsError ? (
              <p className="sent-module__note" data-testid="sentiment-metrics-unavailable">
                指标读面暂不可得（GET /api/v1/metrics/latest?scope_keys=market 失败或未登录）：卡片数值一律留空，不显示 0。
              </p>
            ) : null}
            <SentimentDimensionCards
              metrics={metricsByKey}
              onTrackMetric={setTrackedMetric}
              onPrefetchMetric={handlePrefetchMetric}
              onOpenAllMetrics={() => setViewParams("metrics")}
            />
          </div>
        ) : null}

        {scope === "market" && marketView === "quant" ? (
          <div className="sent-dashboard" data-testid="sentiment-quant-view">
            <SentimentQuantLab
              analytics={analyticsData}
              sectors={sectorListQuery.data?.items}
              sectorsLoaded={Boolean(sectorListQuery.data)}
              sectorsLoading={sectorListQuery.isFetching}
              onRequestSectorScan={() => setSectorScanEnabled(true)}
              isLoading={!analyticsData && (bootstrapQuery.isPending || analyticsQuery.isPending)}
              onTrackMetric={setTrackedMetric}
              onOpenSector={(code) => setScopeParams("sector", { sector: code })}
            />
          </div>
        ) : null}

        {scope === "market" && marketView === "metrics" ? (
          <div className="sent-dashboard" data-testid="sentiment-metrics-view">
            <div className="sent-filter-bar" role="group" aria-label="指标维度筛选">
              <button
                type="button"
                className={`sent-seg__btn${selectedGroup === "all" ? " sent-seg__btn--active" : ""}`}
                onClick={() => setViewParams("metrics", "all")}
              >
                全部维度
              </button>
              {SENTIMENT_GROUPS.map((g) => (
                <button
                  key={g.key}
                  type="button"
                  className={`sent-seg__btn${selectedGroup === g.key ? " sent-seg__btn--active" : ""}`}
                  onClick={() => setViewParams("metrics", g.key)}
                >
                  {g.label}
                </button>
              ))}
            </div>
            {metricsError ? (
              <p className="sent-module__note" data-testid="sentiment-metrics-unavailable">
                指标读面未取到（GET /api/v1/metrics/latest?scope_keys=market 失败或未登录）：下表数值一律留空，不显示 0。
              </p>
            ) : null}
            {visibleGroups.map((group) => (
              <section className="sent-group" id={`sentiment-group-${group.key}`} key={group.key}>
                <h2 className="sent-group__label">{group.label}</h2>
                {group.modules.filter((m) => !m.hero).map((m) => (
                  <SentimentModulePanel
                    key={m.key}
                    module={m}
                    metrics={metricsByKey}
                    metricsPending={metricsPending}
                    trends={trendsData}
                    onTrackMetric={setTrackedMetric}
                    onPrefetchMetric={handlePrefetchMetric}
                  />
                ))}
              </section>
            ))}
          </div>
        ) : null}
      </div>

      {trackedMetric ? (
        <Suspense fallback={null}>
          <LazyMetricTrackDrawer target={trackedMetric} onClose={() => setTrackedMetric(null)} />
        </Suspense>
      ) : null}
    </div>
  );
}
