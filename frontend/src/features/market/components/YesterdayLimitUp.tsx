import { Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { ChangeText } from "@/shared/ui";
import { formatCnDate } from "@/shared/ui/date";
import type { YesterdayLimitUp, YesterdayLimitUpItem } from "@/shared/api/limitUp";

const statusTag = (item: YesterdayLimitUpItem) =>
  item.suspended ? <Tag>停牌</Tag> : item.isLu ? <Tag color="red">晋级</Tag> : item.broken ? <Tag color="orange">炸板</Tag> : <Tag>震荡</Tag>;

const COLUMNS: ColumnsType<YesterdayLimitUpItem> = [
  { title: "代码", dataIndex: "symbol", width: 84, render: (_, r) => <span className="num">{r.symbol}</span> },
  { title: "名称", dataIndex: "name", width: 90 },
  { title: "细分行业", dataIndex: "swL3Name", ellipsis: true, render: (_, r) => r.swL3Name ?? "--" },
  { title: "昨日连板", dataIndex: "prevStreak", align: "right", width: 84, render: (_, r) => `${r.prevStreak}板` },
  { title: "今日今开溢价", dataIndex: "todayOpenPremium", align: "right", width: 110, render: (_, r) => <ChangeText value={r.todayOpenPremium} /> },
  { title: "今日涨幅", dataIndex: "todayPct", align: "right", width: 90, render: (_, r) => <ChangeText value={r.todayPct} /> },
  { title: "状态", key: "status", width: 72, render: (_, r) => statusTag(r) },
];

export function YesterdayLimitUp({ data, degraded = false }: { data: YesterdayLimitUp | null | undefined; degraded?: boolean }) {
  if (degraded) {
    return (
      <Typography.Text type="secondary" style={{ display: "block", padding: "24px 0", textAlign: "center" }}>
        数据不完整，暂不展示昨日表现
      </Typography.Text>
    );
  }
  return (
    <div>
      {data?.asOf && data?.asOfPrev ? (
        <div style={{ fontSize: 12, color: "var(--text-secondary)", marginBottom: 8 }}>
          统计 {formatCnDate(data.asOfPrev)} 涨停股在 {formatCnDate(data.asOf)} 的表现 · 行情 T+1 回补，当日表现次日生成
        </div>
      ) : null}
      <Table<YesterdayLimitUpItem>
        rowKey="symbol" size="small" columns={COLUMNS} dataSource={data?.items ?? []}
        pagination={{ pageSize: 10, size: "small", hideOnSinglePage: true, showSizeChanger: false }}
        scroll={{ x: 700 }} locale={{ emptyText: "无昨日涨停样本" }}
      />
    </div>
  );
}
