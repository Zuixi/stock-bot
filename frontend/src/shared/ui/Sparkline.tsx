import { useId } from "react";

export interface SparklineProps {
  values: Array<number | null>;
  width?: number;
  height?: number;
  color: string;
  strokeWidth?: number;
  showEndDot?: boolean;
}

export function Sparkline({ values, width = 72, height = 20, color, strokeWidth = 1.5, showEndDot = true }: SparklineProps) {
  const clipId = useId().replace(/:/g, "");
  const pts = values.map((v, i) => ({ v, i })).filter((p): p is { v: number; i: number } => p.v != null && Number.isFinite(p.v));
  if (pts.length < 2) {
    return (
      <svg width={width} height={height} aria-hidden="true" focusable="false">
        <line x1={0} y1={height / 2} x2={width} y2={height / 2} stroke={color} strokeOpacity={0.25} strokeWidth={1} />
      </svg>
    );
  }
  const min = Math.min(...pts.map((p) => p.v)), max = Math.max(...pts.map((p) => p.v));
  const span = max - min || 1, pad = strokeWidth + 1;
  const x = (i: number) => (values.length <= 1 ? 0 : (i / (values.length - 1)) * (width - pad * 2) + pad);
  const y = (v: number) => height - pad - ((v - min) / span) * (height - pad * 2);
  const segments: string[] = [];
  let cur: string[] = [];
  values.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) { if (cur.length) segments.push(cur.join(" ")); cur = []; return; }
    cur.push(`${x(i).toFixed(2)},${y(v).toFixed(2)}`);
  });
  if (cur.length) segments.push(cur.join(" "));
  const last = pts[pts.length - 1];
  return (
    <svg width={width} height={height} aria-hidden="true" focusable="false">
      <defs><clipPath id={clipId}><rect x={0} y={0} width={width} height={height} /></clipPath></defs>
      <g clipPath={`url(#${clipId})`}>
        {segments.map((points, i) => (
          <polyline key={i} points={points} fill="none" stroke={color} strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" opacity={0.9} />
        ))}
        {showEndDot && <circle cx={x(last.i)} cy={y(last.v)} r={1.8} fill={color} />}
      </g>
    </svg>
  );
}
