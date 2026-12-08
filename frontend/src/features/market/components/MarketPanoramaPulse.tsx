import { useMemo, type ReactNode } from "react";
import { Segmented, Skeleton } from "antd";
import { ProvenanceLink } from "@/features/provenance/ProvenanceLink";
import { EChart } from "@/shared/ui/EChart";
import { Sparkline } from "@/shared/ui/Sparkline";
import { useTheme } from "@/app/theme-context";
import type { ThemePalette } from "@/app/theme";
import { formatAmountQianToYi, formatYuanToYi, type MarketPanorama, type PanoramaStructurePoint } from "@/shared/api/panorama";
import "./marketCommon.css";

const RANGES = [20, 60, 120, 250] as const;
const toneColor = (tone: string, c: ThemePalette) =>
  tone === "hot" ? c.up : tone === "cold" ? c.down : tone === "extreme" ? c["regime-hot"] : c.accent;
const signed = (v: number | null | undefined, digits = 2, suffix = "") =>
  v == null || !Number.isFinite(v) ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(digits)}${suffix}`;

function CompassChart({ series, current, colors }: { series: PanoramaStructurePoint[]; current: PanoramaStructurePoint | null; colors: ThemePalette }) {
  const option = useMemo(() => {
    const points = series
      .filter((p) => p.upRatio != null && p.top3Share != null)
      .map((p) => ({ value: [p.upRatio as number, p.top3Share as number], date: p.tradeDate, label: p.label, dispersion: p.dispersion }));
    const axisBase = {
      type: "value", min: 0,
      axisLabel: { fontSize: 10, formatter: (v: number) => `${Math.round(v * 100)}%` },
      splitLine: { lineStyle: { color: colors.border, opacity: 0.55 } },
      axisLine: { show: false }, axisTick: { show: false },
    };
    return {
      animation: false,
      grid: { left: 36, right: 12, top: 10, bottom: 26 },
      xAxis: { ...axisBase, max: 1, interval: 0.25 },
      yAxis: { ...axisBase, max: 0.6, splitNumber: 4 },
      tooltip: {
        trigger: "item", backgroundColor: colors.bgElevated, borderColor: colors.border,
        textStyle: { color: colors.textPrimary, fontSize: 11 },
        formatter: (p: { data?: { value?: number[]; date?: string; label?: string; dispersion?: number | null } }) => {
          const d = p.data;
          if (!d?.value) return "";
          const [x, y] = d.value;
          return `${d.date ?? ""} · ${d.label ?? ""}<br/>上涨占比：${(x * 100).toFixed(1)}%<br/>Top3 集中度：${(y * 100).toFixed(1)}%<br/>行业离散度：${d.dispersion == null ? "—" : d.dispersion.toFixed(2)}`;
        },
      },
      series: [
        { type: "line", data: points.map((p) => p.value), showSymbol: false, silent: true, lineStyle: { color: colors.accent, width: 1.2, opacity: 0.35 }, z: 1 },
        {
          type: "scatter", z: 3,
          data: points.map((p, i) => {
            const isLast = i === points.length - 1;
            return {
              ...p, symbolSize: isLast ? 9 : 3.5,
              itemStyle: {
                color: isLast ? toneColor(current?.tone ?? "neutral", colors) : colors.accent,
                opacity: isLast ? 1 : 0.35, borderColor: colors.bgPanel, borderWidth: isLast ? 1.5 : 0,
              },
            };
          }),
        },
        {
          type: "scatter", data: [points.length ? points[points.length - 1].value : [0, 0]], symbolSize: 0, silent: true,
          markLine: {
            silent: true, symbol: "none", label: { show: false },
            lineStyle: { color: colors.border, type: "dashed", opacity: 0.75 },
            data: [{ xAxis: 0.5 }, { yAxis: 0.35 }],
          },
        },
      ],
    };
  }, [colors, current?.tone, series]);
  return <div className="pano-compass" data-testid="market-panorama-compass"><EChart option={option} height={196} /></div>;
}

const Kpi = ({ label, value, unit, sub, delta, spark, color, metricKey, asOf }: {
  label: string; value: string; unit?: string; sub?: ReactNode; delta?: ReactNode;
  spark?: Array<number | null>; color: string; metricKey?: string; asOf?: string | null;
}) => (
  <div className="pano-kpi">
    <div className="pano-kpi__label">
      {label}
      {metricKey ? <ProvenanceLink metricKey={metricKey} asOf={asOf} label={`查看${label}的数据溯源`} /> : null}
    </div>
    <div className="pano-kpi__row">
      <span className="pano-kpi__num">
        <span className="pano-kpi__value num" style={{ color }}>{value}</span>
        {unit ? <span className="pano-kpi__unit">{unit}</span> : null}
      </span>
      {spark ? <Sparkline values={spark} color={color} width={64} height={18} /> : null}
    </div>
    <div className="pano-kpi__sub">{delta}{sub}</div>
  </div>
);

export interface MarketPanoramaPulseProps {
  data?: MarketPanorama; isLoading: boolean; isError?: boolean;
  days: number; onDaysChange: (days: number) => void;
}

export function MarketPanoramaPulse({ data, isLoading, isError, days, onDaysChange }: MarketPanoramaPulseProps) {
  const { colors } = useTheme();
  const latest = data?.breadth.latest ?? null;
  const prev = data?.breadth.previous ?? null;
  const current = data?.structure.current ?? null;
  const series = data?.breadth.series ?? [];
  const flowTop = data?.flows?.topIn?.[0] ?? null;
  const flowStale = data?.flows != null && data.asOf != null && data.flows.asOf < data.asOf;

  const upDelta = latest && prev ? latest.upCount - prev.upCount : null;
  const downDelta = latest && prev ? latest.downCount - prev.downCount : null;
  const amountDelta = latest?.amount != null && prev?.amount != null && prev.amount !== 0
    ? ((latest.amount - prev.amount) / prev.amount) * 100 : null;
  const medianDelta = latest?.medianPct != null && prev?.medianPct != null ? latest.medianPct - prev.medianPct : null;

  return (
    <section className="pano" data-testid="market-panorama" aria-label="市场结构脉搏">
      <header className="pano__head">
        <div className="pano__titleblock">
          <div className="pano__eyebrow">市场结构 <span>全景脉搏</span></div>
          <div className="pano__state" style={{ color: toneColor(current?.tone ?? "neutral", colors) }}>
            {isLoading && !data ? "—" : (current?.label ?? "数据不足")}
          </div>
          <div className="pano__state-meta">
            {latest ? (
              <>
                上涨占比 <b className="num">{((latest.upRatio ?? 0) * 100).toFixed(1)}%</b>
                {" · "}Top3 成交额 <b className="num">{current?.top3Share == null ? "—" : (current.top3Share * 100).toFixed(1)}%</b>
                {" · "}离散度 <b className="num">{current?.dispersion == null ? "—" : current.dispersion.toFixed(2)}</b>
              </>
            ) : "等待日表回补"}
          </div>
        </div>
        <div className="pano__controls">
          <Segmented<number> size="small" value={days} onChange={onDaysChange} options={RANGES.map((d) => ({ label: `${d}D`, value: d }))} />
          <span className="pano__asof">
            {data?.asOf ? `数据截至 ${data.asOf}` : "—"}
            {data?.stale ? <em className="pano__stale">滞后 {data.lagDays} 天</em> : null}
          </span>
        </div>
      </header>
      {isError && !data ? (
        <div className="pano__error" role="status">全景日表暂不可用。这不是“今天没有数据”，请稍后重试；下方卡片仍各自显示自己的口径。</div>
      ) : isLoading && !data ? (
        <div className="pano__grid pano__grid--loading" aria-hidden>
          <Skeleton active paragraph={{ rows: 5 }} title={false} />
          <Skeleton active paragraph={{ rows: 5 }} title={false} />
        </div>
      ) : (
        <div className="pano__grid">
          <div className="pano__left">
            <div className="pano__compass-head">
              <span>广度 × 集中度</span>
              <span className="pano__compass-legend">今日点 · 轨迹 {series.length} 日</span>
            </div>
            <CompassChart series={data?.structure.series ?? []} current={current} colors={colors} />
            <div className="pano__compass-axis">横轴 上涨占比 · 纵轴 Top3 集中度</div>
          </div>
          <div className="pano__kpis">
            <Kpi
              label="上涨 / 下跌" metricKey="up_count" asOf={data?.asOf ?? null}
              value={latest ? `${latest.upCount} / ${latest.downCount}` : "—"} unit="只"
              color={latest && latest.upCount >= latest.downCount ? colors.up : colors.down}
              spark={series.slice(-5).map((p) => p.upRatio)}
              delta={upDelta == null ? null : (
                <span>较昨日 <b className={upDelta >= 0 ? "up" : "down"}>{signed(upDelta, 0)}</b>{downDelta == null ? null : ` · 下跌 ${signed(downDelta, 0)}`}</span>
              )}
            />
            <Kpi
              label="中位涨跌幅" value={latest?.medianPct == null ? "—" : signed(latest.medianPct, 2, "%")}
              color={(latest?.medianPct ?? 0) >= 0 ? colors.up : colors.down}
              spark={series.slice(-5).map((p) => p.medianPct)}
              delta={medianDelta == null ? null : <span>较昨日 {signed(medianDelta, 2, "pp")}</span>}
            />
            <Kpi
              label="成交额" metricKey="total_amount" asOf={data?.asOf ?? null}
              value={formatAmountQianToYi(latest?.amount ?? null)} color={colors.textPrimary}
              spark={series.slice(-5).map((p) => p.amount)}
              delta={amountDelta == null ? null : <span>较昨日 {signed(amountDelta, 1, "%")}</span>}
            />
            <Kpi
              label="主力净流入 Top"
              value={flowTop?.mainNetInflow == null ? "—" : formatYuanToYi(flowTop.mainNetInflow)}
              color={flowTop?.mainNetInflow != null && flowTop.mainNetInflow < 0 ? colors.down : colors.up}
              sub={
                <span className="pano-kpi__flow">
                  {flowTop ? `${flowTop.name} · ${data?.flows?.asOf}${flowStale ? "（非最新）" : ""}` : "暂无完整日资金流"}
                </span>
              }
            />
          </div>
        </div>
      )}
      <footer className="pano__foot">
        <span>结构状态 = 广度 + Top3 集中度（启发式，不是交易信号）</span>
        <span>
          行业归属：按当前申万快照回溯
          {data?.freshness.flowAsOf ? ` · 资金流完整日 ${data.freshness.flowAsOf}` : ""}
          {data?.freshness.flowAvailableFrom ? `（自 ${data.freshness.flowAvailableFrom.slice(5)} 起）` : ""}
        </span>
      </footer>
    </section>
  );
}
