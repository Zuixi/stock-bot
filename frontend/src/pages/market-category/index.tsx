import { Typography, Card, Alert } from "antd";
import { useState, useMemo, useEffect } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { TableProps } from "antd";
import { MarketFilters } from "@/features/market/components/MarketFilters";
import { StockTable } from "@/features/market/components/StockTable";
import { fetchStocksMerged, fetchStocksMergedEnriched } from "@/shared/api/stocks";
import type { Exchange, StockRecord } from "@/shared/types";

export default function CategoryPage() {
  const [filters, setFilters] = useState<{ exchange?: Exchange }>({});
  const [sort, setSort] = useState<{ sortBy?: keyof StockRecord; sortOrder?: "asc" | "desc" }>({ sortBy: "symbol", sortOrder: "asc" });
  const [pagination, setPagination] = useState({ page: 1, pageSize: 20 });

  useEffect(() => { setPagination({ page: 1, pageSize: 20 }); }, [filters.exchange]);
  useEffect(() => { setPagination((p) => ({ ...p, page: 1 })); }, [sort.sortBy, sort.sortOrder]);

  const isFinancialSort = Boolean(sort.sortBy && sort.sortBy !== "symbol" && sort.sortBy !== "name");
  const { data: remoteStocks, isFetching, error } = useQuery({
    queryKey: ["market-category-stocks", filters.exchange, pagination.page, pagination.pageSize],
    queryFn: () => fetchStocksMerged({ exchange: filters.exchange, page: pagination.page, page_size: pagination.pageSize }),
    enabled: !isFinancialSort,
    placeholderData: keepPreviousData,
  });
  const { data: enrichedStocks, isFetching: enrichedFetching } = useQuery({
    queryKey: ["market-category-stocks-enriched", filters.exchange, pagination.page, pagination.pageSize, ...(isFinancialSort ? [sort.sortBy, sort.sortOrder] : [])],
    queryFn: () => fetchStocksMergedEnriched({
      exchange: filters.exchange, page: pagination.page, page_size: pagination.pageSize,
      ...(isFinancialSort && { sort_by: sort.sortBy as string, sort_order: sort.sortOrder }),
    }),
    enabled: Boolean(isFinancialSort || remoteStocks?.items?.length),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });

  const data = useMemo(() => {
    if (isFinancialSort) return enrichedStocks?.items ?? [];
    const map = new Map((enrichedStocks?.items ?? []).map((s) => [s.symbol, s]));
    return (remoteStocks?.items ?? []).map((s) => map.get(s.symbol) ?? s);
  }, [remoteStocks?.items, enrichedStocks?.items, isFinancialSort]);

  const handleTableChange: TableProps<StockRecord>["onChange"] = (tp, _f, sorter) => {
    const pageSize = tp.pageSize ?? pagination.pageSize;
    const hasSort = !Array.isArray(sorter) && sorter.field;
    const page = hasSort ? 1 : (tp.current ?? pagination.page);
    setPagination((prev) => (prev.page === page && prev.pageSize === pageSize ? prev : { page, pageSize }));
    if (hasSort) setSort({ sortBy: sorter.field as keyof StockRecord, sortOrder: sorter.order === "ascend" ? "asc" : "desc" });
  };

  return (
    <div>
      <Typography.Title level={4}>分类市场</Typography.Title>
      <Card size="small" style={{ marginBottom: 16 }}><MarketFilters value={filters} onChange={setFilters} /></Card>
      {error && (
        <Alert type="error" showIcon style={{ marginBottom: 16 }} message="后端数据读取失败" description={error instanceof Error ? error.message : "请检查 backend 服务是否正常"} />
      )}
      <StockTable
        data={data}
        total={isFinancialSort ? (enrichedStocks?.total ?? 0) : (remoteStocks?.total ?? 0)}
        current={pagination.page}
        pageSize={pagination.pageSize}
        loading={isFinancialSort ? enrichedFetching : isFetching}
        sortBy={sort.sortBy}
        sortOrder={sort.sortOrder === "asc" ? "ascend" : "descend"}
        onChange={handleTableChange}
      />
    </div>
  );
}
