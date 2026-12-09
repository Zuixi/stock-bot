import { useEffect, useState } from "react";
import { Button, InputNumber, Space, Table, Tooltip, message } from "antd";
import {
  AimOutlined,
  CheckCircleOutlined,
  CloseOutlined,
  SaveOutlined,
  StopOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  patchRiskPosition,
  type RiskDashboardOut,
  type RiskDashboardPosition,
} from "@/shared/api/risk";
import { fmtFixed } from "@/shared/ui";
import { fmtRiskPct, fmtRiskPlainYuan, fmtRiskPrice, fmtRiskYuan, pnlClass } from "./RiskCommandBar";

interface RiskPositionsViewProps {
  dashboard: RiskDashboardOut;
}

export function RiskPositionsView({ dashboard }: RiskPositionsViewProps) {
  const queryClient = useQueryClient();
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(
    dashboard.positions[0]?.symbol ?? null
  );
  const [fixedPct, setFixedPct] = useState<number>(8);
  const [atrMult, setAtrMult] = useState<number>(2);
  const [customStop, setCustomStop] = useState<number | null>(null);

  const selected: RiskDashboardPosition | undefined = dashboard.positions.find(
    (p) => p.symbol === selectedSymbol
  );

  useEffect(() => {
    if (!selected && dashboard.positions.length > 0) {
      setSelectedSymbol(dashboard.positions[0].symbol);
    }
  }, [selected, dashboard.positions]);

  useEffect(() => {
    if (selected) {
      setFixedPct(selected.fixed_stop_pct);
      setAtrMult(selected.atr_multiplier);
      setCustomStop(selected.custom_stop_price);
    }
  }, [selected]);

  const patchMutation = useMutation({
    mutationFn: (vars: { symbol: string; fixed_stop_pct: number; atr_multiplier: number; custom_stop_price: number | null }) =>
      patchRiskPosition(vars.symbol, {
        fixed_stop_pct: vars.fixed_stop_pct,
        atr_multiplier: vars.atr_multiplier,
        custom_stop_price: vars.custom_stop_price,
      }),
    onSuccess: () => {
      message.success("个股止损防线参数已更新");
      void queryClient.invalidateQueries({ queryKey: ["risk-dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["risk-portfolio"] });
    },
    onError: (err: Error) => message.error(err.message || "更新止损参数失败"),
  });

  return (
    <div className="rk-shell">
      {selected && (
        <section className="rk-panel">
          <div className="rk-panel__head">
            <h2 className="rk-panel__title">
              <AimOutlined style={{ color: "var(--accent)" }} />
              <span>
                三线合一止损标尺 · <span className="num">{selected.symbol}</span> {selected.name}
              </span>
            </h2>
            <Space size={8}>
              <Link to={`/company/${selected.symbol}`}>
                <Button size="small">公司深度研判</Button>
              </Link>
              <Button
                size="small"
                type="text"
                icon={<CloseOutlined />}
                onClick={() => setSelectedSymbol(null)}
                aria-label="收起止损标尺"
              />
            </Space>
          </div>

          <div className="rk-ruler">
            <div className={`rk-ruler__box ${selected.stop_source === "fixed" ? "rk-ruler__box--active" : ""}`}>
              <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                固定回撤线 (-{selected.fixed_stop_pct}%)
              </span>
              <strong className="num" style={{ fontSize: 16 }}>
                {fmtRiskPrice(selected.fixed_stop_price)}
              </strong>
            </div>
            <div className={`rk-ruler__box ${selected.stop_source === "atr" ? "rk-ruler__box--active" : ""}`}>
              <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                ATR 吊灯止损 ({selected.atr_multiplier}× ATR20)
              </span>
              <strong className="num" style={{ fontSize: 16 }}>
                {fmtRiskPrice(selected.atr_stop_price)}
              </strong>
            </div>
            <div className={`rk-ruler__box ${selected.stop_source === "ma20" ? "rk-ruler__box--active" : ""}`}>
              <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>技术均线防线 (MA20)</span>
              <strong className="num" style={{ fontSize: 16 }}>
                {fmtRiskPrice(selected.tech_stop_price)}
              </strong>
            </div>
            <div className={`rk-ruler__box ${selected.stop_source === "custom" ? "rk-ruler__box--active" : ""}`}>
              <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                生效止损 ({selected.stop_source ?? "—"})
              </span>
              <strong className="num" style={{ fontSize: 16, color: "var(--accent)" }}>
                {fmtRiskPrice(selected.effective_stop_price)}
              </strong>
              <span className="num" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                缓冲 {fmtRiskPct(selected.stop_buffer_pct)} · 最大止损{" "}
                {fmtRiskPlainYuan(selected.max_stop_loss_yuan)}
              </span>
            </div>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 14 }}>
            <Space size={6}>
              <span style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>固定止损%</span>
              <InputNumber
                size="small"
                min={1}
                max={50}
                step={0.5}
                value={fixedPct}
                onChange={(v) => setFixedPct(Number(v ?? 8))}
                style={{ width: 78 }}
              />
            </Space>
            <Space size={6}>
              <span style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>ATR 倍数</span>
              <InputNumber
                size="small"
                min={0.5}
                max={6}
                step={0.5}
                value={atrMult}
                onChange={(v) => setAtrMult(Number(v ?? 2))}
                style={{ width: 78 }}
              />
            </Space>
            <Space size={6}>
              <span style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>人工止损价(元)</span>
              <InputNumber
                size="small"
                min={0.01}
                step={0.1}
                value={customStop}
                placeholder="自动取三线最高"
                onChange={(v) => setCustomStop(v ?? null)}
                style={{ width: 130 }}
              />
              {customStop != null && (
                <Button size="small" type="link" onClick={() => setCustomStop(null)}>
                  清除
                </Button>
              )}
            </Space>
            <Button
              size="small"
              type="primary"
              icon={<SaveOutlined />}
              loading={patchMutation.isPending}
              onClick={() =>
                patchMutation.mutate({
                  symbol: selected.symbol,
                  fixed_stop_pct: fixedPct,
                  atr_multiplier: atrMult,
                  custom_stop_price: customStop,
                })
              }
            >
              保存止损参数
            </Button>
          </div>
        </section>
      )}

      <section className="rk-panel">
        <div className="rk-panel__head">
          <h2 className="rk-panel__title">个股防线台账（点击任意行调出止损标尺）</h2>
          <span className="rk-panel__sub num">共 {dashboard.positions.length} 只持仓标的</span>
        </div>

        <Table<RiskDashboardPosition>
          size="small"
          rowKey="symbol"
          dataSource={dashboard.positions}
          scroll={{ x: 1120 }}
          pagination={{ pageSize: 20, hideOnSinglePage: true }}
          onRow={(record) => ({
            onClick: () => setSelectedSymbol(record.symbol),
            style: {
              cursor: "pointer",
              background: record.symbol === selectedSymbol ? "var(--hover)" : undefined,
            },
          })}
          columns={[
            {
              title: "标的 / 申万行业",
              fixed: "left",
              width: 175,
              render: (_, r) => (
                <div style={{ display: "flex", flexDirection: "column" }}>
                  <Link
                    to={`/company/${r.symbol}`}
                    onClick={(e) => e.stopPropagation()}
                    style={{ fontWeight: 600 }}
                  >
                    {r.name} <span className="num" style={{ fontSize: 11.5 }}>{r.symbol}</span>
                  </Link>
                  <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                    {r.sw_l1 || "未分类"} · {r.shares.toLocaleString()}股
                  </span>
                </div>
              ),
            },
            {
              title: "现价 / 成本",
              align: "right",
              width: 120,
              render: (_, r) => (
                <div className="num" style={{ display: "flex", flexDirection: "column", alignItems: "flex-end" }}>
                  <span>{fmtRiskPrice(r.latest_price)}</span>
                  <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                    成本 {fmtRiskPrice(r.cost_price)}
                  </span>
                </div>
              ),
            },
            {
              title: "浮动盈亏",
              align: "right",
              width: 125,
              sorter: (a, b) => (a.pnl_pct ?? -999) - (b.pnl_pct ?? -999),
              render: (_, r) => (
                <div className={`num ${pnlClass(r.pnl_pct)}`} style={{ display: "flex", flexDirection: "column", alignItems: "flex-end" }}>
                  <span>{fmtRiskPct(r.pnl_pct, true)}</span>
                  <span style={{ fontSize: 11.5 }}>{fmtRiskYuan(r.pnl_yuan)}</span>
                </div>
              ),
            },
            {
              title: "仓位 / 上限",
              align: "right",
              width: 120,
              sorter: (a, b) => a.weight_pct - b.weight_pct,
              render: (_, r) => {
                const over = r.weight_pct > r.cap_pct;
                return (
                  <div className="num" style={{ display: "flex", flexDirection: "column", alignItems: "flex-end" }}>
                    <span style={{ color: over ? "var(--up)" : "var(--text-primary)", fontWeight: over ? 700 : 500 }}>
                      {fmtRiskPct(r.weight_pct, false, 1)}
                    </span>
                    <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                      上限 {fmtRiskPct(r.cap_pct, false, 0)}
                    </span>
                  </div>
                );
              },
            },
            {
              title: "三线有效止损",
              align: "right",
              width: 135,
              render: (_, r) => (
                <div className="num" style={{ display: "flex", flexDirection: "column", alignItems: "flex-end" }}>
                  <span>
                    {fmtRiskPrice(r.effective_stop_price)}
                  </span>
                  <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                    {r.stop_source ?? "—"} · 最大亏 {fmtRiskPlainYuan(r.max_stop_loss_yuan)}
                  </span>
                </div>
              ),
            },
            {
              title: "止损缓冲%",
              align: "right",
              width: 100,
              sorter: (a, b) => (a.stop_buffer_pct ?? 999) - (b.stop_buffer_pct ?? 999),
              render: (_, r) => {
                if (r.stop_buffer_pct == null) return <span className="num">—</span>;
                const broken = r.stop_buffer_pct <= 0;
                const near = r.stop_buffer_pct > 0 && r.stop_buffer_pct <= 2;
                return (
                  <span
                    className={`rk-badge num ${
                      broken ? "rk-badge--crit" : near ? "rk-badge--warn" : "rk-badge--safe"
                    }`}
                  >
                    {broken ? <StopOutlined /> : near ? <WarningOutlined /> : <CheckCircleOutlined />}
                    {fmtRiskPct(r.stop_buffer_pct, true)}
                  </span>
                );
              },
            },
            {
              title: "MCR% / DTL",
              align: "right",
              width: 115,
              render: (_, r) => (
                <div className="num" style={{ display: "flex", flexDirection: "column", alignItems: "flex-end" }}>
                  <span>{fmtRiskPct(r.mcr_pct, false, 1)}</span>
                  <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                    {r.dtl_days != null ? `${fmtFixed(r.dtl_days, 2)}天变现` : "—"}
                  </span>
                </div>
              ),
            },
            {
              title: "红线 / 监管 / 解禁信号",
              width: 220,
              render: (_, r) => (
                <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                  {r.red_flags.length === 0 ? (
                    <span className="rk-badge rk-badge--safe">
                      <CheckCircleOutlined /> 合规
                    </span>
                  ) : (
                    r.red_flags.map((f) => (
                      <Tooltip key={f.code} title={f.label}>
                        <span
                          className={`rk-badge ${
                            f.level === "crit"
                              ? "rk-badge--crit"
                              : f.level === "warn"
                                ? "rk-badge--warn"
                                : "rk-badge--safe"
                          }`}
                        >
                          {f.level === "crit" ? (
                            <StopOutlined />
                          ) : f.level === "warn" ? (
                            <WarningOutlined />
                          ) : (
                            <CheckCircleOutlined />
                          )}
                          {f.label}
                        </span>
                      </Tooltip>
                    ))
                  )}
                </div>
              ),
            },
          ]}
        />
      </section>
    </div>
  );
}
