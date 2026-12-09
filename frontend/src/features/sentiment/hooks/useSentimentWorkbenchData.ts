import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchMetricLatest, fetchMetricSeries, type MetricLatest } from "@/shared/api/industryResearch";
import { fetchSentimentMetric, fetchSentimentTrends, isSentimentMetricKey } from "@/shared/api/limitUp";
import { fetchIndexKline } from "@/shared/api/market";
import { fetchRegime } from "@/shared/api/regime";
import {
  fetchSectorSentiments,
  fetchSentimentAnalytics,
  fetchSentimentBootstrap,
  fetchSentimentComposite,
  readBootstrapSnapshot,
  writeBootstrapSnapshot,
} from "../api";
import { SENTIMENT_METRIC_KEYS } from "../moduleTable";
import { loadMetricTrackDrawer } from "../prefetch";
import type { BenchmarkOverlay, TrendRange } from "../components/CompositeTrendChart";

export type SentimentScopeMode = "market" | "sector" | "stock";

const RANGE_CALENDAR_DAYS: Record<TrendRange, number> = { "60d": 95, "1y": 370, "3y": 1100, all: 2200 };

/**
 * Central data orchestration hook for /sentiment:
 * - Same-day localStorage bootstrap hydration
 * - 1-RTT BFF bootstrap with individual-endpoint fallback
 * - Strict lazy loading for sector scan & benchmark kline
 * - compositeAsOf cache invalidation & 120ms metric hover-intent prefetch
 */
export function useSentimentWorkbenchData(scope: SentimentScopeMode) {
  const queryClient = useQueryClient();
  const [trendRange, setTrendRange] = useState<TrendRange>("1y");
  const [benchmark, setBenchmark] = useState<BenchmarkOverlay>("none");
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

  // Analytics & regime: hydrated by bootstrap, or fetched directly on fallback when in market scope.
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

  return {
    compositeData,
    compositeLoading,
    compositeError,
    metricsByKey,
    metricsPending,
    metricsError,
    seriesData,
    seriesLoading,
    seriesError,
    seriesFetching: compositeSeriesQuery.isFetching || benchmarkKlineQuery.isFetching,
    benchmarkSeries,
    trendsData,
    analyticsData,
    analyticsLoading: !analyticsData && (bootstrapQuery.isPending || (analyticsQuery.isPending && !analyticsQuery.isError)),
    quantLoading: !analyticsData && (bootstrapQuery.isPending || analyticsQuery.isPending),
    regimeData,
    sectorList: sectorListQuery.data,
    sectorListLoading: sectorListQuery.isPending,
    sectorListFetching: sectorListQuery.isFetching,
    trendRange,
    setTrendRange,
    benchmark,
    setBenchmark,
    setSectorScanEnabled,
    handlePrefetchMetric,
  };
}
