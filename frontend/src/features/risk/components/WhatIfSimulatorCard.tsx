import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Button, Input, InputNumber, Slider, Space, Switch, message } from "antd";
import {
  CheckCircleOutlined,
  ExperimentOutlined,
  StopOutlined,
  ThunderboltOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { useMutation } from "@tanstack/react-query";
import { fmtFixed } from "@/shared/ui";
import {
  runWhatIf,
  type RiskDashboardOut,
  type RiskDataSource,
  type WhatIfOut,
} from "@/shared/api/risk";
import { fmtRiskPct, fmtRiskPlainYuan, fmtRiskPrice, fmtRiskYuan } from "./RiskCommandBar";

interface WhatIfSimulatorCardProps {
  dashboard: RiskDashboardOut;
  source: RiskDataSource;
}

export function WhatIfSimulatorCard({ dashboard, source }: WhatIfSimulatorCardProps) {
  const [symbol, setSymbol] = useState(dashboard.positions[0]?.symbol || "600519.SH");
  const [plannedAmount, setPlannedAmount] = useState(50000);
  const [riskBudgetPct, setRiskBudgetPct] = useState(1.0);
  const [atrMult, setAtrMult] = useState(2.0);
  const [autoRecalc, setAutoRecalc] = useState(true);
  const [whatIfResult, setWhatIfResult] = useState<WhatIfOut | null>(null);

  const hasRunRef = useRef(false);
  const seqRef = useRef(0);

  const whatIfMutation = useMutation({
    mutationFn: async (vars: { req: Parameters<typeof runWhatIf>[0]; seq: number }) => {
      const res = await runWhatIf(vars.req);
      return { res, seq: vars.seq };
    },
    onSuccess: ({ res, seq }) => {
      if (seq === seqRef.current) {
        setWhatIfResult(res);
      }
    },
    onError: (err: Error) => message.error(err.message || "事前试算失败"),
  });

  const executeWhatIf = useCallback(
    (overrideAmount?: number, silentEmpty = false) => {
      const sym = symbol.trim().toUpperCase();
      if (!sym) {
        if (!silentEmpty) message.warning("请输入股票代码");
        return;
      }
      hasRunRef.current = true;
      const seq = ++seqRef.current;
      whatIfMutation.mutate({
        seq,
        req: {
          source,
          symbol: sym,
          planned_amount_yuan: overrideAmount ?? plannedAmount,
          risk_budget_pct: riskBudgetPct,
          atr_multiplier: atrMult,
        },
      });
    },
    [atrMult, plannedAmount, riskBudgetPct, source, symbol, whatIfMutation],
  );

  // 350ms debounced recalculation when sliders change after an initial run
  useEffect(() => {
    if (!autoRecalc || !hasRunRef.current) return;
    const timer = window.setTimeout(() => {
      executeWhatIf(undefined, true);
    }, 350);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plannedAmount, riskBudgetPct, atrMult, autoRecalc, source]);

  return (
    <section className="rk-panel">
      <div className="rk-panel__head">
        <h2 className="rk-panel__title">
          <ExperimentOutlined style={{ color: "var(--accent)" }} />
          <span>事前开仓试算器（Pre-Trade What-If & ATR 仓位预算）</span>
        </h2>
        <Space size={10} wrap>
          <span className="rk-panel__sub">
            模拟新增买入对单票上限、申万行业集中度、组合 VaR 与相关性的边际影响
          </span>
          <Space size={4}>
            <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>拖动自动试算</span>
            <Switch size="small" checked={autoRecalc} onChange={setAutoRecalc} />
          </Space>
        </Space>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
          gap: 14,
          alignItems: "end",
          marginBottom: 14,
        }}
      >
        <div>
          <div style={{ fontSize: 12, color: "var(--text-secondary)", marginBottom: 4 }}>标的证券代码</div>
          <Input
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            placeholder="如 600519.SH"
          />
        </div>

        <div>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--text-secondary)" }}>
            <span>计划买入金额(元)</span>
            <span className="num">{fmtRiskPlainYuan(plannedAmount)}</span>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <Slider
              min={5000}
              max={Math.max(200000, Math.round(dashboard.portfolio_meta.total_nav * 0.4))}
              step={5000}
              value={plannedAmount}
              onChange={setPlannedAmount}
              style={{ flex: 1 }}
            />
            <InputNumber
              size="small"
              min={1000}
              step={5000}
              value={plannedAmount}
              onChange={(v) => setPlannedAmount(Number(v ?? 10000))}
              style={{ width: 96 }}
            />
          </div>
        </div>

        <div>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--text-secondary)" }}>
            <span>单笔风险预算(% NAV)</span>
            <span className="num">{fmtRiskPct(riskBudgetPct, false, 1)}</span>
          </div>
          <Slider
            min={0.2}
            max={3.0}
            step={0.1}
            value={riskBudgetPct}
            onChange={setRiskBudgetPct}
          />
        </div>

        <div>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--text-secondary)" }}>
            <span>ATR 止损倍数</span>
            <span className="num">{fmtFixed(atrMult, 1)}×</span>
          </div>
          <Slider min={1.0} max={4.0} step={0.5} value={atrMult} onChange={setAtrMult} />
        </div>

        <Space>
          <Button
            type="primary"
            icon={<ThunderboltOutlined />}
            loading={whatIfMutation.isPending}
            onClick={() => executeWhatIf()}
          >
            运行事前风控试算
          </Button>
        </Space>
      </div>

      {whatIfResult && (
        <div
          style={{
            padding: 14,
            borderRadius: 8,
            border: "1px solid var(--border)",
            background: "var(--bg-panel)",
            display: "flex",
            flexDirection: "column",
            gap: 12,
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              {whatIfResult.verdict === "block" ? (
                <span className="rk-badge rk-badge--crit">
                  <StopOutlined /> 硬拦截
                </span>
              ) : whatIfResult.verdict === "warn" ? (
                <span className="rk-badge rk-badge--warn">
                  <WarningOutlined /> 警戒提示
                </span>
              ) : (
                <span className="rk-badge rk-badge--safe">
                  <CheckCircleOutlined /> 试算合规
                </span>
              )}
              <strong>
                {whatIfResult.name || whatIfResult.symbol}{" "}
                <span className="num" style={{ color: "var(--text-secondary)" }}>
                  {whatIfResult.symbol}
                </span>
              </strong>
              <span className="num" style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                现价 {fmtRiskPrice(whatIfResult.latest_price)} · 拟买{" "}
                {whatIfResult.planned_shares != null ? `${whatIfResult.planned_shares}股` : "—"}
              </span>
            </div>

            {whatIfResult.atr_suggested_amount_yuan != null && (
              <Button
                size="small"
                onClick={() => {
                  const suggested = Math.round(whatIfResult.atr_suggested_amount_yuan!);
                  setPlannedAmount(suggested);
                  executeWhatIf(suggested);
                }}
              >
                采纳 ATR 建议仓位 ({fmtRiskPlainYuan(whatIfResult.atr_suggested_amount_yuan)})
              </Button>
            )}
          </div>

          {whatIfResult.missing_reason && (
            <Alert type="warning" showIcon message={whatIfResult.missing_reason} />
          )}

          <div className="rk-kpis">
            <div className="rk-kpi">
              <div className="rk-kpi__label">单票权重变化</div>
              <div className="rk-kpi__value num" style={{ fontSize: 17 }}>
                {fmtRiskPct(whatIfResult.pre_weight_pct, false, 1)} → {fmtRiskPct(whatIfResult.post_weight_pct, false, 1)}
              </div>
              <div className="rk-kpi__sub num">单票上限 {fmtRiskPct(whatIfResult.single_cap_pct, false, 0)}</div>
            </div>
            <div className="rk-kpi">
              <div className="rk-kpi__label">行业暴露 ({whatIfResult.sector || "未分类"})</div>
              <div className="rk-kpi__value num" style={{ fontSize: 17 }}>
                {fmtRiskPct(whatIfResult.pre_sector_pct, false, 1)} → {fmtRiskPct(whatIfResult.post_sector_pct, false, 1)}
              </div>
              <div className="rk-kpi__sub num">行业上限 {fmtRiskPct(whatIfResult.sector_cap_pct, false, 0)}</div>
            </div>
            <div className="rk-kpi">
              <div className="rk-kpi__label">95% 日 VaR 边际变化</div>
              <div className="rk-kpi__value num" style={{ fontSize: 17 }}>
                {fmtRiskPlainYuan(whatIfResult.post_var_95_yuan)}
              </div>
              <div className="rk-kpi__sub num">
                边际增量 {fmtRiskYuan(whatIfResult.var_delta_yuan)}
              </div>
            </div>
            <div className="rk-kpi">
              <div className="rk-kpi__label">最高持仓相关性</div>
              <div className="rk-kpi__value num" style={{ fontSize: 17 }}>
                {whatIfResult.max_corr_value != null ? fmtFixed(whatIfResult.max_corr_value, 2) : "—"}
              </div>
              <div className="rk-kpi__sub">
                {whatIfResult.max_corr_symbol
                  ? `${whatIfResult.max_corr_name || whatIfResult.max_corr_symbol}`
                  : "无高相关冲突"}
              </div>
            </div>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {whatIfResult.checks.map((c) => (
              <span
                key={c.key}
                className={`rk-badge ${
                  c.status === "block"
                    ? "rk-badge--crit"
                    : c.status === "warn"
                      ? "rk-badge--warn"
                      : "rk-badge--safe"
                }`}
              >
                {c.label}：{c.detail}
              </span>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
