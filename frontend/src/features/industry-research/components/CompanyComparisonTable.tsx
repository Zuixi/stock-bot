import { useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { Alert, Table, Tag } from "antd";
import type { ColumnsType, ColumnType } from "antd/es/table";
import { useQuery } from "@tanstack/react-query";
import { fetchIndustryCompanies, type CompanyRow } from "@/shared/api/industryResearch";
import { SourceBadge } from "@/features/industry-research/components/SourceBadge";

const FIXED_FIELDS: Record<string, keyof CompanyRow> = {
  symbol: "symbol", name: "name", latest_price: "latestPrice", total_mv_yi: "totalMvYi", pe_ttm: "peTtm", pb: "pb",
};

const readCell = (row: CompanyRow, key: string): number | string | null =>
  key in FIXED_FIELDS ? (row[FIXED_FIELDS[key]] as number | string | null) : (row.metrics[key] ?? null);

const formatCell = (v: number | string | null): string =>
  v == null ? "—" : typeof v === "string" ? v : v.toLocaleString("zh-CN", { maximumFractionDigits: Math.abs(v) >= 1000 ? 0 : 2 });

export function CompanyComparisonTable({ industryKey }: { industryKey: string }) {
  const navigate = useNavigate();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["industry-companies", industryKey],
    queryFn: () => fetchIndustryCompanies(industryKey),
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });

  const columns: ColumnsType<CompanyRow> = useMemo(
    () =>
      (data?.columns ?? []).map((col): ColumnType<CompanyRow> => {
        const read = (row: CompanyRow) => readCell(row, col.key);
        return {
          title: (
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              {col.label}
              {col.tier && <SourceBadge tier={col.tier} />}
            </span>
          ),
          key: col.key,
          align: col.numeric ? "right" : "left",
          render: (_: unknown, row: CompanyRow) => {
            if (col.key === "name") {
              return (
                <span>
                  {row.name}
                  {row.hasCompanyData && (
                    <Tag color="purple" style={{ marginLeft: 6, fontSize: 10, lineHeight: "14px", paddingInline: 4 }}>跟踪中</Tag>
                  )}
                </span>
              );
            }
            const value = read(row);
            return (
              <span
                className={col.numeric ? "num" : undefined}
                style={{ fontFamily: col.numeric ? '"Bahnschrift","Segoe UI",sans-serif' : undefined, color: value === null ? "#c9cdd4" : undefined }}
              >
                {formatCell(value)}
              </span>
            );
          },
          sorter: (a, b) => {
            const av = read(a), bv = read(b);
            if (av === null) return -1;
            if (bv === null) return 1;
            return typeof av === "number" && typeof bv === "number" ? av - bv : String(av).localeCompare(String(bv));
          },
        };
      }),
    [data]
  );

  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        message="成分股数据加载失败"
        description={error.message}
        action={<a onClick={() => refetch()} style={{ cursor: "pointer" }}>重试</a>}
      />
    );
  }

  return (
    <Table<CompanyRow>
      rowKey="symbol"
      size="small"
      loading={isLoading}
      columns={columns}
      dataSource={data?.rows ?? []}
      pagination={false}
      scroll={{ x: "max-content" }}
      locale={{ emptyText: "该行业暂无成分股数据" }}
      onRow={(r) => ({ onClick: () => navigate(`/company/${r.symbol}`), style: { cursor: "pointer" } })}
    />
  );
}
