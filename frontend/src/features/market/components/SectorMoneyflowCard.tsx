import { useState } from "react";
import { Card, Segmented, Spin, Tooltip } from "antd";
import { useQuery } from "@tanstack/react-query";
import {
  fetchSectorMoneyflow, fetchSectorTrends,
  type SectorDimension, type SectorMoneyflowItem, type SectorTrends,
} from "@/shared/api/marketData";
import { EChart } from "@/shared/ui/EChart";
import { FreshnessNote } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { ThemePalette } from "@/app/theme";
import { useMarketPolling } from "../hooks/useMarketPolling";
import "./marketCommon.css";

const TOP_N = 10, CONTINUITY_CHIPS = 5, MISSING_DAYS_SHOWN = 8;

const lastInflow = (v: number | null) => (v == null ? "--" : `${v > 0 ? "+" : ""}${(v / 1e8).toFixed(2)}亿`);

function buildOption(items: SectorMoneyflowItem[], c: ThemePalette) {
  const top = items.slice(0, TOP_N);
  return {
    grid: { left: 8, right: 24, top: 8, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis", axisPointer: { type: "shadow" },
      formatter: (params: unknown) => {
        const p = (params as Array<{ name: string; data: { value: number | null; pct: number | null; ratio: number | null; leadName: string | null; leadPct: number | null } }>)[0];
        const d = p?.data;
        if (!d || d.value == null) return "";
        return `<div style="font-weight:600">${p.name}</div>`
          + `<div>主力净流入：<b style="color:${d.value >= 0 ? c.up : c.down}">${d.value.toFixed(2)}亿</b></div>`
          + `<div>板块涨跌幅：${d.pct == null ? "—" : `${d.pct.toFixed(2)}%`}</div>`
          + `<div>主力净占比：${d.ratio == null ? "—" : `${d.ratio.toFixed(2)}%`}</div>`
          + `<div>主力净流入最大股：${d.leadName ?? "—"}${d.leadPct == null ? "" : `（${d.leadPct > 0 ? "+" : ""}${d.leadPct.toFixed(2)}%）`}</div>`;
      },
    },
    xAxis: { type: "value", axisLabel: { formatter: (v: number) => `${v}亿` } },
    yAxis: { type: "category", data: top.map((i) => i.boardName ?? i.boardCode).reverse(), axisLabel: { width: 76, overflow: "truncate" } },
    series: [{
      type: "bar", barMaxWidth: 14,
      data: top.map((i) => ({
        value: i.mainNetInflow == null ? null : i.mainNetInflow / 1e8,
        pct: i.pctChange, ratio: i.mainNetRatio, leadName: i.leadStockName, leadPct: i.leadStockPct,
        itemStyle: { color: i.mainNetInflow == null ? c.flat : i.mainNetInflow >= 0 ? c.up : c.down, borderRadius: 2 },
      })).reverse(),
    }],
  };
}

