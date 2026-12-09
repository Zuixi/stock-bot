import { useMemo, useState } from "react";
import { Button } from "antd";
import { BookOutlined, StarFilled, StarOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import type { SignalAction, StrategyEvaluateResponse, StrategyHoldingSignal } from "@/shared/api/strategy";
import { fmtFixed } from "@/shared/ui";

export interface StrategySignalsTabProps {
  evaluateData?: StrategyEvaluateResponse;
  loading: boolean;
  onSelectSignal: (signal: StrategyHoldingSignal) => void;
  onAddWatchlist: (symbol: string) => void;
  addedSymbols: ReadonlySet<string>;
  addingSymbol: string | null;
}

type SignalFilter = "all" | "buy" | "sell";

const ACTION_DISPLAY: Record<SignalAction, { label: string; tone: "buy" | "sell" | "hold" }> = {
  buy: { label: "买入", tone: "buy" },
  add: { label: "加仓", tone: "buy" },
  hold: { label: "持有", tone: "hold" },
  trim: { label: "减仓", tone: "sell" },
  exit: { label: "清仓", tone: "sell" },
};

const REGIME_DISPLAY: Record<string, { label: string; dotClass: string }> = {
  cold: { label: "冰点", dotClass: "strategy-regime-dot--cold" },
  warming: { label: "修复", dotClass: "strategy-regime-dot--warming" },
  neutral: { label: "中性", dotClass: "strategy-regime-dot--neutral" },
  hot: { label: "亢奋", dotClass: "strategy-regime-dot--hot" },
  cooling: { label: "退潮", dotClass: "strategy-regime-dot--cooling" },
  冰点: { label: "冰点", dotClass: "strategy-regime-dot--cold" },
  修复: { label: "修复", dotClass: "strategy-regime-dot--warming" },
  中性: { label: "中性", dotClass: "strategy-regime-dot--neutral" },
  亢奋: { label: "亢奋", dotClass: "strategy-regime-dot--hot" },
  退潮: { label: "退潮", dotClass: "strategy-regime-dot--cooling" },
};

export function StrategySignalsTab({
  evaluateData,
  loading,
  onSelectSignal,
  onAddWatchlist,
  addedSymbols,
  addingSymbol,
}: StrategySignalsTabProps) {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<SignalFilter>("all");

  const signals = evaluateData?.signals ?? [];

  const counts = useMemo(() => {
    let buy = 0;
    let sell = 0;
    for (const s of signals) {
      if (s.action === "buy" || s.action === "add") buy += 1;
      else if (s.action === "trim" || s.action === "exit") sell += 1;
    }
    return { all: signals.length, buy, sell };
  }, [signals]);

  const filteredSignals = useMemo(() => {
    if (filter === "buy") return signals.filter((s) => s.action === "buy" || s.action === "add");
    if (filter === "sell") return signals.filter((s) => s.action === "trim" || s.action === "exit");
    return signals;
  }, [signals, filter]);

  const regime = evaluateData?.regime;
  const regimeMeta = regime ? (REGIME_DISPLAY[regime.state] ?? { label: regime.state || "中性", dotClass: "strategy-regime-dot--neutral" }) : null;
  const allocatedPct = regime?.allocated_pos_pct ?? 0;
  const maxPosPct = regime?.recommended_max_pos_pct ?? 0;
  const budgetFillPct = Math.max(0, Math.min(100, allocatedPct));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Single-line market regime & position budget bar */}
      <div className="strategy-regime-bar">
        <div className="strategy-regime-state">
          <span className={`strategy-regime-dot ${regimeMeta?.dotClass ?? "strategy-regime-dot--neutral"}`} />
          <span>{`市场状态：${regime?.available === false ? "数据待更新" : (regimeMeta?.label ?? "--")}`}</span>
          {regime?.duration_days != null && (
            <span className="num" style={{ fontWeight: 400, color: "var(--text-secondary)" }}>
              {`· 持续 ${regime.duration_days} 天`}
            </span>
          )}
        </div>

        <div className="strategy-kv">
          <span>建议仓位上限</span>
          <span className="strategy-kv__val num">
            {regime ? fmtFixed(maxPosPct, 1, "%") : "--"}
          </span>
        </div>

        <div className="strategy-budget">
          <span style={{ color: "var(--text-secondary)" }}>已分配仓位</span>
          <div className="strategy-budget__track" aria-label="已分配仓位比例">
            <div className="strategy-budget__fill" style={{ width: `${budgetFillPct}%` }} />
          </div>
          <span className="strategy-kv__val num">
            {regime ? fmtFixed(allocatedPct, 1, "%") : "--"}
          </span>
        </div>

        <div className="strategy-kv">
          <span>现金缓冲</span>
          <span className="strategy-kv__val num">
            {evaluateData ? fmtFixed(evaluateData.cash_buffer_pct, 1, "%") : "--"}
          </span>
        </div>
      </div>

      {/* Filter bar */}
      <div className="strategy-filter-bar">
        <div className="strategy-filter-pills" role="group" aria-label="调仓动作筛选">
          {(
            [
              { key: "all", label: "全部", count: counts.all },
              { key: "buy", label: "买入", count: counts.buy },
              { key: "sell", label: "卖出或减仓", count: counts.sell },
            ] as const
          ).map((item) => (
            <button
              key={item.key}
              type="button"
              className={`strategy-filter-pill ${filter === item.key ? "strategy-filter-pill--active" : ""}`}
              onClick={() => setFilter(item.key)}
            >
              <span>{item.label}</span>
              <span className="num" style={{ marginLeft: 6 }}>
                {item.count}
              </span>
            </button>
          ))}
        </div>

        <span className="strategy-section-hint">
          {(evaluateData?.watchlist_compared_count ?? 0) > 0
            ? `已对照自选 ${evaluateData?.watchlist_compared_count} 只 · 预警 ${evaluateData?.exit_warning_count ?? 0} 条 · 点击行查看证据链`
            : "点击任意信号行查看四维评分与失效条件"}
        </span>
      </div>

      {/* Airy signal table */}
      <div className="strategy-table-wrap">
        <table className="strategy-table" data-testid="strategy-signals-table">
          <thead>
            <tr>
              <th>动作</th>
              <th>标的</th>
              <th className="is-num">建议仓位</th>
              <th>核心触发原因</th>
              <th className="is-num">操作</th>
            </tr>
          </thead>
          <tbody>
            {filteredSignals.length === 0 ? (
              <tr>
                <td
                  colSpan={5}
                  style={{ textAlign: "center", color: "var(--text-secondary)", padding: "28px 14px" }}
                >
                  {loading ? "正在生成今日调仓信号…" : "当前筛选下暂无调仓信号"}
                </td>
              </tr>
            ) : (
              filteredSignals.map((sig) => {
                const actionInfo = ACTION_DISPLAY[sig.action];
                const isAdded = addedSymbols.has(sig.symbol);
                const isAdding = addingSymbol === sig.symbol;

                return (
                  <tr key={sig.symbol} onClick={() => onSelectSignal(sig)}>
                    <td>
                      <span className={`strategy-action-tag strategy-action-tag--${actionInfo.tone}`}>
                        {actionInfo.label}
                      </span>
                    </td>
                    <td>
                      <div className="strategy-stock-cell">
                        <span className="strategy-stock-cell__name">{sig.name}</span>
                        <span className="strategy-stock-cell__sub">
                          <span className="num">{sig.ts_code || sig.symbol}</span>
                          {sig.sw_l1 ? ` · ${sig.sw_l1}` : ""}
                        </span>
                      </div>
                    </td>
                    <td className="is-num">
                      <div className="strategy-stock-cell" style={{ alignItems: "flex-end" }}>
                        <span className="num" style={{ fontWeight: 600 }}>
                          {fmtFixed(sig.target_weight_pct, 1, "%")}
                        </span>
                        <span className="strategy-stock-cell__sub">{`置信度 ${sig.confidence}`}</span>
                      </div>
                    </td>
                    <td style={{ maxWidth: 440 }}>{sig.reason}</td>
                    <td className="is-num">
                      <div className="strategy-row-actions">
                        <Button
                          size="small"
                          type="text"
                          icon={isAdded ? <StarFilled /> : <StarOutlined />}
                          loading={isAdding}
                          disabled={isAdded}
                          onClick={(e) => {
                            e.stopPropagation();
                            onAddWatchlist(sig.symbol);
                          }}
                        >
                          {isAdded ? "已加自选" : "+ 自选"}
                        </Button>
                        <Button
                          size="small"
                          type="text"
                          icon={<BookOutlined />}
                          onClick={(e) => {
                            e.stopPropagation();
                            navigate(
                              `/me?tab=journal&symbol=${encodeURIComponent(sig.symbol)}&from=strategy`
                            );
                          }}
                        >
                          记一笔
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
