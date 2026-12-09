import { useMemo, useState } from "react";
import { Select, Slider, Switch } from "antd";
import { DownOutlined, RightOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import type {
  FactorRules,
  FunnelStage,
  RegimeOverlayRules,
  StrategyConfig,
  StrategyEvaluateResponse,
  StrategyHoldingSignal,
  UniverseRules,
  WeightingMode,
} from "@/shared/api/strategy";
import { fetchSwIndustryTree } from "@/shared/api/swIndustry";
import { QUERY_KEYS } from "@/shared/api/queryKeys";
import { fmtFixed, fmtMultiple } from "@/shared/ui";

export interface StrategyRulesTabProps {
  config: StrategyConfig;
  onChange: (next: StrategyConfig) => void;
  evaluateData?: StrategyEvaluateResponse;
  evaluateLoading: boolean;
  onSelectSignal: (signal: StrategyHoldingSignal) => void;
}

const DEFAULT_FUNNEL_LABELS: Array<{ key: string; label: string }> = [
  { key: "universe", label: "全市场 A 股" },
  { key: "risk_excluded", label: "硬排雷后" },
  { key: "liquidity", label: "流动性过滤" },
  { key: "factor", label: "因子筛选" },
  { key: "target", label: "最终目标组合" },
];

const WEIGHTING_OPTIONS: Array<{ value: WeightingMode; label: string }> = [
  { value: "confidence", label: "按置信度加权" },
  { value: "inverse_vol", label: "波动率倒数加权" },
  { value: "equal", label: "等权重分配" },
  { value: "industry_cap", label: "行业均衡上限" },
];

function WeightingLabel(mode: WeightingMode): string {
  return WEIGHTING_OPTIONS.find((o) => o.value === mode)?.label ?? mode;
}

function summarizeUniverse(u: UniverseRules): string {
  const flags: string[] = [];
  if (u.exclude_st) flags.push("去ST");
  if (u.exclude_regulatory) flags.push("去监管风险");
  if (u.exclude_company_red_flags !== false) flags.push("去质押/非标红线");
  if (u.exclude_bse) flags.push("去北交所");
  flags.push(`上市≥${u.exclude_new_days}天`);
  flags.push(`日均成交≥${fmtFixed(u.min_avg_amount_yi, 1, "亿")}`);
  if (u.sw_l1_allow.length > 0) flags.push(`限定${u.sw_l1_allow.length}个行业`);
  return flags.join(" · ");
}

function summarizeFactors(f: FactorRules): string {
  const parts: string[] = [];
  if (f.max_pe_ttm !== null) parts.push(`PE≤${fmtFixed(f.max_pe_ttm, 0)}`);
  if (f.min_roe !== null) parts.push(`ROE≥${fmtFixed(f.min_roe, 0, "%")}`);
  if (f.min_ocf_to_net_profit !== null && f.min_ocf_to_net_profit !== undefined) {
    parts.push(`净现比≥${fmtFixed(f.min_ocf_to_net_profit, 1)}`);
  }
  if (f.max_pb !== null) parts.push(`PB≤${fmtFixed(f.max_pb, 1)}`);
  if (f.min_dv_ratio !== null) parts.push(`股息≥${fmtFixed(f.min_dv_ratio, 1, "%")}`);
  if (f.min_trend_r2 !== null) parts.push(`R²≥${fmtFixed(f.min_trend_r2, 2)}`);
  if (f.require_ma_bullish) parts.push("均线多头");
  return parts.length > 0 ? parts.join(" · ") : "全指标自由排序";
}

function summarizeRegime(r: RegimeOverlayRules): string {
  return `冰点 ${Math.round(r.cold_max_pos * 100)}% / 修复 ${Math.round(r.warming_max_pos * 100)}% · 止损 ${fmtFixed(r.stop_loss_pct, 0, "%")} · 最多 ${r.max_holdings} 只 · ${WeightingLabel(r.weighting_mode)}`;
}

interface NullableSliderProps {
  label: string;
  value: number | null;
  defaultValue: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  digits?: number;
  onChange: (next: number | null) => void;
}

function NullableSlider({
  label,
  value,
  defaultValue,
  min,
  max,
  step,
  unit,
  digits = 1,
  onChange,
}: NullableSliderProps) {
  const enabled = value !== null;
  return (
    <div className="strategy-param-item">
      <div className="strategy-param-item__top">
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <Switch
            size="small"
            checked={enabled}
            onChange={(checked) => onChange(checked ? defaultValue : null)}
          />
          <span>{label}</span>
        </span>
        <span className="strategy-param-item__val num">
          {enabled ? fmtFixed(value, digits, unit) : "不限"}
        </span>
      </div>
      <Slider
        min={min}
        max={max}
        step={step}
        disabled={!enabled}
        value={enabled ? value : defaultValue}
        onChange={(v) => onChange(v)}
      />
    </div>
  );
}

export function StrategyRulesTab({
  config,
  onChange,
  evaluateData,
  evaluateLoading,
  onSelectSignal,
}: StrategyRulesTabProps) {
  const [openStep, setOpenStep] = useState<number | null>(0);

  const swTreeQuery = useQuery({
    queryKey: QUERY_KEYS.swIndustryTree,
    queryFn: fetchSwIndustryTree,
    staleTime: 10 * 60_000,
    retry: 1,
  });

  const swOptions = useMemo(() => {
    const names = new Set<string>();
    for (const node of swTreeQuery.data ?? []) {
      if (node.name) names.add(node.name);
    }
    for (const selected of config.universe.sw_l1_allow) {
      if (selected) names.add(selected);
    }
    return Array.from(names).map((name) => ({ label: name, value: name }));
  }, [swTreeQuery.data, config.universe.sw_l1_allow]);

  const funnelStages: Array<Partial<FunnelStage> & { key: string; label: string }> = useMemo(() => {
    if (evaluateData?.funnel && evaluateData.funnel.length > 0) {
      return evaluateData.funnel;
    }
    return DEFAULT_FUNNEL_LABELS;
  }, [evaluateData?.funnel]);

  const updateUniverse = <K extends keyof UniverseRules>(key: K, value: UniverseRules[K]) => {
    onChange({
      ...config,
      universe: { ...config.universe, [key]: value },
    });
  };

  const updateFactors = <K extends keyof FactorRules>(key: K, value: FactorRules[K]) => {
    onChange({
      ...config,
      factors: { ...config.factors, [key]: value },
    });
  };

  const updateRegime = <K extends keyof RegimeOverlayRules>(key: K, value: RegimeOverlayRules[K]) => {
    onChange({
      ...config,
      regime: { ...config.regime, [key]: value },
    });
  };

  const stepRemainCount = (stepIdx: number): string => {
    const stageIdx = stepIdx === 0 ? 2 : stepIdx === 1 ? 3 : 4;
    const stage = evaluateData?.funnel?.[stageIdx];
    if (!stage) return evaluateLoading ? "计算中…" : "--";
    return `剩 ${stage.count.toLocaleString("zh-CN")} 只`;
  };

  const weightTotalPct = Math.round(
    (config.factors.weight_quality +
      config.factors.weight_value +
      config.factors.weight_trend +
      config.factors.weight_liquidity) *
      100
  );

  const previewSignals = (evaluateData?.signals ?? []).slice(0, 5);

  const toggleStep = (idx: number) => {
    setOpenStep((prev) => (prev === idx ? null : idx));
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      {/* 5-node pure-number horizontal funnel ribbon */}
      <div className="strategy-funnel" data-testid="strategy-funnel-strip">
        {funnelStages.map((stage) => (
          <div className="strategy-funnel__node" key={stage.key} title={stage.hint}>
            <span className="strategy-funnel__label">{stage.label}</span>
            <div className="strategy-funnel__metric">
              <span className="strategy-funnel__count num">
                {typeof stage.count === "number" ? stage.count.toLocaleString("zh-CN") : "--"}
              </span>
              {typeof stage.ratio_pct === "number" && (
                <span className="strategy-funnel__ratio num">
                  {fmtFixed(stage.ratio_pct, 1, "%")}
                </span>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Single-column Accordion: at most ONE step expanded at a time */}
      <div className="strategy-accordion">
        {/* Step 01 */}
        <div className="strategy-step">
          <button
            type="button"
            className="strategy-step__head"
            data-testid="strategy-step-0"
            aria-expanded={openStep === 0}
            onClick={() => toggleStep(0)}
          >
            <div className="strategy-step__main">
              <span className="strategy-step__num num">01</span>
              <span className="strategy-step__title">选股范围与排雷</span>
              {openStep !== 0 && (
                <span className="strategy-step__summary">{summarizeUniverse(config.universe)}</span>
              )}
            </div>
            <div className="strategy-step__meta">
              <span className="num">{stepRemainCount(0)}</span>
              {openStep === 0 ? <DownOutlined /> : <RightOutlined />}
            </div>
          </button>

          {openStep === 0 && (
            <div className="strategy-step__body">
              <div className="strategy-switch-list">
                <label className="strategy-switch-item">
                  <Switch
                    size="small"
                    checked={config.universe.exclude_st}
                    onChange={(v) => updateUniverse("exclude_st", v)}
                  />
                  <span>剔除 ST / *ST</span>
                </label>
                <label className="strategy-switch-item">
                  <Switch
                    size="small"
                    checked={config.universe.exclude_regulatory}
                    onChange={(v) => updateUniverse("exclude_regulatory", v)}
                  />
                  <span>剔除近期监管风险</span>
                </label>
                <label className="strategy-switch-item">
                  <Switch
                    size="small"
                    checked={config.universe.exclude_company_red_flags !== false}
                    onChange={(v) => updateUniverse("exclude_company_red_flags", v)}
                  />
                  <span>剔除公司排雷红线（高质押/非标审计）</span>
                </label>
                <label className="strategy-switch-item">
                  <Switch
                    size="small"
                    checked={config.universe.exclude_bse}
                    onChange={(v) => updateUniverse("exclude_bse", v)}
                  />
                  <span>剔除北交所</span>
                </label>
              </div>

              <div className="strategy-param-grid">
                <div className="strategy-param-item">
                  <div className="strategy-param-item__top">
                    <span>上市满天数</span>
                    <span className="strategy-param-item__val num">
                      {`${config.universe.exclude_new_days} 天`}
                    </span>
                  </div>
                  <Slider
                    min={0}
                    max={365}
                    step={15}
                    value={config.universe.exclude_new_days}
                    onChange={(v) => updateUniverse("exclude_new_days", v)}
                  />
                </div>

                <div className="strategy-param-item">
                  <div className="strategy-param-item__top">
                    <span>解禁回避窗口</span>
                    <span className="strategy-param-item__val num">
                      {`${config.universe.exclude_unlock_days} 天`}
                    </span>
                  </div>
                  <Slider
                    min={0}
                    max={180}
                    step={10}
                    value={config.universe.exclude_unlock_days}
                    onChange={(v) => updateUniverse("exclude_unlock_days", v)}
                  />
                </div>

                <div className="strategy-param-item">
                  <div className="strategy-param-item__top">
                    <span>日均成交额下限</span>
                    <span className="strategy-param-item__val num">
                      {fmtFixed(config.universe.min_avg_amount_yi, 1, " 亿")}
                    </span>
                  </div>
                  <Slider
                    min={0}
                    max={10}
                    step={0.2}
                    value={config.universe.min_avg_amount_yi}
                    onChange={(v) => updateUniverse("min_avg_amount_yi", v)}
                  />
                </div>
              </div>

              <div className="strategy-param-item">
                <span className="strategy-section-label" style={{ marginBottom: 4 }}>
                  限定申万一级行业（留空表示全行业）
                </span>
                <Select
                  mode="multiple"
                  allowClear
                  placeholder="全申万一级行业"
                  value={config.universe.sw_l1_allow}
                  options={swOptions}
                  loading={swTreeQuery.isLoading}
                  onChange={(vals) => updateUniverse("sw_l1_allow", vals)}
                  style={{ width: "100%", maxWidth: 640 }}
                />
              </div>
            </div>
          )}
        </div>

        {/* Step 02 */}
        <div className="strategy-step">
          <button
            type="button"
            className="strategy-step__head"
            data-testid="strategy-step-1"
            aria-expanded={openStep === 1}
            onClick={() => toggleStep(1)}
          >
            <div className="strategy-step__main">
              <span className="strategy-step__num num">02</span>
              <span className="strategy-step__title">核心选股因子</span>
              {openStep !== 1 && (
                <span className="strategy-step__summary">{summarizeFactors(config.factors)}</span>
              )}
            </div>
            <div className="strategy-step__meta">
              <span className="num">{stepRemainCount(1)}</span>
              {openStep === 1 ? <DownOutlined /> : <RightOutlined />}
            </div>
          </button>

          {openStep === 1 && (
            <div className="strategy-step__body">
              <div className="strategy-param-grid">
                <NullableSlider
                  label="市盈率上限"
                  value={config.factors.max_pe_ttm}
                  defaultValue={30}
                  min={5}
                  max={100}
                  step={1}
                  unit=" 倍"
                  digits={0}
                  onChange={(v) => updateFactors("max_pe_ttm", v)}
                />
                <NullableSlider
                  label="ROE 下限"
                  value={config.factors.min_roe}
                  defaultValue={14}
                  min={0}
                  max={40}
                  step={1}
                  unit="%"
                  digits={0}
                  onChange={(v) => updateFactors("min_roe", v)}
                />
                <NullableSlider
                  label="净现比下限"
                  value={config.factors.min_ocf_to_net_profit ?? null}
                  defaultValue={0.8}
                  min={0}
                  max={2}
                  step={0.1}
                  unit=" 倍"
                  digits={1}
                  onChange={(v) => updateFactors("min_ocf_to_net_profit", v)}
                />
                <NullableSlider
                  label="市净率上限"
                  value={config.factors.max_pb}
                  defaultValue={4}
                  min={0.5}
                  max={15}
                  step={0.5}
                  unit=" 倍"
                  digits={1}
                  onChange={(v) => updateFactors("max_pb", v)}
                />
                <NullableSlider
                  label="股息率下限"
                  value={config.factors.min_dv_ratio}
                  defaultValue={2}
                  min={0}
                  max={10}
                  step={0.5}
                  unit="%"
                  digits={1}
                  onChange={(v) => updateFactors("min_dv_ratio", v)}
                />
                <NullableSlider
                  label="趋势拟合下限"
                  value={config.factors.min_trend_r2}
                  defaultValue={0.35}
                  min={0}
                  max={1}
                  step={0.05}
                  unit=""
                  digits={2}
                  onChange={(v) => updateFactors("min_trend_r2", v)}
                />
                <div className="strategy-param-item" style={{ justifyContent: "center" }}>
                  <label className="strategy-switch-item">
                    <Switch
                      size="small"
                      checked={config.factors.require_ma_bullish}
                      onChange={(v) => updateFactors("require_ma_bullish", v)}
                    />
                    <span>要求均线多头排列</span>
                  </label>
                </div>
              </div>

              <div>
                <div className="strategy-weight-head">
                  <span className="strategy-section-label" style={{ marginBottom: 0 }}>
                    多因子打分权重
                  </span>
                  <span className="strategy-section-hint num">
                    {weightTotalPct === 100
                      ? "权重合计 100%"
                      : `当前合计 ${weightTotalPct}%（评估时自动归一化）`}
                  </span>
                </div>
                <div className="strategy-param-grid strategy-param-grid--two">
                  <div className="strategy-param-item">
                    <div className="strategy-param-item__top">
                      <span>质量因子权重</span>
                      <span className="strategy-param-item__val num">
                        {`${Math.round(config.factors.weight_quality * 100)}%`}
                      </span>
                    </div>
                    <Slider
                      min={0}
                      max={1}
                      step={0.05}
                      value={config.factors.weight_quality}
                      onChange={(v) => updateFactors("weight_quality", v)}
                    />
                  </div>
                  <div className="strategy-param-item">
                    <div className="strategy-param-item__top">
                      <span>估值因子权重</span>
                      <span className="strategy-param-item__val num">
                        {`${Math.round(config.factors.weight_value * 100)}%`}
                      </span>
                    </div>
                    <Slider
                      min={0}
                      max={1}
                      step={0.05}
                      value={config.factors.weight_value}
                      onChange={(v) => updateFactors("weight_value", v)}
                    />
                  </div>
                  <div className="strategy-param-item">
                    <div className="strategy-param-item__top">
                      <span>趋势因子权重</span>
                      <span className="strategy-param-item__val num">
                        {`${Math.round(config.factors.weight_trend * 100)}%`}
                      </span>
                    </div>
                    <Slider
                      min={0}
                      max={1}
                      step={0.05}
                      value={config.factors.weight_trend}
                      onChange={(v) => updateFactors("weight_trend", v)}
                    />
                  </div>
                  <div className="strategy-param-item">
                    <div className="strategy-param-item__top">
                      <span>流动性因子权重</span>
                      <span className="strategy-param-item__val num">
                        {`${Math.round(config.factors.weight_liquidity * 100)}%`}
                      </span>
                    </div>
                    <Slider
                      min={0}
                      max={1}
                      step={0.05}
                      value={config.factors.weight_liquidity}
                      onChange={(v) => updateFactors("weight_liquidity", v)}
                    />
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Step 03 */}
        <div className="strategy-step">
          <button
            type="button"
            className="strategy-step__head"
            data-testid="strategy-step-2"
            aria-expanded={openStep === 2}
            onClick={() => toggleStep(2)}
          >
            <div className="strategy-step__main">
              <span className="strategy-step__num num">03</span>
              <span className="strategy-step__title">择时与风控退出</span>
              {openStep !== 2 && (
                <span className="strategy-step__summary">{summarizeRegime(config.regime)}</span>
              )}
            </div>
            <div className="strategy-step__meta">
              <span className="num">{stepRemainCount(2)}</span>
              {openStep === 2 ? <DownOutlined /> : <RightOutlined />}
            </div>
          </button>

          {openStep === 2 && (
            <div className="strategy-step__body">
              <div>
                <div className="strategy-section-label">市场状态仓位上限</div>
                <div className="strategy-param-grid strategy-param-grid--five">
                  {(
                    [
                      ["cold_max_pos", "冰点上限"],
                      ["warming_max_pos", "修复上限"],
                      ["neutral_max_pos", "中性上限"],
                      ["hot_max_pos", "亢奋上限"],
                      ["cooling_max_pos", "退潮上限"],
                    ] as const
                  ).map(([field, label]) => (
                    <div className="strategy-param-item" key={field}>
                      <div className="strategy-param-item__top">
                        <span>{label}</span>
                        <span className="strategy-param-item__val num">
                          {`${Math.round(config.regime[field] * 100)}%`}
                        </span>
                      </div>
                      <Slider
                        min={0}
                        max={100}
                        step={5}
                        value={Math.round(config.regime[field] * 100)}
                        onChange={(pct) => updateRegime(field, pct / 100)}
                      />
                    </div>
                  ))}
                </div>
              </div>

              <div className="strategy-param-grid">
                <div className="strategy-param-item">
                  <div className="strategy-param-item__top">
                    <span>单股止损线</span>
                    <span className="strategy-param-item__val num">
                      {fmtFixed(config.regime.stop_loss_pct, 0, "%")}
                    </span>
                  </div>
                  <Slider
                    min={3}
                    max={35}
                    step={1}
                    value={config.regime.stop_loss_pct}
                    onChange={(v) => updateRegime("stop_loss_pct", v)}
                  />
                </div>

                <div className="strategy-param-item">
                  <div className="strategy-param-item__top">
                    <span>单股仓位上限</span>
                    <span className="strategy-param-item__val num">
                      {`${Math.round(config.regime.max_single_weight * 100)}%`}
                    </span>
                  </div>
                  <Slider
                    min={3}
                    max={35}
                    step={1}
                    value={Math.round(config.regime.max_single_weight * 100)}
                    onChange={(pct) => updateRegime("max_single_weight", pct / 100)}
                  />
                </div>

                <div className="strategy-param-item">
                  <div className="strategy-param-item__top">
                    <span>单行业仓位上限</span>
                    <span className="strategy-param-item__val num">
                      {`${Math.round(config.regime.max_industry_weight * 100)}%`}
                    </span>
                  </div>
                  <Slider
                    min={5}
                    max={60}
                    step={5}
                    value={Math.round(config.regime.max_industry_weight * 100)}
                    onChange={(pct) => updateRegime("max_industry_weight", pct / 100)}
                  />
                </div>

                <div className="strategy-param-item">
                  <div className="strategy-param-item__top">
                    <span>最大持股数量</span>
                    <span className="strategy-param-item__val num">
                      {`${config.regime.max_holdings} 只`}
                    </span>
                  </div>
                  <Slider
                    min={3}
                    max={30}
                    step={1}
                    value={config.regime.max_holdings}
                    onChange={(v) => updateRegime("max_holdings", v)}
                  />
                </div>

                <div className="strategy-param-item">
                  <div className="strategy-param-item__top">
                    <span>仓位分配方式</span>
                  </div>
                  <Select
                    value={config.regime.weighting_mode}
                    options={WEIGHTING_OPTIONS}
                    onChange={(v) => updateRegime("weighting_mode", v)}
                  />
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Preview Table: Top 5 selected holdings */}
      <div>
        <div className="strategy-section-head">
          <h3 className="strategy-section-title">目标组合预览 · 前 5 名</h3>
          <span className="strategy-section-hint">点击任意行展开点位归因依据</span>
        </div>

        <div className="strategy-table-wrap">
          <table className="strategy-table">
            <thead>
              <tr>
                <th>标的</th>
                <th>行业</th>
                <th className="is-num">PE(TTM)</th>
                <th className="is-num">ROE</th>
                <th className="is-num">评分</th>
              </tr>
            </thead>
            <tbody>
              {previewSignals.length === 0 ? (
                <tr>
                  <td colSpan={5} style={{ textAlign: "center", color: "var(--text-secondary)", padding: "24px 14px" }}>
                    {evaluateLoading ? "正在评估当前规则下的目标组合…" : "当前规则下暂无满足全部条件的标的"}
                  </td>
                </tr>
              ) : (
                previewSignals.map((sig) => (
                  <tr key={sig.symbol} onClick={() => onSelectSignal(sig)}>
                    <td>
                      <div className="strategy-stock-cell">
                        <span className="strategy-stock-cell__name">{sig.name}</span>
                        <span className="strategy-stock-cell__sub num">{sig.ts_code || sig.symbol}</span>
                      </div>
                    </td>
                    <td>{sig.sw_l1 ?? "--"}</td>
                    <td className="is-num num">{fmtMultiple(sig.pe_ttm, 1)}</td>
                    <td className="is-num num">{fmtFixed(sig.roe, 1, "%")}</td>
                    <td className="is-num num" style={{ fontWeight: 600 }}>
                      {Math.round(sig.score)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
