import { Button, Segmented, Tooltip } from "antd";
import {
  EditOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { formatAsOf } from "@/shared/ui";
import { fmtRiskPct, fmtRiskPlainYuan, type GlidepathTierLevel, type RiskDashboardOut, type RiskDataSource } from "@/shared/api/risk";

export { fmtRiskPct, fmtRiskPlainYuan, fmtRiskPrice, fmtRiskYuan } from "@/shared/api/risk";

export function pnlClass(val: number | null | undefined): string {
  if (val == null || Number.isNaN(val) || val === 0) return "rk-pnl-flat";
  return val > 0 ? "rk-pnl-up" : "rk-pnl-down";
}

export function tierBadgeClass(tier: GlidepathTierLevel | null | undefined): string {
  if (tier === "halt") return "rk-pill rk-pill--crit";
  if (tier === "defense" || tier === "warn") return "rk-pill rk-pill--warn";
  if (tier === "normal") return "rk-pill rk-pill--safe";
  return "rk-pill";
}

interface RiskCommandBarProps {
  title: string;
  subtitle?: string;
  source: RiskDataSource;
  onSourceChange: (src: RiskDataSource) => void;
  windowDays: number;
  onWindowChange: (days: number) => void;
  dashboard?: RiskDashboardOut;
  isFetching?: boolean;
  onRefresh: () => void;
  onOpenEditor: () => void;
}

export function RiskCommandBar({
  title,
  subtitle,
  source,
  onSourceChange,
  windowDays,
  onWindowChange,
  dashboard,
  isFetching,
  onRefresh,
  onOpenEditor,
}: RiskCommandBarProps) {
  const meta = dashboard?.portfolio_meta;
  const glide = dashboard?.glidepath;
  const breachCount = dashboard?.breaches?.length ?? 0;

  return (
    <div className="rk-cmdbar">
      <div className="rk-cmdbar__left">
        <div>
          <h1 className="rk-cmdbar__title">
            <SafetyCertificateOutlined style={{ color: "var(--accent)" }} />
            <span>{title}</span>
          </h1>
          {subtitle && (
            <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 2 }}>{subtitle}</div>
          )}
        </div>

        <div className="rk-cmdbar__meta">
          <span className="rk-pill">
            截止日：<strong className="num">{dashboard?.as_of ? formatAsOf(dashboard.as_of) : "—"}</strong>
          </span>
          <span className="rk-pill">
            样本窗：
            <strong className="num">
              {dashboard ? `${dashboard.sample_days}/${dashboard.window_days}日` : `—/${windowDays}日`}
            </strong>
          </span>
          {meta && dashboard?.effective_source !== "empty" && (
            <span className="rk-pill">
              总资产：<strong className="num">{fmtRiskPlainYuan(meta.total_nav)}</strong> · 仓位{" "}
              <strong className="num">{fmtRiskPct(meta.position_pct, false, 1)}</strong>
            </span>
          )}
          {glide && dashboard?.effective_source !== "empty" && (
            <span className={tierBadgeClass(glide.current_tier)}>
              {glide.current_tier_label} · 上限 {glide.max_position_pct}%
            </span>
          )}
          {breachCount > 0 && (
            <span className="rk-pill rk-pill--crit">
              <WarningOutlined />
              <span className="num">{breachCount}</span> 项违规预警
            </span>
          )}
          {dashboard && dashboard.effective_source !== dashboard.requested_source && (
            <Tooltip title={`请求口径为「${dashboard.requested_source === "portfolio" ? "我的持仓" : "自选股镜像"}」，当前实际生效为「${dashboard.effective_source}」`}>
              <span className="rk-pill rk-pill--warn">
                口径回退：{dashboard.effective_source === "empty" ? "无持仓" : dashboard.effective_source}
              </span>
            </Tooltip>
          )}
        </div>
      </div>

      <div className="rk-cmdbar__right">
        <Segmented
          size="small"
          value={source}
          onChange={(v) => onSourceChange(v as RiskDataSource)}
          options={[
            { label: "我的持仓", value: "portfolio" },
            { label: "自选股镜像", value: "watchlist" },
          ]}
        />
        <Segmented
          size="small"
          value={windowDays}
          onChange={(v) => onWindowChange(Number(v))}
          options={[
            { label: "60D", value: 60 },
            { label: "120D", value: 120 },
            { label: "250D", value: 250 },
          ]}
        />
        <Button size="small" icon={<EditOutlined />} onClick={onOpenEditor}>
          持仓配置
        </Button>
        <Button
          size="small"
          icon={<ReloadOutlined spin={isFetching} />}
          onClick={onRefresh}
          aria-label="刷新风控数据"
        />
      </div>
    </div>
  );
}
