import { Card, Col, Row, Space, Typography } from "antd";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { TagsOverview, WatchlistPanel } from "@/features/watchlist/components";
import { fetchTriageBadge, triageHitCount } from "@/shared/api/triage";

/**
 * `/watchlist`：自选独立工作台页（2026-11-18 从 redirect 升回真页面）。
 *
 * 设计：docs/design/market-module-tree-and-watchlist-page.md §3.4——自选两级 surface 的
 * 「完整工作台」层；随手 peek 层是顶栏★自选抽屉（`MainLayout`）。`/me?tab=watchlist`
 * **保留**并渲染同一个 `WatchlistPanel`（Ruling 31：已建成能力不删；e2e
 * `userIsolation.spec.ts` 断言的「我的自选（N）」标题继续成立）。
 *
 * 本页只做编排：左 = 自选清单（面板自带「我的自选（N）」标题与清空，页面**不重复**渲染
 * 标题），右 = 「今日体检」入口卡 + 标签速览（`TagsOverview` 原样复用）。
 *
 * 鉴权：路由级 `requiresAuth`（清单条目），与原 redirect 目标 `/me?tab=watchlist` 同姿态。
 */
export default function WatchlistPage() {
  // 与 MePage 的「今日体检」角标同一读面、同一 cache key（两处展示同源，不另造口径）。
  // `fetchTriageBadge` 自带 skipAuth + retry:false——装饰性读面，失败只是不显示数字。
  const triageBadgeQuery = useQuery({
    queryKey: ["triage"],
    queryFn: fetchTriageBadge,
    staleTime: 30_000,
    retry: false,
  });
  const triageHits = triageHitCount(triageBadgeQuery.data);

  return (
    <div data-testid="watchlist-page">
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={16}>
          <WatchlistPanel />
        </Col>
        <Col xs={24} lg={8}>
          <Space direction="vertical" size={16} style={{ width: "100%" }}>
            <Card size="small" title="今日体检" data-testid="watchlist-triage-card">
              <Typography.Text type="secondary">
                {triageHits == null
                  ? "体检数据暂不可得"
                  : triageHits === 0
                    ? "今日无命中，全静默"
                    : `今日命中 ${triageHits} 条待复核`}
              </Typography.Text>
              <div style={{ marginTop: 8 }}>
                <Link to="/me?tab=triage">去体检 ›</Link>
              </div>
            </Card>
            <Card size="small" title="标签分组">
              <TagsOverview />
            </Card>
          </Space>
        </Col>
      </Row>
    </div>
  );
}
