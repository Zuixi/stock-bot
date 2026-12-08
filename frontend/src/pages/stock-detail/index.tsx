import { useMemo, useRef, useState } from "react";
import { useParams, useNavigate, useSearchParams, Link } from "react-router-dom";
import { Typography, Result, Button, Divider, Row, Col, Spin, Breadcrumb, Tabs } from "antd";
import type { BreadcrumbProps } from "antd";
import { useQuery } from "@tanstack/react-query";
import {
  StockHeader, StockTagRow, FundamentalCards, RelatedEvents,
  FinancialTab, ValuationTab, CompanyProfile, CharacterFacts,
} from "@/features/stock-detail/components";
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
import type { StockRecord } from "@/shared/types";

type TabKey = "overview" | "valuation" | "financial";
const normalizeTab = (raw: string | null): TabKey => (raw === "valuation" || raw === "financial" ? raw : "overview");

function buildBreadcrumbItems(stock: StockRecord): BreadcrumbProps["items"] {
  const chain = stock.swChain ?? [];
  const [l1, l2, l3] = [1, 2, 3].map((lvl) => chain.find((n) => n.level === lvl));
  const items: BreadcrumbProps["items"] = [{ title: <Link to="/market">市场</Link> }];
  if (l1) {
    items.push({ title: <Link to={`/market/industry/${l1.code}`}>{l1.name}</Link> });
    if (l2) {
      const l2Route = `/market/industry/${l1.code}/${l2.code}`;
      items.push({ title: <Link to={l2Route}>{l2.name}</Link> });
      if (l3) items.push({ title: <Link to={l2Route}>{l3.name}</Link> });
    }
  } else {
    items.push({ title: <Link to="/market/industry/OTHER">其他</Link> });
  }
  items.push({ title: stock.name });
  return items;
}

export default function StockDetailPage() {
  const { symbol } = useParams<{ symbol: string }>();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = normalizeTab(searchParams.get("tab"));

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

  const [eventKind, setEventKind] = useState<EventTab>("announcements");
  const stockEvents = useStockEvents(normalizedSymbol, tab === "overview" ? eventKind : null);
  const dates = useKlineDates(normalizedSymbol);
  const { colors } = useTheme();
  const markerPalette = useMemo(() => eventMarkerPalette(colors), [colors]);
  const eventMarkers = useMemo(() => toEventMarkers(stockEvents.events, dates, markerPalette), [stockEvents.events, dates, markerPalette]);

  const [focusRequest, setFocusRequest] = useState<KlineFocusRequest | undefined>();
  const focusNonce = useRef(0);
  const handleSelectDate = (date: string) => {
    const index = indexOfDate(dates, date);
    if (index >= 0) setFocusRequest({ index, nonce: ++focusNonce.current });
  };

  if (isLoading) return <div style={{ display: "flex", justifyContent: "center", padding: "64px 0" }}><Spin size="large" /></div>;
  if (isError) {
    return (
      <Result
        status="error" title="加载失败" subTitle={error instanceof Error ? error.message : "获取个股数据失败"}
        extra={[
          <Button key="retry" type="primary" onClick={() => refetch()}>重试</Button>,
          <Button key="back" onClick={() => navigate("/market")}>返回市场</Button>,
        ]}
      />
    );
  }
  if (!stock) {
    return (
      <Result
        status="404" title="未找到该股票" subTitle={`代码 ${symbol ?? ""} 不存在或暂无数据`}
        extra={<Button type="primary" onClick={() => navigate("/market")}>返回市场</Button>}
      />
    );
  }

  return (
    <div>
      <Breadcrumb style={{ marginBottom: 8 }} items={buildBreadcrumbItems(stock)} />
      <StockHeader stock={stock} range={range} percentile={percentile} />
      <div style={{ marginTop: 8 }}><StockTagRow exchange={stock.exchange} symbol={stock.symbol} /></div>
      <Divider style={{ margin: "16px 0" }} />

      <Tabs
        activeKey={tab}
        onChange={(k) => setSearchParams({ tab: normalizeTab(k) }, { replace: true })}
        items={[
          {
            key: "overview", label: "概览",
            children: (
              <>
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
                <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
                  <Col span={24}>
                    <BlockBoundary title="相关数据">
                      <RelatedEvents events={stockEvents} kind={eventKind} onKindChange={setEventKind} onSelectDate={handleSelectDate} />
                    </BlockBoundary>
                  </Col>
                </Row>
              </>
            ),
          },
          { key: "valuation", label: "估值", children: <ValuationTab exchange={stock.exchange} symbol={stock.symbol} /> },
          { key: "financial", label: "财务", children: <FinancialTab exchange={stock.exchange} symbol={stock.symbol} /> },
        ]}
      />

      <Divider style={{ margin: "16px 0" }} />
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        本页数据仅供参考，不构成投资建议。数据来源可能存在延迟，请以交易所实时数据为准。
      </Typography.Text>
    </div>
  );
}
