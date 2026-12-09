import { useState } from "react";
import { Button, Slider, Space, Spin, Table, message } from "antd";
import { FireOutlined } from "@ant-design/icons";
import { useMutation, useQuery } from "@tanstack/react-query";
import { fmtFixed } from "@/shared/ui";
import {
  fetchStressTests,
  runCustomStressTest,
  type RiskDashboardOut,
  type RiskDataSource,
  type StressScenarioOut,
} from "@/shared/api/risk";
import { fmtRiskPct, fmtRiskPlainYuan, fmtRiskYuan, pnlClass, tierBadgeClass } from "./RiskCommandBar";

interface StressTestPanelProps {
  dashboard: RiskDashboardOut;
  source: RiskDataSource;
}

export function StressTestPanel({ dashboard, source }: StressTestPanelProps) {
  const [selectedScenarioKey, setSelectedScenarioKey] = useState<string | null>(null);
  const [customShockPct, setCustomShockPct] = useState<number>(-10);
  const [customScenario, setCustomScenario] = useState<StressScenarioOut | null>(null);

  const stressQuery = useQuery({
    queryKey: ["risk-stress-test", source],
    queryFn: () => fetchStressTests(source),
    enabled: dashboard.effective_source !== "empty",
  });

  const customStressMutation = useMutation({
    mutationFn: runCustomStressTest,
    onSuccess: (res) => {
      setCustomScenario(res);
      setSelectedScenarioKey("__custom__");
    },
    onError: (err: Error) => message.error(err.message || "自定义压力测试失败"),
  });

  const scenarios = stressQuery.data?.scenarios ?? [];
  const activeScenario: StressScenarioOut | undefined =
    selectedScenarioKey === "__custom__" && customScenario
      ? customScenario
      : scenarios.find((s) => s.key === selectedScenarioKey) ?? scenarios[0];

  return (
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
  );
}
