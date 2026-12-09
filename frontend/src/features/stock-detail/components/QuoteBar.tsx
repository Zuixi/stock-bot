import { Button, Tag, Tooltip } from "antd";
import { InfoCircleOutlined, StarFilled, StarOutlined } from "@ant-design/icons";
import { useTheme } from "@/app/theme-context";
import { BlockBoundary, ChangeText, NumberText, formatCnDate, useIsNarrowViewport } from "@/shared/ui";
import { EXCHANGE_LABELS, type StockRecord } from "@/shared/types";
import { useWatchlist } from "@/features/watchlist/useWatchlist";
import type { PeTtmPercentileState } from "../hooks/usePeTtmPercentile";
import type { StockRangeStats, StockRangeStatsState } from "../hooks/useStockRangeStats";
import { JournalEntryAction } from "./JournalEntryAction";
import "./stock-detail.css";

export interface QuoteBarProps {
  stock: StockRecord;
  range: StockRangeStatsState;
  percentile: PeTtmPercentileState;
}

const METRICS: { label: string; read: (s: StockRecord) => number | undefined; kind: "price" | "cap" | "percent"; tip?: string }[] = [
  { label: "今开", read: (s) => s.open, kind: "price" },
  { label: "最高", read: (s) => s.high, kind: "price" },
  { label: "最低", read: (s) => s.low, kind: "price" },
  { label: "昨收", read: (s) => s.prevClose, kind: "price" },
  { label: "成交量", read: (s) => s.volume, kind: "cap" },
  { label: "成交额", read: (s) => s.turnover, kind: "cap" },
  { label: "换手率", read: (s) => s.turnoverRate, kind: "percent", tip: "成交量 / 流通股本" },
  { label: "总市值", read: (s) => s.marketCap, kind: "cap", tip: "总股本 × 最新价" },
];

const formatDistance = (v: number | null | undefined) =>
  v == null || !Number.isFinite(v) ? null : `${v > 0 ? "+" : ""}${v.toFixed(1)}%`;

const formatPercentile = (v: number | null | undefined) =>
  v == null || Number.isNaN(v) ? null : `${v.toLocaleString("zh-CN", { maximumFractionDigits: 2 })}%`;

function RangeRibbon({ stats }: { stats: StockRangeStats }) {
  const label = `现价位于 52 周区间 ${Math.round(stats.positionPct)}%，距高点 ${Math.abs(stats.distanceToHigh).toFixed(1)}%，距低点 ${Math.abs(stats.distanceToLow).toFixed(1)}%`;
  return (
    <div className="range-ribbon" role="img" aria-label={label} data-testid="range-ribbon">
      <div className="range-ribbon__track" />
      {[25, 50, 75].map((tick) => <div key={tick} className="range-ribbon__tick" style={{ left: `${tick}%` }} />)}
      <div className="range-ribbon__cursor" style={{ left: `clamp(0px, calc(${stats.positionPct}% - 1.5px), calc(100% - 3px))` }} />
    </div>
  );
}

function StripValue({ text }: { text: string | null }) {
  return (
    <span className={`num quote-bar__strip-value${text == null ? " quote-bar__strip-value--empty" : ""}`}>
      {text ?? "--"}
    </span>
  );
}

