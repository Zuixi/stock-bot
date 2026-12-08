import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Alert, Button, Card, Col, Row, Segmented } from "antd";
import { useQuery } from "@tanstack/react-query";
import { DegradedNotice, ErrorBoundary, SectionCard } from "@/shared/ui";
import {
  fetchLimitUpLadder,
  fetchSectorLimitUp,
  fetchSentimentCalendar,
  fetchSentimentIntraday,
  fetchSentimentTrends,
  fetchYesterdayLimitUp,
  type SentimentMode,
} from "@/shared/api/limitUp";
import { fetchNewStocks } from "@/shared/api/concept";
import {
  CommodityBoard,
  CoreIndexCards,
  DistributionChart,
  FxRatesBoard,
  GlobalMarketBoard,
  HksccHoldingsCard,
  HotSectors,
  LimitUpLadder,
  MarketDataBoard,
  MarketHeatmapCard,
  MarketMoneyflowCard,
  MarketPanoramaPulse,
  MarketSection,
  NorthboundCard,
  SectorMoneyflowCard,
  SentimentIntradayChart,
  SentimentPulse,
  SentimentThermometer,
  SwIndustryGrid,
  SwL3LimitUpBoard,
  YesterdayLimitUp,
} from "@/features/market/components";
import { useMarketPolling } from "@/features/market/hooks/useMarketPolling";
import { useMarketPanorama } from "@/features/market/hooks/useMarketPanorama";
import { NewStockBoard } from "@/features/concept";

export const cardFallback =
  (title: string) =>
  (error: Error, reset: () => void) => (
    <Alert
      type="error"
      showIcon
      message={`${title}渲染失败`}
      description={error.message || "组件渲染发生异常"}
      action={
        <Button size="small" onClick={reset}>
          重试
        </Button>
      }
    />
  );

/** 分区锚点 id（页级 `?tab=` 的滚动目标；见 `pages/market/index.tsx`）。 */
export const sectionAnchor = (key: string) => `market-section-${key}`;

export function GlobalSection() {
  return (
    <MarketSection title="海外市场" id={sectionAnchor("global")} testId={sectionAnchor("global")}>
      <ErrorBoundary fallback={cardFallback("海外市场")}>
        <GlobalMarketBoard />
      </ErrorBoundary>
    </MarketSection>
  );
}

export function CommoditySection() {
  return (
    <MarketSection
      title="大宗商品"
      id={sectionAnchor("commodities")}
      testId={sectionAnchor("commodities")}
    >
      <ErrorBoundary fallback={cardFallback("大宗商品")}>
        <CommodityBoard />
      </ErrorBoundary>
    </MarketSection>
  );
}

export function FxSection() {
  return (
    <MarketSection title="外汇市场" id={sectionAnchor("fx")} testId={sectionAnchor("fx")}>
      <ErrorBoundary fallback={cardFallback("外汇市场")}>
        <FxRatesBoard />
      </ErrorBoundary>
    </MarketSection>
  );
}

const PANO_RANGES = [20, 60, 120, 250] as const;

