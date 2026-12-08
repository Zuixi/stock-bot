import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Alert, Button, Card, Col, Row, Segmented, Tabs, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { DegradedNotice, ErrorBoundary, SectionCard } from "@/shared/ui";
import {
  fetchLimitUpLadder, fetchSectorLimitUp, fetchSentimentCalendar,
  fetchSentimentIntraday, fetchSentimentTrends, fetchYesterdayLimitUp,
  type SentimentMode,
} from "@/shared/api/limitUp";
import { fetchNewStocks } from "@/shared/api/concept";
import {
  GlobalMarketBoard, CoreIndexCards, DistributionChart, SectorHeatmap,
  SectorMoneyflowCard, MarketMoneyflowCard, NorthboundCard, HotSectors,
  MarketDataBoard, MarketSection, SwIndustryGrid, SentimentThermometer,
  SentimentPulse, MarketPanoramaPulse, SentimentIntradayChart,
  LimitUpLadder, SwL3LimitUpBoard, YesterdayLimitUp,
} from "@/features/market/components";
import { useMarketPolling } from "@/features/market/hooks/useMarketPolling";
import { useMarketPanorama } from "@/features/market/hooks/useMarketPanorama";
import { NewStockBoard } from "@/features/concept";
import "./market.css";

const NAV = [
  { key: "overview", label: "指数总览" },
  { key: "panorama", label: "A股全景" },
  { key: "moneyflow", label: "资金流向" },
  { key: "dataface", label: "数据面" },
  { key: "sentiment", label: "短线情绪" },
] as const;
type SectionKey = (typeof NAV)[number]["key"];
const PANO_RANGES = [20, 60, 120, 250] as const;
const anchor = (k: string) => `market-section-${k}`;

const cardFallback = (title: string) => (error: Error, reset: () => void) => (
  <Alert type="error" showIcon message={`${title}渲染失败`} description={error.message || "组件渲染发生异常"} action={<Button size="small" onClick={reset}>重试</Button>} />
);

function PanoramaSection() {
  const [searchParams, setSearchParams] = useSearchParams();
  const raw = Number(searchParams.get("pano"));
  const panoDays: number = (PANO_RANGES as readonly number[]).includes(raw) ? raw : 60;
  const setPanoDays = (next: number) => {
    const p = new URLSearchParams(searchParams);
    p.set("pano", String(next));
    setSearchParams(p, { replace: true });
  };
  const { data: panorama, isLoading, isError } = useMarketPanorama(panoDays);

  return (
    <MarketSection
      title="A股全景（广度 · 结构 · 资金）" id={anchor("panorama")} testId={anchor("panorama")}
      dimensionStrip={
        <>
          <span>① 涨跌分布 · 全市场 11 桶</span>
          <span>② 板块热力图 · 行业板块（市值加权）</span>
          <span>③ 板块主力资金流 · 末完整日净流入 Top10</span>
          <span>④ 申万行业网格 · 31 个一级行业（点整格下钻）</span>
          <span>⑤ A股热门板块 · 行业/概念榜（点条目看成分股）</span>
        </>
      }
    >
      <MarketPanoramaPulse data={panorama} isLoading={isLoading} isError={isError} days={panoDays} onDaysChange={setPanoDays} />
      <Row gutter={[16, 16]}>
        <Col xs={24} md={12} xl={8}><DistributionChart panorama={panorama} /></Col>
        <Col xs={24} md={12} xl={8}><SectorHeatmap previousDate={panorama?.breadth.previous?.tradeDate ?? null} /></Col>
        <Col xs={24} md={12} xl={8}><SectorMoneyflowCard variant="compact" /></Col>
        <Col span={24}><Card title="申万行业网格" size="small"><SwIndustryGrid industries={panorama?.industries} /></Card></Col>
        <Col span={24}><HotSectors /></Col>
      </Row>
    </MarketSection>
  );
}

