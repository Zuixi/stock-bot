import { useMemo, useState } from "react";
import { Alert } from "antd";
import type { TableProps } from "antd";
import type { StockRecord } from "@/shared/types";
import { IndustryAsOfBar } from "@/features/market/components/IndustryMetricStrip";
import type { Scd2Coverage } from "@/shared/api/swDrilldown";

export type StockSort = { sortBy?: keyof StockRecord; sortOrder?: "asc" | "desc" };

export function useSortedEnrichedStocks(basic: StockRecord[], enriched: StockRecord[]) {
  const [sort, setSort] = useState<StockSort>({ sortBy: "symbol", sortOrder: "asc" });
  const stocks = useMemo(() => {
    const map = new Map(enriched.map((s) => [s.symbol, s]));
    const merged = basic.map((s) => map.get(s.symbol) ?? s);
    if (!sort.sortBy) return merged;
    const dir = sort.sortOrder === "asc" ? 1 : -1;
    const key = sort.sortBy;
    return [...merged].sort((a, b) => {
      const av = a[key] ?? 0, bv = b[key] ?? 0;
      return av > bv ? dir : av < bv ? -dir : 0;
    });
  }, [basic, enriched, sort]);

  const onTableChange: TableProps<StockRecord>["onChange"] = (_p, _f, sorter) => {
    if (!Array.isArray(sorter) && sorter.field) {
      setSort({ sortBy: sorter.field as keyof StockRecord, sortOrder: sorter.order === "ascend" ? "asc" : "desc" });
    }
  };
  return { stocks, sort, onTableChange };
}

interface Scd2Meta {
  as_of: string | null;
  as_of_quality: string;
  as_of_reason: string | null;
  scd2_as_of: string | null;
  scd2_available: boolean;
  scd2_note: string | null;
  scd2_coverage?: Scd2Coverage | null;
}

export function IndustryScd2Header({ meta, onPickDay }: { meta?: Scd2Meta; onPickDay?: (day: string | null) => void }) {
  if (!meta) return null;
  return (
    <>
      <IndustryAsOfBar
        asOf={meta.as_of} asOfQuality={meta.as_of_quality} asOfReason={meta.as_of_reason}
        scd2AsOf={meta.scd2_as_of} scd2Available={meta.scd2_available}
        scd2Note={meta.scd2_note} scd2Coverage={meta.scd2_coverage} onPickDay={onPickDay}
      />
      {!meta.scd2_available && <Alert type="warning" showIcon message="分类归属尚无 SCD2 数据" description={meta.scd2_note} />}
    </>
  );
}
