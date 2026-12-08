import { Children, type CSSProperties, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { DeltaAbsText, DeltaText } from "./DeltaText";
import { TRIPLET_GRID_TEMPLATE, TRIPLET_ORDER } from "./instrumentTriplet";
import "./DataRow.css";

export interface DataRowProps {
  logo?: ReactNode;
  title: string;
  ticker?: string;
  value?: string;
  unit?: string;
  href?: string;
  delta?: number | null;
  valuePlaceholder?: string;
  change?: number | null;
  changePlaceholder?: string;
  variant?: "stack" | "triplet";
}

export function DataRow({
  logo, title, ticker, value, unit, href, delta, valuePlaceholder, change, changePlaceholder, variant = "stack",
}: DataRowProps) {
  const hasValue = value !== undefined && value !== "";
  const displayValue = hasValue ? value : valuePlaceholder;
  const hasChange = change != null && !Number.isNaN(change);
  const body = (
    <>
      <span className="datarow__id">
        {logo}
        <span className="datarow__names">
          <span className="datarow__title">{title}</span>
          {ticker && <span className="datarow__ticker">{ticker}</span>}
        </span>
      </span>
      <span
        className={`datarow__val num${variant === "triplet" ? " datarow__val--triplet" : ""}`}
        style={variant === "triplet" ? ({ gridTemplateColumns: TRIPLET_GRID_TEMPLATE } as CSSProperties) : undefined}
      >
        {displayValue !== undefined && (
          <span className={`datarow__price datarow__slot--${TRIPLET_ORDER[0]}`}>
            {displayValue}{hasValue && unit && <span className="datarow__unit"> {unit}</span>}
          </span>
        )}
        {(hasChange || changePlaceholder !== undefined) && (
          <span className={`datarow__chg datarow__slot--${TRIPLET_ORDER[1]}`}>
            {hasChange ? <DeltaAbsText value={change} /> : <span className="delta-abs delta--flat num">{changePlaceholder}</span>}
          </span>
        )}
        <span className={`datarow__pct datarow__slot--${TRIPLET_ORDER[2]}`}><DeltaText value={delta} /></span>
      </span>
    </>
  );
  return href ? <Link className="datarow" to={href}>{body}</Link> : <div className="datarow">{body}</div>;
}

export interface DataRowListProps {
  columns?: 1 | 2 | 3;
  children: ReactNode;
}

export function DataRowList({ columns = 1, children }: DataRowListProps) {
  if (columns === 1) return <>{children}</>;
  return <div className={`datarow-grid datarow-grid--${columns}`} data-columns={columns} data-rows={Children.count(children)}>{children}</div>;
}
