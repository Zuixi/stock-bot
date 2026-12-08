import { Menu } from "antd";
import type { MenuProps } from "antd";
import { useMemo } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { CountBadge } from "./CountBadge";
import type { NavNode } from "./types";

type NavTreeNode = NonNullable<MenuProps["items"]>[number];

export interface NavTreeProps {
  nodes: NavNode[];
  mode?: "horizontal" | "inline";
  defaultOpenKeys?: string[];
  inlineCollapsed?: boolean;
  navigateOnLeafClick?: boolean;
  style?: React.CSSProperties;
  "data-testid"?: string;
}

export function matchActiveKey(nodes: NavNode[], pathname: string): string | undefined {
  let best: { key: string; length: number } | undefined;
  const walk = (list: NavNode[]) => {
    for (const node of list) {
      if (node.path && (pathname === node.path || pathname.startsWith(`${node.path}/`))) {
        if (!best || node.path.length > best.length) best = { key: node.key, length: node.path.length };
      }
      if (node.children?.length) walk(node.children);
    }
  };
  walk(nodes);
  return best?.key;
}

function toMenuItems(nodes: NavNode[], onLeafClick: (n: NavNode) => void, navigateOnLeafClick: boolean): NavTreeNode[] {
  return nodes.map((node) => {
    const label = (
      <span data-nav-label={node.title}>
        {node.title}
        {node.badge && <CountBadge badge={node.badge} />}
      </span>
    );
    if (!node.children?.length) {
      return {
        key: node.key,
        icon: node.icon,
        label,
        disabled: !node.path,
        onClick: navigateOnLeafClick && node.path ? () => onLeafClick(node) : undefined,
      };
    }
    return {
      key: node.key,
      icon: node.icon,
      label,
      onClick: node.path ? () => onLeafClick(node) : undefined,
      children: toMenuItems(node.children, onLeafClick, navigateOnLeafClick),
    };
  });
}

export function NavTree({
  nodes,
  mode = "horizontal",
  defaultOpenKeys,
  inlineCollapsed = false,
  navigateOnLeafClick = true,
  style,
  "data-testid": dataTestId,
}: NavTreeProps) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const items = useMemo(
    () => toMenuItems(nodes, (n) => n.path && navigate(n.path), navigateOnLeafClick),
    [nodes, navigate, navigateOnLeafClick]
  );
  const selectedKey = useMemo(() => matchActiveKey(nodes, pathname), [nodes, pathname]);

  return (
    <Menu
      mode={mode}
      items={items}
      selectedKeys={selectedKey ? [selectedKey] : []}
      defaultOpenKeys={defaultOpenKeys}
      inlineCollapsed={mode === "inline" ? inlineCollapsed : undefined}
      style={style}
      data-testid={dataTestId}
    />
  );
}
