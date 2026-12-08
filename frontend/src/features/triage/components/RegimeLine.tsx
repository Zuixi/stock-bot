import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { REGIME_STATE_ORDER, fetchRegime, type MarketRegime, type RegimeForwardBucket } from "@/shared/api/regime";
import { formatAsOfDate } from "@/shared/ui/date";
import { regimeClass } from "../regimeStates";

const signedPct = (v: number | null | undefined) => (typeof v === "number" && !Number.isNaN(v) ? `${v > 0 ? "+" : ""}${v.toFixed(1)}%` : "—");
const probText = (v: number | undefined) => (typeof v === "number" && !Number.isNaN(v) ? `${(v * 100).toFixed(1)}%` : "—");
const sampleText = (n: number | null | undefined) => (typeof n === "number" && Number.isFinite(n) ? `n=${n}` : "n —");

function forwardSummary(b: RegimeForwardBucket | null | undefined): string | null {
  if (!b || b.n === null || b.n <= 0) return null;
  return b.median_pct === null
    ? `历史同态 5 日样本 ${sampleText(b.n)}（不足 30，不给分布）`
    : `历史同态 5 日中位 ${signedPct(b.median_pct)}（${sampleText(b.n)}）`;
}

function RegimeDetail({ regime }: { regime: MarketRegime }) {
  const since = regime.since ? formatAsOfDate(regime.since) : null;
  const duration = typeof regime.duration_days === "number" && regime.duration_days >= 1 ? `已 ${regime.duration_days} 天` : null;
  const currentMeta = [since && `自 ${since} 起`, duration].filter(Boolean).join(" · ");
  const bucket = regime.forward["20d"] ?? null;
  const allMissing = REGIME_STATE_ORDER.every((s) => typeof regime.transition[s] !== "number");

  return (
    <div className="triage__regime-detail" data-testid="regime-detail">
      <p className="triage__regime-current">{currentMeta ? `当前处于「${regime.state}」，${currentMeta}` : `当前处于「${regime.state}」`}</p>
      <section className="triage__regime-section" data-testid="regime-transition">
        <h4 className="triage__regime-title">下一日的状态分布（历史上从同态出发的比例）</h4>
        {allMissing ? (
          <p className="triage__regime-muted" data-testid="regime-transition-empty">暂无可展示的转移比例（历史上该状态的出场样本不足）。</p>
        ) : (
          <div
            className="triage__regime-bar" role="img" data-testid="regime-transition-bar"
            aria-label={`下一日状态分布：${REGIME_STATE_ORDER.map((s) => `${s} ${probText(regime.transition[s])}`).join("，")}`}
          >
            {REGIME_STATE_ORDER.map((s) => {
              const pct = regime.transition[s];
              if (typeof pct !== "number" || pct <= 0) return null;
              return (
                <span key={s} className={`triage__regime-seg ${regimeClass(s)}`} style={{ width: `${Math.max(0, Math.min(100, pct * 100))}%` }} data-testid="regime-transition-seg">
                  {pct >= 0.08 ? probText(pct) : null}
                </span>
              );
            })}
          </div>
        )}
        <dl className="triage__regime-legend">
          {REGIME_STATE_ORDER.map((s) => (
            <div className="triage__regime-row" key={s} data-testid="regime-transition-row">
              <dt className="triage__regime-row-label"><span className={`triage__regime-swatch ${regimeClass(s)}`} aria-hidden="true" />{s}</dt>
              <dd className="triage__regime-row-value num">{probText(regime.transition[s])}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section className="triage__regime-section" data-testid="regime-forward-20d">
        <h4 className="triage__regime-title">历史上同态之后 20 个交易日的全市场中位收益</h4>
        {bucket && bucket.n !== null && bucket.n > 0 ? (
          bucket.median_pct === null ? (
            <p className="triage__regime-muted" data-testid="regime-forward-insufficient">{`样本 ${sampleText(bucket.n)}（不足 30，不给分布）`}</p>
          ) : (
            <dl className="triage__regime-cells">
              {[["中位", signedPct(bucket.median_pct)], ["最差 5%", signedPct(bucket.p05_pct)], ["样本", sampleText(bucket.n)]].map(([label, val]) => (
                <div className="triage__regime-cell" key={label}>
                  <dt className="triage__regime-cell-label">{label}</dt>
                  <dd className="triage__regime-cell-value num">{val}</dd>
                </div>
              ))}
            </dl>
          )
        ) : (
          <p className="triage__regime-muted" data-testid="regime-forward-missing">暂无同态样本。</p>
        )}
      </section>
      <p className="triage__regime-foot">以上只描述历史上同态之后的分布，不代表本次的结果；状态由固定规则判定，天然滞后。</p>
    </div>
  );
}

export function RegimeLine() {
  const [open, setOpen] = useState(false);
  const { data, isError } = useQuery({ queryKey: ["market", "regime"], queryFn: fetchRegime, staleTime: 5 * 60_000, retry: false });
  const state = !isError && data ? (data.state ?? "").trim() : "";
  if (!state || !data) return null;

  const hasDuration = typeof data.duration_days === "number" && data.duration_days >= 1;
  const cls = regimeClass(state);
  const summaryParts = [`市场状态：${state}${hasDuration ? `（已 ${data.duration_days} 天）` : ""}`, forwardSummary(data.forward["5d"])].filter(Boolean);

  return (
    <div className={`triage__regime ${cls}`} data-testid="regime-line">
      <button
        type="button" className={`triage__regime-toggle ${cls}`} aria-expanded={open}
        aria-label={`当前状态：${state}${hasDuration ? `，已持续 ${data.duration_days} 个交易日` : ""}`}
        onClick={() => setOpen((p) => !p)} data-testid="regime-toggle" data-regime-state={state}
      >
        <span className={`triage__regime-dot ${cls}`} aria-hidden="true" />
        <span className="triage__regime-summary" data-testid="regime-summary">{summaryParts.join("｜")}</span>
        <span className="triage__regime-cue">{open ? "收起" : "展开"}</span>
      </button>
      {open && <RegimeDetail regime={data} />}
    </div>
  );
}
