import { useEffect, useMemo, useRef, useState } from "react";
import { useParams, useNavigate, useSearchParams, Link } from "react-router-dom";
import { Result, Button, Divider, Row, Col, Spin, Breadcrumb, Tabs, Grid, Badge, Tag } from "antd";
import type { BreadcrumbProps } from "antd";
import { SyncOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import {
  StockHeader, StockTagRow, FundamentalCards, RelatedEvents,
  CompanyProfile, CharacterFacts,
} from "@/features/stock-detail/components";
import {
  RedFlagPanel,
  IndustryKpiStrip,
  EnterpriseValueStrip,
  FinancialDeepDive,
  ValuationCompsPanel,
  DdNineTileGrid,
  BasicProfileSection,
  BusinessModelSection,
  CompetitiveMoatSection,
  ManagementSection,
  EquitySection,
  EventsSection,
  type CompanySectionKey,
} from "@/features/company";
import { useFinancialSummary } from "@/features/stock-detail/hooks/useFinancialSummary";
import { useStockRangeStats } from "@/features/stock-detail/hooks/useStockRangeStats";
import { useCharacterStats } from "@/features/stock-detail/hooks/useCharacterStats";
import { usePeTtmPercentile } from "@/features/stock-detail/hooks/usePeTtmPercentile";
import { useStockEvents, type EventTab } from "@/features/stock-detail/hooks/useStockEvents";
import { useKlineDates } from "@/features/stock-detail/hooks/useKlineDates";
import { eventMarkerPalette, indexOfDate, toEventMarkers } from "@/features/stock-detail/lib/eventMarkers";
import { useTheme } from "@/app/theme-context";
import { BlockBoundary } from "@/shared/ui";
import { KlineChart, type KlineFocusRequest } from "@/shared/ui/kline";
import { fetchKlineBySymbol } from "@/shared/api/quotes";
import { fetchStockEnrichedBySymbol } from "@/shared/api/stocks";
import { fetchCompanyAnalysis } from "@/shared/api/company";
import type { StockRecord } from "@/shared/types";

const VALID_TABS = new Set<CompanySectionKey>([
  "overview", "basic", "redflags", "financial", "valuation",
  "business", "moat", "mgmt", "equity", "events",
]);

const normalizeTab = (raw: string | null): CompanySectionKey =>
  raw && VALID_TABS.has(raw as CompanySectionKey) ? (raw as CompanySectionKey) : "overview";

function buildBreadcrumbItems(stock: StockRecord): BreadcrumbProps["items"] {
  const chain = stock.swChain ?? [];
  const [l1, l2, l3] = [1, 2, 3].map((lvl) => chain.find((n) => n.level === lvl));
  const items: BreadcrumbProps["items"] = [
    { title: <Link to="/company">公司分析</Link> },
  ];
  if (l1) {
    const swMenuItems: Array<{ key: string; label: React.ReactNode }> = [
      {
        key: "screener",
        label: <Link to={`/company?sw_l1=${encodeURIComponent(l1.name)}`}>筛选「{l1.name}」同行池</Link>,
      },
      {
        key: `sw-l1-${l1.code}`,
        label: <Link to={`/market/industry/${l1.code}`}>申万一级 · {l1.name}（行情）</Link>,
      },
    ];
    if (l2) {
      const l2Route = `/market/industry/${l1.code}/${l2.code}`;
      swMenuItems.push({
        key: `sw-l2-${l2.code}`,
        label: <Link to={l2Route}>申万二级 · {l2.name}</Link>,
      });
      if (l3) {
        swMenuItems.push({
          key: `sw-l3-${l3.code}`,
          label: <Link to={l2Route}>申万三级 · {l3.name}</Link>,
        });
      }
    }
    items.push({
      title: <Link to={`/company?sw_l1=${encodeURIComponent(l1.name)}`}>{l1.name}</Link>,
      menu: { items: swMenuItems },
    });
  }
  items.push({ title: stock.name });
  return items;
}

export default function StockDetailPage() {
  const { symbol } = useParams<{ symbol: string }>();
  const navigate = useNavigate();
  const screens = Grid.useBreakpoint();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = normalizeTab(searchParams.get("tab"));
  const setTab = (next: CompanySectionKey) => setSearchParams({ tab: next }, { replace: true });

  const { data: stock, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["stock-detail", symbol],
    queryFn: async () => (symbol ? fetchStockEnrichedBySymbol(symbol) : null),
    enabled: Boolean(symbol),
  });

  const normalizedSymbol = stock?.symbol ?? symbol;
  const summaryQuery = useFinancialSummary(stock?.exchange, stock?.symbol);
  const range = useStockRangeStats(normalizedSymbol);
  const percentile = usePeTtmPercentile(stock?.exchange, normalizedSymbol);
  const character = useCharacterStats(normalizedSymbol);

  const swrPollCountRef = useRef(0);
  useEffect(() => {
    swrPollCountRef.current = 0;
  }, [normalizedSymbol]);

  const analysisQuery = useQuery({
    queryKey: ["company-analysis", normalizedSymbol],
    queryFn: () => fetchCompanyAnalysis(normalizedSymbol ?? ""),
    enabled: Boolean(stock?.symbol),
    staleTime: 60_000,
    retry: false,
    refetchInterval: (query) => {
      if (query.state.data?.dossier?.status === "syncing" && swrPollCountRef.current < 10) {
        swrPollCountRef.current += 1;
        return 2500;
      }
      return false;
    },
  });

  const [eventKind, setEventKind] = useState<EventTab>("announcements");
  const stockEvents = useStockEvents(
    normalizedSymbol,
    tab === "overview" || tab === "events" ? eventKind : null
  );
  const dates = useKlineDates(normalizedSymbol);
  const { colors } = useTheme();
  const markerPalette = useMemo(() => eventMarkerPalette(colors), [colors]);
  const eventMarkers = useMemo(
    () => toEventMarkers(stockEvents.events, dates, markerPalette),
    [stockEvents.events, dates, markerPalette]
  );

  const [focusRequest, setFocusRequest] = useState<KlineFocusRequest | undefined>();
  const focusNonce = useRef(0);
  const handleSelectDate = (date: string) => {
    const index = indexOfDate(dates, date);
    if (index >= 0) {
      if (tab !== "overview") setTab("overview");
      setFocusRequest({ index, nonce: ++focusNonce.current });
    }
  };

  const swFullChainText = useMemo(() => {
    const chain = stock?.swChain ?? [];
    return [1, 2, 3]
      .map((lvl) => chain.find((n) => n.level === lvl)?.name)
      .filter(Boolean)
      .join(" · ");
  }, [stock?.swChain]);

  if (isLoading) return <div style={{ display: "flex", justifyContent: "center", padding: "64px 0" }}><Spin size="large" /></div>;
  if (isError) {
    return (
      <Result
        status="error" title="加载失败" subTitle={error instanceof Error ? error.message : "获取个股数据失败"}
        extra={[
          <Button key="retry" type="primary" onClick={() => refetch()}>重试</Button>,
          <Button key="back" onClick={() => navigate("/company")}>返回公司分析</Button>,
        ]}
      />
    );
  }
  if (!stock) {
    return (
      <Result
        status="404" title="未找到该股票" subTitle={`代码 ${symbol ?? ""} 不存在或暂无数据`}
        extra={<Button type="primary" onClick={() => navigate("/company")}>返回公司分析</Button>}
      />
    );
  }

  const analysis = analysisQuery.data;
  const rfAlertCount = (analysis?.red_flag_high_count ?? 0) + (analysis?.red_flag_medium_count ?? 0);

  return (
    <div>
      <div className="company-breadcrumb-bar">
        <Breadcrumb items={buildBreadcrumbItems(stock)} />
        <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
          {analysis?.dossier?.status === "syncing" && (
            <Tag icon={<SyncOutlined spin />} color="processing" style={{ marginInlineEnd: 0, fontSize: 11 }}>
              深度档案同步中
            </Tag>
          )}
          {swFullChainText && (
            <span className="company-breadcrumb-chain" title="申万三级行业分类">
              {swFullChainText}
            </span>
          )}
        </div>
      </div>

      <div className="company-hero-card">
        <StockHeader stock={stock} range={range} percentile={percentile} />
        {analysis && (
          <EnterpriseValueStrip
            analysis={analysis}
            onClickRedFlags={() => setTab("redflags")}
            onClickComps={() => setTab("valuation")}
          />
        )}
        <div className="company-hero-tags">
          <StockTagRow exchange={stock.exchange} symbol={stock.symbol} />
        </div>
      </div>

      <Divider style={{ margin: "12px 0" }} />

      <Tabs
        className="company-dd-tabs"
        tabPosition={screens.lg ? "left" : "top"}
        activeKey={tab}
        onChange={(k) => setTab(normalizeTab(k))}
        items={[
          {
            key: "overview",
            label: "投行一页纸",
            children: (
              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                {analysis && analysis.red_flag_high_count > 0 && (
                  <RedFlagPanel
                    flags={analysis.red_flags}
                    highCount={analysis.red_flag_high_count}
                    mediumCount={analysis.red_flag_medium_count}
                    variant="banner"
                    onOpenFull={() => setTab("redflags")}
                  />
                )}
                {analysis && (
                  <IndustryKpiStrip
                    workbenchKey={analysis.industry_workbench_key}
                    workbenchName={analysis.industry_workbench_name}
                    kpis={analysis.industry_kpis}
                  />
                )}
                <Row gutter={[16, 16]}>
                  <Col xs={24} lg={16}>
                    <BlockBoundary title="历史行情" minHeight={482}>
                      <KlineChart
                        title="历史行情" queryKey={`stock-kline-${stock.symbol}`}
                        fetcher={(days, adjust) => fetchKlineBySymbol(stock.symbol, days, adjust)}
                        showAdjust eventMarkers={eventMarkers} focusRequest={focusRequest}
                      />
                    </BlockBoundary>
                  </Col>
                  <Col xs={24} lg={8}>
                    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                      <FundamentalCards
                        stock={stock} summary={summaryQuery.data}
                        summaryLoading={summaryQuery.isLoading} summaryError={summaryQuery.isError}
                        onRetrySummary={() => summaryQuery.refetch()}
                      />
                      <BlockBoundary title="股性事实行" minHeight={93}><CharacterFacts stats={character} /></BlockBoundary>
                      <BlockBoundary title="公司概况" minHeight={151}><CompanyProfile stock={stock} /></BlockBoundary>
                    </div>
                  </Col>
                </Row>
                <DdNineTileGrid stock={stock} analysis={analysis} onSelect={setTab} />
                <BlockBoundary title="相关数据">
                  <RelatedEvents events={stockEvents} kind={eventKind} onKindChange={setEventKind} onSelectDate={handleSelectDate} />
                </BlockBoundary>
              </div>
            ),
          },
          {
            key: "basic",
            label: "基本信息",
            children: <BasicProfileSection stock={stock} analysis={analysis} onSelect={setTab} />,
          },
          {
            key: "redflags",
            label: (
              <span>
                风险红线
                {rfAlertCount > 0 && (
                  <Badge
                    count={analysis?.red_flag_high_count || rfAlertCount}
                    size="small"
                    color={analysis?.red_flag_high_count ? colors.up : "#d97706"}
                    style={{ marginLeft: 6 }}
                  />
                )}
              </span>
            ),
            children: (
              <RedFlagPanel
                flags={analysis?.red_flags ?? []}
                highCount={analysis?.red_flag_high_count ?? 0}
                mediumCount={analysis?.red_flag_medium_count ?? 0}
                variant="full"
              />
            ),
          },
          {
            key: "financial",
            label: "财务",
            children: <FinancialDeepDive exchange={stock.exchange} symbol={stock.symbol} analysis={analysis} />,
          },
          {
            key: "valuation",
            label: "估值",
            children: (
              <ValuationCompsPanel
                exchange={stock.exchange}
                symbol={stock.symbol}
                stock={stock}
                analysis={analysis}
                rangeStats={range.stats}
              />
            ),
          },
          {
            key: "business",
            label: "商业模式",
            children: <BusinessModelSection analysis={analysis} />,
          },
          {
            key: "moat",
            label: "竞争力",
            children: <CompetitiveMoatSection stock={stock} analysis={analysis} />,
          },
          {
            key: "mgmt",
            label: "管理层",
            children: <ManagementSection stock={stock} analysis={analysis} />,
          },
          {
            key: "equity",
            label: "股东股权",
            children: <EquitySection stock={stock} analysis={analysis} />,
          },
          {
            key: "events",
            label: "事件驱动",
            children: (
              <EventsSection
                analysis={analysis}
                character={character}
                events={stockEvents}
                eventKind={eventKind}
                onEventKindChange={setEventKind}
                onSelectDate={handleSelectDate}
              />
            ),
          },
        ]}
      />
    </div>
  );
}
