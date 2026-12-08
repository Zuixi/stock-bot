import { useQuery } from "@tanstack/react-query";
import { Alert, Empty, Spin } from "antd";
import { Link } from "react-router-dom";
import { useAuthStore } from "@/features/auth";
import { ApiError } from "@/shared/api/client";
import {
  fetchWatchlistMarketStatus,
  WATCH_CHANGE_LABEL,
  WATCH_STATUS_LABEL,
  type WatchMarketItem,
} from "@/shared/api/watchlistMarket";
import { formatCnDate } from "@/shared/ui/date";
import { NumberText } from "@/shared/ui/NumberText";
import "./WatchlistPanel.css";

/**
 * 我的关注 × 今日涨停态。
 *
 * 排序：**后端已经排好**（异动优先、再按情绪强度），这里原样渲染。
 * 前端再排一次会得到两份互相漂移的"优先级"定义——同一只票在两个面板里位置不同，
 * 谁也说不清哪份是对的。
 */

/** episode 回看窗口：20 个交易日足够覆盖"首板 → 断板"的完整一轮。 */
const WINDOW_DAYS = 20;

/** 缺数据的统一占位（缺失 ≠ 0：封单占比与封板时间可能上游真没给）。 */
const MISSING_SEAL = "待增强";
const MISSING_EPISODE = "无在途轮次";

/** 封板时间只到分钟（后端 `seal_time` 是 `HH:MM:SS`）。 */
function fmtSealTime(value: string | null): string {
  if (!value) return MISSING_SEAL;
  return value.length >= 5 ? value.slice(0, 5) : value;
}

/** 封单占比：比值 → 一位小数百分比；缺失返回占位（**绝不** 0.0%）。走 `NumberText`。 */
function SealRatio({ value }: { value: number | null }) {
  if (value === null) return <>{MISSING_SEAL}</>;
  return (
    <>
      <NumberText value={value * 100} precision={1} />%
    </>
  );
}

/** 轮次摘要：首板日 · 第 N 日 · 年龄 M 日；无在途轮次时显式说明。 */
function fmtEpisode(item: WatchMarketItem): string {
  const ep = item.episode;
  if (!ep) return MISSING_EPISODE;
  return `${formatCnDate(ep.startDate)} · 第 ${ep.days} 日 · 年龄 ${ep.age} 日`;
}

function Row({ item }: { item: WatchMarketItem }) {
  const changed = item.changed;
  return (
    <li className={`wlm-row${changed ? " wlm-row--changed" : ""}`}>
      <span className="wlm-row__identity">
        <span className="wlm-row__name">{item.name}</span>
        <span className="wlm-row__symbol num">{item.symbol}</span>
      </span>

      <span className={`wlm-badge wlm-badge--${item.status}`}>
        {WATCH_STATUS_LABEL[item.status]}
        {item.streak > 0 ? <span className="num"> {item.streak} 板</span> : null}
      </span>

      {changed ? (
        <span
          className={`wlm-badge wlm-badge--change-${changed}`}
          data-testid="watch-changed-badge"
        >
          {WATCH_CHANGE_LABEL[changed]}
        </span>
      ) : null}

      <span className="wlm-row__field">
        <span className="wlm-row__label">封板</span>
        <span className={item.sealTime ? "num" : "wlm-row__missing"}>
          {fmtSealTime(item.sealTime)}
        </span>
      </span>

      <span className="wlm-row__field">
        <span className="wlm-row__label">封单</span>
        <span className={item.sealRatio === null ? "wlm-row__missing" : "num"}>
          <SealRatio value={item.sealRatio} />
        </span>
      </span>

      <span className={`wlm-row__field wlm-row__episode${item.episode ? "" : " wlm-row__missing"}`}>
        <span className="wlm-row__label">轮次</span>
        <span>{fmtEpisode(item)}</span>
      </span>

      <span className="wlm-row__field">
        <span className="wlm-row__label">最后涨停日</span>
        <span className={item.lastLimitUp ? "num" : "wlm-row__missing"}>
          {item.lastLimitUp ? formatCnDate(item.lastLimitUp) : "—"}
        </span>
      </span>
    </li>
  );
}

export function WatchlistPanel() {
  // 只读 store 选择器（不用 useAuth：这个面板可能挂在没有 AuthProvider 的旧页面里）
  const isAuthReady = useAuthStore((s) => s.isAuthReady);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);

  const { data, isLoading, error } = useQuery({
    queryKey: ["watchlists", "market-status", WINDOW_DAYS],
    queryFn: () => fetchWatchlistMarketStatus(WINDOW_DAYS),
    // 30s：盘中要跟手，收盘也不会更贵（后端有缓存，见 watchlist_market_service）
    staleTime: 30_000,
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
    // 未登录不请求：该端点要鉴权，401 只会把全局 auth:unauthorized 事件打出来
    enabled: isAuthReady && isAuthenticated,
  });

  const unauthorized = error instanceof ApiError && error.status === 401;
  const needsLogin = unauthorized || (isAuthReady && !isAuthenticated);
  const changedCount = data?.changedCount ?? 0;
  const items = data?.items ?? [];

  return (
    <section className="wlm" data-testid="watchlist-panel">
      <header className="wlm__head">
        <h3 className="wlm__title">我的关注</h3>
        {changedCount > 0 ? (
          <span className="wlm__chip">
            今日异动 <span className="num">{changedCount}</span> 只
          </span>
        ) : null}
      </header>

      {needsLogin ? (
        <div className="wlm__hint">请先登录查看自选</div>
      ) : !isAuthReady || isLoading ? (
        <div className="wlm__state">
          <Spin />
        </div>
      ) : error ? (
        <Alert
          type="error"
          showIcon
          message="自选行情加载失败"
          description={error instanceof Error ? error.message : undefined}
        />
      ) : !data ? null : data.degradedReason === "no_fact_rows" ? (
        <Alert type="warning" showIcon message="今日涨停事实尚未生成" />
      ) : data.degradedReason === "no_watchlist" || items.length === 0 ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={
            <span>
              还没有自选股，先从异动流里点星加入{" "}
              <Link to="/market?tab=sentiment">去短线情绪 ›</Link>
            </span>
          }
        />
      ) : (
        <ul className="wlm__list">
          {items.map((item) => (
            <Row key={item.symbol} item={item} />
          ))}
        </ul>
      )}
    </section>
  );
}
