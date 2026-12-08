import { Alert, Drawer, Empty, Space, Spin, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useQuery } from "@tanstack/react-query";
import { ChangeText, NumberText } from "@/shared/ui";
import { ApiError } from "@/shared/api/client";
import { fetchBoardStocks, type BoardStockRow } from "@/shared/api/market";

export interface BoardDrilldownTarget { code: string; name: string }

const COLUMNS: ColumnsType<BoardStockRow> = [
  { title: "代码", dataIndex: "symbol", width: 96, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
  { title: "名称", dataIndex: "name", render: (v: string | null) => v ?? "--" },
  { title: "涨跌幅", dataIndex: "pctChange", width: 100, render: (v: number | null) => <ChangeText value={v} /> },
  { title: "主力净额", dataIndex: "mainNetInflow", width: 120, render: (v: number | null) => <NumberText value={v} unit="cap" /> },
];

export function BoardDrilldownDrawer({ board, open, onClose }: {
  board: BoardDrilldownTarget | null; open: boolean; onClose: () => void;
}) {
  const code = board?.code ?? "";
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["market", "board-stocks", code],
    queryFn: () => fetchBoardStocks(code),
    enabled: open && code.length > 0,
    staleTime: 60_000,
  });
  const rows = data ?? [];
  const upstreamDown = error instanceof ApiError && error.status === 502;

  return (
    <Drawer
      title={board ? (
        <Space direction="vertical" size={0}>
          <Space size={8}><Typography.Text strong>{board.name}</Typography.Text><Tag>{board.code}</Tag></Space>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>成分股（主力净流入降序）</Typography.Text>
        </Space>
      ) : "板块成分股"}
      width={560} open={open} onClose={onClose}
    >
      {isLoading ? (
        <div style={{ display: "flex", justifyContent: "center", padding: 48 }}><Spin size="large" /></div>
      ) : isError ? (
        <Alert
          type="error" showIcon message="成分股数据不可用"
          description={upstreamDown
            ? "上游（东方财富）成分股数据不可用，请稍后重试。此处不展示空表，以免被误读为「该板块没有成分股」。"
            : "成分股数据加载失败，请稍后重试。"}
          action={<a onClick={() => void refetch()}>重试</a>}
        />
      ) : rows.length === 0 ? (
        <Empty description="该板块暂无成分股数据" />
      ) : (
        <Table<BoardStockRow> size="small" rowKey="symbol" columns={COLUMNS} dataSource={rows} pagination={{ pageSize: 20, showSizeChanger: false }} />
      )}
    </Drawer>
  );
}
