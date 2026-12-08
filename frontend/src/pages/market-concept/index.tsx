import { useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Alert, Breadcrumb, Card, Col, Empty, Row, Space, Spin, Statistic, Tag, Typography } from "antd";
import type { ColumnsType, TableProps } from "antd/es/table";
import { useQuery } from "@tanstack/react-query";
import { ChangeText, DegradedNotice, SectionCard, formatCnDate } from "@/shared/ui";
import { LimitUpLadder } from "@/features/market/components";
import { BoardTrendCard } from "@/features/market/components/BoardTrendCard";
import { StockTable } from "@/features/market/components/StockTable";
import { ApiError } from "@/shared/api/client";
import { fetchConceptDetail, fetchConceptStocks, type Echelon } from "@/shared/api/concept";
import type { LadderStock } from "@/shared/api/limitUp";
import type { StockRecord } from "@/shared/types";

const CONCEPT_LIST_PATH = "/market/hot-sectors/concept";
const retryExcept4xx = (count: number, err: unknown) =>
  !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 3;

const toLadderEchelons = (echelons: Echelon[]): Array<{ streak: number; label: string; stocks: LadderStock[] }> =>
  echelons.map((e) => ({
    streak: e.streak, label: e.label,
    stocks: e.stocks.map((s) => ({
      symbol: s.symbol, name: s.name, streak: s.streak, daysSpan: s.days_span, boardsInWindow: s.boards_in_window,
      missingDays: s.missing_days, swL1Name: null, swL3Name: null,
      sealTime: s.seal_time ?? null, sealFund: s.seal_fund ?? null, breakCount: s.break_count ?? null,
    })),
  }));

type SortState = { sortBy?: keyof StockRecord; sortOrder?: "asc" | "desc" };

const KpiTile = ({ title, children, note }: { title: string; children: ReactNode; note?: string }) => (
  <Col xs={12} md={6}>
    <Card size="small" style={{ height: "100%" }}>
      <Statistic title={title} valueRender={() => children} />
      {note && <Typography.Text type="secondary" style={{ fontSize: 12 }}>{note}</Typography.Text>}
    </Card>
  </Col>
);

