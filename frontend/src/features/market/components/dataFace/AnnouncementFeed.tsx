import { List, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchAnnouncements } from "@/shared/api/marketData";
import { fmtRelativeTime } from "../format";
import { useMarketPolling } from "../../hooks/useMarketPolling";

const CATEGORY_META: Record<string, { label: string; color: string }> = {
  report: { label: "财报", color: "blue" },
  event: { label: "事项", color: "orange" },
};

export interface AnnouncementFeedProps {
  category?: "report" | "event";
  fetchLimit?: number;
  maxRows?: number;
  timeMode?: "absolute" | "relative";
}

export function AnnouncementFeed({ category, fetchLimit = 30, maxRows, timeMode = "absolute" }: AnnouncementFeedProps) {
  const { refetchInterval } = useMarketPolling();
  const { data = [], isLoading, isError } = useQuery({
    queryKey: ["market", "announcements", fetchLimit],
    queryFn: () => fetchAnnouncements(undefined, fetchLimit),
    staleTime: 5 * 60_000, refetchInterval,
  });

  if (isError) {
    return (
      <div className="announcement-feed__error" style={{ padding: "24px 0", textAlign: "center", color: "var(--text-secondary)", fontSize: 13 }}>
        公告快讯暂不可用，请稍后重试
      </div>
    );
  }

  const rows = (category ? data.filter((a) => a.category === category) : data).slice(0, maxRows ?? data.length);

  return (
    <List
      size="small" loading={isLoading} dataSource={rows} className="announcement-feed"
      style={{ maxHeight: 360, overflowY: "auto" }} locale={{ emptyText: "暂无公告快讯" }}
      renderItem={(a) => {
        const meta = CATEGORY_META[a.category] ?? { label: a.category, color: "default" };
        const time = timeMode === "relative" ? fmtRelativeTime(a.announceTime) : a.announceTime.slice(5, 16).replace("T", " ");
        return (
          <List.Item style={{ padding: "6px 0" }}>
            <div style={{ minWidth: 0, flex: 1 }}>
              <a
                href={a.pdfUrl ?? undefined} target="_blank" rel="noreferrer" title={a.title}
                style={{ fontSize: 13, display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
              >
                {a.title}
              </a>
              <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 2 }}>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>{time}</Typography.Text>
                <Tag color={meta.color} style={{ marginRight: 0 }}>{meta.label}</Tag>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>{a.secName ?? a.secCode}</Typography.Text>
              </div>
            </div>
          </List.Item>
        );
      }}
    />
  );
}
