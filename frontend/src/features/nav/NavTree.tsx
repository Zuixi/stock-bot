import { Menu } from "antd";
import type { MenuProps } from "antd";
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { CountBadge } from "./CountBadge";
import type { NavNode } from "./types";
import "./NavTree.css";

type NavTreeNode = NonNullable<MenuProps["items"]>[number];

const HOVER_INTENT_MS = 120;

export interface NavTreeProps {
  nodes: NavNode[];
  mode?: "horizontal" | "inline";
  defaultOpenKeys?: string[];
  inlineCollapsed?: boolean;
  navigateOnLeafClick?: boolean;
  onItemHover?: (node: NavNode) => void;
  className?: string;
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

interface HoverHandlers {
  enter: (node: NavNode) => void;
  leave: () => void;
}

function toMenuItems(
  nodes: NavNode[],
  onLeafClick: (n: NavNode) => void,
  navigateOnLeafClick: boolean,
  isInline: boolean,
  hover?: HoverHandlers
): NavTreeNode[] {
  return nodes.map((node) => {
    const label = isInline ? (
      <span
        data-nav-label={node.title}
        className={node.meta ? "nav-tree__label nav-tree__label--with-meta" : "nav-tree__label"}
      >
        <span className="nav-tree__title">
          {node.title}
          {node.badge && <CountBadge badge={node.badge} />}
        </span>
        {node.meta && (
          <span className="num nav-tree__meta">
            {node.meta}
          </span>
        )}
      </span>
    ) : (
      <span data-nav-label={node.title}>
        {node.title}
        {node.badge && <CountBadge badge={node.badge} />}
      </span>
    );
    const hoverProps = hover
      ? { onMouseEnter: () => hover.enter(node), onMouseLeave: hover.leave }
      : {};
    const plainTitle = isInline
      ? (node.meta ? `${node.title} (${node.meta})` : node.title)
      : undefined;
    if (!node.children?.length) {
      return {
        key: node.key,
        icon: node.icon,
        label,
        title: plainTitle,
        disabled: !node.path,
        onClick: navigateOnLeafClick && node.path ? () => onLeafClick(node) : undefined,
        ...hoverProps,
      };
    }
    return {
      key: node.key,
      icon: node.icon,
      label,
      onClick: node.path ? () => onLeafClick(node) : undefined,
      ...hoverProps,
      children: toMenuItems(node.children, onLeafClick, navigateOnLeafClick, isInline, hover),
    };
  });
}

export const NavTree = memo(function NavTree({
  nodes,
  mode = "horizontal",
  defaultOpenKeys,
  inlineCollapsed = false,
  navigateOnLeafClick = true,
  onItemHover,
  className,
  style,
  "data-testid": dataTestId,
}: NavTreeProps) {
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const isInline = mode === "inline";
  const hoverTimerRef = useRef<number | null>(null);
  const onItemHoverRef = useRef(onItemHover);
  onItemHoverRef.current = onItemHover;
  const hasHover = Boolean(onItemHover);

  // Separate open state for expanded inline mode vs collapsed hover-popup mode.
  // Prevents rc-menu from bursting all defaultOpenKeys open as stacked floating
  // popups when mounting with inlineCollapsed=true.
  const [inlineOpenKeys, setInlineOpenKeys] = useState<string[]>(() => defaultOpenKeys ?? []);
  const [collapsedPopupKeys, setCollapsedPopupKeys] = useState<string[]>([]);
  const defaultOpenSig = defaultOpenKeys?.join("\0") ?? "";
  const prevDefaultOpenSigRef = useRef(defaultOpenSig);

  useEffect(() => {
    if (isInline && inlineCollapsed) {
      setCollapsedPopupKeys([]);
    }
  }, [isInline, inlineCollapsed]);

  useEffect(() => {
    if (!isInline || defaultOpenSig === prevDefaultOpenSigRef.current) return;
    prevDefaultOpenSigRef.current = defaultOpenSig;
    if (!defaultOpenKeys?.length) return;
    setInlineOpenKeys((prev) => {
      const missing = defaultOpenKeys.filter((k) => !prev.includes(k));
      return missing.length ? [...prev, ...missing] : prev;
    });
  }, [isInline, defaultOpenSig, defaultOpenKeys]);

  const handleOpenChange = useCallback(
    (keys: string[]) => {
      if (inlineCollapsed) {
        setCollapsedPopupKeys(keys);
      } else {
        setInlineOpenKeys(keys);
      }
    },
    [inlineCollapsed]
  );

  const clearHoverTimer = useCallback(() => {
    if (hoverTimerRef.current != null) {
      window.clearTimeout(hoverTimerRef.current);
      hoverTimerRef.current = null;
    }
  }, []);

  useEffect(() => clearHoverTimer, [clearHoverTimer]);

  const scheduleHover = useCallback(
    (node: NavNode) => {
      clearHoverTimer();
      if (!onItemHoverRef.current) return;
      hoverTimerRef.current = window.setTimeout(() => {
        hoverTimerRef.current = null;
        onItemHoverRef.current?.(node);
      }, HOVER_INTENT_MS);
    },
    [clearHoverTimer]
  );

  const items = useMemo(
    () =>
      toMenuItems(
        nodes,
        (n) => n.path && navigate(n.path),
        navigateOnLeafClick,
        isInline,
        hasHover ? { enter: scheduleHover, leave: clearHoverTimer } : undefined
      ),
    [nodes, navigate, navigateOnLeafClick, isInline, hasHover, scheduleHover, clearHoverTimer]
  );
  const selectedKey = useMemo(() => matchActiveKey(nodes, pathname, search), [nodes, pathname, search]);

  return (
    <Menu
      mode={mode}
      items={items}
      selectedKeys={selectedKey ? [selectedKey] : []}
      openKeys={isInline ? (inlineCollapsed ? collapsedPopupKeys : inlineOpenKeys) : undefined}
      onOpenChange={isInline ? handleOpenChange : undefined}
      inlineCollapsed={isInline ? inlineCollapsed : undefined}
      className={className}
      style={style}
      data-testid={dataTestId}
    />
  );
});
