import { Tooltip } from "antd";

export function QualityTag({ quality, source }: { quality?: string | null; source?: string | null }) {
  const preset =
    quality === "derived" ? { color: "#faad14", label: "估算" }
      : quality === "reported" ? { color: "#52c41a", label: "财报" }
      : null;
  return (
    <Tooltip title={`质量: ${quality ?? "未知"}${source ? ` · 来源: ${source}` : ""}`}>
      <span style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 12, color: "#999" }}>
        {preset && <span style={{ width: 8, height: 8, borderRadius: "50%", background: preset.color, display: "inline-block" }} />}
        {preset?.label}
        {source ? ` · ${source}` : ""}
      </span>
    </Tooltip>
  );
}
