import { useEffect, useMemo, useRef } from "react";
import { Typography } from "antd";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchMetricLatest, fetchMetricSeries, type MetricLatest } from "@/shared/api/industryResearch";
import { fetchSentimentTrends } from "@/shared/api/limitUp";
import { formatCnDate } from "@/shared/ui";
import {
  CompositeHero, CompositeTrendChart, SENTIMENT_GROUPS, SENTIMENT_METRIC_KEYS,
  SentimentModuleIndex, SentimentModulePanel, fetchSentimentComposite, type SentimentComposite,
} from "@/features/sentiment";
import "@/features/sentiment/sentiment.css";

const fmtWeight = (v: number | null) => (v == null ? "--" : v.toFixed(2));

function stateSentence(c: SentimentComposite | undefined, isLoading: boolean, isError: boolean): string {
  if (isLoading) return "正在读取综合指数与各模块指标读数。";
  if (isError || !c) return "综合指数读数暂不可得，下方各模块的指标仍逐条标注口径与数据 vintage。";
  const w = c.latestWithheld;
  const wNote = w ? `；当日仅 ${w.legCount}/${w.totalLegs} 条腿、生效权重 ${fmtWeight(w.effectiveWeight)}，未达 ${fmtWeight(w.minEffectiveWeight)} 发布阈值` : "";
  const freshness = c.stale === true
    ? `，落后 ${c.lagTradingDays ?? "--"} 个交易日（日历期望日 ${c.expectedAsOf ? formatCnDate(c.expectedAsOf) : "未知"}${wNote}）`
    : c.stale == null ? "（新鲜度无法判定）" : "";
  const provisional = c.provisional === true
    ? "（本期为临时值：缺融资融券的 T+1 披露，上游披露后会重算，届时可能变化）"
    : c.provisional == null ? "（无法判定本期是否为临时值）" : "";
  const head = `综合指数读到 ${c.asOf ? formatCnDate(c.asOf) : "未知口径日"}${freshness}${provisional}`;
  if (c.insufficientHistory) return `${head}，但历史样本不足，本页不给分位。`;
  if (c.percentile == null) return `${head}，但当期值算不出，本页不给分位。`;
  if ((c.totalLegs ?? 0) <= 0 && c.legs.length === 0) return `${head}。`;
  return `${head}，当日由 ${c.legCount ?? "--"}/${c.totalLegs ?? "--"} 个成分指标合成。`;
}

export default function SentimentPage() {
  const queryClient = useQueryClient();

  const compositeQuery = useQuery({
    queryKey: ["sentiment", "composite"], queryFn: fetchSentimentComposite, staleTime: 5 * 60_000, retry: 1,
    refetchInterval: (q) => (q.state.data?.stale === true ? 300_000 : false), refetchOnWindowFocus: true,
  });
  const metricsQuery = useQuery({
    queryKey: ["sentiment", "metrics", "market", SENTIMENT_METRIC_KEYS],
    queryFn: () => fetchMetricLatest(["market"], SENTIMENT_METRIC_KEYS),
    staleTime: 5 * 60_000, refetchOnWindowFocus: true,
  });
  const trendsQuery = useQuery({
    queryKey: ["sentiment", "trends", 250], queryFn: () => fetchSentimentTrends(250),
    staleTime: 5 * 60_000, refetchOnWindowFocus: true,
  });
  // hero 下方的走势图：S1.2 通用读面读 composite 的日频序列（写面模块声明的官方读路，
  // Redis 缓存）。窗口取 1y（≈ 240 个交易日）：普通用户要的是"这一年情绪怎么走"，
  // 更长的窗口交给 /market-sentiment-metric 详情页的 dataZoom。
  const compositeSeriesQuery = useQuery({
    queryKey: ["sentiment", "composite-series", "market", "market_sentiment_composite", "1y"],
    queryFn: () => fetchMetricSeries("market", "market_sentiment_composite", "1y"),
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: true,
  });


  const compositeAsOf = compositeQuery.data?.asOf ?? null;
  const lastAsOfRef = useRef<string | null>(null);
  useEffect(() => {
    const prev = lastAsOfRef.current;
    lastAsOfRef.current = compositeAsOf;
    if (prev !== null && compositeAsOf !== null && prev !== compositeAsOf) {
      void queryClient.invalidateQueries({ queryKey: ["sentiment", "metrics"] });
      void queryClient.invalidateQueries({ queryKey: ["sentiment", "trends"] });
      void queryClient.invalidateQueries({ queryKey: ["sentiment", "composite-series"] });
    }
  }, [compositeAsOf, queryClient]);

  const metricsByKey = useMemo(() => new Map<string, MetricLatest>((metricsQuery.data ?? []).map((m) => [m.metricKey, m])), [metricsQuery.data]);

  return (
    <div className="sent-page">
      <SentimentModuleIndex />
      <div className="sent-column">
        <header className="sent-head">
          <Typography.Title level={4} className="sent-head__title">情绪分析</Typography.Title>
          <p className="sent-head__state" data-testid="sentiment-state">
            {stateSentence(compositeQuery.data, compositeQuery.isLoading, compositeQuery.isError)}
          </p>
        </header>
        {metricsQuery.isError && (
          <p className="sent-module__note" data-testid="sentiment-metrics-unavailable">
            指标读面未取到（GET /api/v1/metrics/latest?scope_keys=market 失败或未登录）：下表数值一律留空，不显示 0。
          </p>
        )}
        {SENTIMENT_GROUPS.map((group) => (
          <section className="sent-group" id={`sentiment-group-${group.key}`} key={group.key}>
            <h2 className="sent-group__label">{group.label}</h2>
            {group.key === "result" && <CompositeHero data={compositeQuery.data} isLoading={compositeQuery.isLoading} isError={compositeQuery.isError} />}
            {group.key === "result" && <CompositeTrendChart data={compositeSeriesQuery.data} isLoading={compositeSeriesQuery.isPending} isError={compositeSeriesQuery.isError} />}
            {group.modules.filter((m) => !m.hero).map((m) => (
              <SentimentModulePanel key={m.key} module={m} metrics={metricsByKey} metricsPending={metricsQuery.isPending} trends={trendsQuery.data} />
            ))}
          </section>
        ))}
      </div>
    </div>
  );
}
