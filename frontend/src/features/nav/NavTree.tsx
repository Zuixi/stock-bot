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

export function matchActiveKey(nodes: NavNode[], pathname: string, search = ""): string | undefined {
  const full = `${pathname}${search}`;
  const currentParams = new URLSearchParams(search);
  let best: { key: string; score: number } | undefined;
  const walk = (list: NavNode[]) => {
    for (const node of list) {
      if (node.path) {
        const qIdx = node.path.indexOf("?");
        if (qIdx >= 0) {
          const nodePath = node.path.slice(0, qIdx);
          const nodeParams = new URLSearchParams(node.path.slice(qIdx + 1));
          const allMatch =
            pathname === nodePath &&
            Array.from(nodeParams.entries()).every(([k, v]) => currentParams.get(k) === v);
          if (full === node.path || allMatch) {
            const score = node.path.length + (full === node.path ? 1200 : 1000);
            if (!best || score > best.score) best = { key: node.key, score };
          }
        } else if (pathname === node.path || pathname.startsWith(`${node.path}/`)) {
          const score = node.path.length + (pathname === node.path && !search ? 500 : 0);
          if (!best || score > best.score) best = { key: node.key, score };
        }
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
      <span
        data-nav-label={node.title}
        style={node.meta ? { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 } : undefined}
      >
        <span>
          {node.title}
          {node.badge && <CountBadge badge={node.badge} />}
        </span>
        {node.meta && (
          <span className="num" style={{ fontSize: 11, color: "var(--text-secondary)", fontWeight: 500 }}>
            {node.meta}
          </span>
        )}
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
  const { pathname, search } = useLocation();
  const items = useMemo(
    () => toMenuItems(nodes, (n) => n.path && navigate(n.path), navigateOnLeafClick),
    [nodes, navigate, navigateOnLeafClick]
  );
  const selectedKey = useMemo(() => matchActiveKey(nodes, pathname, search), [nodes, pathname, search]);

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