function SentimentSection() {
  const [mode, setMode] = useState<SentimentMode>("close");
  const isIntraday = mode === "intraday";
  const { refetchInterval } = useMarketPolling("session");
  const stale = isIntraday ? 30_000 : 60_000;

  const ladder = useQuery({ queryKey: ["market", "limit-up-ladder", mode], queryFn: () => fetchLimitUpLadder(undefined, 10, mode), staleTime: stale, refetchInterval });
  const sectors = useQuery({ queryKey: ["market", "sector-limit-up", mode], queryFn: () => fetchSectorLimitUp(undefined, undefined, mode), staleTime: stale, refetchInterval });
  const yesterday = useQuery({ queryKey: ["market", "yesterday-limit-up", mode], queryFn: () => fetchYesterdayLimitUp(undefined, mode), staleTime: stale, refetchInterval });
  const intraday = useQuery({ queryKey: ["market", "sentiment-intraday"], queryFn: () => fetchSentimentIntraday(), staleTime: 30_000, refetchInterval, enabled: isIntraday });
  const calendar = useQuery({ queryKey: ["market", "sentiment-calendar", 30], queryFn: () => fetchSentimentCalendar(30), staleTime: 300_000, refetchInterval });
  const trends = useQuery({ queryKey: ["market", "sentiment-trends", 250], queryFn: () => fetchSentimentTrends(250), staleTime: 300_000, refetchInterval });
  const newStocks = useQuery({ queryKey: ["new-stocks"], queryFn: () => fetchNewStocks(), staleTime: 60_000 });

  const degraded = ladder.data?.degradedReason;
  const intradayFallback = Boolean(ladder.data?.intradayFallback);

  return (
    <MarketSection
      title="短线情绪（温度计 · 连板梯队 · 昨日涨停 · 次新股）" id={anchor("sentiment")} testId={anchor("sentiment")}
      dimensionStrip={
        <div className="sentiment-mode-switch" data-testid="sentiment-mode-switch">
          <Segmented<SentimentMode> size="small" value={mode} onChange={setMode} options={[{ label: "收盘", value: "close" }, { label: "盘中", value: "intraday" }]} />
          <span className="sentiment-mode-switch__hint" data-testid="sentiment-mode-hint" data-fallback={isIntraday && intradayFallback ? "true" : "false"}>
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
        <Col span={24}><ErrorBoundary fallback={cardFallback("情绪脉搏")}><SentimentPulse /></ErrorBoundary></Col>
        <Col span={24}>
          <SectionCard title="情绪温度计" asof={ladder.data?.asOf} quality={ladder.data?.asOfQuality} note={ladder.data?.asOfLabel}>
            {degraded ? <DegradedNotice reason={degraded} /> : (
              <ErrorBoundary fallback={cardFallback("情绪温度计")}>
                <SentimentThermometer
                  kpis={ladder.data?.kpis} history={calendar.data ?? []} asOf={ladder.data?.asOf} trends={trends.data}
                  metricHref={isIntraday ? undefined : (key) => `/market/sentiment/${key}`}
                />
              </ErrorBoundary>
            )}
          </SectionCard>
        </Col>
        <Col span={24}>
          <SectionCard title="连板梯队" asof={ladder.data?.asOf} quality={ladder.data?.asOfQuality}>
            {isIntraday && !intradayFallback && (
              <ErrorBoundary fallback={cardFallback("盘中分时")}><SentimentIntradayChart points={intraday.data ?? []} /></ErrorBoundary>
            )}
            <ErrorBoundary fallback={cardFallback("连板梯队")}>
              <LimitUpLadder echelons={ladder.data?.echelons ?? []} degraded={Boolean(degraded)} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
        <Col xs={24} xl={12}>
          <SectionCard title={isIntraday ? "盘中板块（涨停池口径）" : "申万三级最高板"} asof={sectors.data?.asOf} quality={sectors.data?.asOfQuality}>
            <ErrorBoundary fallback={cardFallback("盘中板块")}>
              <SwL3LimitUpBoard data={sectors.data} degraded={Boolean(sectors.data?.degradedReason)} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
        <Col xs={24} xl={12}>
          <SectionCard title="昨日涨停今日表现" asof={yesterday.data?.asOf} quality={yesterday.data?.asOfQuality}>
            <ErrorBoundary fallback={cardFallback("昨日涨停")}>
              <YesterdayLimitUp data={yesterday.data} degraded={Boolean(yesterday.data?.degradedReason)} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
        <Col span={24}>
          <SectionCard title="次新股情绪" asof={newStocks.data?.as_of}>
            <ErrorBoundary fallback={cardFallback("次新股情绪")}>
              <NewStockBoard data={newStocks.data} degraded={Boolean(newStocks.data?.degraded_reason)} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
      </Row>
    </MarketSection>
  );
}

export default function MarketPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const raw = searchParams.get("tab");
  const tab: SectionKey = NAV.some((n) => n.key === raw) ? (raw as SectionKey) : "overview";
  const firstRun = useRef(true);

  useEffect(() => {
    document.getElementById(anchor(tab))?.scrollIntoView({ behavior: firstRun.current ? "auto" : "smooth", block: "start" });
    firstRun.current = false;
  }, [tab]);

  return (
    <div className="market-page">
      <div className="market-page-head">
        <Typography.Title level={4} style={{ margin: 0 }}>行情中心</Typography.Title>
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>{NAV.map((i) => i.label).join(" · ")}</Typography.Text>
        <Link className="market-page-head__sources" to="/market/data-sources">数据覆盖 8 个域 · 查看来源 →</Link>
        <Link className="market-page-head__link" to="/market/regulatory">监管异动雷达 →</Link>
      </div>

      <Tabs
        className="market-page__nav" data-testid="market-tabs" activeKey={tab}
        onChange={(k) => setSearchParams(k === "overview" ? {} : { tab: k }, { replace: true })}
        items={NAV.map(({ key, label }) => ({ key, label }))}
      />

      <MarketSection
        title="指数总览（全球盘面 → A股基准）" id={anchor("overview")} testId={anchor("overview")}
        dimensionStrip={<><span>① 全球指数 · 亚洲/美洲分组（卡内切换）</span><span>② A股核心指数 · 6 大宽基（纯实时，不印日级口径）</span></>}
      >
        <Row gutter={[16, 16]}>
          <Col span={24}><GlobalMarketBoard /></Col>
          <Col span={24}><CoreIndexCards /></Col>
        </Row>
      </MarketSection>

      <PanoramaSection />

      <MarketSection
        title="资金流向（大盘合成 → 北向）" id={anchor("moneyflow")} testId={anchor("moneyflow")}
        dimensionStrip={<><span>① 大盘资金流 · 沪深两市合成 · 近 30 日</span><span>② 北向资金 · 盘后成交额口径（停更与否由卡内自证）</span></>}
      >
        <Row gutter={[16, 16]}>
          <Col xs={24} lg={12}><MarketMoneyflowCard /></Col>
          <Col xs={24} lg={12}><NorthboundCard /></Col>
        </Row>
      </MarketSection>

      <MarketSection title="数据面（龙虎榜 · 大宗 · 解禁 · 回购 · 公告）" id={anchor("dataface")} testId={anchor("dataface")} extra={<span>五个视图在卡内切换</span>}>
        <Row gutter={[16, 16]}><Col span={24}><MarketDataBoard /></Col></Row>
      </MarketSection>

      <SentimentSection />
    </div>
  );
}
