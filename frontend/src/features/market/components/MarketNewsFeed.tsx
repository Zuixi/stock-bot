import { Tabs } from "antd";
import { Link } from "react-router-dom";
import { AnnouncementFeed } from "./dataFace/AnnouncementFeed";
import "./marketCommon.css";

const TABS = [
  { key: "report", label: "财报公告", category: "report" },
  { key: "event", label: "重大事项", category: "event" },
] as const;

export function MarketNewsFeed() {
  return (
    <div className="market-news-feed">
      <Tabs
        defaultActiveKey="report" destroyInactiveTabPane
        items={TABS.map((t) => ({
          key: t.key, label: t.label,
          children: <AnnouncementFeed category={t.category} fetchLimit={60} maxRows={10} timeMode="relative" />,
        }))}
      />
      <div className="market-news-feed__foot"><Link to="/market">查看全部 ›</Link></div>
    </div>
  );
}
