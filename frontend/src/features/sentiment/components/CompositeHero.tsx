import { formatCnDate } from "@/shared/ui";
import type { SentimentComposite, SentimentCompositeWithheld } from "../api";
import { NOTE_COMPOSITE } from "../moduleTable";

const fmtWeight = (v: number | null) => (v == null ? "--" : v.toFixed(2));

function withheldSentence(w: SentimentCompositeWithheld): string {
  const missing = w.missing ?? [];
  const late = missing.filter((m) => m.lateArrival).length;
  const lagged = missing.length - late;
  const kinds = [late > 0 && `${late} 条 T+1 披露`, lagged > 0 && `${lagged} 条源侧滞后`].filter(Boolean);
  const missingText = missing.length > 0 ? `（缺 ${missing.length} 条：${kinds.join("、") || "原因未登记"}）` : "";
  return `${formatCnDate(w.asOf)} 当日只有 ${w.legCount}/${w.totalLegs} 条腿、生效权重 ${fmtWeight(w.effectiveWeight)}，未达 ${fmtWeight(w.minEffectiveWeight)} 发布阈值${missingText}，故本卡不上屏。`;
}

export interface CompositeHeroProps {
  data?: SentimentComposite | null;
  isLoading: boolean;
  isError: boolean;
}

export function CompositeHero({ data, isLoading, isError }: CompositeHeroProps) {
  const p = data?.percentile ?? null;
  const hasPercentile = p != null;
  const markerLeft = hasPercentile ? Math.min(99.7, Math.max(0.3, p)) : null;
  const tone = !hasPercentile ? "mid" : p < 10 ? "cold" : p > 90 ? "hot" : "mid";
  const noPercentileText = data?.insufficientHistory
    ? "样本不足：不给历史分位（也不在轨道上画标记）"
    : "当期 value 为 NULL，没有可定位的今日值：不给历史分位、也不在轨道上画标记";
  const railLabel = hasPercentile
    ? `0 至 100 历史分位轨道；低于 10 为极冷、高于 90 为极热；当日标记在 ${p.toFixed(1)}`
    : "0 至 100 历史分位轨道；低于 10 为极冷、高于 90 为极热；当日不给分位标记";
  const legsRegistered = (data?.totalLegs ?? 0) > 0 || (data?.legs.length ?? 0) > 0;
  const stale = data?.stale ?? null;
  const provisional = data?.provisional ?? null;

  return (
    <section className="sent-hero" id="sentiment-module-composite" data-testid="sentiment-hero">
      <header className="sent-hero__head">
        <h3 className="sent-hero__title">市场情绪综合指数</h3>
        <span className="sent-hero__asof num">{data?.asOf ? `数据截至 ${formatCnDate(data.asOf)}` : "无口径日"}</span>
        {data?.caliberVersion ? <span className="sent-hero__caliber num">口径 {data.caliberVersion}</span> : null}
      </header>

      {isLoading ? (
        <p className="sent-hero__state" data-testid="sentiment-composite-loading">正在读取综合指数…</p>
      ) : isError || !data ? (
        <p className="sent-hero__state" data-testid="sentiment-composite-unavailable">
          综合情绪指数暂不可得：端点 /api/v1/market/sentiment/composite 未就绪或读数失败。本页不显示任何占位数字，
          下方各模块的指标仍逐条标注口径与数据 vintage。
        </p>
      ) : (
        <>
          {stale === true ? (
            <p className="sent-hero__freshness sent-flag num" data-testid="sentiment-composite-stale">
              数据滞后 {data.lagTradingDays ?? "--"} 个交易日（日历期望日 {data.expectedAsOf ? formatCnDate(data.expectedAsOf) : "--"}）：本卡展示的是 {data.asOf ? formatCnDate(data.asOf) : "--"} 的值 —— 指数只发布"各成分指标齐备"的交易日。
            </p>
          ) : stale === null ? (
            <p className="sent-hero__freshness num" data-testid="sentiment-composite-freshness-unknown">
              无法判定新鲜度（本地判不出最新完整交易日）：本卡**不**声称数据是新的。
            </p>
          ) : null}

          {stale === true && data.latestWithheld ? (
            <p className="sent-hero__freshness num" data-testid="sentiment-composite-withheld">
              {withheldSentence(data.latestWithheld)}
            </p>
          ) : null}

          {provisional === true ? (
            <p className="sent-hero__freshness sent-flag num" data-testid="sentiment-composite-provisional">
              本期缺融资融券（交易所 T+1 披露）：该值待上游披露后重算，届时可能变化。
            </p>
          ) : provisional === null ? (
            <p className="sent-hero__freshness num" data-testid="sentiment-composite-provisional-unknown">
              无法判定本期是否为临时值（缺参与集登记或缺交易日历）：本卡**不**声称该值是终值。
            </p>
          ) : null}

          <div className="sent-hero__value-row">
            <span className="sent-hero__value num" data-testid="sentiment-composite-value">
              {data.value == null ? "--" : data.value.toFixed(2)}
            </span>
            <span className="sent-hero__unit">分</span>
            {data.value == null ? (
              <span className="sent-missing">本期 value = NULL（算不出，不是 0 分）</span>
            ) : (
              <span className="sent-hero__raw num">原始值 {data.value}</span>
            )}
          </div>

          <div className="sent-rail" data-testid="sentiment-composite-rail" role="img" aria-label={railLabel}>
            <span className="sent-rail__band sent-rail__band--cold" />
            <span className="sent-rail__band sent-rail__band--hot" />
            {markerLeft != null ? (
              <span
                className={`sent-rail__marker sent-rail__marker--${tone}`}
                style={{ left: `${markerLeft}%` }}
                data-testid="sentiment-composite-marker"
              />
            ) : null}
          </div>
          <div className="sent-rail__scale num">
            <span>0</span>
            <span className="sent-rail__legend sent-rail__legend--cold">低于 10 极冷</span>
            <span className="sent-rail__legend sent-rail__legend--hot">高于 90 极热</span>
            <span>100</span>
          </div>

          {hasPercentile ? (
            <p className={`sent-hero__percentile sent-hero__percentile--${tone} num`}>
              <span data-testid="sentiment-composite-percentile">历史分位 {p.toFixed(1)}</span>
            </p>
          ) : (
            <p className="sent-hero__percentile sent-hero__percentile--none num">
              <span data-testid={data.insufficientHistory ? "sentiment-composite-insufficient" : "sentiment-composite-no-position"}>
                {noPercentileText}
              </span>
            </p>
          )}

          {legsRegistered ? (
            <p className="sent-hero__legs num" data-testid="sentiment-composite-legs-line">
              本日由 {data.legCount ?? "--"}/{data.totalLegs ?? "--"} 个成分指标合成 · 生效权重 {fmtWeight(data.effectiveWeight)}
              {data.minEffectiveWeight == null ? null : `（下限 ${fmtWeight(data.minEffectiveWeight)}）`}
            </p>
          ) : (
            <p className="sent-hero__legs num" data-testid="sentiment-composite-legs-unregistered">
              该行未登记参与成分指标与生效权重（extra 缺 participants / n_constituents），无法披露「N/11 个成分指标」。
            </p>
          )}
          {data.legs.length > 0 ? <p className="sent-hero__legs-list num">参与成分指标：{data.legs.join("、")}</p> : null}
          <p className="sent-hero__window num">
            {data.window == null && data.sampleCount == null
              ? "窗口信息未下发"
              : `分位窗口 ${data.window ?? "--"} 个交易日 · 有效样本 ${data.sampleCount ?? "--"}`}
          </p>
        </>
      )}

      <p className="sent-hero__caliber num" data-testid={`sentiment-caliber-${NOTE_COMPOSITE.id}`}>
        <span className="sent-caliber__src">{NOTE_COMPOSITE.source}</span>
        <span className="sent-caliber__text">{NOTE_COMPOSITE.text}</span>
      </p>
    </section>
  );
}
