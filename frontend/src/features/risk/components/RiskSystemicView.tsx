import { useEffect, useState } from "react";
import { Alert, Checkbox, Spin } from "antd";
import {
  AlertOutlined,
  CheckCircleOutlined,
  DashboardOutlined,
  FundOutlined,
  RadarChartOutlined,
  StopOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { fetchSystemicRisk } from "@/shared/api/risk";
import { fmtFixed, formatAsOf } from "@/shared/ui";

export function RiskSystemicView() {
  const systemicQuery = useQuery({
    queryKey: ["risk-systemic"],
    queryFn: fetchSystemicRisk,
    staleTime: 60_000,
  });

  const data = systemicQuery.data;
  const [selectedKey, setSelectedKey] = useState<"normal" | "retreat" | "crisis">("normal");
  const [checkedIds, setCheckedIds] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (data?.recommended_playbook_key) {
      setSelectedKey(data.recommended_playbook_key);
    }
  }, [data?.recommended_playbook_key]);

  if (systemicQuery.isLoading) {
    return (
      <div style={{ padding: 64, textAlign: "center" }}>
        <Spin size="large" />
      </div>
    );
  }

  if (systemicQuery.isError || !data) {
    return (
      <Alert
        type="error"
        showIcon
        message="系统性风险雷达加载失败"
        description={(systemicQuery.error as Error)?.message || "请检查网络或稍后重试"}
      />
    );
  }

  const activePlaybook =
    data.playbooks.find((p) => p.key === selectedKey) ?? data.playbooks[0];

  return (
    <div className="rk-shell">
      {/* 1. 4 KPI Radar Cards */}
      <section className="rk-kpis">
        <div className="rk-kpi">
          <div className="rk-kpi__label">
            <span>市场状态机</span>
            <RadarChartOutlined />
          </div>
          <div className="rk-kpi__value">
            {data.market_regime.available && data.market_regime.label
              ? data.market_regime.label
              : data.market_regime.state || "—"}
          </div>
          <div className="rk-kpi__sub">
            {data.market_regime.streak_days != null
              ? `已持续 ${data.market_regime.streak_days} 日 (自 ${data.market_regime.since ?? "—"})`
              : "状态机数据暂不可用"}
          </div>
        </div>

        <div className="rk-kpi">
          <div className="rk-kpi__label">
            <span>市场情绪分位</span>
            <DashboardOutlined />
          </div>
          <div className="rk-kpi__value num">
            {data.sentiment.available && data.sentiment.percentile != null
              ? `${fmtFixed(data.sentiment.percentile, 1)} 分位`
              : "—"}
          </div>
          <div className="rk-kpi__sub">
            状态：<strong>{data.sentiment.state || "—"}</strong>
          </div>
        </div>

        <div className="rk-kpi">
          <div className="rk-kpi__label">
            <span>全市场流动性与跌停</span>
            <FundOutlined />
          </div>
          <div className="rk-kpi__value num">
            {data.liquidity.available && data.liquidity.turnover_yi != null
              ? `${fmtFixed(data.liquidity.turnover_yi, 0)} 亿`
              : "—"}
          </div>
          <div className="rk-kpi__sub num">
            跌停 {data.liquidity.limit_down_count ?? "—"} 家 · 涨停 {data.liquidity.limit_up_count ?? "—"} 家 · 炸板率{" "}
            {data.liquidity.broken_rate != null ? `${fmtFixed(data.liquidity.broken_rate, 1)}%` : "—"}
          </div>
        </div>

        <div className="rk-kpi">
          <div className="rk-kpi__label">
            <span>黑天鹅与异动扫描</span>
            <AlertOutlined />
          </div>
          <div className="rk-kpi__value num">{data.black_swan_events.length} 项</div>
          <div className="rk-kpi__sub">
            截止日 <strong className="num">{data.as_of ? formatAsOf(data.as_of) : "—"}</strong>
          </div>
        </div>
      </section>

      {/* 2. Black Swan Events + Interactive Playbook Checklist */}
      <div className="rk-grid-even">
        <section className="rk-panel">
          <div className="rk-panel__head">
            <h2 className="rk-panel__title">
              <AlertOutlined style={{ color: "var(--up)" }} />
              <span>黑天鹅与系统性风险事件</span>
            </h2>
            <span className="rk-panel__sub num">{data.black_swan_events.length} 条信号</span>
          </div>

          {data.black_swan_events.length === 0 ? (
            <div style={{ padding: 32, textAlign: "center", color: "var(--down)" }}>
              <CheckCircleOutlined style={{ marginRight: 6 }} />
              近期未扫描到重大黑天鹅或系统性流动性冲击事件
            </div>
          ) : (
            <div className="rk-breach-list">
              {data.black_swan_events.map((ev) => (
                <div
                  key={ev.id}
                  className={`rk-breach-item ${
                    ev.severity === "crit"
                      ? "rk-breach-item--crit"
                      : ev.severity === "warn"
                        ? "rk-breach-item--warn"
                        : ""
                  }`}
                >
                  <div className="rk-breach-item__head">
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      {ev.severity === "crit" ? (
                        <span className="rk-badge rk-badge--crit">
                          <StopOutlined /> 重大风险
                        </span>
                      ) : ev.severity === "warn" ? (
                        <span className="rk-badge rk-badge--warn">
                          <WarningOutlined /> 警戒
                        </span>
                      ) : (
                        <span className="rk-badge rk-badge--neutral">提示</span>
                      )}
                      <strong style={{ fontSize: 13 }}>{ev.title}</strong>
                      {ev.symbol && (
                        <Link to={`/company/${ev.symbol}`} className="num" style={{ fontSize: 12 }}>
                          {ev.symbol} {ev.name || ""}
                        </Link>
                      )}
                    </div>
                    <span className="num" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                      {ev.category} · {ev.date}
                    </span>
                  </div>
                  <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>{ev.detail}</div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rk-panel">
          <div className="rk-panel__head">
            <h2 className="rk-panel__title">
              <CheckCircleOutlined style={{ color: "var(--accent)" }} />
              <span>分级应急预案清单（Playbook）</span>
            </h2>
            <span className="rk-panel__sub">
              系统推荐：<strong>{data.playbooks.find((p) => p.key === data.recommended_playbook_key)?.title ?? data.recommended_playbook_key}</strong>
            </span>
          </div>

          <div className="rk-playbook-tabs">
            {data.playbooks.map((pb) => {
              const isSelected = pb.key === activePlaybook?.key;
              const isRec = pb.key === data.recommended_playbook_key;
              return (
                <button
                  key={pb.key}
                  type="button"
                  className={`rk-playbook-card ${isSelected ? "rk-playbook-card--selected" : ""}`}
                  onClick={() => setSelectedKey(pb.key)}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 4 }}>
                    <strong style={{ fontSize: 13 }}>{pb.title}</strong>
                    {isRec && <span className="rk-badge rk-badge--safe">当前推荐</span>}
                  </div>
                  <div style={{ fontSize: 11.5, color: "var(--text-secondary)", marginTop: 4 }}>
                    仓位上限 <strong className="num">{pb.max_position_pct}%</strong>
                  </div>
                </button>
              );
            })}
          </div>

          {activePlaybook && (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div
                style={{
                  padding: "10px 12px",
                  borderRadius: 8,
                  background: "var(--bg-panel)",
                  border: "1px solid var(--border)",
                  fontSize: 12.5,
                }}
              >
                <div style={{ fontWeight: 600 }}>{activePlaybook.subtitle}</div>
                <div style={{ color: "var(--text-secondary)", marginTop: 2 }}>
                  触发条件：{activePlaybook.trigger_desc}
                </div>
              </div>

              {activePlaybook.checklist.map((item) => {
                const checked = Boolean(checkedIds[item.id]);
                return (
                  <div
                    key={item.id}
                    style={{
                      display: "flex",
                      alignItems: "flex-start",
                      gap: 10,
                      padding: "10px 12px",
                      borderRadius: 8,
                      border: "1px solid var(--border)",
                      background: "var(--bg-panel)",
                      opacity: checked ? 0.65 : 1,
                    }}
                  >
                    <Checkbox
                      checked={checked}
                      onChange={(e) =>
                        setCheckedIds((prev) => ({ ...prev, [item.id]: e.target.checked }))
                      }
                      style={{ marginTop: 2 }}
                    />
                    <div style={{ flex: 1 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                        <span
                          className={`rk-badge ${
                            item.priority === "high"
                              ? "rk-badge--crit"
                              : item.priority === "medium"
                                ? "rk-badge--warn"
                                : "rk-badge--neutral"
                          }`}
                        >
                          {item.priority === "high" ? "优先" : item.priority === "medium" ? "常规" : "观察"}
                        </span>
                        <strong
                          style={{
                            fontSize: 13,
                            textDecoration: checked ? "line-through" : "none",
                          }}
                        >
                          {item.label}
                        </strong>
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 3 }}>
                        {item.action}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