export default function ConceptBoardPage() {
  const navigate = useNavigate();
  const { boardCode = "" } = useParams();
  const [sort, setSort] = useState<SortState>({ sortBy: "changePercent", sortOrder: "desc" });

  const detail = useQuery({ queryKey: ["concept-detail", boardCode], queryFn: () => fetchConceptDetail(boardCode), staleTime: 60_000, retry: retryExcept4xx });
  const stocks = useQuery({ queryKey: ["concept-stocks", boardCode], queryFn: () => fetchConceptStocks(boardCode), enabled: Boolean(detail.data), staleTime: 60_000 });

  const data = detail.data;
  const board = data?.board;
  const kpis = data?.kpis;
  const ladderEchelons = useMemo(() => toLadderEchelons(data?.echelons ?? []), [data?.echelons]);

  const onTableChange: TableProps<StockRecord>["onChange"] = (_p, _f, sorter) => {
    if (!Array.isArray(sorter) && sorter.field) {
      setSort({ sortBy: sorter.field as keyof StockRecord, sortOrder: sorter.order === "ascend" ? "asc" : "desc" });
    }
  };

  const displayStocks = useMemo(() => {
    const list = stocks.data ?? [];
    if (!sort.sortBy) return list;
    const key = sort.sortBy, dir = sort.sortOrder === "asc" ? 1 : -1;
    return [...list].sort((a, b) => {
      const av = a[key] as number | undefined, bv = b[key] as number | undefined;
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      return av === bv ? 0 : av > bv ? dir : -dir;
    });
  }, [stocks.data, sort]);

  const extraColumns: ColumnsType<StockRecord> = useMemo(() => {
    const map = new Map<string, number>();
    for (const e of data?.echelons ?? []) for (const s of e.stocks) map.set(s.symbol, s.streak);
    return [{ title: "连板", key: "streak", width: 72, align: "right" as const, render: (_: unknown, r: StockRecord) => map.has(r.symbol) ? `${map.get(r.symbol)}板` : "--" }];
  }, [data?.echelons]);

  const pricedCount = board ? board.up_count + board.flat_count + board.down_count : 0;
  const upRatio = board && pricedCount > 0 ? (board.up_count / pricedCount) * 100 : null;
  const inflowYi = board?.main_net_inflow != null ? board.main_net_inflow / 1e8 : null;
  const notFound = detail.error instanceof ApiError && detail.error.status === 404;

  return (
    <div data-testid="concept-board">
      <Space direction="vertical" size={16} style={{ width: "100%" }}>
        <Breadcrumb items={[
          { title: <a onClick={() => navigate("/market")}>市场</a> },
          { title: <a onClick={() => navigate(CONCEPT_LIST_PATH)}>A股热门板块</a> },
          { title: board?.board_name ?? boardCode },
        ]} />

        {detail.isLoading && <Card size="small"><div style={{ display: "flex", justifyContent: "center", padding: 24 }}><Spin /></div></Card>}
        {notFound && <Card size="small"><Empty description="未找到该概念板块"><Link to={CONCEPT_LIST_PATH}>返回概念板块列表</Link></Empty></Card>}
        {detail.isError && !notFound && <Alert type="error" showIcon message="概念板块数据加载失败" description={detail.error instanceof Error ? detail.error.message : undefined} />}

        {board && data && (
          <SectionCard title={board.board_name} asof={data.as_of}>
            <Space direction="vertical" size={8} style={{ width: "100%" }}>
              {data.degraded_reason && <DegradedNotice reason={data.degraded_reason} />}
              {data.unresolved_count > 0 && (
                <Alert type="warning" showIcon data-testid="concept-unresolved" message={`另有 ${data.unresolved_count} 只成分股未收录（名录待刷新），未参与涨跌统计`} />
              )}
              <Space size={12} wrap align="center">
                <Tag>{board.board_code}</Tag>
                <ChangeText value={board.avg_pct} style={{ fontSize: 16, fontWeight: 600 }} />
                <Typography.Text type="secondary">上涨 {board.up_count} · 平盘 {board.flat_count} · 下跌 {board.down_count} · 成分 {board.member_count}</Typography.Text>
              </Space>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                成分截至 {data.membership_as_of ? formatCnDate(data.membership_as_of) : "--"}·涨跌按本地聚合（n={pricedCount} 有行情家数）
              </Typography.Text>
            </Space>
          </SectionCard>
        )}

        {board && (
          <Row gutter={[16, 16]}>
            <KpiTile title="板内涨停" note="口径同连板梯队">
              {kpis ? <span>{kpis.zt_count}<span style={{ fontSize: 14, marginLeft: 4 }}>家</span></span> : <span>--</span>}
            </KpiTile>
            <KpiTile title="最高板" note={`龙头 ${kpis?.leader_name ?? "--"}`}><span>{kpis ? `${kpis.max_streak}连板` : "--"}</span></KpiTile>
            <KpiTile title="主力净流入" note="板块快照；缺行显示 --"><span>{inflowYi == null ? "--" : `${inflowYi.toFixed(2)} 亿`}</span></KpiTile>
            <KpiTile title="今日上涨占比" note={`n=${pricedCount} 有行情家数`}><span>{upRatio == null ? "--" : `${upRatio.toFixed(1)}%`}</span></KpiTile>
          </Row>
        )}

        {board && <BoardTrendCard boardCode={boardCode} />}

        {data && (
          <SectionCard title="板内连板梯队" asof={data.as_of}>
            {ladderEchelons.length === 0 && !data.degraded_reason
              ? <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="今日板内无涨停" />
              : <LimitUpLadder echelons={ladderEchelons} degraded={Boolean(data.degraded_reason)} />}
          </SectionCard>
        )}

        {board && data && (
          <SectionCard title="成分股" asof={data.as_of}>
            {stocks.isError && <Alert type="error" showIcon message="成分列表加载失败" description={stocks.error instanceof Error ? stocks.error.message : undefined} />}
            <StockTable data={displayStocks} loading={stocks.isLoading} onChange={onTableChange} sortBy={sort.sortBy} sortOrder={sort.sortOrder === "asc" ? "ascend" : "descend"} extraColumns={extraColumns} />
          </SectionCard>
        )}
      </Space>
    </div>
  );
}
