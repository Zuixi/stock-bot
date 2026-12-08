import { Tag } from "antd";
import type { NavBadge, NavCountKind } from "./types";

const META: Record<NavCountKind, { label: string; color: string }> = {
  ingested: { label: "已接入", color: "blue" },
  curated: { label: "已策展", color: "green" },
};

export function CountBadge({ badge }: { badge: NavBadge }) {
  const { label, color } = META[badge.countKind];
  return (
    <Tag
      color={color}
      style={{ marginInlineStart: 6, fontSize: 11, lineHeight: "16px", padding: "0 4px" }}
      data-testid="nav-count-badge"
      data-count-kind={badge.countKind}
    >
      {label} {badge.count}
    </Tag>
  );
}
