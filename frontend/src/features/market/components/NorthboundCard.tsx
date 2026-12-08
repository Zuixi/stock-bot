import { Card, Spin, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchNorthbound } from "@/shared/api/marketData";
import type { NorthboundAmountKind, NorthboundWindowKind } from "@/shared/api/marketEnvelope";
import { EChart } from "@/shared/ui/EChart";
import { FreshnessNote } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { ThemePalette } from "@/app/theme";
import {
  NORTHBOUND_QUERY, NORTHBOUND_SOURCE, normalizeSourceStatus, sourceStatusColor, sourceStatusText,
} from "@/shared/config/dataSourceCaliber";
import { fmtNorthYi, fmtTurnoverYi } from "./format";
import { useMarketPolling } from "../hooks/useMarketPolling";

const KIND_LABEL: Record<NorthboundAmountKind, string> = { net_buy: "净买入", turnover: "成交额", unknown: "口径未知" };
const WINDOW_META: Record<NorthboundWindowKind, { header: string; totalLabel: string; blocked: string | null }> = {
  net_buy: { header: "盘后净买入 · 亿元", totalLabel: "近30日累计净买入", blocked: null },
  turnover: { header: "盘后成交额 · 亿元", totalLabel: "近30日累计成交额", blocked: null },
  mixed: { header: "盘后口径混合 · 亿元", totalLabel: "近30日累计", blocked: "口径跨 2024-08-19 断点，不与净买入相加" },
  unknown: { header: "盘后口径未知 · 亿元", totalLabel: "近30日累计", blocked: "口径未标注，不累计" },
};

function buildOption(points: Array<{ date: string; amount: number | null }>, c: ThemePalette, windowKind: NorthboundWindowKind, faint: boolean) {
  const signed = windowKind === "net_buy";
  const lineColor = faint ? c.textSecondary : c.primary;
  return {
    grid: { left: 8, right: 16, top: 24, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      valueFormatter: (v: number | null) => (v == null ? "—" : `${signed && v > 0 ? "+" : ""}${v.toFixed(2)}亿`),
    },
    xAxis: { type: "category", data: points.map((p) => p.date.slice(5)), axisLabel: { fontSize: 10 } },
    yAxis: { type: "value", axisLabel: { formatter: (v: number) => `${v}亿` } },
    series: [{
      type: "line", symbol: "circle", symbolSize: 4, connectNulls: true,
      data: points.map((p) => (p.amount == null ? null : p.amount / 1e4)),
      lineStyle: { width: 2, color: lineColor, opacity: faint ? 0.6 : 1, type: faint ? [5, 3] : "solid" },
      itemStyle: { color: lineColor, opacity: faint ? 0.6 : 1 },
      emphasis: { disabled: faint },
      ...(signed ? { markLine: { silent: true, symbol: "none", lineStyle: { color: c.border, type: "dashed" }, data: [{ yAxis: 0 }], label: { show: false } } } : {}),
    }],
  };
}

export function NorthboundCard() {
  const { colors } = useTheme();
  const { refetchInterval } = useMarketPolling();
  const { data: northbound, isLoading } = useQuery({
    queryKey: NORTHBOUND_QUERY.key,
    queryFn: () => fetchNorthbound(NORTHBOUND_QUERY.days),
    staleTime: 5 * 60_000, refetchInterval,
  });
  const data = northbound?.items ?? [];
  const latestDay = northbound?.asOf ? northbound.asOf.slice(5) : null;
  const last = data[data.length - 1];
  const windowKind: NorthboundWindowKind = northbound?.amountKind ?? "unknown";
  const meta = WINDOW_META[windowKind];
  const couldSum = windowKind === "net_buy" || windowKind === "turnover";
  const total = !couldSum || !data.length ? null
    : data.reduce<number | null>((acc, p) => (p.amount == null || acc == null ? null : acc + p.amount), 0);
  const lastKind: NorthboundAmountKind = last?.amountKind ?? "unknown";
  const lastAmount = last?.amount ?? null;
  const lastColor = lastKind !== "net_buy" ? colors.primary
    : lastAmount == null || lastAmount === 0 ? colors.flat : lastAmount > 0 ? colors.up : colors.down;
  const sourceStatus = normalizeSourceStatus(northbound?.sourceStatus);
  const discontinued = sourceStatus === "discontinued";
  const fmtTotal = windowKind === "net_buy" ? fmtNorthYi : fmtTurnoverYi;

  return (
    <Card title="北向资金" size="small" extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>{meta.header}</Typography.Text>}>
      <Spin spinning={isLoading}>
        <div style={{ marginBottom: 4 }} data-testid="northbound-source-badge">
          <Tag
            color={sourceStatusColor(NORTHBOUND_SOURCE, sourceStatus)}
            style={{ fontSize: 11, lineHeight: "16px", padding: "0 6px", marginInlineEnd: 0 }}
            data-source-key={NORTHBOUND_SOURCE.key} data-source-status={sourceStatus}
          >
            {sourceStatusText(NORTHBOUND_SOURCE, sourceStatus)}
          </Tag>
        </div>
        <FreshnessNote asOf={northbound?.asOf} staleDays={northbound?.staleDays} />
        {discontinued ? (
          <Typography.Text type="warning" data-testid="northbound-discontinued" style={{ display: "block", fontSize: 12, marginTop: 2 }}>
            数据源已停更{latestDay ? `（最新 ${latestDay}）` : ""}
          </Typography.Text>
        ) : null}
        <div style={{ display: "flex", gap: 24, marginBottom: 4, fontSize: 12 }}>
          <span>
            当日{KIND_LABEL[lastKind]}{" "}
            <b style={{ color: lastColor, fontSize: 16 }}>
              {lastKind === "net_buy" ? fmtNorthYi(lastAmount) : fmtTurnoverYi(lastAmount)}
            </b>
          </span>
          <span>
            {meta.totalLabel}{" "}
            <b style={{ color: total == null ? colors.flat : colors.primary }}>{total == null ? "—" : fmtTotal(total)}</b>
            {meta.blocked ? <Typography.Text type="secondary" style={{ fontSize: 11, marginLeft: 4 }}>{meta.blocked}</Typography.Text> : null}
          </span>
        </div>
        {data.length > 0 ? (
          <EChart option={buildOption(data, colors, windowKind, discontinued)} height={216} />
        ) : (
          <div style={{ height: 216, display: "flex", alignItems: "center", justifyContent: "center", color: colors.flat }}>
            暂无北向数据（盘后自动更新）
          </div>
        )}
      </Spin>
    </Card>
  );
}
