import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Alert, Breadcrumb, Button, Card, Empty, Space, Tag, Typography } from "antd";
import type { TableProps } from "antd";
import { LoginOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { StockTable } from "@/features/market/components/StockTable";
import type { StockRecord } from "@/shared/types";
import { fetchStocksByTag } from "@/shared/api/userTags";
import { useAuth } from "@/features/auth";

type SortState = { sortBy?: keyof StockRecord; sortOrder?: "asc" | "desc" };

export function TagsPanel({ tagName }: { tagName: string }) {
  const navigate = useNavigate();
  const { user, isAuthenticated } = useAuth();
  const decoded = decodeURIComponent(tagName ?? "");
  const [sort, setSort] = useState<SortState>({ sortBy: "symbol", sortOrder: "asc" });

  const { data: stocks = [], isLoading } = useQuery({
    queryKey: ["tag-stocks", user?.id, decoded],
    queryFn: () => fetchStocksByTag(decoded),
    enabled: Boolean(decoded && isAuthenticated && user?.id),
    staleTime: 5 * 60_000,
  });

  const displayStocks = useMemo(() => {
    if (!sort.sortBy) return stocks;
    const dir = sort.sortOrder === "asc" ? 1 : -1;
    return [...stocks].sort((a, b) => {
      const av = a[sort.sortBy!] ?? 0;
      const bv = b[sort.sortBy!] ?? 0;
      return av > bv ? dir : av < bv ? -dir : 0;
    });
  }, [stocks, sort]);

  const onTableChange: TableProps<StockRecord>["onChange"] = (_p, _f, sorter) => {
    if (!Array.isArray(sorter) && sorter.field) {
      setSort({ sortBy: sorter.field as keyof StockRecord, sortOrder: sorter.order === "ascend" ? "asc" : "desc" });
    }
  };

  if (!isAuthenticated) {
    return (
      <Card>
        <Alert
          type="warning"
          showIcon
          message="请先登录"
          description={
            <Space align="center" style={{ marginTop: 8 }}>
              <span>自定义标签为私有数据，请登录后查看对应个股。</span>
              <Button type="primary" size="small" icon={<LoginOutlined />} onClick={() => navigate("/login")}>立即登录</Button>
            </Space>
          }
        />
      </Card>
    );
  }
  if (!decoded) return <Card><Empty description="标签不存在" /></Card>;

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Breadcrumb items={[{ title: <a onClick={() => navigate("/me?tab=tags")}>我的</a> }, { title: decoded }]} />
      <Card title={<Space><Typography.Text strong>{decoded}</Typography.Text><Tag color="green">{stocks.length} 只个股</Tag></Space>} size="small">
        {stocks.length === 0 && !isLoading ? (
          <Empty description="该标签下暂无股票" />
        ) : (
          <StockTable
            data={displayStocks}
            onChange={onTableChange}
            sortBy={sort.sortBy}
            sortOrder={sort.sortOrder === "asc" ? "ascend" : "descend"}
            loading={isLoading}
          />
        )}
      </Card>
    </Space>
  );
}
