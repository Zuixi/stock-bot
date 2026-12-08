import { Card } from "antd";
import { formatCnDate } from "@/shared/ui";
import type { StockRecord } from "@/shared/types";
import "./stock-detail.css";

const formatListDate = (iso: string) => (/^\d{4}$/.test(iso.slice(0, 4)) ? `${iso.slice(0, 4)}年${formatCnDate(iso)}` : iso);

export function CompanyProfile({ stock }: { stock: StockRecord }) {
  const rows = [
    { label: "全称", value: stock.fullName },
    { label: "上市日期", value: stock.listDate ? formatListDate(stock.listDate) : undefined },
    { label: "地区", value: stock.area },
    { label: "实控人", value: stock.actName },
  ].filter((r): r is { label: string; value: string } => typeof r.value === "string" && r.value.trim() !== "");

  if (!rows.length) return null;
  return (
    <Card size="small" title="公司概况" data-testid="company-profile">
      <dl className="company-profile">
        {rows.map((r) => (
          <div className="company-profile__row" key={r.label} data-field={r.label}>
            <dt className="company-profile__label">{r.label}</dt>
            <dd className="company-profile__value">{r.value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}