export function QuoteBar({ stock, range, percentile }: QuoteBarProps) {
  const { colors } = useTheme();
  const narrow = useIsNarrowViewport();
  const { items, toggle, isMutating } = useWatchlist();
  const isWatched = items.includes(stock.symbol);
  const cp = stock.changePercent;
  const trendColor = cp == null || cp === 0 ? colors.flat : cp > 0 ? colors.up : colors.down;
  const changeAmount = stock.change == null ? "--" : `${stock.change > 0 ? "+" : ""}${stock.change.toFixed(2)}`;
  const labelSize = narrow ? 11 : 11.5;
  const valueSize = narrow ? 11.5 : 13;
  const failed = range.isError || percentile.isError;
  const prevClose = stock.prevClose;

  const priceTone = (label: string, val: number | undefined): string | undefined => {
    if (val == null || prevClose == null) return undefined;
    if (label !== "今开" && label !== "最高" && label !== "最低") return undefined;
    if (val > prevClose) return colors.up;
    if (val < prevClose) return colors.down;
    return undefined;
  };

  return (
    <div className="quote-bar" data-testid="quote-bar">
      <div className="quote-bar__top">
        <div className="quote-bar__hero">
          <div className="quote-bar__identity">
            <span className="quote-bar__name">{stock.name}</span>
            <span className="quote-bar__symbol num">{stock.symbol}</span>
            <Tag className="quote-bar__tag">{EXCHANGE_LABELS[stock.exchange]}</Tag>
            {stock.industry && <Tag className="quote-bar__tag" color="blue">{stock.industry}</Tag>}
          </div>

          <div className="quote-bar__price">
            <span className="num quote-bar__last" style={{ color: trendColor }}>
              {stock.latestPrice == null ? "--" : stock.latestPrice.toFixed(2)}
            </span>
            {narrow ? (
              <Tooltip title={`涨跌额 ${changeAmount}`}>
                <span className="quote-bar__chg-pill"><ChangeText value={cp} style={{ fontSize: 14, fontWeight: 600 }} /></span>
              </Tooltip>
            ) : (
              <>
                <span className="quote-bar__chg-pill"><ChangeText value={cp} style={{ fontSize: 14, fontWeight: 600 }} /></span>
                <ChangeText value={stock.change} suffix="" style={{ fontSize: 12 }} />
              </>
            )}
          </div>
        </div>

        <div className="quote-bar__metrics" data-testid="quote-metric-row">
          {METRICS.map((m) => {
            const v = m.read(stock);
            const tone = priceTone(m.label, v);
            return (
              <div className="quote-bar__metric" key={m.label} data-metric={m.label}>
                <span className="quote-bar__metric-label" style={{ fontSize: labelSize }}>
                  {m.label}
                  {m.tip && (
                    <Tooltip title={m.tip}>
                      <InfoCircleOutlined style={{ marginLeft: 2, fontSize: 11, color: colors.textSecondary }} />
                    </Tooltip>
                  )}
                </span>
                {v == null ? (
                  <span className="quote-bar__metric-value" style={{ color: colors.textSecondary, fontSize: valueSize }}>--</span>
                ) : m.kind === "cap" ? (
                  <span className="quote-bar__metric-value"><NumberText value={v} unit="cap" style={{ fontSize: valueSize, fontWeight: 600 }} /></span>
                ) : (
                  <span className="quote-bar__metric-value num" style={{ fontSize: valueSize, color: tone }}>
                    {m.kind === "percent" ? `${v.toFixed(2)}%` : v.toFixed(2)}
                  </span>
                )}
              </div>
            );
          })}
        </div>

        <div className="quote-bar__actions">
          <JournalEntryAction key={stock.symbol} symbol={stock.symbol} />
          <Button
            size="small"
            type={isWatched ? "primary" : "default"}
            icon={isWatched ? <StarFilled /> : <StarOutlined />}
            loading={isMutating}
            onClick={() => toggle(stock.symbol)}
          >
            {isWatched ? "已自选" : "加入自选"}
          </Button>
        </div>
      </div>

      <BlockBoundary title="区间与估值分位" minHeight={18}>
        <div className="quote-bar__strip" data-testid="quote-position-strip">
          <span className="quote-bar__strip-item">距高<StripValue text={formatDistance(range.stats?.distanceToHigh)} /></span>
          {range.stats && <RangeRibbon stats={range.stats} />}
          <span className="quote-bar__strip-item">距低<StripValue text={formatDistance(range.stats?.distanceToLow)} /></span>
          <span className="quote-bar__strip-sep" aria-hidden="true" />
          <span className="quote-bar__strip-item">PE_TTM 3年分位<StripValue text={formatPercentile(percentile.value)} /></span>
          <div className="quote-bar__strip-tail">
            {failed && (
              <button type="button" className="quote-bar__retry" onClick={() => { if (range.isError) range.retry(); if (percentile.isError) percentile.retry(); }}>
                加载失败 · 重试
              </button>
            )}
            <span className="quote-bar__asof" data-testid="quote-asof">
              数据截至 {stock.latestQuoteDate ? formatCnDate(stock.latestQuoteDate) : "--"}
            </span>
          </div>
        </div>
      </BlockBoundary>
    </div>
  );
}
