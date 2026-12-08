import "./marketCommon.css";

export interface DistributionBucket { label: string; count: number; direction: "up" | "down" | "flat" }

export function DistributionBars({ buckets, max }: { buckets: DistributionBucket[]; max?: number }) {
  const peak = max ?? Math.max(1, ...buckets.map((b) => b.count));
  return (
    <div className="distribution-bars" data-testid="distribution-bars">
      {buckets.map((b) => (
        <div className={`distribution-bars__row distribution-bars__row--${b.direction}`} key={b.label}>
          <span className="distribution-bars__label">{b.label}</span>
          <span className="distribution-bars__track">
            <span className={`distribution-bars__fill distribution-bars__fill--${b.direction}`} style={{ width: `${Math.round((b.count / peak) * 100)}%` }} />
          </span>
          <span className="distribution-bars__count num">{b.count.toLocaleString()}</span>
        </div>
      ))}
    </div>
  );
}
