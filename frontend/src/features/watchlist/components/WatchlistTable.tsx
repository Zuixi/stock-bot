import { Button, Empty, Table, Tag, Tooltip } from "antd";
import { DeleteOutlined, ReloadOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import type { ColumnsType } from "antd/es/table";
import {
  ChangeText, DeltaAbsText, INSTRUMENT_COL_WIDTH, InstrumentIdentity, NumberText,
  TRIPLET_COLUMNS_WIDTH, TRIPLET_LABEL, TRIPLET_WIDTH,
} from "@/shared/ui";
import { useWatchlist } from "../useWatchlist";
import { fetchStockEnrichedBySymbol } from "@/shared/api/stocks";
import { EXCHANGE_LABELS, type StockRecord } from "@/shared/types";

const EXCHANGE_WIDTH = 72;
const ACTION_WIDTH = 56;
const MIN_TABLE_WIDTH = INSTRUMENT_COL_WIDTH.identity + TRIPLET_COLUMNS_WIDTH + EXCHANGE_WIDTH + INSTRUMENT_COL_WIDTH.extra + ACTION_WIDTH;

interface WatchlistRow { symbol: string; stock: StockRecord | null; }
const numSorter = (pick: (s: StockRecord | null) => number | undefined) => (a: WatchlistRow, b: WatchlistRow) => (pick(a.stock) ?? 0) - (pick(b.stock) ?? 0);

export function WatchlistTable() {
  const navigate = useNavigate();
  const { items, remove, isMutating } = useWatchlist();
  const { data = [], isLoading, isFetching, refetch } = useQuery<WatchlistRow[]>({
    queryKey: ["watchlist-stocks", items],
    queryFn: async () => {
      const settled = await Promise.allSettled(items.map((s) => fetchStockEnrichedBySymbol(s)));
      return items.map((symbol, i) => ({ symbol, stock: settled[i]?.status === "fulfilled" ? settled[i].value : null }));
    },
    enabled: items.length > 0,
  });

  if (!isLoading && items.length === 0) {
    return (
      <Empty description="暂未添加自选股">
        <Button type="primary" onClick={() => navigate("/market")}>去市场页添加</Button>
      </Empty>
    );
  }

  const unresolved = data.filter((r) => r.stock == null);
  const columns: ColumnsType<WatchlistRow> = [
    {
      key: "name", className: "inst-cell--identity", title: "名称",
      render: (_, r) => r.stock ? (
        <InstrumentIdentity symbol={r.stock.symbol} name={<a onClick={() => navigate(`/company/${r.stock!.symbol}`)}>{r.stock.name}</a>} />
      ) : (
        <span className="inst-cell__unresolved" data-testid="watchlist-unresolved">
          <span className="num">{r.symbol}</span><Tag color="default" bordered={false}>行情未取到</Tag>
        </span>
      ),
    },
    { key: "price", className: "inst-cell--triplet", title: TRIPLET_LABEL.price, width: TRIPLET_WIDTH.price, align: "right", sorter: numSorter((s) => s?.latestPrice), render: (_, r) => <NumberText value={r.stock?.latestPrice} /> },
    { key: "change", className: "inst-cell--triplet", title: TRIPLET_LABEL.change, width: TRIPLET_WIDTH.change, align: "right", sorter: numSorter((s) => s?.change), render: (_, r) => <DeltaAbsText value={r.stock?.change} /> },
    { key: "pct", className: "inst-cell--triplet", title: TRIPLET_LABEL.pct, width: TRIPLET_WIDTH.pct, align: "right", sorter: numSorter((s) => s?.changePercent), render: (_, r) => <ChangeText value={r.stock?.changePercent} /> },
    { key: "exchange", title: "交易所", width: EXCHANGE_WIDTH, render: (_, r) => (r.stock ? (EXCHANGE_LABELS[r.stock.exchange as keyof typeof EXCHANGE_LABELS] ?? r.stock.exchange) : "--") },
    { key: "market-cap", title: "总市值", width: INSTRUMENT_COL_WIDTH.extra, align: "right", sorter: numSorter((s) => s?.marketCap), render: (_, r) => <NumberText value={r.stock?.marketCap} unit="cap" /> },
    {
      title: "", key: "action", width: ACTION_WIDTH,
      render: (_, r) => (
        <Tooltip title="移除自选">
          <Button
            type="text" size="small" danger loading={isMutating} aria-label={`移除自选 ${r.symbol}`}
            icon={<DeleteOutlined />} onClick={(e) => { e.stopPropagation(); remove(r.symbol); }}
          />
        </Tooltip>
      ),
    },
  ];

  return (
    <>
      {unresolved.length > 0 && (
        <p className="watchlist__unresolved-hint" data-testid="watchlist-unresolved-hint">
          有 {unresolved.length} 只自选的行情暂未取到（行仍在，可直接移除）。
          <Button type="link" size="small" icon={<ReloadOutlined />} loading={isFetching} onClick={() => void refetch()}>重试</Button>
        </p>
      )}
      <Table<WatchlistRow>
        columns={columns} dataSource={data} tableLayout="fixed" loading={isLoading} rowKey="symbol"
        size="small" pagination={false} scroll={{ x: MIN_TABLE_WIDTH }}
        onRow={(r) => ({ style: { cursor: r.stock ? "pointer" : "default" }, onClick: () => { if (r.stock) navigate(`/company/${r.stock.symbol}`); } })}
      />
    </>
  );
}
