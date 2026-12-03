import { Layout } from "antd";
import type { ReactNode } from "react";
import { NavTree } from "./NavTree";
import type { NavNode } from "./types";

const { Sider } = Layout;

/**
 * 模块内左侧折叠树（IA 文档 §5 的第三层之一）。
 *
 * 只做壳：**树的节点全部来自 `nodes` prop**（由各模块的配置下发，如申万行业树、
 * 产业链节点）。
 *
 * 历史：设计整改 Phase 1 曾按 §0-A 裁定 A1 让本组件**兼任一级导航容器**
 * （导航从 Header 移入左侧栏），owner 实测后**否决 A1、要求保持顶栏**，故该用途已回退。
 * 现在它只在**模块配置真的下发了 `nodes`** 时才渲染；当前调用方传的是空数组 ⇒ 整块不渲染
 * （这正是"三层布局只有两层"的既有状态，属待做项，不在本轮范围内）。
 * 与两个滚动条。`primary` 由调用方传入**已渲染好的节点树**——本组件仍不认识任何业务知识
 * （不知道有哪些一级导航，也不知道图标从哪来）。
 */
export interface ModuleSideNavProps {
  /** 模块内二级/三级树的节点；空数组时不渲染这一层（只留 `primary`） */
  nodes: NavNode[];
  /**
   * 一级导航的**已渲染节点树**（`MainLayout` 传进来，外壳带 `data-testid="primary-nav"`）。
   * 以 `ReactNode` 而非节点数组接收：本组件不该关心一级导航的可见性/图标/路由合成逻辑。
   */
  primary?: ReactNode;
  width?: number;
  /** `true` = 折叠成图标栏（`1024–1279` 档），一级导航与二级树都收成图标/浮层 */
  collapsed?: boolean;
  defaultOpenKeys?: string[];
}

export function ModuleSideNav({
  nodes,
  primary,
  width = 240,
  collapsed = false,
  defaultOpenKeys,
}: ModuleSideNavProps) {
  // 一层都没有才整块不渲染；只有一级导航、没有模块树时仍要渲染（否则左栏会消失）
  if (!nodes.length && !primary) return null;
  return (
    <Sider
      width={width}
      collapsedWidth={64}
      collapsed={collapsed}
      collapsible={false}
      theme="light"
      style={{
        borderInlineEnd: "1px solid var(--border)",
        background: "var(--bg-panel)",
        // App-shell（2026-11-18 owner 裁定）：行区已是「视口剩余高」的固定高 flex 容器
        // （见 MainLayout 根注释），这一列默认 align-stretch 即满高，且**不在任何滚动
        // 上下文里** ⇒ 无需 sticky/显式高度/alignSelf——滚动只发生在 main panel（Content）。
        // 菜单超高由自身 `overflowY` 滚动，`overscrollBehavior` 防滚动链穿透到 main panel。
        // （Phase 1 的「sticky 陷阱」注释与同日的 sticky 补丁均被本方案取代。）
        overflowY: "auto",
        overscrollBehavior: "contain",
      }}
    >
      {primary}
      {nodes.length ? (
        <NavTree
          nodes={nodes}
          mode="inline"
          inlineCollapsed={collapsed}
          defaultOpenKeys={defaultOpenKeys}
          style={{ border: "none", background: "transparent" }}
          data-testid="module-side-nav"
        />
      ) : null}
    </Sider>
  );
}
