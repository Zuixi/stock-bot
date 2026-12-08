import type { ReactNode } from "react";
import "./marketCommon.css";

export interface MarketSectionProps {
  title: string; extra?: ReactNode; dimensionStrip?: ReactNode;
  children: ReactNode; id?: string; testId?: string;
}

export function MarketSection({ title, extra, dimensionStrip, children, id, testId }: MarketSectionProps) {
  return (
    <section className="market-section" id={id} data-testid={testId}>
      <header className="market-section__head">
        <h2 className="market-section__title">{title}</h2>
        {extra ? <div className="market-section__extra">{extra}</div> : null}
      </header>
      {dimensionStrip ? (
        <div className="market-section__dimensions" data-testid={testId ? `${testId}-dimensions` : undefined}>{dimensionStrip}</div>
      ) : null}
      <div className="market-section__body">{children}</div>
    </section>
  );
}
