import { useEffect, useState } from "react";
import { Alert, Button, InputNumber, Spin, Switch, Table, message } from "antd";
import {
  AuditOutlined,
  CheckCircleOutlined,
  SaveOutlined,
  SettingOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  fetchRiskAudit,
  fetchRiskRules,
  updateRiskRules,
  type RiskAuditLogOut,
  type RiskRuleConfigUpdateIn,
} from "@/shared/api/risk";
import { formatAsOf } from "@/shared/ui";
import { fmtRiskPrice, fmtRiskYuan, pnlClass } from "./RiskCommandBar";

interface RuleRow {
  key: keyof RiskRuleConfigUpdateIn;
  label: string;
  desc: string;
  kind: "number" | "switch";
  unit?: string;
  min?: number;
  max?: number;
  step?: number;
}

const RULE_ROWS: RuleRow[] = [
  { key: "max_single_position_pct", label: "单票持仓上限", desc: "正常档位下单个标的占总净值最大比例", kind: "number", unit: "%", min: 5, max: 60, step: 1 },
  { key: "max_sector_pct", label: "申万一级行业上限", desc: "单一申万一级行业合计仓位上限", kind: "number", unit: "%", min: 10, max: 80, step: 1 },
  { key: "dd_warn_pct", label: "回撤警戒线", desc: "触发后进入警戒档，收紧新开仓", kind: "number", unit: "%", min: 1, max: 30, step: 0.5 },
  { key: "dd_defense_pct", label: "回撤防御线", desc: "触发后强制降低总仓位上限", kind: "number", unit: "%", min: 2, max: 40, step: 0.5 },
  { key: "dd_halt_pct", label: "回撤熔断线", desc: "触发后禁止新开仓，仅允许减仓或对冲", kind: "number", unit: "%", min: 5, max: 50, step: 0.5 },
  { key: "default_fixed_stop_pct", label: "默认固定止损比例", desc: "新录入持仓默认成本回撤止损比例", kind: "number", unit: "%", min: 2, max: 30, step: 0.5 },
  { key: "default_atr_multiplier", label: "默认 ATR 止损倍数", desc: "吊灯止损线默认 20 日 ATR 倍数", kind: "number", unit: "×", min: 0.5, max: 6, step: 0.5 },
  { key: "corr_warn_threshold", label: "高相关性预警阈值", desc: "持仓两两相关系数达到该值即标黄预警", kind: "number", unit: "", min: 0.3, max: 0.99, step: 0.05 },
  { key: "min_dtl_days_warn", label: "变现天数(DTL)预警线", desc: "按日均成交额 10% 估算的变现天数上限", kind: "number", unit: "天", min: 0.5, max: 20, step: 0.5 },
  { key: "vol_budget_pct", label: "年化波动率预算", desc: "用于计算风险预算使用率的分母", kind: "number", unit: "%", min: 5, max: 60, step: 1 },
  { key: "enforce_hard_block", label: "事前试算硬拦截", desc: "超限时在 What-If 中给出硬拦截结论", kind: "switch" },
  { key: "enable_unlock_alert", label: "30日解禁排雷预警", desc: "持仓存在近 30 日限售解禁时自动标记", kind: "switch" },
  { key: "enable_regulatory_alert", label: "监管异动雷达联动", desc: "持仓触发交易所异常波动偏离阈值时预警", kind: "switch" },
];

