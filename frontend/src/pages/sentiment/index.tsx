import { lazy, Suspense, useCallback, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Typography } from "antd";
import {
  MarketMetricsView,
  MarketOverviewView,
  SentimentQuantLab,
  SentimentSectionGuard,
  useSentimentWorkbenchData,
  type SentimentScopeMode,
  type TrackedMetricTarget,
} from "@/features/sentiment";
import {
  SENTIMENT_PAGE_TITLES,
  SENTIMENT_PILLAR_TO_GROUP,
  compactSentimentStateNote,
} from "@/features/sentiment/pageMeta";
import { loadMetricTrackDrawer, loadSectorWorkspace, loadStockWorkspace } from "@/features/sentiment/prefetch";
import "@/features/sentiment/sentiment.css";

const LazyMetricTrackDrawer = lazy(loadMetricTrackDrawer);
const LazySectorWorkspace = lazy(loadSectorWorkspace);
const LazyStockWorkspace = lazy(loadStockWorkspace);

type MarketView = "overview" | "quant" | "metrics";

export default function SentimentPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const rawScope = searchParams.get("scope");
  const scope: SentimentScopeMode = rawScope === "sector" || rawScope === "stock" ? rawScope : "market";
  const rawView = searchParams.get("view");
  const marketView: MarketView =
    scope === "market" && (rawView === "quant" || rawView === "metrics") ? rawView : "overview";
  const selectedGroup = searchParams.get("group") ?? "all";
  const selectedSector = searchParams.get("sector") ?? "";
  const selectedStock = searchParams.get("stock") ?? "";

  const [trackedMetric, setTrackedMetric] = useState<TrackedMetricTarget | null>(null);
  const data = useSentimentWorkbenchData(scope);

  const setScopeParams = useCallback(
    (nextScope: SentimentScopeMode, extra?: { sector?: string; stock?: string }) => {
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

  const handleInspectPillar = useCallback(
    (pillarKey: string) => setViewParams("metrics", SENTIMENT_PILLAR_TO_GROUP[pillarKey] ?? "all"),
    [setViewParams],
  );

  const pageKey = scope === "market" ? `market:${marketView}` : scope;
  const pageHeader = SENTIMENT_PAGE_TITLES[pageKey] ?? SENTIMENT_PAGE_TITLES["market:overview"];

  return (
    <div className="sent-page">
      <div className="sent-column">
        <header className="sent-head">
          <div className="sent-head__row">
            <div>
              <Typography.Title level={4} className="sent-head__title">{pageHeader.title}</Typography.Title>
              <p className="sent-head__state" data-testid="sentiment-state">
                {scope === "market"
                  ? compactSentimentStateNote(data.compositeData, data.compositeLoading, data.compositeError)
                  : pageHeader.subtitle}
              </p>
            </div>
            {scope === "market" ? (
              <div className="sent-head__actions">
                {marketView !== "overview" ? (
                  <button type="button" className="sent-audit-btn" onClick={() => setViewParams("overview")}>← 返回综合驾驶舱</button>
                ) : (
                  <button type="button" className="sent-audit-btn" data-testid="sentiment-open-quant" onClick={() => setViewParams("quant")}>
                    进入量化预警与回测 →
                  </button>
                )}
              </div>
            ) : null}
          </div>
        </header>

        {scope === "sector" ? (
          <SentimentSectionGuard title="行业板块情绪工作台" resetKey={selectedSector}>
            <Suspense fallback={<div className="sent-chart-slot" style={{ minHeight: 360 }}><p className="sent-trend__state num">正在加载行业板块情绪工作台…</p></div>}>
              <LazySectorWorkspace
                sectorList={data.sectorList}
                listLoading={data.sectorListLoading}
                selectedCode={selectedSector}
                onSelectSector={(code) => setScopeParams("sector", { sector: code })}
                onDrillStock={(sym) => setScopeParams("stock", { stock: sym })}
              />
            </Suspense>
          </SentimentSectionGuard>
        ) : null}

        {scope === "stock" ? (
          <SentimentSectionGuard title="个股情绪博弈工作台" resetKey={selectedStock}>
            <Suspense fallback={<div className="sent-chart-slot" style={{ minHeight: 360 }}><p className="sent-trend__state num">正在加载个股情绪工作台…</p></div>}>
              <LazyStockWorkspace
                symbol={selectedStock}
                onSelectSymbol={(sym) => setScopeParams("stock", { stock: sym })}
                onJumpSector={(code) => setScopeParams("sector", { sector: code })}
                onJumpMarket={() => setScopeParams("market")}
              />
            </Suspense>
          </SentimentSectionGuard>
        ) : null}

        {scope === "market" && marketView === "overview" ? (
          <MarketOverviewView
            {...data}
            onTrendRangeChange={data.setTrendRange}
            onBenchmarkChange={data.setBenchmark}
            onInspectPillar={handleInspectPillar}
            onTrackMetric={setTrackedMetric}
            onPrefetchMetric={data.handlePrefetchMetric}
            onOpenAllMetrics={() => setViewParams("metrics")}
          />
        ) : null}

        {scope === "market" && marketView === "quant" ? (
          <div className="sent-dashboard" data-testid="sentiment-quant-view">
            <SentimentSectionGuard title="量化预警与回测">
              <SentimentQuantLab
                analytics={data.analyticsData}
                sectors={data.sectorList?.items}
                sectorsLoaded={Boolean(data.sectorList)}
                sectorsLoading={data.sectorListFetching}
                onRequestSectorScan={() => data.setSectorScanEnabled(true)}
                isLoading={data.quantLoading}
                onTrackMetric={setTrackedMetric}
                onOpenSector={(code) => setScopeParams("sector", { sector: code })}
              />
            </SentimentSectionGuard>
          </div>
        ) : null}

        {scope === "market" && marketView === "metrics" ? (
          <MarketMetricsView
            selectedGroup={selectedGroup}
            onSelectGroup={(group) => setViewParams("metrics", group)}
            metricsByKey={data.metricsByKey}
            metricsPending={data.metricsPending}
            metricsError={data.metricsError}
            trendsData={data.trendsData}
            onTrackMetric={setTrackedMetric}
            onPrefetchMetric={data.handlePrefetchMetric}
          />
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
