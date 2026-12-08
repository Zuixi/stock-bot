import { Card, Table, Tabs, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  fetchBlockTrades, fetchDragonTiger, fetchRepurchases, fetchShareFloats,
  type BlockTradeItem, type DragonTigerItem, type RepurchaseItem, type ShareFloatItem,
} from "@/shared/api/marketData";
import {
  ChangeText, DeltaAbsText, INSTRUMENT_COL_WIDTH, InstrumentIdentity, NumberText,
  TRIPLET_COLUMNS_WIDTH, TRIPLET_LABEL, TRIPLET_WIDTH,
} from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import { useMarketPolling } from "../hooks/useMarketPolling";
import { fmtFixed, fmtSignedYi, fmtWanGu, fmtWanYi, fmtYi, fmtYiGu } from "./format";
import { AnnouncementFeed } from "./dataFace/AnnouncementFeed";

const PROC_COLOR: Record<string, string> = { 实施: "blue", 完成: "green" };
const ID_W = INSTRUMENT_COL_WIDTH.identity, EX_W = INSTRUMENT_COL_WIDTH.extra;

function DataFaceTable<T extends { symbol: string }>({ queryKey, queryFn, rowKey, columns, minWidth, emptyText }: {
  queryKey: string; queryFn: () => Promise<T[]>; rowKey: (r: T) => string;
  columns: ColumnsType<T>; minWidth: number; emptyText: string;
}) {
  const navigate = useNavigate();
  const { refetchInterval } = useMarketPolling();
  const { data = [], isLoading } = useQuery({
    queryKey: ["market", queryKey], queryFn, staleTime: 5 * 60_000, refetchInterval,
  });
  return (
    <Table<T>
      rowKey={rowKey} size="small" tableLayout="fixed" loading={isLoading}
      columns={columns} dataSource={data} pagination={false} scroll={{ x: minWidth, y: 320 }}
      locale={{ emptyText }}
      onRow={(r) => ({ onClick: () => navigate(`/company/${r.symbol}`), style: { cursor: "pointer" } })}
    />
  );
}

const idCol = <T extends { symbol: string; name?: string | null }>(withWidth = true) => ({
  className: "inst-cell--identity", title: "名称", dataIndex: "name",
  ...(withWidth ? { width: ID_W } : {}),
  render: (_: unknown, r: T) => <InstrumentIdentity symbol={r.symbol} name={r.name ?? "—"} />,
});

function DragonTigerPane() {
  const { colors } = useTheme();
  const columns: ColumnsType<DragonTigerItem> = [
    idCol(),
    { className: "inst-cell--triplet", title: TRIPLET_LABEL.price, dataIndex: "close", width: TRIPLET_WIDTH.price, align: "right", render: (_, r) => <NumberText value={r.close} /> },
    { className: "inst-cell--triplet", title: TRIPLET_LABEL.change, dataIndex: "change", width: TRIPLET_WIDTH.change, align: "right", render: () => <DeltaAbsText value={undefined} /> },
    { className: "inst-cell--triplet", title: TRIPLET_LABEL.pct, dataIndex: "pctChange", width: TRIPLET_WIDTH.pct, align: "right", render: (_, r) => <ChangeText value={r.pctChange} /> },
    {
      title: "龙虎榜净买额", dataIndex: "netAmount", width: 110, align: "right",
      render: (_, r) => (
        <span className="num" style={{ fontWeight: 600, color: (r.netAmount ?? 0) > 0 ? colors.up : (r.netAmount ?? 0) < 0 ? colors.down : colors.flat }}>
          {fmtSignedYi(r.netAmount)}
        </span>
      ),
    },
    { title: "上榜原因", dataIndex: "reason", ellipsis: true, render: (_, r) => <Typography.Text type="secondary" style={{ fontSize: 12 }}>{r.reason}</Typography.Text> },
  ];
  return (
    <DataFaceTable<DragonTigerItem>
      queryKey="dragon-tiger" queryFn={() => fetchDragonTiger(15)} rowKey={(r) => `${r.tsCode}-${r.reason}`}
      columns={columns} minWidth={ID_W + TRIPLET_COLUMNS_WIDTH + 110 + 180} emptyText="暂无龙虎榜数据（盘后自动更新）"
    />
  );
}

