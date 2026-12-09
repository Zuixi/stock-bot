import { useState } from "react";
import { Drawer } from "antd";
import { formatCnDate } from "@/shared/ui";
import { REGIME_STATE_ORDER, type MarketRegime } from "@/shared/api/regime";
import type { SentimentAnalytics, SentimentComposite, SentimentCompositeWithheld } from "../api";
import { NOTE_COMPOSITE } from "../moduleTable";
import { fmtNum, fmtSigned } from "../metricFormat";

const fmtWeight = (v: number | null) => (v == null ? "--" : fmtNum(v, 2));

const REGIME_VAR: Record<string, string> = {
  冰点: "var(--regime-cold)",
  修复: "var(--regime-warming)",
  中性: "var(--regime-neutral)",
  亢奋: "var(--regime-hot)",
  退潮: "var(--regime-cooling)",
};

function withheldSentence(w: SentimentCompositeWithheld): string {
  const missing = w.missing ?? [];
  const late = missing.filter((m) => m.lateArrival).length;
  const lagged = missing.length - late;
  const kinds = [late > 0 && `${late} 条 T+1 披露`, lagged > 0 && `${lagged} 条源侧滞后`].filter(Boolean);
  const missingText = missing.length > 0 ? `（缺 ${missing.length} 条：${kinds.join("、") || "原因未登记"}）` : "";
  return `${formatCnDate(w.asOf)} 仅 ${w.legCount}/${w.totalLegs} 条腿、生效权重 ${fmtWeight(w.effectiveWeight)}，未达 ${fmtWeight(w.minEffectiveWeight)} 发布阈值${missingText}，故顺延展示上一齐备日。`;
}

export interface CompositeHeroProps {
  data?: SentimentComposite | null;
  analytics?: SentimentAnalytics | null;
  regime?: MarketRegime | null;
  isLoading: boolean;
  isError: boolean;
}

