import { formatAsOfDate } from "./date";
import "./SectionCard.css";

export interface FreshnessNoteProps {
  asOf?: string | null;
  quality?: string | null;
  staleDays?: number | null;
  sourceStatus?: string | null;
}

export function qualityBadgeText(quality?: string | null): string | null {
  return quality === "complete" ? "收盘" : quality === "partial" ? "未完整" : quality === "fallback" ? "按最近完整日" : null;
}

export function freshnessBadges({ quality, staleDays, sourceStatus }: FreshnessNoteProps): string[] {
  const badges: string[] = [];
  const q = qualityBadgeText(quality);
  if (q) badges.push(q);
  if (staleDays != null && staleDays > 0) badges.push(`${staleDays} 天前`);
  if (sourceStatus === "discontinued") badges.push("数据源已停更");
  return badges;
}

export function FreshnessNote({ asOf, quality, staleDays, sourceStatus }: FreshnessNoteProps) {
  if (!asOf) return null;
  return (
    <div className="section-card__asof">
      数据截至 {formatAsOfDate(asOf)}
      {freshnessBadges({ asOf, quality, staleDays, sourceStatus }).map((text) => (
        <span className="section-card__quality" key={text}>{text}</span>
      ))}
    </div>
  );
}
