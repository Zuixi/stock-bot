import { useMemo, useState } from "react";
import { Alert, Button, Input, InputNumber, Slider, Space, Spin, Table, message } from "antd";
import {
  CheckCircleOutlined,
  ExperimentOutlined,
  FireOutlined,
  HeatMapOutlined,
  PieChartOutlined,
  StopOutlined,
  ThunderboltOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery } from "@tanstack/react-query";
import { fmtFixed } from "@/shared/ui";
import { EChart } from "@/shared/ui/EChart";
import { useTheme } from "@/app/theme-context";
import {
  fetchStressTests,
  runCustomStressTest,
  runWhatIf,
  type RiskDashboardOut,
  type RiskDataSource,
  type StressScenarioOut,
  type WhatIfOut,
} from "@/shared/api/risk";
import { fmtRiskPct, fmtRiskPlainYuan, fmtRiskPrice, fmtRiskYuan, pnlClass, tierBadgeClass } from "./RiskCommandBar";

interface RiskPortfolioViewProps {
  dashboard: RiskDashboardOut;
  source: RiskDataSource;
}

export function RiskPortfolioView({ dashboard, source }: RiskPortfolioViewProps) {
  const { colors } = useTheme();

  // What-If state
  const [symbol, setSymbol] = useState(dashboard.positions[0]?.symbol || "600519.SH");
  const [plannedAmount, setPlannedAmount] = useState(50000);
  const [riskBudgetPct, setRiskBudgetPct] = useState(1.0);
  const [atrMult, setAtrMult] = useState(2.0);
  const [whatIfResult, setWhatIfResult] = useState<WhatIfOut | null>(null);

  // Stress test state
  const [selectedScenarioKey, setSelectedScenarioKey] = useState<string | null>(null);
  const [customShockPct, setCustomShockPct] = useState<number>(-10);
  const [customScenario, setCustomScenario] = useState<StressScenarioOut | null>(null);

  const stressQuery = useQuery({
    queryKey: ["risk-stress-test", source],
    queryFn: () => fetchStressTests(source),
    enabled: dashboard.effective_source !== "empty",
  });

  const whatIfMutation = useMutation({
    mutationFn: runWhatIf,
    onSuccess: (res) => setWhatIfResult(res),
    onError: (err: Error) => message.error(err.message || "事前试算失败"),
  });

  const customStressMutation = useMutation({
    mutationFn: runCustomStressTest,
    onSuccess: (res) => {
      setCustomScenario(res);
      setSelectedScenarioKey("__custom__");
    },
    onError: (err: Error) => message.error(err.message || "自定义压力测试失败"),
  });

  const handleRunWhatIf = (overrideAmount?: number) => {
    const sym = symbol.trim().toUpperCase();
    if (!sym) {
      message.warning("请输入股票代码");
      return;
    }
    const amt = overrideAmount ?? plannedAmount;
    whatIfMutation.mutate({
      source,
      symbol: sym,
      planned_amount_yuan: amt,
      risk_budget_pct: riskBudgetPct,
      atr_multiplier: atrMult,
    });
  };

  // Correlation Heatmap Option
  const corr = dashboard.correlation;
  const heatmapOption = useMemo(() => {
    const labels = corr.symbols.map((s, idx) => corr.names[idx] || s);
    const data: Array<[number, number, number | null]> = [];
    for (let i = 0; i < corr.matrix.length; i++) {
      for (let j = 0; j < corr.matrix[i].length; j++) {
        data.push([j, i, corr.matrix[i][j]]);
      }
    }
    return {
      tooltip: {
        position: "top",
        formatter: (p: { value: [number, number, number | null] }) => {
          const [x, y, val] = p.value;
          const a = labels[y] ?? "";
          const b = labels[x] ?? "";
          return `${a} × ${b}<br/>相关系数：<b class="num">${val != null ? fmtFixed(val, 2) : "—"}</b>`;
        },
      },
      grid: { left: 78, right: 24, top: 18, bottom: 52 },
      xAxis: {
        type: "category",
        data: labels,
        axisLabel: { rotate: 30, fontSize: 11 },
      },
      yAxis: {
        type: "category",
        data: labels,
        axisLabel: { fontSize: 11 },
      },
      visualMap: {
        min: -1,
        max: 1,
        calculable: false,
        orient: "horizontal",
        left: "center",
        bottom: 0,
        itemWidth: 12,
        itemHeight: 110,
        inRange: {
          color: [colors.down, colors.bgPanel, colors.up],
        },
        textStyle: { color: colors.textSecondary, fontSize: 11 },
      },
      series: [
        {
          type: "heatmap",
          data,
          label: {
            show: labels.length <= 10,
            fontSize: 10,
            formatter: (p: { value: [number, number, number | null] }) =>
              p.value[2] != null ? fmtFixed(p.value[2], 2) : "—",
          },
        },
      ],
    };
  }, [corr, colors]);

  const scenarios = stressQuery.data?.scenarios ?? [];
  const activeScenario: StressScenarioOut | undefined =
    selectedScenarioKey === "__custom__" && customScenario
      ? customScenario
      : scenarios.find((s) => s.key === selectedScenarioKey) ?? scenarios[0];

  return (
    <div className="rk-shell">
      {/* 1. Pre-Trade What-If Simulator */}
      <section className="rk-panel">
        <div className="rk-panel__head">
          <h2 className="rk-panel__title">
            <ExperimentOutlined style={{ color: "var(--accent)" }} />
            <span>事前开仓试算器（Pre-Trade What-If & ATR 仓位预算）</span>
          </h2>
          <span className="rk-panel__sub">
            模拟新增买入对单票上限、申万行业集中度、组合 VaR 与相关性的边际影响
          </span>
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
              onClick={() => handleRunWhatIf()}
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
                    handleRunWhatIf(suggested);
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

      {/* 2. SW L1 Sector Exposure vs Cap + Correlation Heatmap */}
      <div className="rk-grid-even">
        <section className="rk-panel">
          <div className="rk-panel__head">
            <h2 className="rk-panel__title">
              <PieChartOutlined style={{ color: "var(--accent)" }} />
              <span>申万一级行业集中度 vs 上限</span>
            </h2>
            <span className="rk-panel__sub">{dashboard.sector_exposures.length} 个行业</span>
          </div>

          {dashboard.sector_exposures.length === 0 ? (
            <div style={{ padding: 24, textAlign: "center", color: "var(--text-secondary)" }}>
              暂无行业暴露数据
            </div>
          ) : (
            <div className="rk-sector-list">
              {dashboard.sector_exposures.map((s) => {
                const scaleMax = Math.max(100, s.weight_pct, s.cap_pct);
                const fillPct = Math.min(100, (s.weight_pct / scaleMax) * 100);
                const capLeft = Math.min(99, (s.cap_pct / scaleMax) * 100);
                return (
                  <div key={s.sector} className="rk-sector-row">
                    <div className="rk-sector-row__meta">
                      <span>
                        <strong>{s.sector}</strong>{" "}
                        <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                          ({s.symbols.join(", ")})
                        </span>
                      </span>
                      <span className="num">
                        <strong style={{ color: s.breached ? "var(--up)" : "var(--text-primary)" }}>
                          {fmtRiskPct(s.weight_pct, false, 1)}
                        </strong>{" "}
                        / {fmtRiskPct(s.cap_pct, false, 0)}
                        {s.breached && (
                          <span className="rk-badge rk-badge--crit" style={{ marginLeft: 6 }}>
                            超限
                          </span>
                        )}
                      </span>
                    </div>
                    <div className="rk-sector-bar-track">
                      <div
                        className={`rk-sector-bar-fill ${s.breached ? "rk-sector-bar-fill--breached" : ""}`}
                        style={{ width: `${fillPct}%` }}
                      />
                      <div className="rk-sector-bar-cap" style={{ left: `${capLeft}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section className="rk-panel">
          <div className="rk-panel__head">
            <h2 className="rk-panel__title">
              <HeatMapOutlined style={{ color: "var(--accent)" }} />
              <span>持仓相关性热力矩阵 ({corr.window_days}D)</span>
            </h2>
            <span className="rk-panel__sub">
              高相关对 (≥0.70)：<strong className="num">{corr.high_corr_pairs.length}</strong> 对
            </span>
          </div>

          {corr.symbols.length >= 2 ? (
            <>
              <EChart option={heatmapOption} height={270} />
              {corr.high_corr_pairs.length > 0 && (
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
                  {corr.high_corr_pairs.map((p) => (
                    <span key={`${p.a}-${p.b}`} className="rk-badge rk-badge--warn num">
                      <WarningOutlined /> {p.a_name || p.a} × {p.b_name || p.b} ({fmtFixed(p.corr, 2)})
                    </span>
                  ))}
                </div>
              )}
            </>
          ) : (
            <div style={{ padding: 32, textAlign: "center", color: "var(--text-secondary)" }}>
              至少需要 2 只具足够历史行情的持仓标的才能计算相关性矩阵
            </div>
          )}
        </section>
      </div>

      {/* 3. Stress Test Switcher & Custom Index Shock */}
      <section className="rk-panel">
        <div className="rk-panel__head">
          <h2 className="rk-panel__title">
            <FireOutlined style={{ color: "var(--up)" }} />
            <span>情景压力测试（Stress Testing）</span>
          </h2>
          <Space wrap size={8}>
            <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>自定义大盘冲击：</span>
            <div style={{ width: 140 }}>
              <Slider
                min={-30}
                max={10}
                step={1}
                value={customShockPct}
                onChange={setCustomShockPct}
              />
            </div>
            <span className="num" style={{ fontWeight: 600, minWidth: 48 }}>
              {customShockPct > 0 ? `+${customShockPct}%` : `${customShockPct}%`}
            </span>
            <Button
              size="small"
              type="primary"
              ghost
              loading={customStressMutation.isPending}
              onClick={() => customStressMutation.mutate({ source, index_shock_pct: customShockPct })}
            >
              模拟自定义冲击
            </Button>
          </Space>
        </div>

        {stressQuery.isLoading ? (
          <div style={{ padding: 32, textAlign: "center" }}>
            <Spin />
          </div>
        ) : (
          <>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 14 }}>
              {scenarios.map((sc) => {
                const isActive = activeScenario?.key === sc.key;
                return (
                  <button
                    key={sc.key}
                    type="button"
                    className={`rk-chip-btn ${isActive ? "rk-chip-btn--active" : ""}`}
                    onClick={() => setSelectedScenarioKey(sc.key)}
                  >
                    {sc.name} (<span className="num">{sc.index_shock_pct}%</span>)
                  </button>
                );
              })}
              {customScenario && (
                <button
                  type="button"
                  className={`rk-chip-btn ${selectedScenarioKey === "__custom__" ? "rk-chip-btn--active" : ""}`}
                  onClick={() => setSelectedScenarioKey("__custom__")}
                >
                  自定义冲击 (<span className="num">{customScenario.index_shock_pct}%</span>)
                </button>
              )}
            </div>

            {activeScenario && (
              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <div className="rk-kpis">
                  <div className="rk-kpi">
                    <div className="rk-kpi__label">情景名称</div>
                    <div className="rk-kpi__value" style={{ fontSize: 16 }}>
                      {activeScenario.name}
                    </div>
                    <div className="rk-kpi__sub">{activeScenario.description}</div>
                  </div>
                  <div className="rk-kpi">
                    <div className="rk-kpi__label">预计组合盈亏</div>
                    <div className={`rk-kpi__value num ${pnlClass(activeScenario.estimated_pnl_yuan)}`}>
                      {fmtRiskYuan(activeScenario.estimated_pnl_yuan)}
                    </div>
                    <div className={`rk-kpi__sub num ${pnlClass(activeScenario.estimated_pnl_pct)}`}>
                      幅度 {fmtRiskPct(activeScenario.estimated_pnl_pct, true)}
                    </div>
                  </div>
                  <div className="rk-kpi">
                    <div className="rk-kpi__label">冲击后净值 & 回撤</div>
                    <div className="rk-kpi__value num" style={{ fontSize: 18 }}>
                      {fmtRiskPlainYuan(activeScenario.post_nav)}
                    </div>
                    <div className="rk-kpi__sub num">
                      冲击后回撤 {fmtRiskPct(activeScenario.post_drawdown_pct)}
                    </div>
                  </div>
                  <div className="rk-kpi">
                    <div className="rk-kpi__label">触发滑行道档位</div>
                    <div className="rk-kpi__value" style={{ fontSize: 16 }}>
                      <span className={tierBadgeClass(activeScenario.post_tier)}>
                        {activeScenario.post_tier_label || "—"}
                      </span>
                    </div>
                    <div className="rk-kpi__sub num">
                      基准冲击 {activeScenario.index_shock_pct > 0 ? "+" : ""}
                      {activeScenario.index_shock_pct}%
                    </div>
                  </div>
                </div>

                <Table
                  size="small"
                  rowKey="symbol"
                  dataSource={activeScenario.top_impacts}
                  pagination={false}
                  columns={[
                    {
                      title: "标的名称",
                      render: (_, r) => (
                        <span>
                          <strong>{r.name}</strong>{" "}
                          <span className="num" style={{ color: "var(--text-secondary)", fontSize: 12 }}>
                            {r.symbol}
                          </span>
                        </span>
                      ),
                    },
                    {
                      title: "个股 Beta",
                      dataIndex: "beta",
                      align: "right",
                      className: "num",
                      render: (v: number | null) => (v != null ? fmtFixed(v, 2) : "—"),
                    },
                    {
                      title: "预计涨跌幅",
                      dataIndex: "shock_pct",
                      align: "right",
                      render: (v: number | null) => (
                        <span className={`num ${pnlClass(v)}`}>{fmtRiskPct(v, true)}</span>
                      ),
                    },
                    {
                      title: "预计损益",
                      dataIndex: "pnl_yuan",
                      align: "right",
                      render: (v: number | null) => (
                        <span className={`num ${pnlClass(v)}`}>{fmtRiskYuan(v)}</span>
                      ),
                    },
                  ]}
                />
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}
