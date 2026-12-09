import { memo, useMemo } from "react";
import type { MetricLatest } from "@/shared/api/industryResearch";
import type { SentimentTrends } from "@/shared/api/limitUp";
import { SENTIMENT_GROUPS } from "../moduleTable";
import type { TrackedMetricTarget } from "./MetricTrackDrawer";
import { SentimentModulePanel } from "./SentimentModulePanel";
import { SentimentSectionGuard } from "./SentimentSectionGuard";

export interface MarketMetricsViewProps {
  selectedGroup: string;
  onSelectGroup: (group: string) => void;
  metricsByKey: Map<string, MetricLatest>;
  metricsPending: boolean;
  metricsError: boolean;
  trendsData: SentimentTrends | undefined;
  onTrackMetric: (target: TrackedMetricTarget) => void;
  onPrefetchMetric: (metricKey: string, kind: "industry_metric" | "sentiment_daily") => void;
}

export const MarketMetricsView = memo(function MarketMetricsView({
  selectedGroup,
  onSelectGroup,
  metricsByKey,
  metricsPending,
  metricsError,
  trendsData,
  onTrackMetric,
  onPrefetchMetric,
}: MarketMetricsViewProps) {
  const visibleGroups = useMemo(
    () => (selectedGroup === "all" ? SENTIMENT_GROUPS : SENTIMENT_GROUPS.filter((g) => g.key === selectedGroup)),
    [selectedGroup],
  );

  return (
    <div className="sent-dashboard" data-testid="sentiment-metrics-view">
      <div className="sent-filter-bar" role="group" aria-label="指标维度筛选">
        <button
          type="button"
          className={`sent-seg__btn${selectedGroup === "all" ? " sent-seg__btn--active" : ""}`}
          onClick={() => onSelectGroup("all")}
        >
          全部维度
        </button>
        {SENTIMENT_GROUPS.map((g) => (
          <button
            key={g.key}
            type="button"
            className={`sent-seg__btn${selectedGroup === g.key ? " sent-seg__btn--active" : ""}`}
            onClick={() => onSelectGroup(g.key)}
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
          {group.modules
            .filter((m) => !m.hero)
            .map((m) => (
              <SentimentSectionGuard key={m.key} title={m.title}>
                <SentimentModulePanel
                  module={m}
                  metrics={metricsByKey}
                  metricsPending={metricsPending}
                  trends={trendsData}
                  onTrackMetric={onTrackMetric}
                  onPrefetchMetric={onPrefetchMetric}
                />
              </SentimentSectionGuard>
            ))}
        </section>
      ))}
    </div>
  );
});
