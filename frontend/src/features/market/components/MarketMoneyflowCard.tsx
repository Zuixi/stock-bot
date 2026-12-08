import { Card, Spin, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchMarketMoneyflow, type MarketMoneyflowDay } from "@/shared/api/marketData";
import { EChart } from "@/shared/ui/EChart";
import { FreshnessNote } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { ThemePalette } from "@/app/theme";
import { fmtSignedYi, fmtYi } from "./format";
import { useMarketPolling } from "../hooks/useMarketPolling";

const FLOW_ROWS = [
  ["superLargeNet", "超大单"], ["largeNet", "大单"], ["midNet", "中单"], ["smallNet", "小单"],
] as const;

const signColor = (v: number | null | undefined, c: ThemePalette) =>
  (v ?? 0) > 0 ? c.up : (v ?? 0) < 0 ? c.down : c.flat;

function buildHistoryOption(history: MarketMoneyflowDay[], c: ThemePalette) {
  return {
    grid: { left: 8, right: 8, top: 14, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      formatter: (params: unknown) => {
        const p = (params as Array<{ name: string; data: { value: number | null; pct: number | null } }>)?.[0];
        if (!p || p.data?.value == null) return "";
        const color = p.data.value >= 0 ? c.up : c.down;
        return `<div style="font-weight:600">${p.name}</div><div>主力净流入：<b style="color:${color}">${p.data.value.toFixed(2)}亿</b></div><div>上证涨跌幅：${p.data.pct == null ? "—" : `${p.data.pct.toFixed(2)}%`}</div>`;
      },
    },
    xAxis: { type: "category", data: history.map((h) => h.date.slice(5)), axisLabel: { fontSize: 10 } },
    yAxis: { type: "value", axisLabel: { formatter: (v: number) => `${v}亿` } },
    series: [{
      type: "bar", barMaxWidth: 8,
      data: history.map((h) => ({
        value: h.mainNet == null ? null : h.mainNet / 1e8, pct: h.pctChange,
        itemStyle: { color: h.mainNet == null ? c.flat : h.mainNet >= 0 ? c.up : c.down, borderRadius: 1 },
      })),
      markLine: { silent: true, symbol: "none", lineStyle: { color: c.border, type: "dashed" }, data: [{ yAxis: 0 }], label: { show: false } },
    }],
  };
}

export function MarketMoneyflowContent() {
  const { colors } = useTheme();
  const { refetchInterval } = useMarketPolling();
  const { data, isLoading } = useQuery({
    queryKey: ["market", "market-moneyflow"],
    queryFn: fetchMarketMoneyflow,
    staleTime: 60_000, refetchInterval,
  });
  const total = data?.today?.total ?? null;
  const history = data?.history ?? [];

  return (
    <Spin spinning={isLoading}>
      <FreshnessNote asOf={data?.historyAsOf} staleDays={data?.historyStaleDays} />
      {total ? (
        <div style={{ marginBottom: 8 }}>
          <div style={{ display: "flex", alignItems: "baseline", gap: 12 }}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>今日主力净流入</Typography.Text>
            <span className="num" style={{ fontSize: 22, fontWeight: 600, color: signColor(total.mainNet, colors) }}>
              {fmtSignedYi(total.mainNet)}
            </span>
          </div>
          <div style={{ display: "flex", gap: 14, flexWrap: "wrap", marginTop: 2, fontSize: 12 }}>
            {FLOW_ROWS.map(([key, label]) => (
              <span key={key}>
                {label}<b className="num" style={{ color: signColor(total[key], colors), marginLeft: 4 }}>{fmtYi(total[key])}</b>
              </span>
            ))}
          </div>
        </div>
      ) : null}
      {history.length > 0 ? (
        <EChart option={buildHistoryOption(history, colors)} height={168} />
      ) : (
        <div style={{ height: 200, display: "flex", alignItems: "center", justifyContent: "center", color: colors.flat }}>
          暂无大盘资金流数据（盘后自动更新）
        </div>
      )}
    </Spin>
  );
}

export function MarketMoneyflowCard() {
  return (
    <Card title="大盘资金流" size="small" extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>沪深两市 · 近30日</Typography.Text>}>
      <MarketMoneyflowContent />
    </Card>
  );
}
