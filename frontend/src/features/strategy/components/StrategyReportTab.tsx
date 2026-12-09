import { useMemo, useState } from "react";
import { Alert, Button, Checkbox, Skeleton, Tag } from "antd";
import { ReloadOutlined, PlayCircleOutlined } from "@ant-design/icons";
import { useTheme } from "@/app/theme-context";
import type { ThemePalette } from "@/app/theme";
import { fmtFixed, fmtMultiple, fmtSigned } from "@/shared/ui";
import { EChart } from "@/shared/ui/EChart";
import type {
  EquityPoint,
  StrategyBacktestResponse,
  StrategyConfig,
  StrategyEvaluateResponse,
} from "@/shared/api/strategy";
import { StrategyDiagnostics } from "./StrategyDiagnostics";
import "./StrategyReportTab.css";

export interface StrategyReportTabProps {
  config: StrategyConfig;
  onConfigChange?: (next: StrategyConfig) => void;
  evaluateData?: StrategyEvaluateResponse;
  backtestData?: StrategyBacktestResponse;
  backtestLoading: boolean;
  backtestError?: string | null;
  onRunBacktest: () => void;
}

interface RegimeVisual {
  label: string;
  colorKey: keyof Pick<
    ThemePalette,
    "regime-cold" | "regime-warming" | "regime-neutral" | "regime-hot" | "regime-cooling"
  >;
  fillInBackground: boolean;
}

const REGIME_MAP: Record<string, RegimeVisual> = {
  冰点: { label: "冰点", colorKey: "regime-cold", fillInBackground: true },
  cold: { label: "冰点", colorKey: "regime-cold", fillInBackground: true },
  修复: { label: "修复", colorKey: "regime-warming", fillInBackground: true },
  warming: { label: "修复", colorKey: "regime-warming", fillInBackground: true },
  中性: { label: "中性", colorKey: "regime-neutral", fillInBackground: false },
  neutral: { label: "中性", colorKey: "regime-neutral", fillInBackground: false },
  亢奋: { label: "亢奋", colorKey: "regime-hot", fillInBackground: true },
  hot: { label: "亢奋", colorKey: "regime-hot", fillInBackground: true },
  退潮: { label: "退潮", colorKey: "regime-cooling", fillInBackground: true },
  cooling: { label: "退潮", colorKey: "regime-cooling", fillInBackground: true },
};

function formatDateYmd(raw: string | null | undefined): string {
  if (!raw) return "--";
  const trimmed = raw.trim();
  if (trimmed.length >= 10) return trimmed.slice(0, 10);
  return trimmed || "--";
}

function resolveRegimeVisual(state: string | null | undefined): RegimeVisual | null {
  if (!state) return null;
  const trimmed = state.trim();
  return REGIME_MAP[trimmed] ?? REGIME_MAP[trimmed.toLowerCase()] ?? null;
}

function buildRegimeMarkAreas(
  points: EquityPoint[],
  colors: ThemePalette
): Array<[{ xAxis: string; itemStyle: { color: string } }, { xAxis: string }]> {
  const bands: Array<[{ xAxis: string; itemStyle: { color: string } }, { xAxis: string }]> = [];
  let runStart: string | null = null;
  let runEnd: string | null = null;
  let runColor: string | null = null;

  const flush = () => {
    if (runStart && runEnd && runColor) {
      bands.push([{ xAxis: runStart, itemStyle: { color: runColor } }, { xAxis: runEnd }]);
    }
    runStart = null;
    runEnd = null;
    runColor = null;
  };

  for (const pt of points) {
    const visual = resolveRegimeVisual(pt.regime_state);
    const nextColor = visual?.fillInBackground ? `${colors[visual.colorKey]}1f` : null;
    if (!nextColor) {
      flush();
      continue;
    }
    if (runColor === nextColor) {
      runEnd = pt.date;
    } else {
      flush();
      runStart = pt.date;
      runEnd = pt.date;
      runColor = nextColor;
    }
  }
  flush();
  return bands;
}

function resolveOosSplitDate(points: EquityPoint[], oosFrom: string | null): string | null {
  if (points.length === 0) return null;
  const dates = points.map((p) => p.date);
  const ymd = oosFrom ? formatDateYmd(oosFrom) : null;
  if (ymd && dates.includes(ymd)) return ymd;
  const firstOos = points.find((p) => p.is_oos);
  if (firstOos) return firstOos.date;
  if (ymd) {
    const firstAfter = dates.find((d) => d >= ymd);
    if (firstAfter) return firstAfter;
  }
  return null;
}

