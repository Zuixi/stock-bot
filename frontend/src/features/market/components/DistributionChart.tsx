import { Card, Spin, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchDistribution } from "@/shared/api/market";
import { fetchMarketMoneyflow } from "@/shared/api/marketData";
import { DegradedNotice, FreshnessNote } from "@/shared/ui";
import { Sparkline } from "@/shared/ui/Sparkline";
import { EChart } from "@/shared/ui/EChart";
import type { MarketPanorama } from "@/shared/api/panorama";
import { useTheme } from "@/app/theme-context";
import type { ThemePalette } from "@/app/theme";
import { useMarketPolling } from "../hooks/useMarketPolling";
import "./marketCommon.css";

const BUCKET_META: Record<string, { mid: number; flat?: boolean }> = {
  跌停: { mid: -10 }, ">-7%": { mid: -8.25 }, "-5~-7%": { mid: -6 }, "-3~-5%": { mid: -4 },
  "-1~-3%": { mid: -2 }, "0~-1%": { mid: -0.5 }, "0~1%": { mid: 0.5, flat: true },
  "1~3%": { mid: 2 }, "3~5%": { mid: 4 }, ">5%": { mid: 7.25 }, 涨停: { mid: 10 },
};

export function hexLerp(a: string, b: string, t: number): string {
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
  const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return `#${pa.map((v, i) => Math.round(v + (pb[i] - v) * t).toString(16).padStart(2, "0")).join("")}`;
}

const bucketColor = (label: string, c: ThemePalette) => {
  const m = BUCKET_META[label];
  if (m?.flat) return c.border;
  const mid = m?.mid ?? 0;
  return hexLerp(c.bgPanel, mid > 0 ? c.up : c.down, Math.min(1, 0.3 + Math.abs(mid) / 10));
};

function DistributionChange({ panorama }: { panorama?: MarketPanorama | null }) {
  const latest = panorama?.breadth.latest ?? null;
  const prev = panorama?.breadth.previous ?? null;
  if (!latest) {
    return (
      <div className="dist-change" aria-label="较昨日变化">
        <span className="dist-change__label">较昨日</span>
        <span className="dist-change__none">等待日表回补</span>
      </div>
    );
  }
  const upDelta = prev ? latest.upCount - prev.upCount : null;
  const downDelta = prev ? latest.downCount - prev.downCount : null;
  const fmt = (v: number | null) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v}`);
  return (
    <div className="dist-change" aria-label="较昨日变化">
      <span className="dist-change__label">较昨日</span>
      <span>上涨 <b className={upDelta != null && upDelta >= 0 ? "up" : "down"}>{fmt(upDelta)}</b></span>
      <span>下跌 <b className={downDelta != null && downDelta <= 0 ? "down" : "up"}>{fmt(downDelta)}</b></span>
      <span className="dist-change__spark" title="近 5 个交易日上涨占比">
        <Sparkline values={(panorama?.breadth.series ?? []).slice(-5).map((p) => p.upRatio)} color="var(--text-secondary)" width={48} height={14} showEndDot={false} />
        <span>5日上涨占比</span>
      </span>
    </div>
  );
}

export interface DistributionChartProps { panorama?: MarketPanorama | null }

export function DistributionChart({ panorama }: DistributionChartProps) {
  const { colors } = useTheme();
  const { refetchInterval } = useMarketPolling();
  const { data: dist, isLoading, error } = useQuery({
    queryKey: ["market", "distribution"], queryFn: fetchDistribution, staleTime: 5 * 60_000, refetchInterval,
  });
  const { data: mm } = useQuery({
    queryKey: ["market", "market-moneyflow"], queryFn: fetchMarketMoneyflow, staleTime: 60_000, refetchInterval,
  });

  const data = dist?.items ?? [];
  const amount = mm?.today?.total?.amount ?? null;
  const counts: Record<string, number> = Object.fromEntries(data.map((d) => [d.range, d.count]));
  const sum = (keys: string[]) => keys.reduce((a, k) => a + (counts[k] ?? 0), 0);
  const up = sum(["1~3%", "3~5%", ">5%", "涨停"]);
  const flat = counts["0~1%"] ?? 0;
  const down = sum(["0~-1%", "-1~-3%", "-3~-5%", "-5~-7%", ">-7%", "跌停"]);
  const total = up + flat + down || 1;
  const seg = (n: number) => `${((n / total) * 100).toFixed(2)}%`;

  const option = {
    tooltip: {
      trigger: "axis" as const,
      formatter: (params: any) => {
        const p = params[0];
        const pct = total > 0 ? ((p.value / total) * 100).toFixed(1) : null;
        return `${p.name}<br/>数量: <b>${p.value}</b>（占 ${pct == null ? "—" : `${pct}%`}）`;
      },
    },
    grid: { left: 40, right: 16, top: 24, bottom: 32 },
    xAxis: { type: "category" as const, data: data.map((d) => d.range), axisLabel: { fontSize: 10, rotate: 30 } },
    yAxis: { type: "value" as const, splitLine: { lineStyle: { type: "dashed" as const } } },
    series: [{
      type: "bar" as const, barMaxWidth: 36,
      data: data.map((d) => ({ value: d.count, itemStyle: { color: bucketColor(d.range, colors), borderRadius: 2 } })),
    }],
  };

  return (
    <Card
      title="A股涨跌分布" size="small"
      extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>成交额 {amount == null ? "—" : `${(amount / 1e12).toFixed(2)} 万亿`}</Typography.Text>}
    >
      <Spin spinning={isLoading}>
        <FreshnessNote asOf={dist?.asOf} quality={dist?.asOfQuality} />
        {data.length > 0 ? (
          <>
            <EChart option={option} height={220} />
            <div style={{ marginTop: 10 }}>
              <div style={{ display: "flex", height: 14, borderRadius: 7, overflow: "hidden" }}>
                <div style={{ width: seg(up), background: colors.up }} title={`上涨 ${up} 只`} />
                <div style={{ width: seg(flat), background: colors.border }} title={`平/微涨 ${flat} 只`} />
                <div style={{ width: seg(down), background: colors.down }} title={`下跌 ${down} 只`} />
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginTop: 4 }}>
                <Typography.Text type="secondary">上涨 <b className="num" style={{ color: colors.up }}>{up.toLocaleString()}</b> 只</Typography.Text>
                <Typography.Text type="secondary">下跌 <b className="num" style={{ color: colors.down }}>{down.toLocaleString()}</b> 只</Typography.Text>
              </div>
            </div>
            <DistributionChange panorama={panorama} />
          </>
        ) : error ? (
          <DegradedNotice reason={`涨跌分布读取失败：${(error as Error).message}`} />
        ) : (
          <Typography.Text type="secondary" data-testid="distribution-empty" style={{ display: "block", padding: "44px 0", textAlign: "center" }}>
            {dist?.asOfReason ? `当日涨跌分布暂不可用（${dist.asOfReason}）` : "暂无已解析的判据日：涨跌分布按交易日解析后展示（不是平盘日）"}
          </Typography.Text>
        )}
      </Spin>
    </Card>
  );
}
