import { memo, useRef } from "react";
import { Tooltip } from "antd";
import type { MetricLatest } from "@/shared/api/industryResearch";
import { fmtNum, formatMetricValue } from "../metricFormat";
import type { TrackedMetricTarget } from "./MetricTrackDrawer";

interface DimTileProps {
  metricKey: string;
  label: string;
  metric?: MetricLatest;
  sub?: string;
  tone?: "up" | "down" | "neutral";
  onTrack: (target: TrackedMetricTarget) => void;
  onPrefetch?: (metricKey: string, kind: "industry_metric" | "sentiment_daily") => void;
}

const DimTile = memo(function DimTile({
  metricKey,
  label,
  metric,
  sub,
  tone = "neutral",
  onTrack,
  onPrefetch,
}: DimTileProps) {
  const timer = useRef<number | null>(null);
  const valText = formatMetricValue(metric?.value, metric?.unit);
  const missingTip = metric?.value == null ? (metric?.missingReason ?? "暂无数据") : null;
  return (
    <button
      type="button"
      className="sent-dim-tile"
      data-testid={`sentiment-tile-${metricKey}`}
      onClick={() =>
        onTrack({
          kind: "industry_metric",
          metricKey,
          label: metric?.name ?? label,
          unit: metric?.unit,
          caliberText: metric?.description ?? null,
        })
      }
      onMouseEnter={() => {
        if (!onPrefetch) return;
        timer.current = window.setTimeout(() => onPrefetch(metricKey, "industry_metric"), 120);
      }}
      onMouseLeave={() => {
        if (timer.current != null) {
          window.clearTimeout(timer.current);
          timer.current = null;
        }
      }}
    >
      <span className="sent-dim-tile__label">{label}</span>
      <strong className={`sent-dim-tile__val num${tone === "up" ? " sent-val--up" : tone === "down" ? " sent-val--down" : ""}`}>
        {valText}
      </strong>
      <span className="sent-dim-tile__sub num">{missingTip ?? sub ?? "点击看折线 ↗"}</span>
    </button>
  );
});

export interface SentimentDimensionCardsProps {
  metrics: Map<string, MetricLatest>;
  onTrackMetric: (target: TrackedMetricTarget) => void;
  onPrefetchMetric?: (metricKey: string, kind: "industry_metric" | "sentiment_daily") => void;
  onOpenAllMetrics: () => void;
}

