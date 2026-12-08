import { Empty, Tabs, Typography } from "antd";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { ContentList } from "@/features/content/ContentList";

const TAB_KEYS = ["announcements", "policy", "research", "flash"] as const;
type NewsTab = (typeof TAB_KEYS)[number];
const UNWIRED_TEXT = "该类别尚未接入（Wave 2 Plan 3–4）";

export default function NewsPage() {
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();

  const tabParam = searchParams.get("tab");
  const activeTab: NewsTab = TAB_KEYS.includes(tabParam as NewsTab) ? (tabParam as NewsTab) : "announcements";

  return (
    <div>
      <Typography.Title level={4} style={{ marginTop: 0 }}>资讯 · 带状态、可溯源的内容流</Typography.Title>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 16 }}>
        每条内容都可以顺着标题回到 <strong>原文</strong>（公告存 URL、不存正文，PDF 在交易所侧）。已读 / 忽略按当前用户独立记录，匿名访问时不显示状态按钮。
      </Typography.Paragraph>
      <Tabs
        activeKey={activeTab}
        onChange={(key) => navigate(`${location.pathname}?${new URLSearchParams({ tab: key }).toString()}`)}
        items={[
          { key: "announcements", label: "公告", children: <ContentList contentType="announcement" /> },
          { key: "policy", label: "政策", children: <Empty description={UNWIRED_TEXT} /> },
          { key: "research", label: "研报", children: <ContentList contentType="report" /> },
          { key: "flash", label: "快讯", children: <Empty description={UNWIRED_TEXT} /> },
        ]}
      />
    </div>
  );
}