export function AShareSection() {
  const [searchParams, setSearchParams] = useSearchParams();
  const rawPano = Number(searchParams.get("pano"));
  const panoDays: number = (PANO_RANGES as readonly number[]).includes(rawPano) ? rawPano : 60;
  const setPanoDays = (next: number) => {
    const params = new URLSearchParams(searchParams);
    params.set("pano", String(next));
    setSearchParams(params, { replace: true });
  };
  const { data: panorama, isLoading: panoramaLoading, isError: panoramaError } = useMarketPanorama(panoDays);

  return (
    <MarketSection title="A股市场" id={sectionAnchor("ashare")} testId={sectionAnchor("ashare")}>
      <Row gutter={[16, 16]}>
        <Col span={24}>
          <ErrorBoundary fallback={cardFallback("主要指数")}>
            <CoreIndexCards />
          </ErrorBoundary>
        </Col>
        <Col span={24}>
          <ErrorBoundary fallback={cardFallback("个股+板块热力图")}>
            <MarketHeatmapCard previousDate={panorama?.breadth.previous?.tradeDate ?? null} />
          </ErrorBoundary>
        </Col>
        <Col span={24}>
          <MarketPanoramaPulse
            data={panorama}
            isLoading={panoramaLoading}
            isError={panoramaError}
            days={panoDays}
            onDaysChange={setPanoDays}
          />
        </Col>
        <Col xs={24} xl={12}>
          <ErrorBoundary fallback={cardFallback("A股涨跌分布")}>
            <DistributionChart panorama={panorama} />
          </ErrorBoundary>
        </Col>
        <Col xs={24} xl={12}>
          <ErrorBoundary fallback={cardFallback("行业主力净流入")}>
            <SectorMoneyflowCard variant="compact" />
          </ErrorBoundary>
        </Col>
        <Col span={24}>
          <Card title="申万行业网格" size="small">
            <SwIndustryGrid industries={panorama?.industries} />
          </Card>
        </Col>
        <Col span={24}>
          <HotSectors />
        </Col>
        <Col span={24}>
          <ErrorBoundary fallback={cardFallback("大盘资金流")}>
            <MarketMoneyflowCard />
          </ErrorBoundary>
        </Col>
        <Col xs={24} lg={12}>
          <ErrorBoundary fallback={cardFallback("北向资金")}>
            <NorthboundCard />
          </ErrorBoundary>
        </Col>
        <Col xs={24} lg={12}>
          <ErrorBoundary fallback={cardFallback("香港中央结算有限公司持仓")}>
            <HksccHoldingsCard />
          </ErrorBoundary>
        </Col>
      </Row>
    </MarketSection>
  );
}

export function DatafaceSection() {
  return (
    <MarketSection
      title="数据面"
      id={sectionAnchor("dataface")}
      testId={sectionAnchor("dataface")}
      extra={<span>五个视图在卡内切换</span>}
    >
      <Row gutter={[16, 16]}>
        <Col span={24}>
          <MarketDataBoard />
        </Col>
      </Row>
    </MarketSection>
  );
}

