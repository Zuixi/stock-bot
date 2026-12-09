import { useMemo, useState } from "react";
import { EChart } from "@/shared/ui/EChart";
import { formatCnDate } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { SectorSentimentItem, SentimentAnalytics } from "../api";
import { fmtNum, fmtSigned } from "../metricFormat";
import type { TrackedMetricTarget } from "./MetricTrackDrawer";

type LabTab = "extreme" | "turning" | "backtest" | "leading";

export interface SentimentQuantLabProps {
  analytics?: SentimentAnalytics | null;
  sectors?: SectorSentimentItem[];
  sectorsLoaded?: boolean;
  sectorsLoading?: boolean;
  onRequestSectorScan?: () => void;
  isLoading?: boolean;
  onTrackMetric: (target: TrackedMetricTarget) => void;
  onOpenSector: (industryCode: string) => void;
}

export function SentimentQuantLab({
  analytics,
  sectors = [],
  sectorsLoaded = false,
  sectorsLoading = false,
  onRequestSectorScan,
  isLoading = false,
  onTrackMetric,
  onOpenSector,
}: SentimentQuantLabProps) {
  const { colors } = useTheme();
  const [tab, setTab] = useState<LabTab>("extreme");
  const [scenarioKey, setScenarioKey] = useState<string>("cold_p15");
  const [horizonDays, setHorizonDays] = useState<number>(20);
  const [icSort, setIcSort] = useState<"ic5d" | "ic20d">("ic20d");

  const combinedExtremes = useMemo(() => {
    const marketItems = (analytics?.extremes ?? []).map((e) => ({
      id: `m-${e.key}`,
      scopeLabel: "全市场",
      label: e.label,
      percentile: e.percentile,
      direction: e.direction,
      detail: e.detail,
      asOf: e.asOf,
      onClick: () =>
        onTrackMetric({ kind: "industry_metric", metricKey: e.key, label: e.label }),
    }));
    const sectorItems = sectors
      .filter((s) => s.score != null && (s.score >= 85 || s.score <= 15))
      .map((s) => ({
        id: `s-${s.industryCode}`,
        scopeLabel: "申万一级",
        label: s.industryName,
        percentile: s.score as number,
        direction: (s.score as number) >= 85 ? ("extreme_hot" as const) : ("extreme_cold" as const),
        detail: `成交占比 ${fmtNum(s.amountSharePct, 2, "%")} · 站上MA20 ${fmtNum(s.aboveMa20Ratio, 1, "%")}`,
        asOf: s.asOf,
        onClick: () => onOpenSector(s.industryCode),
      }));
    return [...marketItems, ...sectorItems];
  }, [analytics?.extremes, sectors, onTrackMetric, onOpenSector]);

  const combinedTurning = useMemo(() => {
    const mkt = (analytics?.turningPoints ?? []).map((t) => ({
      id: `tm-${t.key}`,
      scopeLabel: "全市场",
      label: t.label,
      pattern: t.pattern,
      tone: t.tone,
      detail: t.detail,
      asOf: t.asOf,
      onClick: () =>
        onTrackMetric({ kind: "industry_metric", metricKey: t.key, label: t.label }),
    }));
    const sec = sectors
      .filter((s) => Boolean(s.turningSignal))
      .map((s) => ({
        id: `ts-${s.industryCode}`,
        scopeLabel: "申万一级",
        label: s.industryName,
        pattern: s.turningSignal as string,
        tone: (s.turningSignal ?? "").includes("拐点") ? ("warming" as const) : ("hot" as const),
        detail: `综合情绪 ${fmtNum(s.score, 1)} · 成交占比 ${fmtNum(s.amountSharePct, 2, "%")}`,
        asOf: s.asOf,
        onClick: () => onOpenSector(s.industryCode),
      }));
    return [...mkt, ...sec];
  }, [analytics?.turningPoints, sectors, onTrackMetric, onOpenSector]);

  const activeScenario = useMemo(() => {
    const list = analytics?.backtests ?? [];
    return list.find((s) => s.key === scenarioKey) ?? list[0] ?? null;
  }, [analytics?.backtests, scenarioKey]);

  const activeHorizon = useMemo(() => {
    if (!activeScenario) return null;
    return (
      activeScenario.horizons.find((h) => h.horizonDays === horizonDays) ??
      activeScenario.horizons[0] ??
      null
    );
  }, [activeScenario, horizonDays]);

  const histOption = useMemo(() => {
    const bins = activeHorizon?.bins ?? [];
    const labels = activeHorizon?.binLabels ?? [];
    return {
      animation: false,
      grid: { left: 32, right: 12, top: 20, bottom: 28 },
      tooltip: { trigger: "axis" },
      xAxis: { type: "category", data: labels, axisLabel: { fontSize: 10 } },
      yAxis: { type: "value", minInterval: 1 },
      series: [
        {
          type: "bar",
          data: bins.map((count, i) => ({
            value: count,
            itemStyle: { color: i >= 3 ? colors.up : colors.down },
          })),
          barMaxWidth: 28,
        },
      ],
    };
  }, [activeHorizon, colors]);

  const sortedLeading = useMemo(() => {
    const list = [...(analytics?.leadingIndicators ?? [])];
    list.sort((a, b) => ((b[icSort] ?? -9) - (a[icSort] ?? -9)));
    return list;
  }, [analytics?.leadingIndicators, icSort]);

  return (
    <section className="sent-lab" data-testid="sentiment-quant-lab">
      <header className="sent-lab__head">
        <div>
          <h3 className="sent-module__title">量化预警 · 拐点 · 历史回测与领先筛选</h3>
          <p className="sent-module__question">
            基于 PIT 已发布序列实时计算（无前视偏差），点击任意指标或板块查看连续走势折线图。
          </p>
        </div>
        <div className="sent-seg" role="tablist" aria-label="量化分析视图">
          {([
            ["extreme", `极端值信号 (${combinedExtremes.length})`],
            ["turning", `拐点检测 (${combinedTurning.length})`],
            ["backtest", "情绪-收益回测"],
            ["leading", "领先指标筛选"],
          ] as Array<[LabTab, string]>).map(([key, text]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              className={`sent-seg__btn${tab === key ? " sent-seg__btn--active" : ""}`}
              data-testid={`sentiment-lab-tab-${key}`}
              onClick={() => setTab(key)}
            >
              {text}
            </button>
          ))}
        </div>
      </header>

      <div className="sent-lab__body">
      {isLoading && !analytics ? (
        <p className="sent-trend__state num">正在计算量化预警、回测与领先性指标…</p>
      ) : null}

      {(tab === "extreme" || tab === "turning") && !sectorsLoaded && onRequestSectorScan ? (
        <div className="sent-lazy-bar">
          <span className="sent-module__note">
            当前默认仅扫描全市场（保障首屏秒开）；如需叠加 31 个申万一级行业扫描可按需加载：
          </span>
          <button
            type="button"
            className="sent-track-btn"
            disabled={sectorsLoading}
            onClick={onRequestSectorScan}
          >
            {sectorsLoading ? "行业扫描中…" : "叠加申万行业扫描"}
          </button>
        </div>
      ) : null}

      {tab === "extreme" ? (
        combinedExtremes.length === 0 ? (
          <p className="sent-trend__state">当前无极热（≥85/90分位）或极冷（≤15/10分位）越界项。</p>
        ) : (
          <table className="sent-table">
            <thead>
              <tr>
                <th>层级 / 标的</th>
                <th className="sent-th--num">分位</th>
                <th>越界说明</th>
              </tr>
            </thead>
            <tbody>
              {combinedExtremes.map((item) => (
                <tr key={item.id} className="sent-row sent-row--clickable" onClick={item.onClick}>
                  <td className="sent-cell-label">
                    <span className="sent-tag">{item.scopeLabel}</span> {item.label}
                    <span className="sent-track-btn">走势 ↗</span>
                  </td>
                  <td className="sent-cell-value num">
                    <span
                      className={`sent-tone-badge sent-tone-badge--${item.direction === "extreme_hot" ? "hot" : "cold"}`}
                    >
                      P{fmtNum(item.percentile, 1)} · {item.direction === "extreme_hot" ? "极热" : "极冷"}
                    </span>
                  </td>
                  <td className="sent-cell-meta num">
                    {item.detail}
                    {item.asOf ? ` · ${formatCnDate(item.asOf)}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      ) : null}

      {tab === "turning" ? (
        combinedTurning.length === 0 ? (
          <p className="sent-trend__state">近期未检测到缩量放量反转或情绪极值拐点。</p>
        ) : (
          <table className="sent-table">
            <thead>
              <tr>
                <th>层级 / 标的</th>
                <th>拐点形态</th>
                <th>触发依据</th>
              </tr>
            </thead>
            <tbody>
              {combinedTurning.map((item) => (
                <tr key={item.id} className="sent-row sent-row--clickable" onClick={item.onClick}>
                  <td className="sent-cell-label">
                    <span className="sent-tag">{item.scopeLabel}</span> {item.label}
                    <span className="sent-track-btn">走势 ↗</span>
                  </td>
                  <td>
                    <span className={`sent-tone-badge sent-tone-badge--${item.tone}`}>
                      {item.pattern}
                    </span>
                  </td>
                  <td className="sent-cell-meta num">
                    {item.detail}
                    {item.asOf ? ` · ${formatCnDate(item.asOf)}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      ) : null}

      {tab === "backtest" ? (
        <div className="sent-bt" data-testid="sentiment-backtest-pane">
          <div className="sent-bt__controls">
            <div className="sent-seg" role="group" aria-label="触发条件">
              {(analytics?.backtests ?? []).map((sc) => (
                <button
                  key={sc.key}
                  type="button"
                  className={`sent-seg__btn${activeScenario?.key === sc.key ? " sent-seg__btn--active" : ""}`}
                  onClick={() => setScenarioKey(sc.key)}
                >
                  {sc.label}
                </button>
              ))}
            </div>
            <div className="sent-seg" role="group" aria-label="持有窗口">
              {[5, 10, 20, 60].map((h) => (
                <button
                  key={h}
                  type="button"
                  className={`sent-seg__btn${horizonDays === h ? " sent-seg__btn--active" : ""}`}
                  onClick={() => setHorizonDays(h)}
                >
                  T+{h}
                </button>
              ))}
            </div>
          </div>
          {activeScenario ? <p className="sent-module__note">{activeScenario.description}</p> : null}
          {activeHorizon ? (
            <>
              <div className="sent-drawer__kpis num">
                <div className="sent-mini-kpi">
                  <span className="sent-mini-kpi__label">有效触发次数</span>
                  <strong className="sent-mini-kpi__val">{activeHorizon.sampleCount} 次</strong>
                  <span className="sent-mini-kpi__sub">样本 &lt; 5 不输出胜率</span>
                </div>
                <div className="sent-mini-kpi">
                  <span className="sent-mini-kpi__label">T+{activeHorizon.horizonDays} 胜率</span>
                  <strong className="sent-mini-kpi__val">
                    {fmtNum(activeHorizon.winRate, 1, "%")}
                  </strong>
                  <span className="sent-mini-kpi__sub">
                    盈亏比 {fmtNum(activeHorizon.payoffRatio, 2)}
                  </span>
                </div>
                <div className="sent-mini-kpi">
                  <span className="sent-mini-kpi__label">中位收益率</span>
                  <strong className="sent-mini-kpi__val">
                    {fmtSigned(activeHorizon.medianReturnPct, 2, "%")}
                  </strong>
                  <span className="sent-mini-kpi__sub">
                    均值 {fmtSigned(activeHorizon.meanReturnPct, 2, "%")}
                  </span>
                </div>
                <div className="sent-mini-kpi">
                  <span className="sent-mini-kpi__label">P05 尾险 / P95 上沿</span>
                  <strong className="sent-mini-kpi__val">
                    {fmtSigned(activeHorizon.p05ReturnPct, 2, "%")}
                  </strong>
                  <span className="sent-mini-kpi__sub">
                    P95 {fmtSigned(activeHorizon.p95ReturnPct, 2, "%")}
                  </span>
                </div>
              </div>
              {activeHorizon.bins.length > 0 ? (
                <div className="sent-bt__grid">
                  <div className="sent-card">
                    <h4 className="sent-card__title">收益分布直方图</h4>
                    <EChart option={histOption} height={190} />
                  </div>
                  <div className="sent-card">
                    <h4 className="sent-card__title">最近触发事件</h4>
                    <table className="sent-table">
                      <thead>
                        <tr>
                          <th>触发日</th>
                          <th>当时读数</th>
                          <th className="sent-th--num">T+{activeHorizon.horizonDays} 收益</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeHorizon.recentEvents.map((ev) => (
                          <tr key={ev.triggerDate} className="sent-row">
                            <td className="num">{formatCnDate(ev.triggerDate)}</td>
                            <td className="num">{ev.reading}</td>
                            <td className="sent-cell-value num">
                              {fmtSigned(ev.forwardReturnPct, 2, "%")}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : (
                <p className="sent-trend__state num">历史样本不足，暂不绘制收益分布。</p>
              )}
            </>
          ) : (
            <p className="sent-trend__state num">暂无可回测序列。</p>
          )}
        </div>
      ) : null}

      {tab === "leading" ? (
        <div data-testid="sentiment-leading-pane">
          <div className="sent-bt__controls">
            <span className="sent-module__note">
              按各指标与 {analytics?.benchmarkName ?? "基准"} 未来收益的 Spearman Rank IC 排序（点击行查看连续走势）：
            </span>
            <div className="sent-seg" role="group" aria-label="领先排序">
              <button
                type="button"
                className={`sent-seg__btn${icSort === "ic5d" ? " sent-seg__btn--active" : ""}`}
                onClick={() => setIcSort("ic5d")}
              >
                按 T+5 排序
              </button>
              <button
                type="button"
                className={`sent-seg__btn${icSort === "ic20d" ? " sent-seg__btn--active" : ""}`}
                onClick={() => setIcSort("ic20d")}
              >
                按 T+20 排序
              </button>
            </div>
          </div>
          {sortedLeading.length === 0 ? (
            <p className="sent-trend__state num">暂无可计算的领先指标样本。</p>
          ) : (
            <table className="sent-table">
              <thead>
                <tr>
                  <th>情绪指标（点击看走势）</th>
                  <th className="sent-th--num">T+5 IC</th>
                  <th className="sent-th--num">T+10 IC</th>
                  <th className="sent-th--num">T+20 IC</th>
                  <th>样本 / 结论</th>
                </tr>
              </thead>
              <tbody>
                {sortedLeading.map((item) => (
                  <tr
                    key={item.metricKey}
                    className="sent-row sent-row--clickable"
                    onClick={() =>
                      onTrackMetric({
                        kind: "industry_metric",
                        metricKey: item.metricKey,
                        label: item.label,
                      })
                    }
                  >
                    <td className="sent-cell-label">
                      {item.label}
                      <span className="sent-track-btn">走势 ↗</span>
                    </td>
                    <td className="sent-cell-value num">{fmtSigned(item.ic5d, 3)}</td>
                    <td className="sent-cell-value num">{fmtSigned(item.ic10d, 3)}</td>
                    <td className="sent-cell-value num">{fmtSigned(item.ic20d, 3)}</td>
                    <td className="sent-cell-meta num">
                      <span className="sent-tag">{item.leadTag}</span> n={item.sampleCount}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : null}
      </div>
    </section>
  );
}
