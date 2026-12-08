import { useState, type ReactNode } from "react";
import { Empty, Typography } from "antd";
import { Link } from "react-router-dom";
import type { LadderStock } from "@/shared/api/limitUp";
import { fmtYi } from "./format";
import "./marketCommon.css";

interface Props {
  echelons: Array<{ streak: number; label: string; stocks: LadderStock[] }>;
  degraded?: boolean;
}

const COLLAPSE_LIMIT = 12;
const heatClass = (streak: number) => `ladder-tier--h${Math.min(Math.max(streak, 1), 4)}`;
const sealComparator = (a: LadderStock, b: LadderStock) =>
  !a.sealTime && !b.sealTime ? 0 : !a.sealTime ? 1 : !b.sealTime ? -1 : a.sealTime.localeCompare(b.sealTime);

function StockItem({ s }: { s: LadderStock }) {
  const badges: ReactNode[] = [
    s.boardsInWindow !== s.streak && <span key="nb" className="ladder-badge">{s.daysSpan}天{s.boardsInWindow}板</span>,
    s.missingDays > 0 && <span key="miss" className="ladder-badge ladder-badge--warn">缺少 {s.missingDays} 个交易日</span>,
    s.breakCount != null && s.breakCount > 0 && <span key="brk" className="ladder-badge ladder-badge--warn">炸板 {s.breakCount} 次</span>,
    s.sealFund != null && <span key="fund" className="ladder-badge">封单 {fmtYi(s.sealFund)}</span>,
  ].filter(Boolean);
  return (
    <li>
      <Link className="ladder-stock" to={`/company/${s.symbol}`}>
        <span className="ladder-stock__row">
          <span className="ladder-stock__name">{s.name}</span>
          <span className="ladder-stock__seal num">封板 {s.sealTime ?? "--"}</span>
        </span>
        {badges.length > 0 ? <span className="ladder-stock__badges">{badges}</span> : null}
      </Link>
    </li>
  );
}

export function LimitUpLadder({ echelons, degraded = false }: Props) {
  const [expanded, setExpanded] = useState<ReadonlySet<number>>(new Set());

  if (degraded) {
    return (
      <div className="sentiment-ladder">
        <Typography.Text type="secondary" style={{ display: "block", padding: "24px 0", textAlign: "center" }}>
          数据不完整，暂不展示梯队
        </Typography.Text>
      </div>
    );
  }
  if (!echelons.length) {
    return (
      <div className="sentiment-ladder">
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="当日无连板梯队" />
      </div>
    );
  }

  const tiers = [...echelons].sort((a, b) => b.streak - a.streak);
  const maxCount = Math.max(...tiers.map((t) => t.stocks.length), 1);
  const topStreak = tiers[0]?.streak ?? 0;
  const countWhere = (pred: (s: number) => boolean) => tiers.filter((t) => pred(t.streak)).reduce((s, t) => s + t.stocks.length, 0);
  const toggle = (streak: number) =>
    setExpanded((prev) => { const next = new Set(prev); next.has(streak) ? next.delete(streak) : next.add(streak); return next; });

  return (
    <div className="sentiment-ladder">
      <div className="ladder-summary">
        <span className="ladder-pill ladder-pill--accent num">空间板 {topStreak} 板</span>
        <span className="ladder-pill num">连板 {countWhere((s) => s >= 2)} 家</span>
        <span className="ladder-pill num">首板 {countWhere((s) => s === 1)} 家</span>
      </div>
      <div className="ladder">
        {tiers.map((e) => {
          const sorted = [...e.stocks].sort(sealComparator);
          const collapsed = !expanded.has(e.streak) && sorted.length > COLLAPSE_LIMIT;
          const shown = collapsed ? sorted.slice(0, COLLAPSE_LIMIT) : sorted;
          return (
            <article key={e.streak} className={`ladder-tier ${heatClass(e.streak)}`}>
              <header className="ladder-tier__head">
                <span className="ladder-tier__name">{e.label}</span>
                <span className="ladder-tier__count num">{sorted.length} 家</span>
              </header>
              <div className="ladder-tier__bar" aria-hidden>
                <span style={{ width: `${maxCount ? (sorted.length / maxCount) * 100 : 0}%` }} />
              </div>
              <ul className="ladder-tier__list">{shown.map((s) => <StockItem key={s.symbol} s={s} />)}</ul>
              {sorted.length > COLLAPSE_LIMIT ? (
                <button type="button" className="ladder-tier__toggle" onClick={() => toggle(e.streak)}>
                  {collapsed ? `展开全部 ${sorted.length} 家` : "收起"}
                </button>
              ) : null}
            </article>
          );
        })}
      </div>
    </div>
  );
}
