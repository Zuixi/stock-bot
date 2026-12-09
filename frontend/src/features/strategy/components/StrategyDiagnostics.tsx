import { useMemo, useState } from "react";
import { Segmented, Tag, Tooltip } from "antd";
import { CheckCircleFilled, ExclamationCircleFilled } from "@ant-design/icons";
import { useTheme } from "@/app/theme-context";
import type { ThemePalette } from "@/app/theme";
import { fmtFixed, fmtSigned } from "@/shared/ui";
import type {
  PlateauCell,
  StrategyBacktestResponse,
  StrategyConfig,
  StrategyEvaluateResponse,
  WeightingMode,
} from "@/shared/api/strategy";
import "./StrategyReportTab.css";

type DiagTabKey = "monthly" | "plateau" | "risk" | "audit";

export interface StrategyDiagnosticsProps {
  config: StrategyConfig;
  onConfigChange?: (next: StrategyConfig) => void;
  evaluateData?: StrategyEvaluateResponse;
  backtestData: StrategyBacktestResponse;
}

const DIAG_OPTIONS: Array<{ value: DiagTabKey; label: string }> = [
  { value: "monthly", label: "月度收益" },
  { value: "plateau", label: "参数稳健性" },
  { value: "risk", label: "行业与相关性" },
  { value: "audit", label: "PIT 审计" },
];

const WEIGHTING_OPTIONS: Array<{ value: WeightingMode; label: string }> = [
  { value: "confidence", label: "置信度加权" },
  { value: "inverse_vol", label: "逆波动率" },
  { value: "equal", label: "等权" },
  { value: "industry_cap", label: "行业中性" },
];

const MONTH_LABELS = ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"];

function heatCellStyle(val: number | null, colors: ThemePalette): React.CSSProperties {
  if (val == null || !Number.isFinite(val)) {
    return { color: colors.textSecondary };
  }
  if (val === 0) {
    return { color: colors.textSecondary };
  }
  const abs = Math.min(Math.abs(val), 15);
  const ratio = abs / 15;
  // Subtle tint alpha in [0x12 .. 0x33] so text retains strong contrast in light & dark themes
  const alphaInt = Math.round(18 + ratio * 33);
  const alphaHex = alphaInt.toString(16).padStart(2, "0");
  const base = val > 0 ? colors.up : colors.down;
  return {
    backgroundColor: `${base}${alphaHex}`,
    color: base,
    fontWeight: Math.abs(val) >= 5 ? 600 : 400,
  };
}

function plateauCellStyle(cell: PlateauCell | undefined, colors: ThemePalette): React.CSSProperties {
  if (!cell || cell.sharpe_oos == null || !Number.isFinite(cell.sharpe_oos)) {
    return { color: colors.textSecondary };
  }
  const s = cell.sharpe_oos;
  let backgroundColor = "transparent";
  let color = colors.textPrimary;
  if (s >= 1.2) {
    backgroundColor = `${colors.up}2c`;
    color = colors.up;
  } else if (s >= 0.6) {
    backgroundColor = `${colors.up}18`;
    color = colors.up;
  } else if (s < 0) {
    backgroundColor = `${colors.down}24`;
    color = colors.down;
  }
  return {
    backgroundColor,
    color,
    fontWeight: cell.is_current ? 700 : 500,
    boxShadow: cell.is_current ? `inset 0 0 0 2px ${colors.accent}` : undefined,
  };
}

