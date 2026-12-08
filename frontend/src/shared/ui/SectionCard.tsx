import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { FreshnessNote } from "./FreshnessNote";
import "./SectionCard.css";

export interface SectionCardProps {
  id?: string;
  title: string;
  moreHref?: string;
  moreText?: string;
  asof?: string | null;
  quality?: string | null;
  staleDays?: number | null;
  sourceStatus?: string | null;
  note?: string | null;
  children: ReactNode;
}

export function SectionCard({
  id, title, moreHref, moreText = "查看全部", asof, quality, staleDays, sourceStatus, note, children,
}: SectionCardProps) {
  return (
    <section className="section-card" id={id} data-testid={`section-${id ?? title}`}>
      <header className="section-card__head">
        <h3 className="section-card__title">
          {title}
          {note && <span className="section-card__asof-label">{note}</span>}
        </h3>
        {moreHref && <Link className="section-card__more" to={moreHref}>{moreText} ›</Link>}
      </header>
      <FreshnessNote asOf={asof} quality={quality} staleDays={staleDays} sourceStatus={sourceStatus} />
      <div className="section-card__body">{children}</div>
    </section>
  );
}
