import { Tooltip } from "antd";

const SOURCE_META: Record<string, { label: string; color: string; bg: string; border: string; tip: string }> = {
  index_daily: { label: "TuShare 指数日线", color: "#1256c4", bg: "#e8f1ff", border: "#b8d4ff", tip: "TuShare Pro `index_daily`（A 股宽基日线，单一主源；实时快照由东财延迟行情补齐）" },
  index_global: { label: "TuShare 全球指数", color: "#1f6d45", bg: "#ecfdf3", border: "#b7ebc9", tip: "TuShare Pro `index_global`（已接入且在用的全球指数日线源）" },
  sina_index: { label: "新浪美股指数", color: "#8c6a00", bg: "#fffbe6", border: "#ffe58f", tip: "新浪财经 `hq.sinajs.cn`（美股指数行情）。TuShare `index_global` 无此标的，故为补位源；日线回补适配器待独立任务接入" },
};

const PRICE_SOURCE_META: Record<string, { label: string; color: string; tip: string }> = {
  realtime: { label: "实时", color: "#1f6d45", tip: "东财延迟行情实时快照" },
  realtime_sina: { label: "实时", color: "#1f6d45", tip: "新浪美股指数实时行情" },
  eod: { label: "收盘", color: "#6b7686", tip: "实时快照不可用时回落库内最近一根日线" },
  none: { label: "数据源待接入", color: "#c2410c", tip: "该标的尚无可用行情（既无实时快照也无日线）。本页**不显示占位数**，待数据源适配器落地后自动出现" },
};

export function DataSourceBadge({ source }: { source: string }) {
  const m = SOURCE_META[source];
  return (
    <Tooltip title={m?.tip ?? `数据源代码：${source}`}>
      <span style={{
        fontSize: 10.5, lineHeight: 1, padding: "3px 6px", borderRadius: 4, whiteSpace: "nowrap", cursor: "help",
        color: m?.color ?? "#6b7686", background: m?.bg ?? "#f7f8fa", border: `1px solid ${m?.border ?? "#e5e9ef"}`,
      }}>
        {m?.label ?? source}
      </span>
    </Tooltip>
  );
}

export function PriceSourceBadge({ priceSource }: { priceSource: string }) {
  const m = PRICE_SOURCE_META[priceSource] ?? { label: priceSource, color: "#6b7686", tip: priceSource };
  return (
    <Tooltip title={m.tip}>
      <span style={{ fontSize: 11, color: m.color, cursor: "help" }}>{m.label}</span>
    </Tooltip>
  );
}