export function RiskRulesAuditView() {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<RiskRuleConfigUpdateIn>({});

  const rulesQuery = useQuery({
    queryKey: ["risk-rules"],
    queryFn: fetchRiskRules,
  });

  const auditQuery = useQuery({
    queryKey: ["risk-audit"],
    queryFn: () => fetchRiskAudit(50),
  });

  useEffect(() => {
    if (rulesQuery.data) {
      setDraft({
        max_single_position_pct: rulesQuery.data.max_single_position_pct,
        max_sector_pct: rulesQuery.data.max_sector_pct,
        dd_warn_pct: rulesQuery.data.dd_warn_pct,
        dd_defense_pct: rulesQuery.data.dd_defense_pct,
        dd_halt_pct: rulesQuery.data.dd_halt_pct,
        default_fixed_stop_pct: rulesQuery.data.default_fixed_stop_pct,
        default_atr_multiplier: rulesQuery.data.default_atr_multiplier,
        corr_warn_threshold: rulesQuery.data.corr_warn_threshold,
        min_dtl_days_warn: rulesQuery.data.min_dtl_days_warn,
        vol_budget_pct: rulesQuery.data.vol_budget_pct,
        enforce_hard_block: rulesQuery.data.enforce_hard_block,
        enable_unlock_alert: rulesQuery.data.enable_unlock_alert,
        enable_regulatory_alert: rulesQuery.data.enable_regulatory_alert,
      });
    }
  }, [rulesQuery.data]);

  const saveMutation = useMutation({
    mutationFn: updateRiskRules,
    onSuccess: () => {
      message.success("风控规则阈值已保存并生效");
      void queryClient.invalidateQueries({ queryKey: ["risk-rules"] });
      void queryClient.invalidateQueries({ queryKey: ["risk-dashboard"] });
    },
    onError: (err: Error) => message.error(err.message || "保存规则失败"),
  });

  const audit = auditQuery.data;

  return (
    <div className="rk-shell">
      {/* 1. Rules Engine Table */}
      <section className="rk-panel">
        <div className="rk-panel__head">
          <h2 className="rk-panel__title">
            <SettingOutlined style={{ color: "var(--accent)" }} />
            <span>风控规则引擎参数配置</span>
          </h2>
          <Button
            type="primary"
            size="small"
            icon={<SaveOutlined />}
            loading={saveMutation.isPending}
            disabled={rulesQuery.isLoading || rulesQuery.isError}
            onClick={() => saveMutation.mutate(draft)}
          >
            保存规则配置
          </Button>
        </div>

        {rulesQuery.isLoading ? (
          <div style={{ padding: 32, textAlign: "center" }}>
            <Spin />
          </div>
        ) : rulesQuery.isError ? (
          <Alert type="error" showIcon message="加载风控规则配置失败" />
        ) : (
          <Table<RuleRow>
            size="small"
            rowKey="key"
            dataSource={RULE_ROWS}
            pagination={false}
            columns={[
              {
                title: "规则项",
                dataIndex: "label",
                width: 190,
                render: (v: string) => <strong>{v}</strong>,
              },
              {
                title: "风控口径说明",
                dataIndex: "desc",
                render: (v: string) => <span style={{ color: "var(--text-secondary)", fontSize: 12.5 }}>{v}</span>,
              },
              {
                title: "阈值 / 开关",
                width: 190,
                align: "right",
                render: (_, row) => {
                  const val = draft[row.key];
                  if (row.kind === "switch") {
                    return (
                      <Switch
                        size="small"
                        checked={Boolean(val)}
                        onChange={(checked) => setDraft((prev) => ({ ...prev, [row.key]: checked }))}
                      />
                    );
                  }
                  return (
                    <span className="num" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      <InputNumber
                        size="small"
                        min={row.min}
                        max={row.max}
                        step={row.step}
                        value={typeof val === "number" ? val : undefined}
                        onChange={(next) =>
                          setDraft((prev) => ({ ...prev, [row.key]: next ?? prev[row.key] }))
                        }
                        style={{ width: 96 }}
                      />
                      {row.unit && <span style={{ minWidth: 18, textAlign: "left" }}>{row.unit}</span>}
                    </span>
                  );
                },
              },
            ]}
          />
        )}
      </section>

      {/* 2. Override Cost Audit Ledger */}
      <section className="rk-panel">
        <div className="rk-panel__head">
          <h2 className="rk-panel__title">
            <AuditOutlined style={{ color: "var(--accent)" }} />
            <span>违纪豁免与执行审计台账（Override Cost Ledger）</span>
          </h2>
          {audit && (
            <span className="rk-panel__sub">
              统计窗口：近 <strong className="num">{audit.window_days}</strong> 日
            </span>
          )}
        </div>

        {audit && (
          <div className="rk-kpis" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))", marginBottom: 14 }}>
            <div className="rk-kpi">
              <div className="rk-kpi__label">违纪豁免次数</div>
              <div className="rk-kpi__value num">{audit.override_count_90d} 次</div>
            </div>
            <div className="rk-kpi">
              <div className="rk-kpi__label">累计违纪成本</div>
              <div className={`rk-kpi__value num ${pnlClass(audit.override_cost_90d_yuan)}`}>
                {fmtRiskYuan(audit.override_cost_90d_yuan)}
              </div>
            </div>
            <div className="rk-kpi">
              <div className="rk-kpi__label">严格执行次数</div>
              <div className="rk-kpi__value num" style={{ color: "var(--down)" }}>
                {audit.executed_count_90d} 次
              </div>
            </div>
          </div>
        )}

        <Table<RiskAuditLogOut>
          size="small"
          rowKey="id"
          loading={auditQuery.isLoading}
          dataSource={audit?.logs ?? []}
          scroll={{ x: 960 }}
          pagination={{ pageSize: 15, hideOnSinglePage: true }}
          columns={[
            {
              title: "时间",
              dataIndex: "created_at",
              width: 120,
              className: "num",
              render: (v: string) => formatAsOf(v),
            },
            {
              title: "规则",
              dataIndex: "rule_label",
              width: 150,
              render: (v: string) => <strong>{v}</strong>,
            },
            {
              title: "标的",
              width: 140,
              render: (_, r) =>
                r.symbol ? (
                  <Link to={`/company/${r.symbol}`} className="num">
                    {r.symbol} {r.name || ""}
                  </Link>
                ) : (
                  <span style={{ color: "var(--text-secondary)" }}>组合级</span>
                ),
            },
            {
              title: "处置动作",
              dataIndex: "action",
              width: 110,
              render: (act: "execute" | "override") =>
                act === "execute" ? (
                  <span className="rk-badge rk-badge--safe">
                    <CheckCircleOutlined /> 严格执行
                  </span>
                ) : (
                  <span className="rk-badge rk-badge--warn">
                    <WarningOutlined /> 人工豁免
                  </span>
                ),
            },
            {
              title: "理由 / 备注",
              dataIndex: "reason",
              render: (v: string | null) => (
                <span style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>{v || "—"}</span>
              ),
            },
            {
              title: "触发价",
              dataIndex: "trigger_price",
              align: "right",
              width: 90,
              className: "num",
              render: (v: number | null) => fmtRiskPrice(v),
            },
            {
              title: "5D 后续损益",
              dataIndex: "impact_5d_yuan",
              align: "right",
              width: 115,
              render: (v: number | null) => <span className={`num ${pnlClass(v)}`}>{fmtRiskYuan(v)}</span>,
            },
            {
              title: "10D 后续损益",
              dataIndex: "impact_10d_yuan",
              align: "right",
              width: 115,
              render: (v: number | null) => <span className={`num ${pnlClass(v)}`}>{fmtRiskYuan(v)}</span>,
            },
          ]}
        />
      </section>
    </div>
  );
}