export const SentimentDimensionCards = memo(function SentimentDimensionCards({
  metrics,
  onTrackMetric,
  onPrefetchMetric,
  onOpenAllMetrics,
}: SentimentDimensionCardsProps) {
  const get = (k: string) => metrics.get(k);
  const adv = get("market_advance_count")?.value ?? null;
  const dec = get("market_decline_count")?.value ?? null;
  const totalBreadth = (adv ?? 0) + (dec ?? 0);
  const advPct = totalBreadth > 0 && adv != null ? (adv / totalBreadth) * 100 : null;

  const turnoverItems = [
    { key: "idx_turnover_ratio_bse50", label: "北证50" },
    { key: "idx_turnover_ratio_chinext", label: "创业板" },
    { key: "idx_turnover_ratio_star", label: "科创综" },
    { key: "idx_turnover_ratio_csi300", label: "沪深300" },
  ];
  const maxTurn = Math.max(1, ...turnoverItems.map((t) => get(t.key)?.value ?? 0));

  const basisTone = (v: number | null | undefined): "up" | "down" | "neutral" =>
    v == null ? "neutral" : v > 0 ? "up" : v < 0 ? "down" : "neutral";

  return (
    <section className="sent-dim-section" data-testid="sentiment-dimension-cards">
      <header className="sent-dim-section__head">
        <div>
          <h3 className="sent-module__title">六维核心情绪仪表</h3>
          <span className="sent-card__meta">点击任意指标卡片即可打开连续折线图跟踪历史变化</span>
        </div>
        <button type="button" className="sent-audit-btn" onClick={onOpenAllMetrics}>
          展开全维 37 项明细表 →
        </button>
      </header>

      <div className="sent-dim-grid">
        {/* 1. Market Breadth */}
        <article className="sent-card sent-dim-card">
          <header className="sent-card__head">
            <h4 className="sent-card__title">市场宽度与接力</h4>
            <Tooltip title="上涨/下跌家数与 /market 同源；涨停/炸板/连板来自交易所 stk_limit 限价自算">
              <span className="sent-info-icon">ⓘ</span>
            </Tooltip>
          </header>
          <div className="sent-breadth-bar">
            <div className="sent-breadth-bar__labels num">
              <span className="sent-val--up">涨 {adv == null ? "--" : fmtNum(adv, 0)}</span>
              <span className="sent-val--down">跌 {dec == null ? "--" : fmtNum(dec, 0)}</span>
            </div>
            <div className="sent-breadth-bar__track">
              <span
                className="sent-breadth-bar__up"
                style={{ width: `${advPct ?? 50}%` }}
              />
            </div>
          </div>
          <div className="sent-dim-tiles">
            <DimTile metricKey="above_ma20_ratio" label="站上MA20占比" metric={get("above_ma20_ratio")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="limit_up_break_ratio" label="炸板率" metric={get("limit_up_break_ratio")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="max_consecutive_limit_up" label="连板高度" metric={get("max_consecutive_limit_up")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="first_board_promotion_ratio" label="首板晋级率" metric={get("first_board_promotion_ratio")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
          </div>
        </article>

        {/* 2. Trading Activity */}
        <article className="sent-card sent-dim-card">
          <header className="sent-card__head">
            <h4 className="sent-card__title">交易活跃度</h4>
            <Tooltip title="7 个指数换手率均为自由流通股本口径，点击柱条或金额可追踪历史折线">
              <span className="sent-info-icon">ⓘ</span>
            </Tooltip>
          </header>
          <DimTile
            metricKey="market_turnover_amount"
            label="全市场成交额"
            metric={get("market_turnover_amount")}
            sub="点击看成交额趋势 ↗"
            onTrack={onTrackMetric}
            onPrefetch={onPrefetchMetric}
          />
          <div className="sent-mini-bars">
            {turnoverItems.map((it) => {
              const m = get(it.key);
              const w = m?.value != null ? Math.min(100, (m.value / maxTurn) * 100) : 0;
              return (
                <button
                  key={it.key}
                  type="button"
                  className="sent-mini-bar-row"
                  onClick={() =>
                    onTrackMetric({
                      kind: "industry_metric",
                      metricKey: it.key,
                      label: m?.name ?? `${it.label}换手率`,
                      unit: m?.unit ?? "%",
                    })
                  }
                >
                  <span className="sent-mini-bar-row__name">{it.label}</span>
                  <span className="sent-mini-bar-row__track">
                    <span className="sent-mini-bar-row__fill" style={{ width: `${w}%` }} />
                  </span>
                  <span className="sent-mini-bar-row__val num">{formatMetricValue(m?.value, m?.unit ?? "%")}</span>
                </button>
              );
            })}
          </div>
        </article>

        {/* 3. Leverage */}
        <article className="sent-card sent-dim-card">
          <header className="sent-card__head">
            <h4 className="sent-card__title">杠杆资金（两融）</h4>
            <Tooltip title="交易所 T+1 披露；杠杆存量与融资买入额占比反映右侧杠杆情绪">
              <span className="sent-info-icon">ⓘ</span>
            </Tooltip>
          </header>
          <div className="sent-dim-tiles sent-dim-tiles--stack">
            <DimTile metricKey="margin_financing_balance" label="融资余额" metric={get("margin_financing_balance")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="margin_financing_buy_ratio" label="融资买入额占比" metric={get("margin_financing_buy_ratio")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="margin_short_balance" label="融券余额" metric={get("margin_short_balance")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
          </div>
        </article>

        {/* 4. Volatility & Derivatives */}
        <article className="sent-card sent-dim-card">
          <header className="sent-card__head">
            <h4 className="sent-card__title">波动率与衍生品</h4>
            <Tooltip title="基差 = 期货 − 现货（负为贴水、正为升水）；QVIX 为第三方口径，源滞后落 NULL 不填 0">
              <span className="sent-info-icon">ⓘ</span>
            </Tooltip>
          </header>
          <div className="sent-dim-tiles">
            <DimTile metricKey="qvix_50etf" label="50ETF QVIX" metric={get("qvix_50etf")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="qvix_kcb_etf" label="科创50 QVIX" metric={get("qvix_kcb_etf")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="if_basis" label="IF 基差" metric={get("if_basis")} tone={basisTone(get("if_basis")?.value)} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="im_discount_rate" label="IM 贴水率" metric={get("im_discount_rate")} tone={basisTone(get("im_discount_rate")?.value)} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
          </div>
        </article>

        {/* 5. Capital Flows (S1.7) */}
        <article className="sent-card sent-dim-card">
          <header className="sent-card__head">
            <h4 className="sent-card__title">资金流向四件套</h4>
            <Tooltip title="严格遵循 S1.7 口径：不使用已取消的北向每日净买入；陆股通仅作季度滞后参照">
              <span className="sent-info-icon">ⓘ</span>
            </Tooltip>
          </header>
          <div className="sent-dim-tiles">
            <DimTile metricKey="etf_share_change" label="宽基ETF份额" metric={get("etf_share_change")} tone={basisTone(get("etf_share_change")?.value)} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="southbound_net_buy" label="南向净买入" metric={get("southbound_net_buy")} tone={basisTone(get("southbound_net_buy")?.value)} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="industrial_capital_net_change" label="产业资本增减持" metric={get("industrial_capital_net_change")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="northbound_holding_quarterly" label="陆股通(季度)" metric={get("northbound_holding_quarterly")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
          </div>
        </article>

        {/* 6. Valuation & Participants */}
        <article className="sent-card sent-dim-card">
          <header className="sent-card__head">
            <h4 className="sent-card__title">估值锚与参与者</h4>
            <Tooltip title="10Y ERP = 1/沪深300整体法PE − 10Y国债；公募仓位为第三方周度参考，不进信号链路">
              <span className="sent-info-icon">ⓘ</span>
            </Tooltip>
          </header>
          <div className="sent-dim-tiles">
            <DimTile metricKey="erp_10y" label="10Y 股债收益差" metric={get("erp_10y")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="pe_csi300" label="沪深300 PE" metric={get("pe_csi300")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="new_fund_share" label="新发基金(下界)" metric={get("new_fund_share")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
            <DimTile metricKey="public_fund_equity_position" label="公募仓位(参考)" metric={get("public_fund_equity_position")} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
          </div>
        </article>
      </div>
    </section>
  );
});
