import { useMemo, useState } from "react";
import { Switch, Tag, Typography } from "antd";
import { useNavigate } from "react-router-dom";
import type { SectorLimitUp, SectorLimitUpItem } from "@/shared/api/limitUp";
import "./marketCommon.css";

const ALL = "all";
const COLLAPSE_LIMIT = 10;
const heatClass = (streak: number) => `sw3-row--h${Math.min(Math.max(streak, 1), 4)}`;
const rowKey = (i: SectorLimitUpItem) => i.l3Code ?? i.boardName ?? i.leaderSymbol;
const rowLabel = (i: SectorLimitUpItem) => i.l3Name ?? i.boardName ?? null;
const centerStyle = { display: "block", padding: "24px 0", textAlign: "center" as const };

export function SwL3LimitUpBoard({ data, degraded = false }: { data: SectorLimitUp | null | undefined; degraded?: boolean }) {
  const navigate = useNavigate();
  const [l1, setL1] = useState(ALL);
  const [lianzOnly, setLianzOnly] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const items = data?.items ?? [];
  const isEastmoney = data?.source === "eastmoney_intraday";

  const l1Options = useMemo(() => {
    const seen = new Map<string, { name: string; count: number }>();
    for (const item of items) {
      if (!item.l1Code) continue;
      const prev = seen.get(item.l1Code);
      if (prev) prev.count += 1;
      else seen.set(item.l1Code, { name: item.l1Name ?? item.l1Code, count: 1 });
    }
    return [...seen.entries()].sort((a, b) => b[1].count - a[1].count || a[0].localeCompare(b[0]));
  }, [items]);

  const rows = useMemo(
    () => items
      .filter((i) => (l1 === ALL || i.l1Code === l1) && (!lianzOnly || i.maxStreak >= 2))
      .sort((a, b) => b.maxStreak - a.maxStreak || b.ztCount - a.ztCount || rowKey(a).localeCompare(rowKey(b))),
    [items, l1, lianzOnly],
  );

  if (degraded) {
    return (
      <div className="sector-limit-up">
        <Typography.Text type="secondary" style={centerStyle}>数据不完整，暂不展示板块板高</Typography.Text>
      </div>
    );
  }

  const maxZt = Math.max(...rows.map((r) => r.ztCount), 1);
  const collapsed = !expanded && rows.length > COLLAPSE_LIMIT;
  const shown = collapsed ? rows.slice(0, COLLAPSE_LIMIT) : rows;

  return (
    <div className="sector-limit-up">
      <div className="sw3-filter">
        <div className="sw3-filter__tags">
          <Tag.CheckableTag className="sw3-tag" checked={l1 === ALL} onChange={() => setL1(ALL)}>
            全部 <span className="sw3-tag__count num">{items.length}</span>
          </Tag.CheckableTag>
          {l1Options.map(([code, { name, count }]) => (
            <Tag.CheckableTag key={code} className="sw3-tag" checked={l1 === code} onChange={() => setL1(l1 === code ? ALL : code)}>
              {name} <span className="sw3-tag__count num">{count}</span>
            </Tag.CheckableTag>
          ))}
        </div>
        <label className="sw3-lianz-toggle">
          <Switch size="small" checked={lianzOnly} onChange={setLianzOnly} />
          仅看 ≥2 板
        </label>
      </div>
      <div className="sw3-head" aria-hidden>
        <span>{isEastmoney ? "板块名" : "细分行业"}</span>
        <span>最高板</span>
        <span>龙头</span>
        <span className="sw3-head__right">涨停家数</span>
      </div>
      {rows.length === 0 ? (
        <Typography.Text type="secondary" style={centerStyle}>
          {lianzOnly ? "当前筛选下无连板板块" : isEastmoney ? "盘中暂无板块映射数据" : "无申万三级涨停数据"}
        </Typography.Text>
      ) : (
        <ul className="sw3-list">
          {shown.map((r) => (
            <li key={rowKey(r)}>
              <div
                className={`sw3-row ${heatClass(r.maxStreak)}`}
                onClick={() => navigate(`/company/${r.leaderSymbol}`)}
                title={`${rowLabel(r) ?? "--"} · 龙头 ${r.leaderName ?? "--"} → 个股页`}
              >
                <span className="sw3-row__names">
                  <span className="sw3-row__l3">{rowLabel(r) ?? "--"}</span>
                  {r.l1Name && l1 === ALL ? <span className="sw3-row__l1">{r.l1Name}</span> : null}
                </span>
                <span className="sw3-row__streak num">
                  <span className="sw3-cells" aria-hidden>
                    {[1, 2, 3, 4].map((n) => <i key={n} className={n <= r.maxStreak ? "sw3-cells__on" : undefined} />)}
                  </span>
                  {r.maxStreak}板
                </span>
                <span className="sw3-row__leader">{r.leaderName ?? "--"}</span>
                <span className="sw3-row__zt num">
                  <span className="sw3-row__zt-bar" aria-hidden><span style={{ width: `${(r.ztCount / maxZt) * 100}%` }} /></span>
                  {r.ztCount}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
      {rows.length > COLLAPSE_LIMIT ? (
        <button type="button" className="sw3-toggle" onClick={() => setExpanded(!expanded)}>
          {collapsed ? `展开全部 ${rows.length} 个行业` : "收起"}
        </button>
      ) : null}
    </div>
  );
}
