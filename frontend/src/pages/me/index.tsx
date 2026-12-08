import { type ReactNode } from "react";
import { Tabs, Typography } from "antd";
import { StarOutlined, TagsOutlined, FundOutlined, SafetyCertificateOutlined, BookOutlined } from "@ant-design/icons";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { PlaceholderPage } from "@/shared/ui/PlaceholderPage";
import { fetchJournalSummary, summaryCount } from "@/shared/api/journal";
import { fetchTriageBadge, triageHitCount } from "@/shared/api/triage";
import { TagsOverview, TagsPanel, WatchlistPanel } from "@/features/watchlist/components";
import { TriagePanel } from "@/features/triage/components/TriagePanel";
import { JournalPanel } from "@/features/journal/components/JournalPanel";
import "./index.css";

const TAB_KEYS = ["triage", "watchlist", "tags", "journal", "industry"] as const;
type MeTab = (typeof TAB_KEYS)[number];

const TabLabel = ({ icon, text, count, testId, title }: { icon: ReactNode; text: string; count: number | null; testId: string; title: string }) => (
  <span className="me-tab">
    {icon} {text}
    {count !== null && count > 0 && <span className="me-tab__badge num" data-testid={testId} title={`${title} ${count}`}>{count}</span>}
  </span>
);

export default function MePage() {
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();

  const tabParam = searchParams.get("tab");
  const activeTab: MeTab = TAB_KEYS.includes(tabParam as MeTab) ? (tabParam as MeTab) : "triage";
  const tagName = searchParams.get("name") ?? "";

  const summaryQuery = useQuery({ queryKey: ["journal", "summary"], queryFn: fetchJournalSummary, staleTime: 60_000, retry: false });
  const triageBadgeQuery = useQuery({ queryKey: ["triage"], queryFn: fetchTriageBadge, enabled: activeTab !== "triage", staleTime: 30_000, retry: false });

  const onTabChange = (key: string) => {
    const next = new URLSearchParams({ tab: key });
    if (key === "tags" && tagName) next.set("name", tagName);
    navigate(`${location.pathname}?${next.toString()}`);
  };

  return (
    <div>
      <Typography.Title level={4} style={{ marginTop: 0 }}>我的</Typography.Title>
      <Tabs
        activeKey={activeTab}
        onChange={onTabChange}
        items={[
          { key: "triage", label: <TabLabel icon={<SafetyCertificateOutlined />} text="今日体检" count={triageHitCount(triageBadgeQuery.data)} testId="me-tab-badge-triage" title="今日命中" />, children: <TriagePanel /> },
          { key: "watchlist", label: <span><StarOutlined /> 自选</span>, children: <WatchlistPanel /> },
          { key: "tags", label: <span><TagsOutlined /> 标签</span>, children: tagName ? <TagsPanel tagName={tagName} /> : <TagsOverview /> },
          { key: "journal", label: <TabLabel icon={<BookOutlined />} text="决策日志" count={summaryCount(summaryQuery.data, "due")} testId="me-tab-badge-journal" title="待复盘" />, children: <JournalPanel /> },
          { key: "industry", label: <span><FundOutlined /> 我的行业</span>, children: <PlaceholderPage title="我的行业" hint="我的行业（关注行业列表）尚未落地，本页为骨架占位。" /> },
        ]}
      />
    </div>
  );
}
