import { Layout, Tooltip } from "antd";
import { MenuFoldOutlined, MenuUnfoldOutlined } from "@ant-design/icons";
import { memo, useMemo, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { NavTree, matchActiveKey } from "./NavTree";
import type { NavNode } from "./types";
import "./ModuleSideNav.css";

export interface ModuleSideNavProps {
  nodes: NavNode[];
  primary?: ReactNode;
  width?: number;
  collapsed?: boolean;
  defaultOpenKeys?: string[];
  onItemHover?: (node: NavNode) => void;
  onToggleCollapse?: () => void;
}

export const ModuleSideNav = memo(function ModuleSideNav({
  nodes,
  primary,
  width = 216,
  collapsed = false,
  defaultOpenKeys,
  onItemHover,
  onToggleCollapse,
}: ModuleSideNavProps) {
  if (!nodes.length && !primary) return null;

  const toggleBtn = onToggleCollapse ? (
    <button
      type="button"
      className="module-side-nav__toggle"
      onClick={onToggleCollapse}
      aria-label={collapsed ? "展开侧栏" : "收起侧栏"}
      aria-expanded={!collapsed}
      data-testid="sidebar-collapse-toggle"
    >
      {collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
      {!collapsed && <span>收起侧栏</span>}
    </button>
  ) : null;

  return (
    <Layout.Sider
      width={width}
      collapsedWidth={64}
      collapsed={collapsed}
      collapsible={false}
      theme="light"
      className="module-side-nav"
    >
      <div className="module-side-nav__body">
        {primary}
        {nodes.length > 0 && (
          <NavTree
            nodes={nodes}
            mode="inline"
            inlineCollapsed={collapsed}
            defaultOpenKeys={defaultOpenKeys}
            onItemHover={onItemHover}
            className="module-side-nav__menu"
            data-testid="module-side-nav"
          />
        )}
      </div>
      {toggleBtn && (
        <div className="module-side-nav__footer">
          {collapsed ? (
            <Tooltip title="展开侧栏" placement="right">
              {toggleBtn}
            </Tooltip>
          ) : (
            toggleBtn
          )}
        </div>
      )}
    </Layout.Sider>
  );
});

function flattenNavLeaves(nodes: NavNode[]): NavNode[] {
  const leaves: NavNode[] = [];
  const walk = (list: NavNode[]) => {
    for (const node of list) {
      if (node.children?.length) {
        walk(node.children);
      } else if (node.path) {
        leaves.push(node);
      }
    }
  };
  walk(nodes);
  return leaves;
}

export const ModuleMobileBar = memo(function ModuleMobileBar({ nodes }: { nodes: NavNode[] }) {
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const leaves = useMemo(() => flattenNavLeaves(nodes), [nodes]);
  const activeKey = useMemo(() => matchActiveKey(nodes, pathname, search), [nodes, pathname, search]);

  if (!leaves.length) return null;

  return (
    <nav className="module-mobile-nav" aria-label="模块导航" data-testid="module-mobile-nav">
      {leaves.map((leaf) => {
        const isActive = leaf.key === activeKey;
        return (
          <button
            key={leaf.key}
            type="button"
            className={`module-mobile-nav__chip${isActive ? " module-mobile-nav__chip--active" : ""}`}
            aria-current={isActive ? "page" : undefined}
            onClick={() => leaf.path && navigate(leaf.path)}
          >
            {leaf.icon}
            <span>{leaf.title}</span>
          </button>
        );
      })}
    </nav>
  );
});
