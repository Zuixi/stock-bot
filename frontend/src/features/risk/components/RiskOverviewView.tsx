import { useMemo, useState } from "react";
import { Alert, Button, Input, Modal, Tooltip, message } from "antd";
import {
  CheckCircleOutlined,
  ExclamationCircleOutlined,
  InfoCircleOutlined,
  LineChartOutlined,
  SafetyOutlined,
  StopOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { fmtFixed } from "@/shared/ui";
import { EChart } from "@/shared/ui/EChart";
import { useTheme } from "@/app/theme-context";
import {
  createRiskAudit,
  type RiskBreachItem,
  type RiskDashboardOut,
} from "@/shared/api/risk";
import { fmtRiskPct, fmtRiskPlainYuan, fmtRiskYuan, pnlClass } from "./RiskCommandBar";

interface RiskOverviewViewProps {
  dashboard: RiskDashboardOut;
}

export function RiskOverviewView({ dashboard }: RiskOverviewViewProps) {
  const { colors } = useTheme();
  const queryClient = useQueryClient();
  const [overrideTarget, setOverrideTarget] = useState<RiskBreachItem | null>(null);
  const [overrideReason, setOverrideReason] = useState("");

  const auditMutation = useMutation({
    mutationFn: createRiskAudit,
    onSuccess: (_, vars) => {
      message.success(vars.action === "execute" ? "已标记为严格执行" : "已记录人工豁免并纳入90日纪律审计");
      setOverrideTarget(null);
      setOverrideReason("");
      void queryClient.invalidateQueries({ queryKey: ["risk-dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["risk-audit"] });
    },
    onError: (err: Error) => message.error(err.message || "提交审计记录失败"),
  });

  const { kpis, glidepath, portfolio_meta: meta, breaches, underwater_series, market_regime } = dashboard;

  const missingTip = kpis.missing_reason || "有效历史样本不足，暂不给出估计值";

  const underwaterOption = useMemo(() => {
    const dates = underwater_series.map((d) => d.trade_date);
    const values = underwater_series.map((d) => d.drawdown_pct);
    return {
      tooltip: {
        trigger: "axis",
        formatter: (params: Array<{ name: string; value: number }>) => {
          const p = params[0];
          if (!p) return "";
          const pt = underwater_series.find((x) => x.trade_date === p.name);
          return `${p.name}<br/>水下回撤：<b style="font-family:var(--font-num)">${fmtRiskPct(p.value)}</b>` +
            (pt ? `<br/>净值指数：<b style="font-family:var(--font-num)">${fmtFixed(pt.nav_index, 4)}</b>` : "");
        },
      },
      grid: { left: 12, right: 16, top: 28, bottom: 16, containLabel: true },
      xAxis: {
        type: "category",
        data: dates,
        boundaryGap: false,
        axisLabel: { hideOverlap: true },
      },
      yAxis: {
        type: "value",
        max: 0,
        axisLabel: { formatter: "{value}%" },
      },
      series: [
        {
          name: "组合回撤",
          type: "line",
          data: values,
          smooth: 0.25,
          symbol: "none",
          lineStyle: { width: 2, color: colors.up },
          areaStyle: {
            color: {
              type: "linear",
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: `${colors.up}10` },
                { offset: 1, color: `${colors.up}44` },
              ],
            },
          },
          markLine: {
            silent: true,
            symbol: "none",
            label: { position: "insideEndTop", fontSize: 11 },
            lineStyle: { type: "dashed", width: 1 },
            data: [
              { yAxis: -5, name: "警戒 -5%", lineStyle: { color: colors["sent-extreme-hot"] }, label: { formatter: "-5% 警戒" } },
              { yAxis: -8, name: "防御 -8%", lineStyle: { color: colors["regime-hot"] }, label: { formatter: "-8% 防御" } },
              { yAxis: -12, name: "熔断 -12%", lineStyle: { color: colors.up }, label: { formatter: "-12% 熔断" } },
            ],
          },
        },
      ],
    };
  }, [underwater_series, colors]);

  return (
    <div className="rk-shell">
      {dashboard.unavailable_notes.length > 0 && (
        <Alert
          type="info"
          showIcon
          icon={<InfoCircleOutlined />}
          message={dashboard.unavailable_notes.join(" · ")}
        />
      )}

      {/* 1. 4-Tier Drawdown Glidepath Strip */}
      <section className="rk-panel">
        <div className="rk-panel__head">
          <h2 className="rk-panel__title">
            <SafetyOutlined style={{ color: "var(--accent)" }} />
            <span>四级回撤滑行道（Drawdown Glidepath）</span>
          </h2>
          <div className="rk-panel__sub">
            当前回撤 <strong className="num">{fmtRiskPct(meta.current_drawdown_pct)}</strong> · 回本所需涨幅{" "}
            <strong className="num">{fmtRiskPct(meta.recovery_needed_pct)}</strong>
            {glidepath.overweight_pct > 0 && (
              <span className="rk-badge rk-badge--crit" style={{ marginLeft: 8 }}>
                <WarningOutlined /> 超配 {fmtRiskPct(glidepath.overweight_pct, false, 1)}
              </span>
            )}
          </div>
        </div>

        <div className="rk-glidepath">
          {glidepath.tiers.map((t) => {
            const active = t.level === glidepath.current_tier;
            return (
              <div
                key={t.level}
                className={`rk-tier rk-tier--${t.level} ${active ? "rk-tier--active" : ""}`}
              >
                <div className="rk-tier__top">
                  <span className="rk-tier__name">
                    {t.label}
                    {active && (
                      <span className="rk-badge rk-badge--neutral" style={{ marginLeft: 6 }}>
                        当前档位
                      </span>
                    )}
                  </span>
                  <span className="rk-tier__range num">
                    {t.min_dd}% ~ {t.max_dd}%
                  </span>
                </div>
                <div className="rk-tier__caps num">
                  总仓上限 <strong>{t.max_pos_pct}%</strong> · 单票上限 <strong>{t.single_cap_pct}%</strong>
                  {t.atr_mult_override != null && ` · ATR ${t.atr_mult_override}×`}
                </div>
                <div className="rk-tier__desc">{t.desc}</div>
              </div>
            );
          })}
        </div>
      </section>

      {/* 2. 4 CRO KPI Cards */}
      <section className="rk-kpis">
        <div className="rk-kpi">
          <div className="rk-kpi__label">
            <span>风险预算使用率</span>
            <Tooltip title="组合年化实现波动率 / 设定年化波动率预算">
              <InfoCircleOutlined />
            </Tooltip>
          </div>
          <div className="rk-kpi__value num">
            {kpis.risk_budget_used_pct != null ? (
              fmtRiskPct(kpis.risk_budget_used_pct, false, 1)
            ) : (
              <Tooltip title={missingTip}>
                <span>—</span>
              </Tooltip>
            )}
          </div>
          <div className="rk-kpi__sub">
            年化波动{" "}
            <strong className="num">
              {kpis.annualized_vol_pct != null ? fmtRiskPct(kpis.annualized_vol_pct) : "—"}
            </strong>{" "}
            / 预算 <strong className="num">{fmtRiskPct(kpis.vol_budget_pct, false, 1)}</strong>
          </div>
        </div>

        <div className="rk-kpi">
          <div className="rk-kpi__label">
            <span>95% 日 VaR / CVaR</span>
            <Tooltip title="历史模拟法（不假设正态分布）：95% 置信度单日最大预期损失及尾部均值 CVaR">
              <InfoCircleOutlined />
            </Tooltip>
          </div>
          <div className="rk-kpi__value num">
            {kpis.var_95_yuan != null ? (
              fmtRiskPlainYuan(kpis.var_95_yuan)
            ) : (
              <Tooltip title={missingTip}>
                <span>—</span>
              </Tooltip>
            )}
          </div>
          <div className="rk-kpi__sub">
            占比 <strong className="num">{fmtRiskPct(kpis.var_95_pct)}</strong> · CVaR{" "}
            <strong className="num">{fmtRiskPlainYuan(kpis.cvar_95_yuan)}</strong> · 99% VaR{" "}
            <strong className="num">{fmtRiskPlainYuan(kpis.var_99_yuan)}</strong>
          </div>
        </div>

        <div className="rk-kpi">
          <div className="rk-kpi__label">
            <span>组合 Beta & 分散度</span>
            <Tooltip title="有效持仓数 Effective N = 1 / Σw²；加权变现天数 DTL 按日均成交额 10% 估算">
              <InfoCircleOutlined />
            </Tooltip>
          </div>
          <div className="rk-kpi__value num">
            {kpis.portfolio_beta != null ? (
              fmtFixed(kpis.portfolio_beta, 2)
            ) : (
              <Tooltip title={missingTip}>
                <span>—</span>
              </Tooltip>
            )}
          </div>
          <div className="rk-kpi__sub">
            Effective N{" "}
            <strong className="num">{kpis.effective_n != null ? fmtFixed(kpis.effective_n, 1) : "—"}</strong>{" "}
            · 加权 DTL{" "}
            <strong className="num">
              {kpis.weighted_dtl_days != null ? `${fmtFixed(kpis.weighted_dtl_days, 2)}天` : "—"}
            </strong>
          </div>
        </div>

        <div className="rk-kpi">
          <div className="rk-kpi__label">
            <span>90日纪律审计 & 市场状态</span>
            <Tooltip title="近 90 日人工豁免次数及其后续违纪盈亏成本；右侧为市场状态机当前标签">
              <InfoCircleOutlined />
            </Tooltip>
          </div>
          <div className="rk-kpi__value num">
            {kpis.override_count_90d} 次豁免
          </div>
          <div className="rk-kpi__sub">
            违纪成本{" "}
            <strong className={`num ${pnlClass(kpis.override_cost_90d_yuan)}`}>
              {fmtRiskYuan(kpis.override_cost_90d_yuan)}
            </strong>
            {" · "}
            {market_regime.available && market_regime.state ? (
              <span>
                市场：<strong>{market_regime.state}</strong>
                {market_regime.sentiment_pctile != null && (
                  <span className="num"> ({fmtFixed(market_regime.sentiment_pctile, 0)}分位)</span>
                )}
              </span>
            ) : (
              <span>市场状态：—</span>
            )}
          </div>
        </div>
      </section>

      {/* 3. Underwater Chart & Actionable Breach Queue */}
      <div className="rk-grid-2">
        <section className="rk-panel">
          <div className="rk-panel__head">
            <h2 className="rk-panel__title">
              <LineChartOutlined style={{ color: "var(--accent)" }} />
              <span>水下回撤曲线（Underwater Curve）</span>
            </h2>
            <span className="rk-panel__sub">含 -5% 警戒 / -8% 防御 / -12% 熔断参考线</span>
          </div>
          {underwater_series.length >= 2 ? (
            <EChart option={underwaterOption} height={310} />
          ) : (
            <div style={{ padding: "48px 16px", textAlign: "center", color: "var(--text-secondary)" }}>
              {kpis.missing_reason || "样本天数不足，暂无法绘制水下回撤曲线"}
            </div>
          )}
        </section>

        <section className="rk-panel">
          <div className="rk-panel__head">
            <h2 className="rk-panel__title">
              <ExclamationCircleOutlined style={{ color: "var(--up)" }} />
              <span>待处置违规与预警队列</span>
            </h2>
            <span className="rk-panel__sub num">{breaches.length} 项待处理</span>
          </div>

          {breaches.length === 0 ? (
            <div
              style={{
                padding: "36px 16px",
                textAlign: "center",
                color: "var(--down)",
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 8,
              }}
            >
              <CheckCircleOutlined style={{ fontSize: 24 }} />
              <span>当前持仓全线合规，未触发止损线或集中度红线</span>
            </div>
          ) : (
            <div className="rk-breach-list">
              {breaches.map((b) => (
                <div key={b.id} className={`rk-breach-item rk-breach-item--${b.severity}`}>
                  <div className="rk-breach-item__head">
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      {b.severity === "crit" ? (
                        <span className="rk-badge rk-badge--crit">
                          <StopOutlined /> 破线/硬拦截
                        </span>
                      ) : (
                        <span className="rk-badge rk-badge--warn">
                          <WarningOutlined /> 警戒
                        </span>
                      )}
                      <strong style={{ fontSize: 13 }}>{b.rule_label}</strong>
                      {b.symbol && (
                        <Link to={`/company/${b.symbol}`} style={{ fontSize: 12.5 }} className="num">
                          {b.symbol} {b.name || ""}
                        </Link>
                      )}
                    </div>
                    <div className="rk-breach-item__actions">
                      <Button
                        size="small"
                        type="primary"
                        ghost
                        loading={auditMutation.isPending}
                        onClick={() =>
                          auditMutation.mutate({
                            rule_key: b.rule_key,
                            rule_label: b.rule_label,
                            symbol: b.symbol,
                            action: "execute",
                            trigger_price: b.trigger_price,
                          })
                        }
                      >
                        标记执行
                      </Button>
                      <Button
                        size="small"
                        onClick={() => {
                          setOverrideTarget(b);
                          setOverrideReason("");
                        }}
                      >
                        人工豁免
                      </Button>
                    </div>
                  </div>
                  <div style={{ fontSize: 12.5, color: "var(--text-primary)" }}>{b.detail}</div>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>建议：{b.suggestion}</div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <Modal
        open={Boolean(overrideTarget)}
        title={`人工豁免确认 · ${overrideTarget?.rule_label ?? ""}`}
        onCancel={() => setOverrideTarget(null)}
        onOk={() => {
          if (!overrideTarget) return;
          if (!overrideReason.trim()) {
            message.warning("请填写豁免理由以便后续 5D/10D 纪律归因");
            return;
          }
          auditMutation.mutate({
            rule_key: overrideTarget.rule_key,
            rule_label: overrideTarget.rule_label,
            symbol: overrideTarget.symbol,
            action: "override",
            reason: overrideReason.trim(),
            trigger_price: overrideTarget.trigger_price,
          });
        }}
        confirmLoading={auditMutation.isPending}
        okText="确认豁免并留痕"
        cancelText="取消"
      >
        <p style={{ fontSize: 13, color: "var(--text-secondary)", marginBottom: 10 }}>
          豁免记录将写入风控审计台账，系统会自动追踪豁免后 5 日 / 10 日盈亏变化，量化“违纪成本”。
        </p>
        <Input.TextArea
          rows={3}
          value={overrideReason}
          onChange={(e) => setOverrideReason(e.target.value)}
          placeholder="请输入豁免理由（例如：财报前缩量洗盘、等待次日竞价确认等）"
        />
      </Modal>
    </div>
  );
}
