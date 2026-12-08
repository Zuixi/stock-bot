import { useEffect, useState } from "react";
import { Button, Table, Tooltip } from "antd";
import { StarFilled, StarOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import type { ColumnsType, TableProps } from "antd/es/table";
import { ChangeText, NumberText } from "@/shared/ui";
import { useWatchlist } from "@/features/watchlist/useWatchlist";
import { EXCHANGE_LABELS, type StockRecord } from "@/shared/types";

interface Props {
  data: StockRecord[];
  total?: number; current?: number; pageSize?: number; loading?: boolean;
  onChange?: TableProps<StockRecord>["onChange"];
  sortBy?: keyof StockRecord; sortOrder?: "ascend" | "descend";
  extraColumns?: ColumnsType<StockRecord>;
}

export function StockTable({ data, total, current, pageSize, loading, onChange, sortBy, sortOrder, extraColumns = [] }: Props) {
  const navigate = useNavigate();
  const { items, toggle } = useWatchlist();
  const [pg, setPg] = useState({ current: current ?? 1, pageSize: pageSize ?? 20 });

  useEffect(() => {
    if (current === undefined && pageSize === undefined) return;
    setPg((prev) => ({ current: current ?? prev.current, pageSize: pageSize ?? prev.pageSize }));
  }, [current, pageSize]);

  const totalCount = total ?? data.length;
  const isControlled = current !== undefined || pageSize !== undefined;

  useEffect(() => {
    if (isControlled) return;
    const maxPage = Math.max(1, Math.ceil(totalCount / Math.max(1, pg.pageSize)));
    if (pg.current > maxPage) setPg((prev) => ({ ...prev, current: maxPage }));
  }, [isControlled, pg.current, pg.pageSize, totalCount]);

  const curPage = current ?? pg.current;
  const curSize = pageSize ?? pg.pageSize;

  const handleTableChange: TableProps<StockRecord>["onChange"] = (pagination, filters, sorter, extra) => {
    const nextSize = Math.max(1, pagination.pageSize ?? curSize);
    const nextCur = nextSize !== curSize ? 1 : (pagination.current ?? curPage);
    if (!isControlled) setPg({ current: nextCur, pageSize: nextSize });
    onChange?.({ ...pagination, current: nextCur, pageSize: nextSize, total: totalCount }, filters, sorter, extra);
  };

  const numCol = (title: string, dataIndex: keyof StockRecord, width: number, render: (v: number | undefined) => JSX.Element) => ({
    title, dataIndex, width, sorter: true, align: "right" as const,
    sortOrder: sortBy === dataIndex ? sortOrder : undefined, render,
  });

  const columns: ColumnsType<StockRecord> = [
    { title: "代码", dataIndex: "symbol", width: 80, fixed: "left", render: (v: string) => <span style={{ fontFamily: "monospace" }}>{v}</span> },
    { title: "名称", dataIndex: "name", width: 100, fixed: "left", render: (v: string, r) => <a onClick={() => navigate(`/company/${r.symbol}`)}>{v}</a> },
    { title: "交易所", dataIndex: "exchange", width: 80, render: (v: string) => EXCHANGE_LABELS[v as keyof typeof EXCHANGE_LABELS] ?? v },
    { title: "行业", dataIndex: "industry", width: 90 },
    numCol("最新价", "latestPrice", 90, (v) => <NumberText value={v} />),
    numCol("涨跌幅", "changePercent", 90, (v) => <ChangeText value={v} />),
    numCol("成交额", "turnover", 100, (v) => <NumberText value={v} unit="cap" />),
    numCol("总市值", "marketCap", 100, (v) => <NumberText value={v} unit="cap" />),
    numCol("PE(TTM)", "pe", 80, (v) => <NumberText value={v} />),
    ...extraColumns,
    {
      title: "", key: "action", width: 48, fixed: "right",
      render: (_, r) => {
        const watched = items.includes(r.symbol);
        return (
          <Tooltip title={watched ? "取消自选" : "加入自选"}>
            <Button
              type="text" size="small"
              icon={watched ? <StarFilled style={{ color: "#faad14" }} /> : <StarOutlined />}
              onClick={(e) => { e.stopPropagation(); toggle(r.symbol); }}
            />
          </Tooltip>
        );
      },
    },
  ];

  return (
    <Table<StockRecord>
      columns={columns} dataSource={data} rowKey="symbol" size="small" loading={loading} scroll={{ x: 900 }}
      pagination={{ current: curPage, pageSize: curSize, total: totalCount, showSizeChanger: true, showTotal: (t) => `共 ${t} 条` }}
      onChange={handleTableChange}
      onRow={(r) => ({ style: { cursor: "pointer" }, onClick: () => navigate(`/company/${r.symbol}`) })}
    />
  );
}
