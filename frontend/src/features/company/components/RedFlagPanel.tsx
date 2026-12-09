import { useMemo, useState } from "react";
import { Button, Card, Empty, Segmented, Space, Tag, Typography } from "antd";
import { SafetyCertificateOutlined, WarningOutlined } from "@ant-design/icons";
import type { RedFlagItem } from "@/shared/api/company";
import "../company.css";

interface Props {
  flags: RedFlagItem[];
  highCount: number;
  mediumCount: number;
  variant: "banner" | "full";
  onOpenFull?: () => void;
}

const LEVEL_TAG: Record<RedFlagItem["level"], { color: string; label: string }> = {
  high: { color: "error", label: "高危红线" },
  medium: { color: "warning", label: "重点关注" },
  pass: { color: "success", label: "通过" },
};

export function RedFlagPanel({ flags, highCount, mediumCount, variant, onOpenFull }: Props) {
  const [filter, setFilter] = useState<"all" | "alert" | "pass">("all");

  const filtered = useMemo(() => {
    if (filter === "alert") return flags.filter((f) => f.level !== "pass");
    if (filter === "pass") return flags.filter((f) => f.level === "pass");
    return flags;
  }, [flags, filter]);

  if (variant === "banner") {
    if (!flags.length) return null;
    const topAlert = flags.find((f) => f.level === "high") ?? flags.find((f) => f.level === "medium");
    return (
      <div
        className={`company-rf-banner ${highCount > 0 ? "company-rf-banner--high" : "company-rf-banner--safe"}`}
        data-testid="red-flag-banner"
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <Space size={6}>
            {highCount > 0 ? <WarningOutlined style={{ color: "var(--up)" }} /> : <SafetyCertificateOutlined style={{ color: "var(--down)" }} />}
            <Typography.Text strong>
              {highCount > 0
                ? `风险红线预警：${topAlert?.title ?? ""}（${topAlert?.value_text ?? ""}）`
                : mediumCount > 0
                  ? `未触发高危红线，有 ${mediumCount} 项关注提示`
                  : "风险红线排雷通过：未触发高危一票否决项"}
            </Typography.Text>
          </Space>
          <Space size={4}>
            <Tag color={highCount > 0 ? "error" : "success"}>高危 {highCount}</Tag>
            <Tag color={mediumCount > 0 ? "warning" : "default"}>关注 {mediumCount}</Tag>
            <Tag>已扫描 {flags.length} 项</Tag>
          </Space>
          {onOpenFull && (
            <Button size="small" style={{ marginLeft: "auto" }} onClick={onOpenFull}>
              查看「风险红线」清单 →
            </Button>
          )}
        </div>
      </div>
    );
  }

  return (
    <Card
      size="small"
      title="风险红线 · 财务法务与交易排雷清单"
      data-testid="red-flag-full"
      extra={
        <Segmented
          size="small"
          value={filter}
          onChange={(v) => setFilter(v as "all" | "alert" | "pass")}
          options={[
            { label: `全部 (${flags.length})`, value: "all" },
            { label: `异常/关注 (${highCount + mediumCount})`, value: "alert" },
            { label: `通过 (${flags.length - highCount - mediumCount})`, value: "pass" },
          ]}
        />
      }
    >
      {!filtered.length ? (
        <Empty description="当前筛选条件下暂无记录" />
      ) : (
        <div className="company-rf-grid">
          {filtered.map((item) => {
            const meta = LEVEL_TAG[item.level];
            return (
              <div key={item.key} className={`company-rf-item company-rf-item--${item.level}`}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <Typography.Text strong style={{ fontSize: 13 }}>{item.title}</Typography.Text>
                  <Tag color={meta.color} style={{ marginInlineEnd: 0 }}>{meta.label}</Tag>
                </div>
                <div className="num" style={{ fontWeight: 700, fontSize: 13 }}>
                  {item.value_text}{" "}
                  <Typography.Text type="secondary" style={{ fontSize: 11, fontWeight: 400 }}>
                    ({item.threshold_text})
                  </Typography.Text>
                </div>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>{item.detail}</Typography.Text>
                <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                  [{item.group}] {item.source}
                </Typography.Text>
              </div>
            );
          })}
        </div>
      )}
    </Card>
  );
}