const BLOCK_COLS: ColumnsType<BlockTradeItem> = [
  idCol(),
  { title: "成交价", dataIndex: "price", width: TRIPLET_WIDTH.price, align: "right", render: (_, r) => <NumberText value={r.price} /> },
  { title: "成交量", dataIndex: "volume", width: EX_W, align: "right", render: (_, r) => <span className="num">{fmtWanGu(r.volume)}</span> },
  { title: "成交额", dataIndex: "amount", width: EX_W, align: "right", render: (_, r) => <span className="num" style={{ fontWeight: 600 }}>{fmtWanYi(r.amount)}</span> },
  { title: "买方营业部", dataIndex: "buyer", className: "inst-cell--flex", ellipsis: true, render: (_, r) => <Typography.Text type="secondary" style={{ fontSize: 12 }}>{r.buyer ?? "—"}</Typography.Text> },
  { title: "卖方营业部", dataIndex: "seller", className: "inst-cell--flex", ellipsis: true, render: (_, r) => <Typography.Text type="secondary" style={{ fontSize: 12 }}>{r.seller ?? "—"}</Typography.Text> },
];

const FLOAT_COLS: ColumnsType<ShareFloatItem> = [
  { title: "解禁日", dataIndex: "floatDate", width: 100, render: (_, r) => <span className="num">{r.floatDate}</span> },
  idCol(),
  { title: "解禁数量", dataIndex: "floatShare", width: EX_W, align: "right", render: (_, r) => <span className="num">{fmtYiGu(r.floatShare)}</span> },
  { title: "占总股本", dataIndex: "floatRatio", width: TRIPLET_WIDTH.pct, align: "right", render: (_, r) => <span className="num">{fmtFixed(r.floatRatio, 2, "%")}</span> },
  { title: "类型", dataIndex: "shareType", className: "inst-cell--flex", ellipsis: true, render: (_, r) => r.shareType ?? "—" },
];

const REPURCHASE_COLS: ColumnsType<RepurchaseItem> = [
  { title: "公告日", dataIndex: "annDate", width: 100, render: (_, r) => <span className="num">{r.annDate}</span> },
  idCol(false),
  { title: "进度", dataIndex: "proc", width: 96, render: (_, r) => <Tag color={PROC_COLOR[r.proc] ?? "default"} style={{ marginRight: 0 }}>{r.proc}</Tag> },
  { title: "回购金额", dataIndex: "amount", width: TRIPLET_WIDTH.price, align: "right", render: (_, r) => <span className="num" style={{ fontWeight: 600 }}>{fmtYi(r.amount)}</span> },
  { title: "回购数量", dataIndex: "vol", width: EX_W, align: "right", render: (_, r) => <span className="num">{fmtFixed(r.vol == null ? null : r.vol / 1e4, 0, "万股")}</span> },
];

export function MarketDataBoard() {
  return (
    <Card title="数据面" size="small">
      <Tabs
        defaultActiveKey="dragon-tiger"
        items={[
          { key: "dragon-tiger", label: "龙虎榜", children: <DragonTigerPane /> },
          {
            key: "block-trades", label: "大宗交易",
            children: <DataFaceTable<BlockTradeItem> queryKey="block-trades" queryFn={() => fetchBlockTrades(undefined, 15)} rowKey={(r) => `${r.tsCode}-${r.buyer}-${r.price}-${r.volume}`} columns={BLOCK_COLS} minWidth={ID_W + TRIPLET_WIDTH.price + EX_W * 2 + 360} emptyText="暂无大宗交易数据" />,
          },
          {
            key: "share-floats", label: "解禁",
            children: <DataFaceTable<ShareFloatItem> queryKey="share-floats" queryFn={() => fetchShareFloats(undefined, 30)} rowKey={(r) => `${r.tsCode}-${r.floatDate}-${r.holderName}`} columns={FLOAT_COLS} minWidth={100 + ID_W + EX_W + TRIPLET_WIDTH.pct + 140} emptyText="暂无限售解禁数据" />,
          },
          {
            key: "repurchases", label: "回购",
            children: <DataFaceTable<RepurchaseItem> queryKey="repurchases" queryFn={() => fetchRepurchases(undefined, 30)} rowKey={(r) => `${r.tsCode}-${r.annDate}-${r.proc}`} columns={REPURCHASE_COLS} minWidth={100 + ID_W + 96 + TRIPLET_WIDTH.price + EX_W} emptyText="暂无回购数据" />,
          },
          { key: "announcements", label: "公告快讯", children: <AnnouncementFeed /> },
        ]}
      />
    </Card>
  );
}