function buildEquityChartOption(
  backtestData: StrategyBacktestResponse,
  showRegimeBg: boolean,
  colors: ThemePalette
): Record<string, unknown> {
  const points = backtestData.equity_curve;
  const dates = points.map((p) => formatDateYmd(p.date));
  const strategyNavs = points.map((p) => p.strategy_nav);
  const benchmarkNavs = points.map((p) => p.benchmark_nav);
  const drawdowns = points.map((p) => p.drawdown_pct);
  const benchmarkName = `基准 (${backtestData.benchmark})`;
  const oosSplitDate = resolveOosSplitDate(
    points.map((p) => ({ ...p, date: formatDateYmd(p.date) })),
    backtestData.oos_from
  );
  const regimeBands = showRegimeBg
    ? buildRegimeMarkAreas(
        points.map((p) => ({ ...p, date: formatDateYmd(p.date) })),
        colors
      )
    : [];

  return {
    animation: false,
    tooltip: {
      trigger: "axis",
      confine: true,
      axisPointer: {
        type: "cross",
        link: [{ xAxisIndex: "all" }],
      },
      backgroundColor: colors.bgElevated,
      borderColor: colors.border,
      textStyle: { color: colors.textPrimary, fontSize: 12 },
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const first = list[0] as { dataIndex?: number } | undefined;
        const idx = typeof first?.dataIndex === "number" ? first.dataIndex : -1;
        const pt = idx >= 0 ? points[idx] : undefined;
        if (!pt) return "";

        const excessPct =
          Number.isFinite(pt.benchmark_nav) && pt.benchmark_nav > 0
            ? ((pt.strategy_nav / pt.benchmark_nav) - 1) * 100
            : null;
        const excessColor =
          excessPct == null ? colors.textSecondary : excessPct >= 0 ? colors.up : colors.down;
        const regimeInfo = resolveRegimeVisual(pt.regime_state);
        const regimeText = regimeInfo?.label ?? (pt.regime_state || "--");
        const phaseLabel = pt.is_oos ? "样本外 OOS" : "样本内 IS";

        const row = (label: string, val: string, valColor?: string) =>
          `<div style="display:flex;justify-content:space-between;align-items:center;gap:18px;line-height:1.6;">` +
          `<span style="color:${colors.textSecondary};">${label}</span>` +
          `<span class="num" style="color:${valColor ?? colors.textPrimary};font-weight:600;">${val}</span>` +
          `</div>`;

        return (
          `<div style="min-width:190px;">` +
          `<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:6px;padding-bottom:4px;border-bottom:1px solid ${colors.border};">` +
          `<span class="num" style="font-weight:600;">${formatDateYmd(pt.date)}</span>` +
          `<span style="font-size:11px;color:${pt.is_oos ? colors.accent : colors.textSecondary};">${phaseLabel}</span>` +
          `</div>` +
          row("策略净值", fmtFixed(pt.strategy_nav, 3)) +
          row(benchmarkName, fmtFixed(pt.benchmark_nav, 3)) +
          row("相对超额", fmtSigned(excessPct, 2, "%"), excessColor) +
          row("动态回撤", fmtFixed(pt.drawdown_pct, 2, "%"), colors.down) +
          row("五态环境", regimeText) +
          `</div>`
        );
      },
    },
    axisPointer: {
      link: [{ xAxisIndex: "all" }],
    },
    legend: {
      top: 2,
      left: 54,
      itemWidth: 16,
      itemHeight: 8,
      textStyle: { color: colors.textSecondary, fontSize: 12 },
      data: ["策略净值", benchmarkName, "动态回撤"],
    },
    grid: [
      { left: 54, right: 18, top: 34, height: "54%" },
      { left: 54, right: 18, top: "74%", height: "16%" },
    ],
    xAxis: [
      {
        type: "category",
        gridIndex: 0,
        data: dates,
        boundaryGap: false,
        axisLabel: { show: false },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: colors.border } },
      },
      {
        type: "category",
        gridIndex: 1,
        data: dates,
        boundaryGap: false,
        axisLabel: { color: colors.textSecondary, fontSize: 11, hideOverlap: true },
        axisLine: { lineStyle: { color: colors.border } },
      },
    ],
    yAxis: [
      {
        type: "value",
        gridIndex: 0,
        scale: true,
        axisLabel: {
          color: colors.textSecondary,
          fontSize: 11,
          formatter: (v: number) => fmtFixed(v, 2),
        },
        splitLine: { lineStyle: { color: colors.border, type: "dashed" } },
      },
      {
        type: "value",
        gridIndex: 1,
        max: 0,
        splitNumber: 2,
        axisLabel: {
          color: colors.textSecondary,
          fontSize: 11,
          formatter: (v: number) => `${fmtFixed(v, 0)}%`,
        },
        splitLine: { lineStyle: { color: colors.border, type: "dashed" } },
      },
    ],
    dataZoom: [
      {
        type: "inside",
        xAxisIndex: [0, 1],
      },
    ],
    series: [
      {
        name: "策略净值",
        type: "line",
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: strategyNavs,
        showSymbol: false,
        lineStyle: { width: 2, color: colors.accent },
        itemStyle: { color: colors.accent },
        markLine: oosSplitDate
          ? {
              symbol: ["none", "none"],
              silent: true,
              lineStyle: { color: colors.textSecondary, type: "dashed", width: 1.2 },
              label: {
                show: true,
                formatter: "样本外起点",
                position: "insideEndTop",
                color: colors.textSecondary,
                fontSize: 11,
              },
              data: [{ xAxis: oosSplitDate }],
            }
          : undefined,
        markArea:
          showRegimeBg && regimeBands.length > 0
            ? {
                silent: true,
                data: regimeBands,
              }
            : undefined,
      },
      {
        name: benchmarkName,
        type: "line",
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: benchmarkNavs,
        showSymbol: false,
        lineStyle: { width: 1.5, type: "dashed", color: colors.textSecondary },
        itemStyle: { color: colors.textSecondary },
      },
      {
        name: "动态回撤",
        type: "line",
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: drawdowns,
        showSymbol: false,
        lineStyle: { width: 1.2, color: colors.down },
        itemStyle: { color: colors.down },
        areaStyle: { color: `${colors.down}2e` },
      },
    ],
  };
}

