import type { ReactNode } from "react";
import {
  AimOutlined,
  AlertOutlined,
  ApartmentOutlined,
  AppstoreOutlined,
  AuditOutlined,
  BankOutlined,
  ClusterOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  FileSearchOutlined,
  GlobalOutlined,
  HeatMapOutlined,
  LineChartOutlined,
  NotificationOutlined,
  OrderedListOutlined,
  PieChartOutlined,
  RadarChartOutlined,
  SafetyCertificateOutlined,
  StarOutlined,
  StockOutlined,
  TableOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";
import type { NavNode } from "./types";

const MODULE_NODE_ICONS: Record<string, ReactNode> = {
  // Market
  "market-overview": <LineChartOutlined />,
  "market-industry-tree": <ApartmentOutlined />,
  "market-boards": <AppstoreOutlined />,
  "market-heatmap-leaf": <HeatMapOutlined />,
  "market-rankings-leaf": <OrderedListOutlined />,
  "market-regulatory-leaf": <RadarChartOutlined />,
  "market-global-leaf": <GlobalOutlined />,
  "market-data-sources-leaf": <DatabaseOutlined />,
  // News
  "news-brief": <ThunderboltOutlined />,
  "news-announcements": <NotificationOutlined />,
  "news-policy": <BankOutlined />,
  "news-research": <FileSearchOutlined />,
  "news-market": <StockOutlined />,
  "news-personal": <StarOutlined />,
  // Sentiment
  "sentiment-market": <DashboardOutlined />,
  "sentiment-sector": <ClusterOutlined />,
  "sentiment-stock": <AimOutlined />,
  // Risk
  "risk-overview": <SafetyCertificateOutlined />,
  "risk-positions": <TableOutlined />,
  "risk-portfolio": <PieChartOutlined />,
  "risk-systemic": <AlertOutlined />,
  "risk-rules": <AuditOutlined />,
};

/** Attach first-level AntD icons to a module tree without polluting pure-data route-manifest.ts. */
export function attachModuleIcons(nodes: NavNode[]): NavNode[] {
  return nodes.map((node) => {
    const icon = node.icon ?? MODULE_NODE_ICONS[node.key];
    return icon ? { ...node, icon } : node;
  });
}
