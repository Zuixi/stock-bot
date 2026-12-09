import { memo } from "react";
import type { MetricLatest, MetricSeries } from "@/shared/api/industryResearch";
import type { MarketRegime } from "@/shared/api/regime";
import type { BenchmarkPoint, SentimentAnalytics, SentimentComposite } from "../api";
import { CompositeHero } from "./CompositeHero";
import { CompositeTrendChart, type BenchmarkOverlay, type TrendRange } from "./CompositeTrendChart";
import type { TrackedMetricTarget } from "./MetricTrackDrawer";
import { SentimentDimensionCards } from "./SentimentDimensionCards";
import { SentimentExecutiveStrip } from "./SentimentExecutiveStrip";
import { SentimentSectionGuard } from "./SentimentSectionGuard";

const BENCHMARK_LABELS: Record<Exclude<BenchmarkOverlay, "none">, string> = {
  "000300.SH": "沪深300",
  "399006.SZ": "创业板指",
  "000001.SH": "上证指数",
};

export interface MarketOverviewViewProps {
  compositeData: SentimentComposite | undefined;
  compositeLoading: boolean;
  compositeError: boolean;
  analyticsData: SentimentAnalytics | undefined;
  analyticsLoading: boolean;
  regimeData: MarketRegime | undefined;
  seriesData: MetricSeries | undefined;
  seriesLoading: boolean;
  seriesFetching: boolean;
  seriesError: boolean;
  trendRange: TrendRange;
  onTrendRangeChange: (range: TrendRange) => void;
  benchmark: BenchmarkOverlay;
  benchmarkSeries: BenchmarkPoint[];
  onBenchmarkChange: (benchmark: BenchmarkOverlay) => void;
  metricsByKey: Map<string, MetricLatest>;
  metricsError: boolean;
  onInspectPillar: (pillarKey: string) => void;
  onTrackMetric: (target: TrackedMetricTarget) => void;
  onPrefetchMetric: (metricKey: string, kind: "industry_metric" | "sentiment_daily") => void;
  onOpenAllMetrics: () => void;
}

export const MarketOverviewView = memo(function MarketOverviewView({
  compositeData,
  compositeLoading,
  compositeError,
  analyticsData,
  analyticsLoading,
  regimeData,
  seriesData,
  seriesLoading,
  seriesFetching,
  seriesError,
  trendRange,
  onTrendRangeChange,
  benchmark,
  benchmarkSeries,
  onBenchmarkChange,
  metricsByKey,
  metricsError,
  onInspectPillar,
  onTrackMetric,
  onPrefetchMetric,
  onOpenAllMetrics,
}: MarketOverviewViewProps) {
  return (
    <div className="sent-dashboard" data-testid="sentiment-overview">
      <SentimentSectionGuard title="综合情绪仪表盘">
        <CompositeHero
          data={compositeData}
          analytics={analyticsData}
          regime={regimeData}
          isLoading={compositeLoading}
          isError={compositeError}
        />
      </SentimentSectionGuard>

      <SentimentSectionGuard title="综合情绪走势图">
        <CompositeTrendChart
          data={seriesData}
          isLoading={seriesLoading}
          isFetching={seriesFetching}
          isError={seriesError}
          range={trendRange}
          onRangeChange={onTrendRangeChange}
          benchmark={benchmark}
          benchmarkName={benchmark === "none" ? undefined : BENCHMARK_LABELS[benchmark]}
          benchmarkSeries={benchmarkSeries}
          onBenchmarkChange={onBenchmarkChange}
        />
      </SentimentSectionGuard>

      <SentimentSectionGuard title="周期时钟与支柱归因">
        <SentimentExecutiveStrip
          analytics={analyticsData}
          isLoading={analyticsLoading}
          onInspectPillar={onInspectPillar}
        />
      </SentimentSectionGuard>

      {metricsError ? (
        <p className="sent-module__note" data-testid="sentiment-metrics-unavailable">
          指标读面暂不可得（GET /api/v1/metrics/latest?scope_keys=market 失败或未登录）：卡片数值一律留空，不显示 0。
        </p>
      ) : null}

      <SentimentSectionGuard title="六维核心仪表">
        <SentimentDimensionCards
          metrics={metricsByKey}
          onTrackMetric={onTrackMetric}
          onPrefetchMetric={onPrefetchMetric}
          onOpenAllMetrics={onOpenAllMetrics}
        />
      </SentimentSectionGuard>
    </div>
  );
});
