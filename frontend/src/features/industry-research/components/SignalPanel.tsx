import { Timeline, Tooltip } from "antd";
import type { Signal } from "@/shared/api/industryResearch";
import { buildSignalHistoryRows, type SignalChange, type SignalHistoryRow } from "./signalHistoryDiff";
import "./SignalPanel.css";

const SIGNAL_META: Record<string, { color: string; desc: string }> = {
  买入: { color: "#ef4444", desc: "右侧趋势确认，做多" },
  卖出: { color: "#22c55e", desc: "过热/见顶，兑现收益" },
  关注: { color: "#faad14", desc: "左侧布局窗口临近，建仓观察" },
  空仓: { color: "#8c8c8c", desc: "防守等待，回避亏损期" },
};
const metaOf = (type: string) => SIGNAL_META[type] ?? { color: "#8c8c8c", desc: "" };

function ChangeLine({ change }: { change: SignalChange }) {
  if (change.kind === "value") {
    return (
      <div className="signal-change" data-change-kind="value">
        <span className="signal-change__from">{change.from}</span>
        <span className="signal-change__arrow">→</span>
        <span className="signal-change__to">{change.text}</span>
      </div>
    );
  }
  return (
    <div className="signal-change" data-change-kind="changed">
      <span className="signal-change__new" aria-label="新增判据">＋</span>
      {change.text}
    </div>
  );
}

function RowBody({ row, index }: { row: SignalHistoryRow; index: number }) {
  if (row.kind === "collapsed") {
    return (
      <div className="signal-history__collapsed" data-testid={`signal-history-collapsed-${index}`} data-collapsed-count={row.entries}>
        连续 {row.entries} 条无变化
        {row.effectiveDate !== row.untilDate && <span className="signal-history__range"> （{row.effectiveDate} ~ {row.untilDate}）</span>}
      </div>
    );
  }
  if (!row.changes.length) return <div className="signal-history__nochange">与上一条无变化</div>;
  return (
    <div className="signal-history__changes" data-testid={`signal-history-changes-${index}`}>
      {row.changes.map((c, i) => <ChangeLine key={`${c.kind}-${i}-${c.text}`} change={c} />)}
    </div>
  );
}

export function SignalPanel({ current, history }: { current: Signal; history: Signal[] }) {
  const meta = metaOf(current.signalType);
  const rows = buildSignalHistoryRows(history.slice(0, 6));
  const firstFull = history[0]?.reason ?? "";

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: 14, marginTop: 12, background: "linear-gradient(135deg,#fffbeb,#fffdf4)", border: "1px solid #ffe58f", borderRadius: 10, padding: "12px 16px" }}>
        <span style={{ width: 12, height: 12, borderRadius: "50%", background: meta.color, boxShadow: `0 0 0 4px ${meta.color}2e` }} />
        <span style={{ fontSize: 12.5, color: "#4e5969" }}>当前信号</span>
        <span style={{ fontWeight: 700, fontSize: 22, lineHeight: 1, color: meta.color }}>{current.signalType}</span>
        <span style={{ fontSize: 12, color: "#86909c" }}>{current.effectiveDate} 生效</span>
        <Tooltip title={meta.desc}>
          <span style={{ marginLeft: "auto", fontSize: 12, color: "#86909c", cursor: "help" }}>信号说明 ⓘ</span>
        </Tooltip>
      </div>
      {current.reason && <div style={{ marginTop: 8, fontSize: 12, color: "#86909c", lineHeight: 1.7 }}>{current.reason}</div>}
      <Timeline
        style={{ marginTop: 16, marginBottom: 0 }}
        items={rows.map((row, index) => {
          const m = metaOf(row.signalType);
          return {
            color: row.kind === "collapsed" ? "#d9d9d9" : m.color,
            children: (
              <div data-testid={`signal-history-row-${index}`} data-row-kind={row.kind}>
                <div style={{ display: "flex", alignItems: "baseline", gap: 9 }}>
                  <b style={{ fontSize: 14, color: m.color }}>{row.signalType}</b>
                  <span style={{ fontSize: 12, color: "#86909c" }} className="num">{row.effectiveDate}</span>
                </div>
                {index === 0 && firstFull ? (
                  <div className="signal-history__full" data-testid="signal-history-full" style={{ fontSize: 12, color: "#86909c", marginTop: 2, lineHeight: 1.55 }}>
                    {firstFull}
                  </div>
                ) : (
                  <RowBody row={row} index={index} />
                )}
              </div>
            ),
          };
        })}
      />
    </div>
  );
}
