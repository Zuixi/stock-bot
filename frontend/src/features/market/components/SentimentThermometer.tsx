import { useId, useMemo, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type {
  SentimentCalendarPoint, SentimentKpis, SentimentMetricKey, SentimentPercentileField, SentimentTrends,
} from "@/shared/api/limitUp";
import { ProvenanceLink } from "@/features/provenance/ProvenanceLink";
import "./marketCommon.css";

interface Props {
  kpis: SentimentKpis | null | undefined;
  history: SentimentCalendarPoint[];
  asOf: string | null | undefined;
  trends?: SentimentTrends | null;
  metricHref?: (key: SentimentMetricKey) => string;
}

const PERCENTILE_METRICS: Array<{ field: SentimentPercentileField; label: string; ratio: boolean }> = [
  { field: "zt_count", label: "涨停家数", ratio: false },
  { field: "broken_rate", label: "炸板率", ratio: true },
  { field: "promo_1to2", label: "1进2晋级率", ratio: true },
];

const pct = (r: number | null | undefined) => (r == null ? "--" : `${(r * 100).toFixed(2)}%`);
const quantile = (v: number | null | undefined, ratio: boolean) =>
  v == null ? "--" : ratio ? `${(v * 100).toFixed(2)}%` : `${Math.round(v)}`;
const signedPct = (v: number | null | undefined) => (v == null ? "--" : `${v > 0 ? "+" : ""}${v.toFixed(2)}%`);
const signTone = (v: number | null | undefined) =>
  v == null ? "thermo-metric__num--muted" : v > 0 ? "thermo-metric__num--up" : v < 0 ? "thermo-metric__num--down" : "";
const ppDiff = (today: number | null, before: number | null | undefined) =>
  today == null || before == null ? null : (today - before) * 100;

function PercentileBlock({ trends }: { trends: SentimentTrends }) {
  const { window: win, percentile, insufficientHistory } = trends;
  return (
    <div className="thermo-pct" data-testid="thermo-percentile">
      <div className="thermo-pct__head">
        <span className="thermo-pct__title">历史分位</span>
        <span className="thermo-pct__range num">样本 {win.from ?? "--"} → {win.to ?? "--"}（{win.samples} 个交易日）</span>
        <span className="thermo-pct__streak num" data-testid="thermo-streak">涨停家数高于中位数 {trends.streak.ztAboveMedianDays} 天</span>
      </div>
      {insufficientHistory || !percentile ? (
        <div className="thermo-pct__insufficient" data-testid="thermo-percentile-insufficient">
          样本不足（近 {win.samples} 个交易日 · 不足 60 日不给分位）
        </div>
      ) : (
        <div className="thermo-pct__chips">
          {PERCENTILE_METRICS.map(({ field, label, ratio }) => {
            const p = percentile[field];
            return (
              <span className="thermo-pct__chip num" key={field} data-testid={`thermo-pct-${field}`}>
                <span className="thermo-pct__chip-label">{label}</span>
                {p ? (
                  <>
                    <span className="thermo-pct__chip-q">P25 {quantile(p.p25, ratio)} / P50 {quantile(p.p50, ratio)} / P75 {quantile(p.p75, ratio)}</span>
                    <span className="thermo-pct__chip-window">近 {p.sampleCount} 交易日分位</span>
                  </>
                ) : <span className="thermo-pct__chip-window">无有效样本</span>}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}

function DeltaChip({ diff, unit = "" }: { diff: number | null; unit?: string }) {
  if (diff == null) return null;
  const cls = diff > 0 ? "thermo-chip--up" : diff < 0 ? "thermo-chip--down" : "thermo-chip--flat";
  const sign = diff > 0 ? "+" : diff < 0 ? "\u2212" : "";
  return <span className={`thermo-chip ${cls} num`} title="较前一交易日">{sign}{Math.abs(diff).toFixed(unit === "%" ? 2 : 0)}{unit}</span>;
}

function TileShell({ href, className, label, children }: { href?: string; className: string; label: string; children: ReactNode }) {
  if (!href) return <div className={className}>{children}</div>;
  return (
    <Link className={`${className} thermo-tile--link`} to={href} aria-label={`${label}：查看历史追踪`} title={`${label}：查看历史追踪`}>
      {children}<span className="thermo-tile__go" aria-hidden="true">↗</span>
    </Link>
  );
}

const PrimaryTile = ({ label, count, prev, tone, href }: {
  label: string; count: number; prev: number | undefined; tone: "up" | "warn" | "down"; href?: string;
}) => (
  <TileShell href={href} className={`thermo-tile thermo-tile--${tone}`} label={label}>
    <span className="thermo-tile__label">{label}</span>
    <span className="thermo-tile__row">
      <span className="thermo-tile__num num">{count}</span>
      <span className="thermo-tile__unit">家</span>
      <DeltaChip diff={prev == null ? null : count - prev} />
    </span>
  </TileShell>
);

const MetricTile = ({ label, note, children, href }: { label: string; note?: ReactNode; children: ReactNode; href?: string }) => (
  <TileShell href={href} className="thermo-tile thermo-tile--metric" label={label}>
    <span className="thermo-tile__label">{label}</span>
    <div className="thermo-metric">{children}</div>
    {note ? <div className="thermo-tile__note">{note}</div> : null}
  </TileShell>
);

function TrendSpark({ points }: { points: Array<Pick<SentimentCalendarPoint, "tradeDate" | "ztCount" | "dtCount">> }) {
  const gid = useId();
  const w = 600, h = 64, pad = 4;
  const zs = points.map((p) => p.ztCount), ds = points.map((p) => p.dtCount);
  const max = Math.max(...zs, ...ds, 1);
  const x = (i: number) => pad + (i * (w - 2 * pad)) / (points.length - 1);
  const y = (v: number) => h - pad - (v / max) * (h - 2 * pad);
  const line = (vals: number[]) => vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const area = `${line(zs)} L${x(zs.length - 1).toFixed(1)},${h - pad} L${x(0).toFixed(1)},${h - pad} Z`;
  const last = points[points.length - 1];
  return (
    <div className="thermo-trend">
      <div className="thermo-trend__legend">
        <span className="thermo-trend__key num"><i className="thermo-trend__dot thermo-trend__dot--up" />涨停 {last.ztCount}</span>
        <span className="thermo-trend__key num"><i className="thermo-trend__dot thermo-trend__dot--down" />跌停 {last.dtCount}</span>
        <span className="thermo-trend__range">近 {points.length} 个交易日</span>
      </div>
      <svg className="thermo-trend__svg" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img" aria-label={`近 ${points.length} 个交易日涨停/跌停家数趋势`}>
        <defs>
          <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" style={{ stopColor: "var(--up)", stopOpacity: 0.2 }} />
            <stop offset="100%" style={{ stopColor: "var(--up)", stopOpacity: 0 }} />
          </linearGradient>
        </defs>
        <path d={area} fill={`url(#${gid})`} />
        <path d={line(zs)} className="thermo-trend__line thermo-trend__line--up" vectorEffect="non-scaling-stroke" />
        <path d={line(ds)} className="thermo-trend__line thermo-trend__line--down" vectorEffect="non-scaling-stroke" />
      </svg>
    </div>
  );
}

export function SentimentThermometer({ kpis, history, asOf, trends, metricHref }: Props) {
  const sorted = useMemo(() => [...history].sort((a, b) => a.tradeDate.localeCompare(b.tradeDate)), [history]);
  const prev = useMemo(() => {
    if (!asOf) return undefined;
    const earlier = sorted.filter((p) => p.tradeDate < asOf);
    return earlier[earlier.length - 1];
  }, [sorted, asOf]);
  const trendSeries = useMemo(() => {
    const base = trends && trends.series.length >= 2
      ? trends.series.map((p) => ({ tradeDate: p.tradeDate, ztCount: p.ztCount, dtCount: p.dtCount }))
      : sorted;
    if (!asOf || !kpis) return base;
    const last = base[base.length - 1];
    return last && last.tradeDate >= asOf ? base : [...base, { tradeDate: asOf, ztCount: kpis.ztCount, dtCount: kpis.dtCount }];
  }, [sorted, trends, kpis, asOf]);

  if (!kpis) return <div className="thermo-empty" data-testid="sentiment-thermometer-empty">--</div>;

  const strengthSegs = [
    ["up", "涨停", kpis.ztCount], ["warn", "炸板", kpis.zbCount], ["down", "跌停", kpis.dtCount],
  ] as const;

  return (
    <div className="thermo" data-testid="sentiment-thermometer">
      <div className="thermo-primary">
        <PrimaryTile label="涨停家数" count={kpis.ztCount} prev={prev?.ztCount} tone="up" href={metricHref?.("zt_count")} />
        <PrimaryTile label="炸板家数" count={kpis.zbCount} prev={prev?.zbCount} tone="warn" href={metricHref?.("zb_count")} />
        <PrimaryTile label="跌停家数" count={kpis.dtCount} prev={prev?.dtCount} tone="down" href={metricHref?.("dt_count")} />
      </div>
      <div className="thermo-bar" role="img" aria-label={`涨停 ${kpis.ztCount} 家 · 炸板 ${kpis.zbCount} 家 · 跌停 ${kpis.dtCount} 家`}>
        {strengthSegs.map(([tone, name, count]) => count > 0 && (
          <span key={tone} className={`thermo-bar__seg thermo-bar__seg--${tone}`} style={{ flexGrow: count }} title={`${name} ${count} 家`} />
        ))}
      </div>
      <div className="thermo-grid">
        <MetricTile label="炸板率" href={metricHref?.("broken_rate")}>
          <span className="thermo-metric__num num">{pct(kpis.brokenRate)}</span>
          <DeltaChip diff={ppDiff(kpis.brokenRate, prev?.brokenRate ?? null)} unit="%" />
        </MetricTile>
        <MetricTile label="昨日涨停均值" note={kpis.yztN > 0 ? `n=${kpis.yztN}` : undefined} href={metricHref?.("yzt_avg_pct")}>
          <span className={`thermo-metric__num num ${signTone(kpis.yztAvgPct)}`}>{signedPct(kpis.yztAvgPct)}</span>
        </MetricTile>
        <MetricTile label="今开溢价均值" href={metricHref?.("yzt_avg_open_premium")}>
          <span className={`thermo-metric__num num ${signTone(kpis.yztAvgOpenPremium)}`}>{signedPct(kpis.yztAvgOpenPremium)}</span>
        </MetricTile>
        <MetricTile label="1进2晋级率" note={kpis.promo1to2Noisy ? `n=${kpis.promo1to2N}，样本小` : `n=${kpis.promo1to2N}`} href={metricHref?.("promo_1to2")}>
          <span className={`thermo-metric__num num${kpis.promo1to2Noisy ? " thermo-metric__num--muted" : ""}`}>{pct(kpis.promo1to2)}</span>
          <DeltaChip diff={ppDiff(kpis.promo1to2, prev?.promo1to2 ?? null)} unit="%" />
        </MetricTile>
        <MetricTile label="2进3晋级率" note={kpis.promo2to3Noisy ? `n=${kpis.promo2to3N}，样本小` : `n=${kpis.promo2to3N}`} href={metricHref?.("promo_2to3")}>
          <span className={`thermo-metric__num num${kpis.promo2to3Noisy ? " thermo-metric__num--muted" : ""}`}>{pct(kpis.promo2to3)}</span>
          <DeltaChip diff={ppDiff(kpis.promo2to3, prev?.promo2to3 ?? null)} unit="%" />
        </MetricTile>
        <MetricTile label="最高板" href={metricHref?.("max_streak")}>
          <span className="thermo-metric__num num">{kpis.maxStreak}</span>
          <span className="thermo-metric__unit">板</span>
          <DeltaChip diff={prev == null ? null : kpis.maxStreak - prev.maxStreak} />
        </MetricTile>
      </div>
      {trends ? <PercentileBlock trends={trends} /> : null}
      {trendSeries.length >= 2 ? (
        <TrendSpark points={trendSeries} />
      ) : (
        <div className="thermo-trend thermo-trend--pending">趋势线需 ≥2 个交易日（每日盘后写入情绪周期缓存后自动出现）</div>
      )}
      <div className="thermo-provenance" data-testid="thermo-provenance">
        <span>数据溯源</span>
        <ProvenanceLink metricKey="zt_count" asOf={asOf} label="查看涨停家数的数据溯源" />
        <ProvenanceLink metricKey="broken_rate" asOf={asOf} label="查看炸板率的数据溯源" />
        <ProvenanceLink metricKey="promo_1to2" asOf={asOf} label="查看 1进2 晋级率的数据溯源" />
      </div>
    </div>
  );
}