function ContinuityStrip({ trends }: { trends: SectorTrends }) {
  const boards = trends.boards.slice(0, CONTINUITY_CHIPS);
  const luAvailable = trends.luCountSource === "point_in_time_membership";
  const { days, observedDays, from, to, samples } = trends.window;
  return (
    <div className="mf-continuity" data-testid="sector-continuity">
      <div className="mf-continuity__head">
        <span className="mf-continuity__title">板块连续性（近 {samples} 个完整日 · 上榜口径 Top {trends.topN}）</span>
        <span className="mf-continuity__tag" data-testid="sector-continuity-window">
          请求近 {days} 交易日 · 实际观察 {observedDays} 个交易日{from && to ? `（${from} → ${to}）` : ""}
        </span>
        <span className="mf-continuity__tag" data-testid="sector-continuity-attribution">{trends.attributionNote}</span>
        <span className="mf-continuity__tag" data-testid="sector-continuity-available-from">
          {trends.availableFrom ? `自 ${trends.availableFrom} 起累积` : "尚无完整日，连续性无法累积"}
        </span>
      </div>
      {boards.length > 0 ? (
        <div className="mf-continuity__chips">
          {boards.map((b) => {
            const luCount = luAvailable ? (b.series[b.series.length - 1]?.luCount ?? null) : null;
            return (
              <span className="mf-continuity__chip num" key={b.boardCode} data-testid={`sector-continuity-${b.boardCode}`}>
                <span className="mf-continuity__name">{b.boardName ?? b.boardCode}</span>
                {b.streakOnTopN > 0 ? <span className="mf-continuity__stat">连续 {b.streakOnTopN} 天上榜</span> : null}
                {b.streakInflow > 0 ? <span className="mf-continuity__stat mf-continuity__stat--in">连续 {b.streakInflow} 天净流入</span> : null}
                {b.streakOutflow > 0 ? <span className="mf-continuity__stat mf-continuity__stat--out">连续 {b.streakOutflow} 天净流出</span> : null}
                <span className="mf-continuity__stat">末完整日 {lastInflow(b.mainNetInflow)}</span>
                {luCount != null ? <span className="mf-continuity__stat">当日涨停 {luCount} 家</span> : null}
              </span>
            );
          })}
        </div>
      ) : (
        <div className="mf-continuity__empty">暂无连续性数据（连续性只在完整日上累积；缺完整日的日子不进统计）</div>
      )}
      {trends.missingDays.length > 0 ? (
        <div className="mf-continuity__missing" data-testid="sector-continuity-missing">
          缺完整日 {trends.missingDays.length} 天（不计 0 流入）：
          {trends.missingDays.slice(0, MISSING_DAYS_SHOWN).join("、")}
          {trends.missingDays.length > MISSING_DAYS_SHOWN ? " …" : ""}
        </div>
      ) : null}
      {trends.leaderChangeCount > 0 ? <div className="mf-continuity__leaders">窗口内龙头更替 {trends.leaderChangeCount} 次</div> : null}
    </div>
  );
}

export interface SectorMoneyflowCardProps { variant?: "full" | "compact" }

export function SectorMoneyflowCard({ variant = "full" }: SectorMoneyflowCardProps) {
  const { colors } = useTheme();
  const [dimension, setDimension] = useState<SectorDimension>("industry");
  const [showContinuity, setShowContinuity] = useState(false);
  const { refetchInterval } = useMarketPolling();
  const { data: moneyflow, isLoading } = useQuery({
    queryKey: ["market", "sector-moneyflow", dimension],
    queryFn: () => fetchSectorMoneyflow(dimension),
    staleTime: 60_000, refetchInterval,
  });
  const { data: trends } = useQuery({
    queryKey: ["market", "sector-trends", dimension],
    queryFn: () => fetchSectorTrends(dimension),
    staleTime: 300_000, refetchInterval,
  });
  const data = moneyflow?.items ?? [];

  return (
    <Card
      title="板块主力资金流" size="small"
      extra={
        <Segmented
          size="small" value={dimension} onChange={(v) => setDimension(v as SectorDimension)}
          options={[
            { label: "行业", value: "industry" },
            { label: <Tooltip title="主力资金流为按净流入排序的 Top100 样本，非全量板块"><span>概念</span></Tooltip>, value: "concept" },
            { label: "地域", value: "region" },
          ]}
        />
      }
    >
      <Spin spinning={isLoading}>
        <FreshnessNote asOf={moneyflow?.asOf} staleDays={moneyflow?.staleDays} />
        {data.length > 0 ? (
          <EChart option={buildOption(data, colors)} height={260} />
        ) : (
          <div style={{ height: 260, display: "flex", alignItems: "center", justifyContent: "center", color: colors.flat }}>
            暂无资金流数据（交易日盘中自动更新）
          </div>
        )}
        {variant === "compact" && trends ? (
          <button
            type="button" className="mf-continuity-toggle" data-testid="sector-continuity-toggle"
            aria-expanded={showContinuity} onClick={() => setShowContinuity((o) => !o)}
          >
            <span className="mf-continuity-toggle__caret" aria-hidden="true">{showContinuity ? "▾" : "▸"}</span>
            <span className="mf-continuity-toggle__title">板块连续性</span>
            <span className="mf-continuity-toggle__hint">近 {trends.window.samples} 个完整日 · 上榜口径 Top {trends.topN}</span>
            <span className="mf-continuity-toggle__action">{showContinuity ? "收起" : "展开"}</span>
          </button>
        ) : null}
        {trends && (variant === "full" || showContinuity) ? <ContinuityStrip trends={trends} /> : null}
      </Spin>
    </Card>
  );
}
