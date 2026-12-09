import { Button, Drawer } from "antd";
import { BookOutlined, LinkOutlined, StarFilled, StarOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import type { SignalAction, StrategyHoldingSignal } from "@/shared/api/strategy";
import { fmtFixed, fmtMultiple, fmtSigned } from "@/shared/ui";

export interface SignalEvidenceDrawerProps {
  signal: StrategyHoldingSignal | null;
  open: boolean;
  onClose: () => void;
  onAddWatchlist: (symbol: string) => void;
  addedSymbols: ReadonlySet<string>;
  addingSymbol: string | null;
}

const ACTION_META: Record<SignalAction, { label: string; tone: "buy" | "sell" | "hold" }> = {
  buy: { label: "买入", tone: "buy" },
  add: { label: "加仓", tone: "buy" },
  hold: { label: "持有", tone: "hold" },
  trim: { label: "减仓", tone: "sell" },
  exit: { label: "清仓", tone: "sell" },
};

export function SignalEvidenceDrawer({
  signal,
  open,
  onClose,
  onAddWatchlist,
  addedSymbols,
  addingSymbol,
}: SignalEvidenceDrawerProps) {
  const navigate = useNavigate();

  const isAdded = signal ? addedSymbols.has(signal.symbol) : false;
  const isAdding = signal ? addingSymbol === signal.symbol : false;
  const actionMeta = signal ? ACTION_META[signal.action] : ACTION_META.hold;
  const changeClass =
    signal?.change_pct == null
      ? ""
      : signal.change_pct > 0
        ? "strategy-val--up"
        : signal.change_pct < 0
          ? "strategy-val--down"
          : "";

  return (
    <Drawer
      title="个股信号依据"
      placement="right"
      width={460}
      open={open && Boolean(signal)}
      onClose={onClose}
      data-testid="strategy-evidence-drawer"
    >
      {signal && (
        <div className="strategy-drawer">
          <div className="strategy-drawer__head">
            <div>
              <h3 className="strategy-drawer__title">{signal.name}</h3>
              <div className="strategy-drawer__sub">
                <span className="num">{signal.ts_code || signal.symbol}</span>
                {signal.sw_l1 && <span>{` · ${signal.sw_l1}`}</span>}
                <span>{` · 置信度 ${signal.confidence}`}</span>
              </div>
            </div>
            <div style={{ textAlign: "right" }}>
              <span className={`strategy-action-tag strategy-action-tag--${actionMeta.tone}`}>
                {actionMeta.label}
              </span>
              <div className="strategy-drawer__sub num">
                {`目标仓位 ${fmtFixed(signal.target_weight_pct, 1, "%")} · 评分 ${Math.round(signal.score)}`}
              </div>
            </div>
          </div>

          <div className="strategy-drawer__metrics">
            <div className="strategy-metric-cell">
              <span className="strategy-metric-cell__label">最新价</span>
              <span className="strategy-metric-cell__val num">{fmtFixed(signal.close, 2)}</span>
            </div>
            <div className="strategy-metric-cell">
              <span className="strategy-metric-cell__label">涨跌幅</span>
              <span className={`strategy-metric-cell__val num ${changeClass}`}>
                {fmtSigned(signal.change_pct, 2, "%")}
              </span>
            </div>
            <div className="strategy-metric-cell">
              <span className="strategy-metric-cell__label">PE(TTM)</span>
              <span className="strategy-metric-cell__val num">{fmtMultiple(signal.pe_ttm, 1)}</span>
            </div>
            <div className="strategy-metric-cell">
              <span className="strategy-metric-cell__label">ROE</span>
              <span className="strategy-metric-cell__val num">{fmtFixed(signal.roe, 1, "%")}</span>
            </div>
            <div className="strategy-metric-cell">
              <span className="strategy-metric-cell__label">PB</span>
              <span className="strategy-metric-cell__val num">{fmtMultiple(signal.pb, 2)}</span>
            </div>
            <div className="strategy-metric-cell">
              <span className="strategy-metric-cell__label">股息率</span>
              <span className="strategy-metric-cell__val num">{fmtFixed(signal.dv_ratio, 2, "%")}</span>
            </div>
            <div className="strategy-metric-cell">
              <span className="strategy-metric-cell__label">趋势拟合</span>
              <span className="strategy-metric-cell__val num">{fmtFixed(signal.trend_r2, 2)}</span>
            </div>
            <div className="strategy-metric-cell">
              <span className="strategy-metric-cell__label">年化波动</span>
              <span className="strategy-metric-cell__val num">
                {fmtFixed(signal.annual_volatility, 1, "%")}
              </span>
            </div>
          </div>

          <div>
            <div className="strategy-section-label">四维因子评分</div>
            <div className="strategy-dim-list">
              {signal.dimensions.map((dim) => {
                const clamped = Math.max(0, Math.min(100, dim.score));
                return (
                  <div className="strategy-dim-row" key={dim.key}>
                    <span className="strategy-dim-row__label">{dim.label}</span>
                    <div className="strategy-dim-row__track">
                      <div className="strategy-dim-row__fill" style={{ width: `${clamped}%` }} />
                    </div>
                    <span className="strategy-dim-row__score num">{Math.round(dim.score)}</span>
                  </div>
                );
              })}
            </div>
          </div>

          <div>
            <div className="strategy-section-label">时点归因依据</div>
            {signal.basis.length > 0 ? (
              <ul className="strategy-basis-list">
                {signal.basis.map((item, idx) => (
                  <li key={`${idx}-${item}`}>{item}</li>
                ))}
              </ul>
            ) : (
              <div className="strategy-section-hint">暂无额外归因条款，参考核心触发原因：{signal.reason}</div>
            )}
          </div>

          <div className="strategy-invalidation">
            <span className="strategy-invalidation__label">失效与退出条件</span>
            <span>{signal.invalidation}</span>
          </div>

          <div className="strategy-drawer__footer">
            <Button
              type={isAdded ? "default" : "primary"}
              icon={isAdded ? <StarFilled /> : <StarOutlined />}
              loading={isAdding}
              disabled={isAdded}
              onClick={() => onAddWatchlist(signal.symbol)}
            >
              {isAdded ? "已加自选" : "+ 加入自选"}
            </Button>
            <Button
              icon={<BookOutlined />}
              onClick={() => {
                onClose();
                navigate(
                  `/me?tab=journal&symbol=${encodeURIComponent(signal.symbol)}&from=strategy`
                );
              }}
            >
              记一笔进决策日志
            </Button>
            <Button
              icon={<LinkOutlined />}
              onClick={() => {
                onClose();
                navigate(`/company/${encodeURIComponent(signal.symbol)}`);
              }}
            >
              查看公司详情
            </Button>
          </div>
        </div>
      )}
    </Drawer>
  );
}
