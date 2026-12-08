import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Alert, Breadcrumb, Card, Empty, Space, Table, Tag, Typography } from "antd";
import type { TableProps } from "antd";
import { useQuery } from "@tanstack/react-query";
import { DeltaText } from "@/shared/ui/DeltaText";
import { fetchIndustryMembers, type IndustryMember } from "@/shared/api/swDrilldown";
import { IndustryMetricStrip } from "@/features/market/components/IndustryMetricStrip";
import { IndustryScd2Header } from "@/pages/market-industry-level2/drillShared";

const DASH = "--";
const fmtNum = (v: number | null, d = 2) => (v == null ? DASH : v.toFixed(d));
const fmtScale = (v: number | null) =>
  v == null ? DASH : Math.abs(v) >= 1e8 ? `${(v / 1e8).toFixed(2)}亿` : Math.abs(v) >= 1e4 ? `${(v / 1e4).toFixed(2)}万` : v.toFixed(0);

const COLUMNS: TableProps<IndustryMember>["columns"] = [
  { title: "代码", dataIndex: "symbol", key: "symbol", fixed: "left", render: (s: string) => <Link to={`/company/${s}`}>{s}</Link> },
  { title: "名称", dataIndex: "name", key: "name", render: (v: string | null) => v ?? DASH },
  { title: "开/高/低/收", key: "kline", render: (_, r) => `${fmtNum(r.open)} / ${fmtNum(r.high)} / ${fmtNum(r.low)} / ${fmtNum(r.close)}` },
  { title: "涨跌幅", dataIndex: "pct_chg", key: "pct_chg", sorter: true, render: (v: number | null) => <DeltaText value={v} /> },
  { title: "换手率", dataIndex: "turnover_rate", key: "turnover_rate", sorter: true, render: (v: number | null) => `${fmtNum(v)}%` },
  { title: "成交量", dataIndex: "volume", key: "volume", sorter: true, render: fmtScale },
  { title: "量比", dataIndex: "volume_ratio", key: "volume_ratio", sorter: true, render: (v: number | null) => fmtNum(v) },
  { title: "振幅", dataIndex: "amplitude", key: "amplitude", sorter: true, render: (v: number | null) => `${fmtNum(v)}%` },
  { title: "成交额", dataIndex: "amount", key: "amount", sorter: true, render: fmtScale },
  { title: "归属区间（SCD2）", key: "period", render: (_, r) => <Typography.Text type="secondary" style={{ fontSize: 12 }}>{r.effective_from} ~ {r.effective_to ?? "至今"}</Typography.Text> },
];

export default function IndustryLevel4Page() {
  const navigate = useNavigate();
  const { level1Code = "", level2Code = "", level3Code = "" } = useParams();
  const [sort, setSort] = useState<{ by: keyof IndustryMember | null; order: "asc" | "desc" }>({ by: null, order: "asc" });
  const [asOf, setAsOf] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["sw-drill-members", level1Code, level2Code, level3Code, asOf],
    queryFn: () => fetchIndustryMembers({ level1Code, level2Code, level3Code, asOf: asOf ?? undefined }),
    enabled: Boolean(level1Code && level2Code && level3Code),
    staleTime: 30_000,
  });

  const rows = useMemo(() => {
    const items = data?.items ?? [];
    if (!sort.by) return items;
    const dir = sort.order === "asc" ? 1 : -1;
    const key = sort.by;
    return [...items].sort((a, b) => {
      const av = a[key], bv = b[key];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      return av > bv ? dir : av < bv ? -dir : 0;
    });
  }, [data?.items, sort]);

  const onTableChange: TableProps<IndustryMember>["onChange"] = (_p, _f, sorter) => {
    setSort(!Array.isArray(sorter) && sorter.field
      ? { by: sorter.field as keyof IndustryMember, order: sorter.order === "ascend" ? "asc" : "desc" }
      : { by: null, order: "asc" });
  };

  const chain = data?.chain ?? [];
  const title = chain.length ? chain[chain.length - 1].name : level3Code;

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Breadcrumb items={[
        { title: <Link to="/market">市场</Link> },
        { title: <Link to={`/market/industry/${level1Code}`}>{chain[0]?.name ?? level1Code}</Link> },
        { title: <Link to={`/market/industry/${level1Code}/${level2Code}`}>{chain[1]?.name ?? level2Code}</Link> },
        { title },
      ]} />
      {error && <Alert type="error" showIcon message="行业成分读取失败" description={error instanceof Error ? error.message : undefined} />}
      <IndustryScd2Header meta={data} onPickDay={setAsOf} />
      <Card title={`${title} · 7 项行情字段（行业聚合）`} size="small"><IndustryMetricStrip metrics={data?.metrics ?? null} /></Card>
      <Card title={`${title} · 成分股（${rows.length}）`} size="small" extra={<Tag color="geekblue">按 {data?.scd2_as_of ?? "—"} 的分类归属还原</Tag>}>
        {rows.length ? (
          <Table<IndustryMember>
            rowKey="symbol" size="small" columns={COLUMNS} dataSource={rows} loading={isLoading}
            onChange={onTableChange} pagination={{ pageSize: 50, showSizeChanger: false }} scroll={{ x: 1100 }}
          />
        ) : (
          <Empty description={isLoading ? "加载中…" : data?.scd2_available ? "该三级行业在所选归属口径日无成分股" : "分类归属数据尚未接入（不是「当日无成分」）"} />
        )}
      </Card>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        返回 <a onClick={() => navigate(`/market/industry/${level1Code}/${level2Code}`)}>二级行业</a>
      </Typography.Text>
    </Space>
  );
}
