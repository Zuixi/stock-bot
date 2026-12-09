import { Layout } from "antd";
import type { ReactNode } from "react";
import { NavTree } from "./NavTree";
import type { NavNode } from "./types";

export interface ModuleSideNavProps {
  nodes: NavNode[];
  primary?: ReactNode;
  width?: number;
  collapsed?: boolean;
  defaultOpenKeys?: string[];
  onItemHover?: (node: NavNode) => void;
}

export function ModuleSideNav({ nodes, primary, width = 240, collapsed = false, defaultOpenKeys, onItemHover }: ModuleSideNavProps) {
  if (!nodes.length && !primary) return null;
  return (
    <Layout.Sider
      width={width}
      collapsedWidth={64}
      collapsed={collapsed}
      collapsible={false}
      theme="light"
      style={{
        borderInlineEnd: "1px solid var(--border)",
        background: "var(--bg-panel)",
        overflowY: "auto",
        overscrollBehavior: "contain",
      }}
    >
      {primary}
      {nodes.length > 0 && (
        <NavTree
          nodes={nodes}
          mode="inline"
          inlineCollapsed={collapsed}
          defaultOpenKeys={defaultOpenKeys}
          onItemHover={onItemHover}
          style={{ border: "none", background: "transparent" }}
          data-testid="module-side-nav"
        />
      )}
    </Layout.Sider>
  );
}
