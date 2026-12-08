import { Select, Space } from "antd";
import { EXCHANGE_LABELS, type Exchange } from "@/shared/types";

const EXCHANGE_OPTIONS = [
  { label: "全部交易所", value: "" },
  ...Object.entries(EXCHANGE_LABELS).map(([value, label]) => ({ label, value })),
];

export function MarketFilters({ value, onChange }: { value: { exchange?: Exchange }; onChange: (v: { exchange?: Exchange }) => void }) {
  return (
    <Space wrap>
      <Select
        style={{ width: 140 }} value={value.exchange ?? ""} options={EXCHANGE_OPTIONS}
        onChange={(v) => onChange({ exchange: (v || undefined) as Exchange | undefined })}
      />
    </Space>
  );
}
