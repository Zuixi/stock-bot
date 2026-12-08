import { Alert, Button, Card, Segmented, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useRef, useState } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import type { AnnouncementItem, BlockTradeItem, DragonTigerItem, RepurchaseItem, ShareFloatItem } from "@/shared/api/marketData";
import { useTheme } from "@/app/theme-context";
import { fmtSignedYi, fmtWanGu, fmtWanYi, fmtYi, fmtYiGu } from "@/features/market/components/format";
import { UnfilteredResultError, type EventTab, type StockEventsResult } from "../hooks/useStockEvents";

const KIND_OPTIONS: { label: string; value: EventTab }[] = [
  { label: "公告", value: "announcements" }, { label: "龙虎榜", value: "dragon-tiger" },
  { label: "大宗", value: "block-trades" }, { label: "解禁", value: "share-floats" }, { label: "回购", value: "repurchases" },
];

const numCell = (v: string) => <span className="num">{v}</span>;
const mutedCell = (v?: string | null) => <Typography.Text type="secondary" style={{ fontSize: 12 }}>{v ?? "—"}</Typography.Text>;

function EventsTable<T extends object>({ query, emptyText, columns, rowKey, dateOf, onSelectDate }: {
  query: UseQueryResult<T[]>; emptyText: string; columns: ColumnsType<T>;
  rowKey: string | ((r: T) => string); dateOf?: (r: T) => string; onSelectDate?: (date: string) => void;
}) {
  const [retrying, setRetrying] = useState(false);
  const lastErrorRef = useRef<unknown>(null);
  if (query.isError) lastErrorRef.current = query.error;

  const handleRetry = async () => {
    setRetrying(true);
    try { await query.refetch(); } finally { setRetrying(false); }
  };

  if (query.isError || retrying) {
    const unfiltered = (query.error ?? lastErrorRef.current) instanceof UnfilteredResultError;
    return (
      <div data-testid="related-events-error">
        <Alert
          type="error" showIcon
          message={unfiltered ? "返回结果未按本股过滤" : "加载失败"}
          description={unfiltered ? "接口返回了数据，但里面没有本股记录；这不等于本股没上榜。请重试。" : "本次请求未能完成，不代表没有记录。请重试。"}
          action={<Button size="small" loading={retrying} disabled={retrying} data-testid="related-events-retry" onClick={() => void handleRetry()}>重试</Button>}
        />
      </div>
    );
  }
  return (
    <Table<T>
      rowKey={rowKey} size="small" loading={query.isLoading} pagination={false}
      dataSource={query.data ?? []} columns={columns} locale={{ emptyText }}
      onRow={dateOf && onSelectDate ? (r) => ({ onClick: () => onSelectDate(dateOf(r)), style: { cursor: "pointer" } }) : undefined}
    />
  );
}

export interface RelatedEventsProps {
  events: StockEventsResult;
  kind: EventTab;
  onKindChange: (kind: EventTab) => void;
  onSelectDate?: (date: string) => void;
}

export function RelatedEvents({ events, kind, onKindChange, onSelectDate }: RelatedEventsProps) {
  const { colors } = useTheme();
  const { announcement: ann, dragon, block, floats, repo } = events;

  const tables: Record<EventTab, React.ReactNode> = {
    announcements: (
      <EventsTable<AnnouncementItem>
        query={ann} rowKey="announcementId" emptyText="暂无相关公告" dateOf={(r) => r.announceTime.slice(0, 10)} onSelectDate={onSelectDate}
        columns={[
          { title: "时间", dataIndex: "announceTime", width: 130, render: (v: string) => numCell(v.slice(0, 16).replace("T", " ")) },
          { title: "标题", dataIndex: "title", ellipsis: true, render: (_, r) => <a href={r.pdfUrl ?? undefined} target="_blank" rel="noreferrer">{r.title}</a> },
        ]}
      />
    ),
    "dragon-tiger": (
      <EventsTable<DragonTigerItem>
        query={dragon} rowKey={(r) => `${r.tradeDate}-${r.reason}`} emptyText="暂无上榜记录" dateOf={(r) => r.tradeDate} onSelectDate={onSelectDate}
        columns={[
          { title: "日期", dataIndex: "tradeDate", width: 100, render: numCell },
          { title: "净买额", dataIndex: "netAmount", width: 100, align: "right", render: (_, r) => <span className="num" style={{ color: (r.netAmount ?? 0) > 0 ? colors.up : colors.down }}>{fmtSignedYi(r.netAmount)}</span> },
          { title: "上榜原因", dataIndex: "reason", ellipsis: true, render: (_, r) => mutedCell(r.reason) },
        ]}
      />
    ),
    "block-trades": (
      <EventsTable<BlockTradeItem>
        query={block} rowKey={(r) => `${r.tradeDate}-${r.buyer}-${r.price}-${r.volume}`} emptyText="暂无大宗交易记录" dateOf={(r) => r.tradeDate} onSelectDate={onSelectDate}
        columns={[
          { title: "日期", dataIndex: "tradeDate", width: 100, render: numCell },
          { title: "成交价", dataIndex: "price", width: 80, align: "right", render: (v) => numCell(v?.toFixed(2) ?? "—") },
          { title: "成交量", dataIndex: "volume", width: 90, align: "right", render: (v) => fmtWanGu(v) },
          { title: "成交额", dataIndex: "amount", width: 90, align: "right", render: (v) => fmtWanYi(v) },
          { title: "买方", dataIndex: "buyer", ellipsis: true, render: mutedCell },
        ]}
      />
    ),
    "share-floats": (
      <EventsTable<ShareFloatItem>
        query={floats} rowKey={(r) => `${r.floatDate}-${r.shareType}-${r.holderName}`} emptyText="暂无解禁记录" dateOf={(r) => r.floatDate} onSelectDate={onSelectDate}
        columns={[
          { title: "解禁日", dataIndex: "floatDate", width: 100, render: numCell },
          { title: "数量", dataIndex: "floatShare", width: 90, align: "right", render: (v) => fmtYiGu(v) },
          { title: "占比", dataIndex: "floatRatio", width: 70, align: "right", render: (v) => (v == null ? "—" : `${v.toFixed(2)}%`) },
          { title: "类型", dataIndex: "shareType", ellipsis: true, render: mutedCell },
        ]}
      />
    ),
    repurchases: (
      <EventsTable<RepurchaseItem>
        query={repo} rowKey={(r) => `${r.annDate}-${r.proc}`} emptyText="暂无回购记录" dateOf={(r) => r.annDate} onSelectDate={onSelectDate}
        columns={[
          { title: "公告日", dataIndex: "annDate", width: 100, render: numCell },
          { title: "进度", dataIndex: "proc", width: 70, render: (v: string) => <Typography.Text>{v}</Typography.Text> },
          { title: "回购金额", dataIndex: "amount", width: 100, align: "right", render: (v) => fmtYi(v) },
        ]}
      />
    ),
  };

  return (
    <Card title="相关数据" size="small" extra={<Segmented size="small" value={kind} onChange={(v) => onKindChange(v as EventTab)} options={KIND_OPTIONS} />}>
      {tables[kind]}
      <Typography.Text type="secondary" style={{ fontSize: 11, display: "block", marginTop: 4 }}>
        龙虎榜按本股代码查询，最多展示最近 50 条。点击任一行可在日K上定位到该日期（周K/月K
        暂不支持）；K 线上的事件气泡只包含已展开过的类型——没有气泡不代表没有事件。
      </Typography.Text>
    </Card>
  );
}
