import { useMemo } from "react";
import { EChart } from "@/shared/ui/EChart";
import { formatCnDate } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { SentimentAnalytics, SentimentPillar } from "../api";
import { fmtNum, fmtSigned } from "../metricFormat";

export interface SentimentExecutiveStripProps {
  analytics?: SentimentAnalytics | null;
  isLoading?: boolean;
  onInspectPillar?: (pillarKey: string) => void;
}

export function SentimentExecutiveStrip({
  analytics,
  isLoading = false,
  onInspectPillar,
}: SentimentExecutiveStripProps) {
  const { colors } = useTheme();

  const clockOption = useMemo(() => {
    const trail = (analytics?.clockTrail ?? []).filter((p) => p.momentum20d != null);
    const coords = trail.map((p) => [p.value, p.momentum20d as number]);
    const last = trail.length > 0 ? trail[trail.length - 1] : null;
    return {
      animation: false,
      grid: { left: 40, right: 18, top: 18, bottom: 28 },
      tooltip: {
        trigger: "item",
        formatter: (params: unknown) => {
          const p = params as { dataIndex?: number };
          const item = p.dataIndex != null ? trail[p.dataIndex] : undefined;
          if (!item) return "";
          return `<b>${formatCnDate(item.period)}</b><br/>情绪水位：${fmtNum(item.value, 1)}<br/>20D 动量：${fmtSigned(item.momentum20d, 1)}`;
        },
      },
      xAxis: {
        type: "value",
        min: 0,
        max: 100,
        splitLine: { lineStyle: { type: "dashed" } },
      },
      yAxis: {
        type: "value",
        scale: true,
        splitLine: { lineStyle: { type: "dashed" } },
      },
      series: [
        {
          type: "line",
          data: coords,
          showSymbol: true,
          symbolSize: (_val: unknown, params: { dataIndex: number }) =>
            params.dataIndex === coords.length - 1 ? 9 : 5,
          lineStyle: { width: 2, color: colors.accent },
          itemStyle: { color: colors.accent },
          markLine: {
            silent: true,
            symbol: "none",
            label: { show: false },
            lineStyle: { color: colors.textSecondary, type: "dashed", opacity: 0.55 },
            data: [{ xAxis: 50 }, { yAxis: 0 }],
          },
        },
        ...(last
          ? [
              {
                type: "scatter",
                data: [[last.value, last.momentum20d]],
                symbolSize: 11,
                itemStyle: { color: colors["sent-extreme-hot"] },
                z: 5,
              },
            ]
          : []),
      ],
    };
  }, [analytics?.clockTrail, colors]);

  const hasClock = (analytics?.clockTrail ?? []).some((p) => p.momentum20d != null);
  const pillars = analytics?.pillars ?? [];

  if (isLoading && !analytics) {
    return (
      <section className="sent-exec-grid" aria-busy="true" data-testid="sentiment-executive-strip">
        <div className="sent-card sent-exec-skeleton" />
        <div className="sent-card sent-exec-skeleton" />
      </section>
    );
  }
  if (!analytics) return null;

  const barTone = (score: number | null) =>
    score == null
      ? "var(--text-secondary)"
      : score >= 75
        ? "var(--regime-hot)"
        : score <= 25
          ? "var(--regime-cold)"
          : "var(--accent)";

  const renderPillar = (p: SentimentPillar) => {
    const barPct = p.score == null ? 0 : Math.min(100, Math.max(0, p.score));
    return (
      <button
        key={p.key}
        type="button"
        className="sent-pillar"
        onClick={() => onInspectPillar?.(p.key)}
      >
        <div className="sent-pillar__top">
          <span className="sent-pillar__name">
            {p.label}
            {p.weight > 0 ? <span className="sent-tag num">{fmtNum(p.weight * 100, 0, "%")}</span> : null}
          </span>
          <span className="sent-pillar__score num">
            {p.score == null ? "--" : `P${fmtNum(p.score, 1)}`}
            {p.contribution != null ? (
              <span className="sent-pillar__contrib"> ({fmtSigned(p.contribution, 1)})</span>
            ) : null}
          </span>
        </div>
        <div className="sent-pillar__track">
          <span className="sent-pillar__mid" />
          <span
            className="sent-pillar__fill"
            style={{ width: `${barPct}%`, background: barTone(p.score) }}
          />
        </div>
        <div className="sent-pillar__sub num">
          <span>参与 {p.participatingCount}/{p.totalCount} 成分</span>
          <span>进入指标明细 →</span>
        </div>
      </button>
    );
  };

  return (
    <section className="sent-exec-grid" data-testid="sentiment-executive-strip">
      <div className="sent-card">
        <header className="sent-card__head">
          <h4 className="sent-card__title">情绪周期时钟（水位 × 20日动量）</h4>
          <span className="sent-card__meta num">
            近 {analytics.clockTrail.length} 日轨迹
          </span>
        </header>
        {hasClock ? (
          <>
            <EChart option={clockOption} height={212} />
            <div className="sent-clock-legend">
              <span>↖ 左侧修复</span>
              <span>↗ 主升亢奋</span>
              <span>↘ 高位钝化</span>
              <span>↙ 冰点出清</span>
            </div>
          </>
        ) : (
          <p className="sent-trend__state num">有效历史不足 21 个交易日，暂不绘制周期时钟轨迹。</p>
        )}
      </div>

      <div className="sent-card">
        <header className="sent-card__head">
          <h4 className="sent-card__title">四大支柱拆解 &amp; 偏离贡献</h4>
          <span className="sent-card__meta num">
            结构分化度 σ = {fmtNum(analytics.dispersion, 1, "pt")}
          </span>
        </header>
        {pillars.length > 0 ? (
          <div className="sent-pillar-list">{pillars.map(renderPillar)}</div>
        ) : (
          <p className="sent-trend__state num">当日未登记成分拆解数据。</p>
        )}
      </div>
    </section>
  );
}
