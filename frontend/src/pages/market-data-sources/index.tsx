import { useQuery } from "@tanstack/react-query";
import { Alert, Space, Spin, Table, Tag, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { SectionCard } from "@/shared/ui";
import { fetchDataFreshness, type CoverageDomain } from "@/shared/api/dataFreshness";
import { fetchNorthbound } from "@/shared/api/marketData";
import {
  NORTHBOUND_QUERY, NORTHBOUND_SOURCE, normalizeSourceStatus, sourceStatusColor, sourceStatusText,
} from "@/shared/config/dataSourceCaliber";
import "./dataSources.css";

const CoverBadge = ({ row }: { row: CoverageDomain }) => {
  if (row.status !== "ok") {
    return <Tag color="red" data-testid={`coverage-status-${row.domain}`}>{row.status === "missing_table" ? "缺表" : "缺列"}</Tag>;
  }
  if (row.cover_pct == null) return <Tag data-testid={`coverage-status-${row.domain}`}>分母为空</Tag>;
  const color = row.cover_pct >= 99 ? "green" : row.cover_pct >= 50 ? "orange" : "red";
  return <Tag color={color} data-testid={`coverage-status-${row.domain}`}>{`${row.cover_pct.toFixed(2)}%`}</Tag>;
};

const COLUMNS: ColumnsType<CoverageDomain> = [
  {
    title: "数据域", dataIndex: "domain", key: "domain", width: 180,
    render: (domain: string, r) => (
      <Space direction="vertical" size={0}>
        <Typography.Text strong>{domain}</Typography.Text>
        <Typography.Text type="secondary" style={{ fontSize: 11 }}>{r.table} · {r.date_column}</Typography.Text>
      </Space>
    ),
  },
  { title: "覆盖率", dataIndex: "cover_pct", key: "cover_pct", width: 100, align: "right", sorter: (a, b) => (a.cover_pct ?? -1) - (b.cover_pct ?? -1), render: (_, r) => <CoverBadge row={r} /> },
  {
    title: "完整日 / 应有交易日", key: "days", width: 180, align: "right",
    render: (_, r) => (
      <Tooltip title={`完整日 = 该域判据认可的天数（其余域 == have_days）；有任何行的交易日 have_days = ${r.have_days}。${r.missing_days.length ? `窗口内缺 ${r.missing_days.length} 个交易日：${r.missing_days.slice(0, 5).join("、")}${r.missing_days.length > 5 ? " …" : ""}` : "窗口内无缺日。"}`}>
        <span className="ds-num num">{r.complete_days} / {r.trading_days}</span>
      </Tooltip>
    ),
  },
  { title: "窗口", key: "window", width: 200, render: (_, r) => <span className="ds-num num">{r.first_day ?? "--"} ~ {r.last_day ?? "--"}</span> },
  { title: "窗口内行数", dataIndex: "row_count", key: "row_count", width: 110, align: "right", sorter: (a, b) => a.row_count - b.row_count, render: (v: number) => <span className="ds-num num">{v.toLocaleString("zh-CN")}</span> },
];

export default function MarketDataSourcesPage() {
  const { data, isLoading, isError, error } = useQuery({ queryKey: ["market", "data-freshness"], queryFn: fetchDataFreshness, staleTime: 5 * 60_000 });
  const { data: northbound } = useQuery({ queryKey: NORTHBOUND_QUERY.key, queryFn: () => fetchNorthbound(NORTHBOUND_QUERY.days), staleTime: 5 * 60_000 });

  const coverage = data?.coverage ?? [];
  const failed = data?.failed_jobs ?? [];
  const refreshable = Object.entries(data?.domains ?? {});
  const stale = refreshable.filter(([, d]) => d.status !== "ok");
  const nbStatus = normalizeSourceStatus(northbound?.sourceStatus);

  const stats: Array<[string | number, string]> = [
    [coverage.length, "只读巡检域"],
    [refreshable.length, "可自愈对账域"],
    [data ? data.universe.toLocaleString("zh-CN") : "--", "股票名录（universe）"],
    [failed.length, "最近失败任务"],
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <SectionCard
        id="market-data-sources" title="数据版图 · 数据来源"
        asof={data?.expected_latest ?? undefined}
        quality={data?.degraded_calendar ? "partial" : "complete"}
        note={data ? `巡检日 ${data.as_of}` : undefined}
      >
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <div className="ds-stats" data-testid="data-sources-stats">
            {stats.map(([num, label]) => (
              <div className="ds-stat" key={label}>
                <div className="ds-stat__num num">{num}</div>
                <div className="ds-stat__label">{label}</div>
              </div>
            ))}
          </div>

          {isLoading ? (
            <div style={{ textAlign: "center", padding: 60 }}><Spin size="large" /></div>
          ) : isError ? (
            <Alert type="error" showIcon message="数据新鲜度巡检取不到" description={String(error)} />
          ) : (
            <>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                逐域覆盖率（只读巡检；cover_pct 以<b>完整日</b>为分子、该域区间内的<b>交易日</b>为分母）。「分母为空」= 该域还没有任何交易日窗口，<b>不是 0% 覆盖</b>。
              </Typography.Text>
              <div className="table-scroll">
                <Table<CoverageDomain> size="small" rowKey="domain" columns={COLUMNS} dataSource={coverage} pagination={false} scroll={{ x: "max-content" }} data-testid="data-coverage-table" />
              </div>
              <Typography.Text strong style={{ marginTop: 8 }}>可自愈对账域（缺日会被对账器回补）</Typography.Text>
              <div className="ds-refreshable" data-testid="refreshable-domains">
                {refreshable.length === 0 ? <Typography.Text type="secondary">无</Typography.Text> : refreshable.map(([name, d]) => (
                  <Tooltip key={name} title={`${d.latest_in_db ? `库内最新 ${d.latest_in_db}；` : "库内无数据；"}${d.missing_days.length ? `缺 ${d.missing_days.join("、")}` : "窗口内无缺日"}${d.partial_days.length ? `；不完整日 ${d.partial_days.join("、")}` : ""}`}>
                    <Tag color={d.status === "ok" ? "green" : "orange"}>{name} · {d.status}{d.latest_in_db ? ` · ${d.latest_in_db}` : ""}</Tag>
                  </Tooltip>
                ))}
              </div>
              {stale.length > 0 && (
                <Alert type="warning" showIcon data-testid="stale-domains-alert" message={`${stale.length} 个可自愈域不是 ok：${stale.map(([n, d]) => `${n}(${d.status})`).join("、")}`} />
              )}
            </>
          )}

          <div className="ds-northbound" data-testid="data-sources-northbound">
            <div className="ds-northbound__head">
              <Typography.Text strong style={{ fontSize: 13 }}>{NORTHBOUND_SOURCE.label}</Typography.Text>
              <Tag color={sourceStatusColor(NORTHBOUND_SOURCE, nbStatus)} style={{ fontSize: 11, lineHeight: "16px", padding: "0 6px", marginInlineEnd: 0 }} data-source-key={NORTHBOUND_SOURCE.key} data-source-status={nbStatus}>
                {sourceStatusText(NORTHBOUND_SOURCE, nbStatus)}
              </Tag>
            </div>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {NORTHBOUND_SOURCE.scope}{northbound?.asOf ? <>；库内最新 <span className="ds-num num">{northbound.asOf}</span></> : "；库内最新 --"}
            </Typography.Text>
            <Typography.Text type="secondary" style={{ fontSize: 11, display: "block", marginTop: 2 }}>
              产地 <code>{NORTHBOUND_SOURCE.upstream}</code>（公开行情页不披露供应商名，本页是运维向的来源登记，见 e2e/marketTrust.spec.ts 的门禁范围）
            </Typography.Text>
          </div>

          {failed.length > 0 && (
            <Alert
              type={failed.length > 5 ? "error" : "warning"} showIcon data-testid="failed-jobs-alert"
              message={`最近 ${failed.length} 个调度任务失败`}
              description={
                <ul className="ds-failed-list">
                  {failed.map((f) => (
                    <li key={`${f.job_id}-${f.at}`}>
                      <b>{f.job_id}</b> <span className="ds-num num">{f.at.slice(0, 19).replace("T", " ")}</span> <span className="ds-failed-error">{f.error}</span>
                    </li>
                  ))}
                </ul>
              }
            />
          )}

          <Typography.Paragraph type="secondary" style={{ marginBottom: 0, fontSize: 12 }}>
            口径：本页数据来自后端只读巡检端点 <code>GET /api/v1/market/data-freshness</code>（<code>apply=false</code>，绝不触发回补）。行情/估值/涨跌停价三类主域的「数据截至」以工作台各卡片的 as_of 徽标为准；本页只回答「我们接了哪些域、每个域在窗口内完整到哪一天」。上游来源（TuShare / 东财 / 巨潮等）与逐域内容说明见 <code>docs/design/landing-market-theme.md</code> 的「已下线」历史存档一节。
          </Typography.Paragraph>
        </Space>
      </SectionCard>
    </Space>
  );
}