export function SentimentSection() {
  const [mode, setMode] = useState<SentimentMode>("close");
  const isIntraday = mode === "intraday";
  const { refetchInterval } = useMarketPolling("session");
  const ladder = useQuery({
    queryKey: ["market", "limit-up-ladder", mode],
    queryFn: () => fetchLimitUpLadder(undefined, 10, mode),
    staleTime: isIntraday ? 30_000 : 60_000,
    refetchInterval,
  });
  const sectors = useQuery({
    queryKey: ["market", "sector-limit-up", mode],
    queryFn: () => fetchSectorLimitUp(undefined, undefined, mode),
    staleTime: isIntraday ? 30_000 : 60_000,
    refetchInterval,
  });
  const yesterday = useQuery({
    queryKey: ["market", "yesterday-limit-up", mode],
    queryFn: () => fetchYesterdayLimitUp(undefined, mode),
    staleTime: isIntraday ? 30_000 : 60_000,
    refetchInterval,
  });
  const intraday = useQuery({
    queryKey: ["market", "sentiment-intraday"],
    queryFn: () => fetchSentimentIntraday(),
    staleTime: 30_000,
    refetchInterval,
    enabled: isIntraday,
  });
  const calendar = useQuery({
    queryKey: ["market", "sentiment-calendar", 30],
    queryFn: () => fetchSentimentCalendar(30),
    staleTime: 300_000,
    refetchInterval,
  });
  const trends = useQuery({
    queryKey: ["market", "sentiment-trends", 250],
    queryFn: () => fetchSentimentTrends(250),
    staleTime: 300_000,
    refetchInterval,
  });
  const newStocks = useQuery({
    queryKey: ["new-stocks"],
    queryFn: () => fetchNewStocks(),
    staleTime: 60_000,
  });
  const degraded = ladder.data?.degradedReason;
  const sectorsDegraded = Boolean(sectors.data?.degradedReason);
  const yesterdayDegraded = Boolean(yesterday.data?.degradedReason);
  const newStocksDegraded = Boolean(newStocks.data?.degraded_reason);
  const intradayFallback = Boolean(ladder.data?.intradayFallback);
  return (
    <MarketSection
      title="短线情绪"
      id={sectionAnchor("sentiment")}
      testId={sectionAnchor("sentiment")}
      dimensionStrip={
        <div className="sentiment-mode-switch" data-testid="sentiment-mode-switch">
          <Segmented<SentimentMode>
            size="small"
            value={mode}
            onChange={setMode}
            options={[
              { label: "收盘", value: "close" },
              { label: "盘中", value: "intraday" },
            ]}
          />
          <span
            className="sentiment-mode-switch__hint"
            data-testid="sentiment-mode-hint"
            data-fallback={isIntraday && intradayFallback ? "true" : "false"}
          >
            {isIntraday
              ? intradayFallback
                ? `盘中池不可用 · 已回落到 ${ladder.data?.asOf ?? "最近完整交易日"} 收盘口径`
                : "盘中口径（今日涨停池 · 30 秒刷新 · 不落库）"
              : "收盘口径（本地自算 · 可回放 · 点任一指标看历史）"}
          </span>
        </div>
      }
    >
      <Row gutter={[16, 16]}>
        {/* hero：当日在瓦片（温度计）、趋势在脉搏 —— 同一批口径的两张视图合成一张卡，
            一个卡头 as_of、一个降级门禁（理由见本组件顶部 ①）。两栏/单栏切换全在
            `market.css` 的 `.sentiment-hero*`：≥1200px 左温度计 3fr / 右脉搏 2fr，窄屏单栏。 */}
        <Col span={24}>
          <SectionCard
            title="情绪脉冲"
            asof={ladder.data?.asOf}
            quality={ladder.data?.asOfQuality}
            note={ladder.data?.asOfLabel}
          >
            {degraded ? (
              <DegradedNotice reason={degraded} />
            ) : (
              <div className="sentiment-hero">
                <div className="sentiment-hero__thermo">
                  <ErrorBoundary fallback={cardFallback("情绪温度计")}>
                    <SentimentThermometer
                      kpis={ladder.data?.kpis}
                      history={calendar.data ?? []}
                      asOf={ladder.data?.asOf}
                      trends={trends.data}
                      // 收盘口径才有可回放的历史（`market_sentiment_daily` 由盘后任务写入）；
                      // 盘中口径不落库，点进去只会看到另一套口径的旧序列，故不可点。
                      metricHref={isIntraday ? undefined : (key) => `/market/sentiment/${key}`}
                    />
                  </ErrorBoundary>
                </div>
                <div className="sentiment-hero__pulse">
                  <ErrorBoundary fallback={cardFallback("情绪脉搏")}>
                    <SentimentPulse />
                  </ErrorBoundary>
                </div>
              </div>
            )}
          </SectionCard>
        </Col>
        <Col span={24}>
          <SectionCard title="连板梯队" asof={ladder.data?.asOf} quality={ladder.data?.asOfQuality}>
            {isIntraday && !intradayFallback ? (
              <ErrorBoundary fallback={cardFallback("盘中分时")}>
                <SentimentIntradayChart points={intraday.data ?? []} />
              </ErrorBoundary>
            ) : null}
            <ErrorBoundary fallback={cardFallback("连板梯队")}>
              <LimitUpLadder echelons={ladder.data?.echelons ?? []} degraded={Boolean(degraded)} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
        <Col xs={24} xl={12}>
          <SectionCard
            title={isIntraday ? "盘中板块（涨停池口径）" : "申万三级最高板"}
            asof={sectors.data?.asOf}
            quality={sectors.data?.asOfQuality}
          >
            <ErrorBoundary fallback={cardFallback("盘中板块")}>
              <SwL3LimitUpBoard data={sectors.data} degraded={sectorsDegraded} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
        <Col xs={24} xl={12}>
          <SectionCard
            title="昨日涨停今日表现"
            asof={yesterday.data?.asOf}
            quality={yesterday.data?.asOfQuality}
          >
            <ErrorBoundary fallback={cardFallback("昨日涨停")}>
              <YesterdayLimitUp data={yesterday.data} degraded={yesterdayDegraded} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
        <Col span={24}>
          <SectionCard title="次新股情绪" asof={newStocks.data?.as_of}>
            <ErrorBoundary fallback={cardFallback("次新股情绪")}>
              <NewStockBoard data={newStocks.data} degraded={newStocksDegraded} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
      </Row>
    </MarketSection>
  );
}
