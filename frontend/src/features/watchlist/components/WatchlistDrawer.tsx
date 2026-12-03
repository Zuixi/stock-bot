import { Drawer, Space } from "antd";
import { Link } from "react-router-dom";
import { WatchlistTable } from "./WatchlistTable";

/**
 * 顶栏「★自选」抽屉：在不离开当前页面的前提下扫一眼自选。
 *
 * 兑现 IA §3「顶栏全局工具」的规划（自选是**全局工具**，不是某个模块的页内面板），
 * 设计出处 `docs/design/market-module-tree-and-watchlist-page.md` §3.1。
 *
 * 为什么直接整块复用 `WatchlistTable` 而不是再写一份：它是**自足组件**（自带行情 `useQuery`、
 * 移除按钮、行点击跳 `/company/:symbol`、取不到行情的行仍保留）。复制一份必然漂移。
 *
 * 未登录也能看：自选清单存在 `useWatchlist`（Zustand 本地持久化）里，与登录态无关——
 * 本抽屉**不改动这份存储语义**，只是给它一个随手的入口。
 */
export function WatchlistDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Drawer
      title="我的自选"
      placement="right"
      width={380}
      open={open}
      onClose={onClose}
      /* `data-testid` 由 rc-drawer 的 `pickAttrs({ data: true })` 落到抽屉面板容器上，
         E2E/用例以它定位"抽屉是否打开"（而不是靠文案）。 */
      data-testid="watchlist-drawer"
    >
      <WatchlistTable />
      {/* 抽屉只做"扫一眼"，深活用真 `<Link>` 引导去专页（不是 `onClick` + navigate）：
          `<a>` 可键盘聚焦、可中键新开标签页，满足可达性要求。 */}
      <Space style={{ marginTop: 16, width: "100%", justifyContent: "space-between" }}>
        <Link to="/watchlist">进入自选页 ›</Link>
        <Link to="/me?tab=triage">今日体检 ›</Link>
      </Space>
    </Drawer>
  );
}