function MonthlyHeatmapPanel({ backtestData, colors }: { backtestData: StrategyBacktestResponse; colors: ThemePalette }) {
  const rows = backtestData.monthly_returns;
  if (rows.length === 0) {
    return (
      <div data-testid="strategy-diag-monthly" style={{ padding: "24px 0", textAlign: "center", color: colors.textSecondary }}>
        暂无月度收益分解数据
      </div>
    );
  }

  return (
    <div data-testid="strategy-diag-monthly">
      <div className="strategy-diag-table-wrap">
        <table className="strategy-heatmap-table">
          <thead>
            <tr>
              <th style={{ textAlign: "left", paddingLeft: 10 }}>年份</th>
              {MONTH_LABELS.map((m) => (
                <th key={m}>{m}</th>
              ))}
              <th>全年</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.year}>
                <td className="strategy-heatmap-table__row-label num">
                  <span>{row.year}</span>
                  {row.is_oos_year && (
                    <Tooltip title="样本外 (OOS) 年份">
                      <span style={{ color: colors.accent, marginLeft: 4 }}>*</span>
                    </Tooltip>
                  )}
                </td>
                {MONTH_LABELS.map((_, idx) => {
                  const val = row.months[idx] ?? null;
                  return (
                    <td key={idx} className="num" style={heatCellStyle(val, colors)}>
                      {val == null ? "--" : fmtSigned(val, 1, "%")}
                    </td>
                  );
                })}
                <td className="num" style={{ ...heatCellStyle(row.annual_pct, colors), fontWeight: 600 }}>
                  {row.annual_pct == null ? "--" : fmtSigned(row.annual_pct, 1, "%")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div style={{ marginTop: 8, fontSize: 12, color: colors.textSecondary }}>
        注：标有 <span style={{ color: colors.accent, fontWeight: 600 }}>*</span> 的年份包含样本外 (OOS) 区间；红涨绿跌反映月度净值变动。
      </div>
    </div>
  );
}

