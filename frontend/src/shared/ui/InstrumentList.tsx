import type { ReactNode } from "react";
import "./InstrumentList.css";

export interface InstrumentIdentityProps {
  symbol: string;
  name: ReactNode;
}

export function InstrumentIdentity({ symbol, name }: InstrumentIdentityProps) {
  return (
    <span className="inst-identity">
      <span className="inst-identity__name">{name}</span>
      <span className="inst-identity__code num">{symbol}</span>
    </span>
  );
}
