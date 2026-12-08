import { StarFilled, StarOutlined } from "@ant-design/icons";
import { Button } from "antd";
import type { MouseEvent } from "react";
import { useWatchlist } from "@/features/watchlist/useWatchlist";

interface Props {
  symbol: string;
  size?: "small" | "middle";
}

/**
 * 自选星标（列表行内复用件）。
 *
 * 写操作**不在这里**实现一遍：`useWatchlist` 已经是自选写面的唯一入口
 * （登录态走 `shared/api/watchlist` 的 add/remove，未登录走本地持久化），并且
 * 失败路径已按"不撒谎"实现 —— mutation `onError` 只 `message.error`，
 * **不**做乐观改写、也不写本地缓存，`items` 仍以服务端 refetch 为准。
 * 于是"请求失败但星星已经变亮"这种假成功在本组件里不可能发生；
 * 这也正是需求要的"on API error → message.error + 保持原状态"。
 *
 * 图标颜色沿用 `features/market/components/StockTable.tsx` 的金色硬编码
 * （主题令牌里没有 warn 金色，见 theme.css 注释）。
 */
export function WatchButton({ symbol, size = "small" }: Props) {
  const { items, toggle } = useWatchlist();
  const watched = items.includes(symbol);
  const label = watched ? "取消自选" : "加入自选";

  const handleClick = (e: MouseEvent<HTMLElement>) => {
    // 星标通常落在可点行（整行跳详情）里：不拦截冒泡就会"点一次既加自选又跳页"
    e.stopPropagation();
    toggle(symbol);
  };

  return (
    <Button
      type="text"
      size={size}
      className="movers-watch"
      icon={watched ? <StarFilled style={{ color: "#faad14" }} /> : <StarOutlined />}
      aria-label={label}
      aria-pressed={watched}
      title={label}
      onClick={handleClick}
    />
  );
}
