import { useState } from "react";
import { InfoCircleOutlined } from "@ant-design/icons";
import { Button } from "antd";
import { ProvenanceDrawer } from "./ProvenanceDrawer";

interface Props {
  metricKey: string;
  asOf?: string | null;
  scopeKey?: string | null;
  label?: string;
  size?: "small" | "middle";
}

export function ProvenanceLink({ metricKey, asOf, scopeKey, label, size = "small" }: Props) {
  const [open, setOpen] = useState(false);
  const text = label ?? `查看 ${metricKey} 的数据溯源`;
  return (
    <>
      <Button
        type="text"
        size={size}
        aria-label={text}
        title={text}
        icon={<InfoCircleOutlined />}
        onClick={() => setOpen(true)}
        style={{ opacity: 0.55, paddingInline: 4 }}
        data-testid={`provenance-link-${metricKey}`}
      />
      <ProvenanceDrawer open={open} metricKey={metricKey} asOf={asOf} scopeKey={scopeKey} onClose={() => setOpen(false)} />
    </>
  );
}
