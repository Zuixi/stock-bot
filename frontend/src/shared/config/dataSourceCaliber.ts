export type SourceStatus = "live" | "discontinued";

export interface DataSourceCaliber {
  key: string;
  label: string;
  scope: string;
  upstream: string;
  statusText: Record<SourceStatus, string>;
  statusColor: Record<SourceStatus, string>;
}

export const PUBLIC_SOURCE_DISCLOSURE = false;

export const NORTHBOUND_SOURCE: DataSourceCaliber = {
  key: "northbound",
  label: "北向资金",
  scope: "沪深股通日频序列（2024-08-19 起为成交额口径；此前为净买入，两者不可拼接）",
  upstream: "tushare.moneyflow_hsgt",
  statusText: { discontinued: "已接入 · 上游停更", live: "已接入 · 上游日更" },
  statusColor: { discontinued: "orange", live: "green" },
};

export const sourceStatusText = (src: DataSourceCaliber, status: SourceStatus): string => src.statusText[status];
export const sourceStatusColor = (src: DataSourceCaliber, status: SourceStatus): string => src.statusColor[status];
export const normalizeSourceStatus = (raw: string | null | undefined): SourceStatus => (raw === "live" ? "live" : "discontinued");

export const NORTHBOUND_QUERY = { key: ["market", "northbound", 30] as const, days: 30 };
