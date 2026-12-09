import { useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Breadcrumb, Card, Input, Segmented, Space, Table, Tag, Typography } from "antd";
import { SearchOutlined } from "@ant-design/icons";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { ColumnsType, TableProps } from "antd/es/table";
import { ChangeText, DEGRADED_REASON_TEXT, NumberText, formatCnDate } from "@/shared/ui";
import { fetchHotBoards, type HotBoardCategory, type HotBoardItem } from "@/shared/api/market";
import { hotBoardDegradedText } from "@/shared/api/marketEnvelope";
import { fetchConceptList, type ConceptBoardItem } from "@/shared/api/concept";
import { useMarketPolling } from "@/features/market/hooks/useMarketPolling";
import { BoardDrilldownDrawer, type BoardDrilldownTarget } from "@/features/market/components/BoardDrilldownDrawer";

const CATEGORIES: { key: HotBoardCategory; label: string }[] = [
  { key: "industry", label: "行业板块" },
  { key: "concept", label: "概念板块" },
  { key: "region", label: "地域板块" },
];

type HotBoardRow = Omit<HotBoardItem, "changePercent"> & { changePercent: number | null };
type SortState = { sortBy?: keyof HotBoardRow; sortOrder?: "asc" | "desc" };

const conceptItemToRow = (item: ConceptBoardItem): HotBoardRow => ({
  id: `concept-${item.board_code}`, name: item.board_name, code: item.board_code,
  changePercent: item.avg_pct, upCount: item.up_count, flatCount: item.flat_count, downCount: item.down_count,
  leaders: item.leaders.flatMap((l) => l.change_percent == null ? [] : [{ symbol: l.symbol, name: l.name, changePercent: l.change_percent }]),
  mainNetInflow: item.main_net_inflow, mainNetRatio: item.main_net_ratio, amount: null,
});

const COLUMNS: ColumnsType<HotBoardRow> = [
  {
    title: "板块名称", key: "name", width: 220,
    render: (_, r) => (
      <Space direction="vertical" size={0}>
        <Typography.Text strong>{r.name}</Typography.Text>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>{r.code || "--"}</Typography.Text>
      </Space>
    ),
  },
  { title: "板块涨跌幅", dataIndex: "changePercent", width: 120, sorter: true, render: (v: number | null) => <ChangeText value={v} /> },
  { title: "成交额", dataIndex: "amount", key: "amount", width: 130, sorter: true, render: (v: number | null | undefined) => <NumberText value={v} unit="cap" /> },
  { title: "主力净额", dataIndex: "mainNetInflow", width: 130, sorter: true, render: (v: number | null | undefined) => <NumberText value={v} unit="cap" /> },
  { title: "上涨家数", dataIndex: "upCount", width: 100, sorter: true },
  { title: "平盘家数", dataIndex: "flatCount", width: 100, sorter: true },
  { title: "下跌家数", dataIndex: "downCount", width: 100, sorter: true },
  {
    title: "领涨股", key: "leaders",
    render: (_, r) => (
      <Space wrap>
        {(r.leaders ?? []).map((s) => (
          <Tag key={s.symbol} color={s.changePercent >= 0 ? "red" : "green"}>
            {s.name} {s.changePercent > 0 ? "+" : ""}{s.changePercent.toFixed(2)}%
          </Tag>
        ))}
      </Space>
    ),
  },
];

