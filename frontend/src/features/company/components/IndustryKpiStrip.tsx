import { Link } from "react-router-dom";
import { Button, Tag, Typography } from "antd";
import { FundOutlined } from "@ant-design/icons";
import type { IndustryKpiItem } from "@/shared/api/company";
import { fmtFixed, formatCnDate } from "@/shared/ui";
import "../company.css";

interface Props {
  workbenchKey: string | null;
  workbenchName?: string | null;
  kpis: IndustryKpiItem[];
}

export function IndustryKpiStrip({ workbenchKey, workbenchName, kpis }: Props) {
  if (!workbenchKey && !kpis.length) return null;

  return (
    <div className="company-ind-strip" data-testid="industry-kpi-strip">
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <FundOutlined style={{ color: "var(--accent)" }} />
        <Typography.Text strong>行业工作台穿透</Typography.Text>
        {workbenchKey && (
          <Link to={`/industry/${workbenchKey}`}>
            <Button size="small" type="primary" ghost>
              进入「{workbenchName || workbenchKey}」工作台 ↗
            </Button>
          </Link>
        )}
      </div>
      {kpis.slice(0, 6).map((item) => (
        <div key={`${item.industry_key}-${item.metric_key}`} className="company-ind-kpi">
          <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{item.label}</div>
          <div className="num" style={{ fontSize: 14, fontWeight: 700 }}>
            {fmtFixed(item.value, 2)}
            {item.unit ? ` ${item.unit}` : ""}
          </div>
          <div style={{ fontSize: 10, color: "var(--text-secondary)", display: "flex", gap: 4, alignItems: "center" }}>
            {item.period && <span>{formatCnDate(item.period)}</span>}
            {item.source_tier && <Tag style={{ fontSize: 10, lineHeight: "14px", marginInlineEnd: 0 }}>{item.source_tier}</Tag>}
          </div>
        </div>
      ))}
    </div>
  );
}
