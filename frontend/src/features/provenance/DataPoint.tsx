import { NumberText } from "@/shared/ui/NumberText";
import { ProvenanceLink } from "./ProvenanceLink";

interface Props {
  value: number | undefined | null;
  metricKey: string;
  asOf?: string | null;
  scopeKey?: string | null;
  unit?: "yuan" | "cap";
  precision?: number;
}

export function DataPoint({ value, metricKey, asOf, scopeKey, unit, precision }: Props) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 2 }}>
      <NumberText value={value} unit={unit} precision={precision} />
      <ProvenanceLink metricKey={metricKey} asOf={asOf} scopeKey={scopeKey} />
    </span>
  );
}