export default function MarketHotSectorsPage() {
  const navigate = useNavigate();
  const { category = "industry" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeCategory: HotBoardCategory = CATEGORIES.some((c) => c.key === category) ? (category as HotBoardCategory) : "industry";
  const isConcept = activeCategory === "concept";
  const [sort, setSort] = useState<SortState>({ sortBy: "changePercent", sortOrder: "desc" });
  const [keyword, setKeyword] = useState("");
  const [boardTarget, setBoardTarget] = useState<BoardDrilldownTarget | null>(null);

  const { refetchInterval } = useMarketPolling();
  const { data: boardEnvelope, isFetching: boardFetching } = useQuery({
    queryKey: ["market", "hot-boards", activeCategory],
    queryFn: () => fetchHotBoards(activeCategory),
    enabled: !isConcept,
    placeholderData: keepPreviousData,
    refetchInterval,
  });
  const { data: conceptEnvelope, isFetching: conceptFetching, isError: conceptIsError } = useQuery({
    queryKey: ["market", "concepts", "list"],
    queryFn: () => fetchConceptList(),
    enabled: isConcept,
    placeholderData: keepPreviousData,
    refetchInterval: 300_000,
  });

  const conceptRows = useMemo(() => (conceptEnvelope?.items ?? []).map(conceptItemToRow), [conceptEnvelope]);
  const boardRows: HotBoardRow[] = isConcept ? conceptRows : (boardEnvelope?.items ?? []);
  const selectedBoardCode = searchParams.get("board");
  const degradedText = isConcept
    ? conceptIsError ? "概念数据加载失败，稍后重试" : conceptEnvelope?.degraded_reason ? (DEGRADED_REASON_TEXT[conceptEnvelope.degraded_reason] ?? conceptEnvelope.degraded_reason) : null
    : boardEnvelope ? hotBoardDegradedText(boardEnvelope.source, boardEnvelope.degradedReason) : null;

  const rows = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    const filtered = q ? boardRows.filter((i) => i.name.toLowerCase().includes(q) || i.code.toLowerCase().includes(q)) : boardRows;
    if (!sort.sortBy) return filtered;
    const dir = sort.sortOrder === "asc" ? 1 : -1;
    const missing = dir < 0 ? -Infinity : Infinity;
    const key = sort.sortBy;
    return [...filtered].sort((a, b) => {
      const av = a[key] ?? missing, bv = b[key] ?? missing;
      return av > bv ? dir : av < bv ? -dir : 0;
    });
  }, [boardRows, keyword, sort]);

  const onTableChange: TableProps<HotBoardRow>["onChange"] = (_p, _f, sorter) => {
    if (!Array.isArray(sorter) && sorter.field) {
      setSort({ sortBy: sorter.field as keyof HotBoardRow, sortOrder: sorter.order === "ascend" ? "asc" : "desc" });
    }
  };

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Breadcrumb items={[
        { title: <a onClick={() => navigate("/market")}>市场</a> },
        { title: "板块中心" },
        { title: CATEGORIES.find((c) => c.key === activeCategory)?.label ?? "板块中心" },
      ]} />

      <Card title="板块中心" size="small" extra={<Typography.Text type="secondary">点击行可查看该板块成分股</Typography.Text>}>
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <Segmented
            block value={activeCategory}
            options={CATEGORIES.map((c) => ({ label: c.label, value: c.key }))}
            onChange={(v) => navigate(`/market/hot-sectors/${v as HotBoardCategory}${selectedBoardCode ? `?board=${selectedBoardCode}` : ""}`)}
          />
          {degradedText && <Tag color="warning" style={{ margin: 0 }}>{degradedText}</Tag>}
          {isConcept && conceptEnvelope && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              按本地成分聚合 · 行情截至 {conceptEnvelope.as_of ? formatCnDate(conceptEnvelope.as_of) : "--"} · 成分快照 {conceptEnvelope.membership_as_of ? formatCnDate(conceptEnvelope.membership_as_of) : "--"}（全库）
            </Typography.Text>
          )}
          <Input allowClear prefix={<SearchOutlined />} placeholder="搜索板块名称或代码" value={keyword} onChange={(e) => setKeyword(e.target.value)} style={{ maxWidth: 320 }} />
          <Table<HotBoardRow>
            size="small" rowKey="id"
            loading={isConcept ? conceptFetching : boardFetching}
            columns={isConcept ? COLUMNS.filter((c) => c.key !== "amount") : COLUMNS}
            dataSource={rows}
            pagination={{ pageSize: 10, showSizeChanger: false, total: keyword.trim() || !conceptEnvelope?.items.length ? rows.length : conceptEnvelope.total }}
            onChange={onTableChange}
            rowClassName={(r) => (selectedBoardCode && selectedBoardCode === r.code ? "ant-table-row-selected" : "")}
            onRow={(r) => ({
              style: { cursor: r.code ? "pointer" : "default" },
              onClick: () => {
                if (!r.code) return;
                if (isConcept) { navigate(`/market/concept/${r.code}`); return; }
                setBoardTarget({ code: r.code, name: r.name });
                setSearchParams({ board: r.code });
              },
            })}
            scroll={{ x: 1100 }}
          />
        </Space>
      </Card>
      <BoardDrilldownDrawer board={boardTarget} open={boardTarget !== null} onClose={() => setBoardTarget(null)} />
    </Space>
  );
}