function signedColor(value: number | null | undefined, colors: ThemePalette): string {
  if (value == null || !Number.isFinite(value) || value === 0) return colors.textSecondary;
  return value > 0 ? colors.up : colors.down;
}

export function StrategyReportTab({
  config,
  onConfigChange,
  evaluateData,
  backtestData,
  backtestLoading,
  backtestError,
  onRunBacktest,
}: StrategyReportTabProps) {
  const { colors } = useTheme();
  const [showRegimeBg, setShowRegimeBg] = useState(false);

  const chartOption = useMemo(() => {
    if (!backtestData || backtestData.equity_curve.length === 0) return null;
    return buildEquityChartOption(backtestData, showRegimeBg, colors);
  }, [backtestData, showRegimeBg, colors]);

  if (backtestLoading && !backtestData) {
    return (
      <div className="strategy-report" data-testid="strategy-report-loading">
        <div className="strategy-panel">
          <Skeleton active paragraph={{ rows: 2 }} />
        </div>
        <div className="strategy-panel">
          <Skeleton active paragraph={{ rows: 6 }} />
        </div>
      </div>
    );
  }

  if (backtestError && !backtestData) {
    return (
      <div className="strategy-report">
        <Alert
          type="error"
          showIcon
          message="回测运行失败"
          description={backtestError}
          action={
            <Button size="small" type="primary" icon={<ReloadOutlined />} onClick={onRunBacktest}>
              重试回测
            </Button>
          }
        />
      </div>
    );
  }

  if (!backtestData) {
    return (
      <div className="strategy-report">
        <div className="strategy-empty-box">
          <div style={{ fontSize: 15, fontWeight: 600, color: colors.textPrimary }}>尚未运行 PIT 样本外回测</div>
          <div style={{ fontSize: 13, color: colors.textSecondary, maxWidth: 460 }}>
            基于当前选股与风控参数运行历史点时 (Point-in-Time) 回测，检验样本外收益、最大回撤、参数高原与防过拟合审计。
          </div>
          <Button
            type="primary"
            icon={<PlayCircleOutlined />}
            data-testid="strategy-run-backtest-btn"
            onClick={onRunBacktest}
          >
            运行 PIT 回测
          </Button>
        </div>
      </div>
    );
  }

  const warningParts: string[] = [];
  if (backtestData.missing_reason) warningParts.push(backtestData.missing_reason);
  if (backtestData.insufficient_sample) {
    warningParts.push(`当前有效样本仅 ${backtestData.sample_count} 个交易点，统计显著性不足，以下指标仅供参考。`);
  }

  const windowRange =
    backtestData.window_from || backtestData.window_to
      ? `${formatDateYmd(backtestData.window_from)} ~ ${formatDateYmd(backtestData.window_to)}`
      : "--";

  return (
    <div className="strategy-report">
      {backtestError && (
        <Alert
          type="error"
          showIcon
          message="最新一次回测刷新失败"
          description={backtestError}
          action={
            <Button size="small" onClick={onRunBacktest}>
              重试
            </Button>
          }
        />
      )}

      {warningParts.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message="样本与数据提示"
          description={warningParts.join(" ")}
        />
      )}

      <div className="strategy-report__toolbar">
        <div className="strategy-report__meta">
          <Tag style={{ margin: 0 }}>基准 {backtestData.benchmark}</Tag>
          <span className="num">样本数 {backtestData.sample_count} 期</span>
          {backtestData.as_of && <span className="num">数据截至 {formatDateYmd(backtestData.as_of)}</span>}
        </div>
        <Button
          size="small"
          icon={<ReloadOutlined />}
          loading={backtestLoading}
          data-testid="strategy-run-backtest-btn"
          onClick={onRunBacktest}
        >
          重新运行回测
        </Button>
      </div>

      {/* 4 Headline KPI Cards */}
      <div className="strategy-report__kpis" data-testid="strategy-report-kpis">
        <div className="strategy-kpi-card">
          <div className="strategy-kpi-card__label">样本外年化收益</div>
          <div
            className="strategy-kpi-card__value num"
            style={{ color: signedColor(backtestData.cagr_pct.oos, colors) }}
          >
            {fmtSigned(backtestData.cagr_pct.oos, 1, "%")}
          </div>
          <div className="strategy-kpi-card__sub num">
            样本内 {fmtSigned(backtestData.cagr_pct.is_val, 1, "%")} · 基准 {fmtSigned(backtestData.cagr_pct.benchmark, 1, "%")}
          </div>
        </div>

        <div className="strategy-kpi-card">
          <div className="strategy-kpi-card__label">最大回撤</div>
          <div
            className="strategy-kpi-card__value num"
            style={{
              color:
                backtestData.max_drawdown_pct.oos == null
                  ? colors.textSecondary
                  : backtestData.max_drawdown_pct.oos < 0
                    ? colors.down
                    : colors.textPrimary,
            }}
          >
            {fmtFixed(backtestData.max_drawdown_pct.oos, 1, "%")}
          </div>
          <div className="strategy-kpi-card__sub num">
            基准同期 {fmtFixed(backtestData.max_drawdown_pct.benchmark, 1, "%")}
          </div>
        </div>

        <div className="strategy-kpi-card">
          <div className="strategy-kpi-card__label">夏普比率 (OOS)</div>
          <div
            className="strategy-kpi-card__value num"
            style={{
              color:
                backtestData.sharpe.oos == null
                  ? colors.textSecondary
                  : backtestData.sharpe.oos < 0
                    ? colors.down
                    : colors.textPrimary,
            }}
          >
            {fmtFixed(backtestData.sharpe.oos, 2)}
          </div>
          <div className="strategy-kpi-card__sub num">
            样本内 {fmtFixed(backtestData.sharpe.is_val, 2)} · 换手{" "}
            {backtestData.turnover_annual != null ? `${fmtMultiple(backtestData.turnover_annual, 1)}/年` : "--"}
          </div>
        </div>

        <div className="strategy-kpi-card">
          <div className="strategy-kpi-card__label">超额年化 Alpha</div>
          <div
            className="strategy-kpi-card__value num"
            style={{ color: signedColor(backtestData.alpha_pct.oos, colors) }}
          >
            {fmtSigned(backtestData.alpha_pct.oos, 1, "%")}
          </div>
          <div className="strategy-kpi-card__sub num">
            胜率 {backtestData.win_rate_pct.oos != null ? fmtFixed(backtestData.win_rate_pct.oos, 1, "%") : "--"}
          </div>
        </div>
      </div>

      {/* Primary ECharts Equity & Underwater Drawdown Chart */}
      <section className="strategy-panel" data-testid="strategy-equity-chart">
        <div className="strategy-panel__head">
          <h3 className="strategy-panel__title">净值曲线与水下回撤</h3>
          <Checkbox
            checked={showRegimeBg}
            data-testid="strategy-regime-bg-toggle"
            onChange={(e) => setShowRegimeBg(e.target.checked)}
          >
            <span style={{ fontSize: 12, color: colors.textSecondary }}>显示五态背景</span>
          </Checkbox>
        </div>

        {chartOption ? (
          <EChart option={chartOption} height={360} />
        ) : (
          <div style={{ padding: "48px 0", textAlign: "center", color: colors.textSecondary, fontSize: 13 }}>
            暂无净值曲线序列
          </div>
        )}

        <div className="strategy-panel__footer">
          <span>{backtestData.cost_note || "--"}</span>
          <span className="num">
            回测窗口 {windowRange}
            {backtestData.oos_from ? ` · 样本外起点 ${formatDateYmd(backtestData.oos_from)}` : ""}
          </span>
        </div>
      </section>

      {/* Focused Diagnostic Panel (1 at a time) */}
      <StrategyDiagnostics
        config={config}
        onConfigChange={onConfigChange}
        evaluateData={evaluateData}
        backtestData={backtestData}
      />
    </div>
  );
}