export function CompositeHero({ data, analytics, regime, isLoading, isError }: CompositeHeroProps) {
  const [auditOpen, setAuditOpen] = useState(false);

  const p = data?.percentile ?? null;
  const hasPercentile = p != null;
  const markerLeft = hasPercentile ? Math.min(99.5, Math.max(0.5, p)) : null;
  const tone = !hasPercentile ? "mid" : p < 10 ? "cold" : p > 90 ? "hot" : "mid";
  const legsRegistered = (data?.totalLegs ?? 0) > 0 || (data?.legs.length ?? 0) > 0;
  const stale = data?.stale ?? null;
  const provisional = data?.provisional ?? null;

  const transitionEntries = REGIME_STATE_ORDER
    .map((st) => ({ state: st, prob: regime?.transition[st] ?? 0 }))
    .filter((item) => item.prob > 0.001);

  return (
    <section className="sent-hero" id="sentiment-module-composite" data-testid="sentiment-hero">
      <header className="sent-hero__bar">
        <div className="sent-hero__title-wrap">
          <h3 className="sent-hero__title">市场情绪综合指数</h3>
          <span className="sent-pill num">{data?.asOf ? `截至 ${formatCnDate(data.asOf)}` : "无口径日"}</span>
          {legsRegistered ? (
            <span className="sent-pill num" data-testid="sentiment-composite-legs-line">
              {data?.legCount ?? "--"}/{data?.totalLegs ?? "--"} 成分 · 权重 {fmtWeight(data?.effectiveWeight ?? null)}
            </span>
          ) : data ? (
            <span className="sent-pill sent-pill--warn" data-testid="sentiment-composite-legs-unregistered">
              未登记参与成分指标
            </span>
          ) : null}
          {stale === true ? (
            <span className="sent-pill sent-pill--warn num" data-testid="sentiment-composite-stale">
              滞后 {data?.lagTradingDays ?? "--"} 交易日 · 期望 {data?.expectedAsOf ? formatCnDate(data.expectedAsOf) : "--"}
            </span>
          ) : stale === null && data ? (
            <span className="sent-pill sent-pill--muted" data-testid="sentiment-composite-freshness-unknown">
              无法判定新鲜度
            </span>
          ) : null}
          {provisional === true ? (
            <span className="sent-pill sent-pill--accent" data-testid="sentiment-composite-provisional">
              临时值（缺T+1两融，披露后重算可能变化）
            </span>
          ) : provisional === null && data ? (
            <span className="sent-pill sent-pill--muted" data-testid="sentiment-composite-provisional-unknown">
              无法判定是否临时值
            </span>
          ) : null}
        </div>
        <button
          type="button"
          className="sent-audit-btn"
          data-testid="sentiment-audit-trigger"
          onClick={() => setAuditOpen(true)}
        >
          口径与数据审计 ⓘ
        </button>
      </header>

      {isLoading ? (
        <div className="sent-hero__skeleton" data-testid="sentiment-composite-loading" />
      ) : isError || !data ? (
        <p className="sent-hero__state" data-testid="sentiment-composite-unavailable">
          综合情绪指数暂不可得（/api/v1/market/sentiment/composite 读数失败）：本页不显示占位数字。
        </p>
      ) : (
        <div className="sent-hero__grid">
          {/* Col 1: Core Score + Momentum */}
          <div className="sent-hero__score-col">
            <div className="sent-hero__value-row">
              <span className="sent-hero__value num" data-testid="sentiment-composite-value">
                {data.value == null ? "--" : fmtNum(data.value, 2)}
              </span>
              <span className="sent-hero__unit">分</span>
              {hasPercentile ? (
                <span
                  className={`sent-pct-pill sent-pct-pill--${tone} num`}
                  data-testid="sentiment-composite-percentile"
                >
                  历史分位 P{fmtNum(p, 1)}
                </span>
              ) : (
                <span
                  className="sent-pct-pill sent-pct-pill--none num"
                  data-testid={data.insufficientHistory ? "sentiment-composite-insufficient" : "sentiment-composite-no-position"}
                >
                  {data.insufficientHistory ? "样本不足" : "当期缺失"}
                </span>
              )}
            </div>
            <div className="sent-hero__chips num">
              <span className="sent-chip">
                5D动量 <strong>{fmtSigned(analytics?.delta5d, 1)}</strong>
              </span>
              <span className="sent-chip">
                20D动量 <strong>{fmtSigned(analytics?.delta20d, 1)}</strong>
              </span>
              <span className="sent-chip">
                分化度 σ <strong>{fmtNum(analytics?.dispersion, 1, "pt")}</strong>
              </span>
            </div>
          </div>

          {/* Col 2: Visual Spectrum Gauge */}
          <div className="sent-hero__gauge-col">
            <div className="sent-hero__subcap">
              <span>0–100 历史分位光谱</span>
              <span className="num">窗口 {data.window ?? "--"} 交易日 · 样本 {data.sampleCount ?? "--"}</span>
            </div>
            <div className="sent-rail sent-rail--spectrum" data-testid="sentiment-composite-rail" role="img" aria-label="情绪历史分位光谱">
              {markerLeft != null ? (
                <span
                  className={`sent-rail__marker sent-rail__marker--${tone}`}
                  style={{ left: `${markerLeft}%` }}
                  data-testid="sentiment-composite-marker"
                />
              ) : null}
            </div>
            <div className="sent-rail__scale num">
              <span className="sent-rail__legend--cold">0 极冷(&lt;10)</span>
              <span>30</span>
              <span>50 中位</span>
              <span>70</span>
              <span className="sent-rail__legend--hot">极热(&gt;90) 100</span>
            </div>
            {stale === true && data.latestWithheld ? (
              <p className="sent-hero__hint num" data-testid="sentiment-composite-withheld">
                {withheldSentence(data.latestWithheld)}
              </p>
            ) : null}
          </div>

          {/* Col 3: S10 Market Regime Compact Panel */}
          <div className="sent-hero__regime-col">
            <div className="sent-hero__subcap">
              <span>市场体制（S10 状态机）</span>
              {regime?.state ? (
                <strong style={{ color: REGIME_VAR[regime.state] ?? "var(--text-primary)" }}>
                  ● {regime.state} · {regime.duration_days ?? "--"}天
                </strong>
              ) : (
                <span>--</span>
              )}
            </div>
            {transitionEntries.length > 0 ? (
              <div className="sent-trans-bar" title="历史同态下一交易日转移频率">
                {transitionEntries.map((item) => {
                  const pct = Math.round(item.prob * 100);
                  return (
                    <span
                      key={item.state}
                      className="sent-trans-bar__seg num"
                      style={{
                        width: `${item.prob * 100}%`,
                        background: REGIME_VAR[item.state] ?? "var(--regime-neutral)",
                      }}
                    >
                      {pct >= 14 ? `${item.state} ${pct}%` : ""}
                    </span>
                  );
                })}
              </div>
            ) : (
              <div className="sent-trans-bar sent-trans-bar--empty" />
            )}
            <div className="sent-hero__chips num">
              <span className="sent-chip">
                T+5中位 <strong>{fmtSigned(regime?.forward["5d"]?.median_pct, 2, "%")}</strong>
              </span>
              <span className="sent-chip">
                T+20中位 <strong>{fmtSigned(regime?.forward["20d"]?.median_pct, 2, "%")}</strong>
              </span>
            </div>
          </div>
        </div>
      )}

      <Drawer
        open={auditOpen}
        onClose={() => setAuditOpen(false)}
        width={520}
        title="综合情绪口径与数据健康审计"
      >
        <div className="sent-audit-drawer">
          <div className="sent-audit-box num">
            <strong>当前快照元数据</strong>
            <p>口径日：{data?.asOf ? formatCnDate(data.asOf) : "--"} · 版本：{data?.caliberVersion ?? "--"}</p>
            <p>
              参与成分：{data?.legCount ?? "--"}/{data?.totalLegs ?? "--"} · 生效权重 {fmtWeight(data?.effectiveWeight ?? null)}
              {data?.minEffectiveWeight != null ? `（发布下限 ${fmtWeight(data.minEffectiveWeight)}）` : ""}
            </p>
            {data?.legs.length ? <p>参与键：{data.legs.join("、")}</p> : null}
            {data?.latestWithheld ? <p>{withheldSentence(data.latestWithheld)}</p> : null}
          </div>
          <div className="sent-audit-box" data-testid="sentiment-caliber-composite-weights">
            <strong>{NOTE_COMPOSITE.source}</strong>
            <p>{NOTE_COMPOSITE.text}</p>
          </div>
          {regime?.notes?.length ? (
            <div className="sent-audit-box">
              <strong>S10 市场体制说明</strong>
              {regime.notes.map((n) => <p key={n}>• {n}</p>)}
            </div>
          ) : null}
        </div>
      </Drawer>
    </section>
  );
}