function PlateauMatrixPanel({ backtestData, colors }: { backtestData: StrategyBacktestResponse; colors: ThemePalette }) {
  const { roeValues, peValues, lookup } = useMemo(() => {
    const roeSet = new Set<number>();
    const peSet = new Set<number>();
    const map = new Map<string, PlateauCell>();
    for (const cell of backtestData.plateau) {
      roeSet.add(cell.roe_min);
      peSet.add(cell.pe_max);
      map.set(`${cell.roe_min}|${cell.pe_max}`, cell);
    }
    return {
      roeValues: [...roeSet].sort((a, b) => a - b),
      peValues: [...peSet].sort((a, b) => a - b),
      lookup: map,
    };
  }, [backtestData.plateau]);

  if (backtestData.plateau.length === 0) {
    return (
      <div data-testid="strategy-diag-plateau" style={{ padding: "24px 0", textAlign: "center", color: colors.textSecondary }}>
        暂无参数稳健性矩阵数据
      </div>
    );
  }

  return (
    <div data-testid="strategy-diag-plateau">
      <div className="strategy-diag-table-wrap">
        <table className="strategy-heatmap-table">
          <thead>
            <tr>
              <th style={{ textAlign: "left", paddingLeft: 10 }}>ROE 下限 \ PE 上限</th>
              {peValues.map((pe) => (
                <th key={pe} className="num">
                  PE ≤ {fmtFixed(pe, 0)}x
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {roeValues.map((roe) => (
              <tr key={roe}>
                <td className="strategy-heatmap-table__row-label num">ROE ≥ {fmtFixed(roe, 0)}%</td>
                {peValues.map((pe) => {
                  const cell = lookup.get(`${roe}|${pe}`);
                  const sharpeText = cell?.sharpe_oos != null ? fmtFixed(cell.sharpe_oos, 2) : "--";
                  return (
                    <td key={pe} className="num" style={plateauCellStyle(cell, colors)}>
                      {cell?.is_current ? `★ ${sharpeText}` : sharpeText}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div style={{ marginTop: 8, fontSize: 12, color: colors.textSecondary }}>
        单元格展示样本外夏普比率 (OOS Sharpe)；<span style={{ color: colors.accent, fontWeight: 600 }}>★</span> 为当前参数组合。相邻网格平稳高于 0.6 表明处于参数高原，避免孤立尖峰过拟合。
      </div>
    </div>
  );
}

function RiskExposurePanel({
  config,
  onConfigChange,
  evaluateData,
  colors,
}: {
  config: StrategyConfig;
  onConfigChange?: (next: StrategyConfig) => void;
  evaluateData?: StrategyEvaluateResponse;
  colors: ThemePalette;
}) {
  const exposures = evaluateData?.industry_exposure ?? [];
  const pairs = evaluateData?.correlation_pairs ?? [];
  const maxBarPct = useMemo(() => {
    let peak = 25;
    for (const row of exposures) {
      if (row.weight_pct > peak) peak = row.weight_pct;
      if (row.benchmark_pct > peak) peak = row.benchmark_pct;
    }
    return peak;
  }, [exposures]);

  const handleWeightingChange = (nextMode: WeightingMode) => {
    if (!onConfigChange || nextMode === config.regime.weighting_mode) return;
    onConfigChange({
      ...config,
      regime: {
        ...config.regime,
        weighting_mode: nextMode,
      },
    });
  };

  return (
    <div data-testid="strategy-diag-risk" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="strategy-panel__head">
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span style={{ fontSize: 12, color: colors.textSecondary }}>组合加权方式</span>
          <div data-testid="strategy-risk-weighting">
            <Segmented<WeightingMode>
              size="small"
              value={config.regime.weighting_mode}
              options={WEIGHTING_OPTIONS}
              onChange={(val) => handleWeightingChange(val)}
            />
          </div>
        </div>
      </div>

      <div className="strategy-risk-stats">
        <div className="strategy-risk-stat">
          <span className="strategy-risk-stat__label">组合年化波动估算</span>
          <span className="strategy-risk-stat__value num">
            {evaluateData?.portfolio_vol_est_pct != null ? fmtFixed(evaluateData.portfolio_vol_est_pct, 1, "%") : "--"}
          </span>
        </div>
        <div className="strategy-risk-stat">
          <span className="strategy-risk-stat__label">持仓集中度 (HHI)</span>
          <span className="strategy-risk-stat__value num">
            {evaluateData?.concentration_hhi != null ? fmtFixed(evaluateData.concentration_hhi, 3) : "--"}
          </span>
        </div>
        <div className="strategy-risk-stat">
          <span className="strategy-risk-stat__label">现金缓冲比例</span>
          <span className="strategy-risk-stat__value num">
            {evaluateData?.cash_buffer_pct != null ? fmtFixed(evaluateData.cash_buffer_pct, 1, "%") : "--"}
          </span>
        </div>
      </div>

      <div className="strategy-risk-grid">
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: colors.textPrimary }}>
            申万一级行业暴露 vs 基准
          </div>
          {exposures.length === 0 ? (
            <div style={{ fontSize: 12, color: colors.textSecondary, padding: "12px 0" }}>暂无行业暴露数据</div>
          ) : (
            <div className="strategy-risk-bars">
              {exposures.map((item) => {
                const fillWidth = Math.min(100, Math.max(0, (item.weight_pct / maxBarPct) * 100));
                const benchLeft = Math.min(100, Math.max(0, (item.benchmark_pct / maxBarPct) * 100));
                const activeColor = item.active_pct > 0 ? colors.up : item.active_pct < 0 ? colors.down : colors.textSecondary;
                return (
                  <div key={item.sw_l1} className="strategy-risk-bar-row">
                    <div className="strategy-risk-bar-row__top">
                      <span style={{ color: colors.textPrimary }}>
                        {item.sw_l1}
                        <span style={{ color: colors.textSecondary, marginLeft: 6 }}>({item.count}只)</span>
                      </span>
                      <span className="num" style={{ color: colors.textSecondary }}>
                        组合 {fmtFixed(item.weight_pct, 1, "%")} · 基准 {fmtFixed(item.benchmark_pct, 1, "%")} ·{" "}
                        <span style={{ color: activeColor }}>偏离 {fmtSigned(item.active_pct, 1, "%")}</span>
                      </span>
                    </div>
                    <div className="strategy-risk-bar-track">
                      <div className="strategy-risk-bar-fill" style={{ width: `${fillWidth}%` }} />
                      <Tooltip title={`基准权重 ${fmtFixed(item.benchmark_pct, 1, "%")}`}>
                        <div className="strategy-risk-bar-bench" style={{ left: `${benchLeft}%` }} />
                      </Tooltip>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: colors.textPrimary }}>
            60D 滚动相关性预警（ρ ≥ 0.70 标红提示）
          </div>
          {pairs.length === 0 ? (
            <div style={{ fontSize: 12, color: colors.textSecondary, padding: "12px 0" }}>暂无高相关性配对数据</div>
          ) : (
            <div className="strategy-corr-list">
              {pairs.map((pair) => (
                <div
                  key={`${pair.symbol_a}-${pair.symbol_b}`}
                  className="strategy-corr-row"
                  style={
                    pair.warning
                      ? { borderColor: `${colors.up}66`, backgroundColor: `${colors.up}10` }
                      : undefined
                  }
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ color: colors.textPrimary, fontWeight: 500 }}>
                      {pair.name_a} ({pair.symbol_a}) ↔ {pair.name_b} ({pair.symbol_b})
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
                    {pair.warning && <Tag color="error" style={{ margin: 0 }}>高相关预警</Tag>}
                    <span
                      className="num"
                      style={{
                        fontWeight: 600,
                        color: pair.warning ? colors.up : colors.textPrimary,
                      }}
                    >
                      ρ = {fmtFixed(pair.corr, 2)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function PitAuditPanel({ backtestData, colors }: { backtestData: StrategyBacktestResponse; colors: ThemePalette }) {
  const items = backtestData.audit;
  if (items.length === 0) {
    return (
      <div data-testid="strategy-diag-audit" style={{ padding: "24px 0", textAlign: "center", color: colors.textSecondary }}>
        暂无 PIT 审计项
      </div>
    );
  }
  const passedCount = items.filter((it) => it.passed).length;

  return (
    <div data-testid="strategy-diag-audit" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div style={{ fontSize: 12, color: colors.textSecondary }}>
        已通过 <span className="num" style={{ color: colors.textPrimary, fontWeight: 600 }}>{passedCount}/{items.length}</span> 项 PIT 与防过拟合检查
      </div>
      <div className="strategy-audit-list">
        {items.map((item) => (
          <div key={item.key} className="strategy-audit-item">
            {item.passed ? (
              <CheckCircleFilled style={{ color: colors.down, fontSize: 16, marginTop: 2, flexShrink: 0 }} />
            ) : (
              <ExclamationCircleFilled style={{ color: colors["sent-extreme-hot"], fontSize: 16, marginTop: 2, flexShrink: 0 }} />
            )}
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <span style={{ fontWeight: 600, fontSize: 13, color: colors.textPrimary }}>{item.title}</span>
                <Tag color={item.passed ? "success" : "warning"} style={{ margin: 0 }}>
                  {item.passed ? "通过" : "警示"}
                </Tag>
              </div>
              <div style={{ fontSize: 12, color: colors.textSecondary, marginTop: 3 }}>{item.detail}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function StrategyDiagnostics({
  config,
  onConfigChange,
  evaluateData,
  backtestData,
}: StrategyDiagnosticsProps) {
  const { colors } = useTheme();
  const [activeDiag, setActiveDiag] = useState<DiagTabKey>("monthly");

  return (
    <section className="strategy-panel" aria-label="回测诊断面板">
      <div className="strategy-panel__head">
        <h3 className="strategy-panel__title">回测深度诊断</h3>
        <div data-testid="strategy-diag-tabs">
          <Segmented<DiagTabKey>
            value={activeDiag}
            options={DIAG_OPTIONS}
            onChange={(val) => setActiveDiag(val)}
          />
        </div>
      </div>

      {activeDiag === "monthly" && <MonthlyHeatmapPanel backtestData={backtestData} colors={colors} />}
      {activeDiag === "plateau" && <PlateauMatrixPanel backtestData={backtestData} colors={colors} />}
      {activeDiag === "risk" && (
        <RiskExposurePanel
          config={config}
          onConfigChange={onConfigChange}
          evaluateData={evaluateData}
          colors={colors}
        />
      )}
      {activeDiag === "audit" && <PitAuditPanel backtestData={backtestData} colors={colors} />}
    </section>
  );
}
