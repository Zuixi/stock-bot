import { useId, useMemo } from "react";
import type { SentimentIntradayPoint } from "@/shared/api/limitUp";
import "./marketCommon.css";

const W = 600, H = 72, PAD = 6;
const SH_TIME = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", hour12: false,
});
const fmtTime = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "--:--" : SH_TIME.format(d);
};

export function SentimentIntradayChart({ points }: { points: SentimentIntradayPoint[] }) {
  const gid = useId();
  const sorted = useMemo(() => [...points].sort((a, b) => Date.parse(a.capturedAt) - Date.parse(b.capturedAt)), [points]);

  if (sorted.length < 2) {
    return (
      <div className="intraday intraday--pending" data-testid="sentiment-intraday-empty">
        {sorted.length === 0 ? "暂无盘中分时点（交易时段每 5 分钟采集一次）" : "分时曲线需 ≥2 个采样点，当前仅 1 点"}
      </div>
    );
  }

  const ys = sorted.map((p) => p.ztCount);
  const min = Math.min(...ys), max = Math.max(...ys), span = max - min;
  const x = (i: number) => PAD + (i * (W - 2 * PAD)) / (sorted.length - 1);
  const y = (v: number) => (span === 0 ? H / 2 : H - PAD - ((v - min) / span) * (H - 2 * PAD));
  const line = sorted.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.ztCount).toFixed(1)}`).join(" ");
  const area = `${line} L${x(sorted.length - 1).toFixed(1)},${H - PAD} L${x(0).toFixed(1)},${H - PAD} Z`;
  const first = sorted[0], last = sorted[sorted.length - 1];
  const range = span === 0 ? `恒 ${max} 家` : `${min}–${max} 家`;

  return (
    <div className="intraday" data-testid="sentiment-intraday-chart">
      <div className="intraday__legend">
        <span className="intraday__key num"><i className="intraday__dot" />涨停 {last.ztCount}</span>
        <span className="intraday__note num">{fmtTime(first.capturedAt)}–{fmtTime(last.capturedAt)} · {sorted.length} 点 · {range}</span>
      </div>
      <svg
        className="intraday__svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
        aria-label={`盘中涨停家数分时：${fmtTime(first.capturedAt)} 至 ${fmtTime(last.capturedAt)} 共 ${sorted.length} 个采样点，区间 ${range}，最新 ${last.ztCount} 家`}
      >
        <title>盘中涨停家数分时（{sorted.length} 个采样点，最新 {last.ztCount} 家）</title>
        <defs>
          <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" style={{ stopColor: "var(--up)", stopOpacity: 0.18 }} />
            <stop offset="100%" style={{ stopColor: "var(--up)", stopOpacity: 0 }} />
          </linearGradient>
        </defs>
        <path d={area} fill={`url(#${gid})`} />
        <path d={line} className="intraday__line" vectorEffect="non-scaling-stroke" />
      </svg>
    </div>
  );
}
