import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Alert,
  Badge,
  Button,
  Card,
  Col,
  Input,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import {
  FundOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
  SwapOutlined,
} from "@ant-design/icons";
import {
  fetchCompanyCompare,
  fetchCompanyScreener,
  type CompanyScreenerItem,
  type PeerMetricItem,
} from "@/shared/api/company";
import { ChangeText, fmtFixed, fmtMultiple, fmtRatioX, fmtYi, formatCnDate } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import "../company.css";

const SORT_OPTIONS = [
  { label: "按总市值降序", value: "market_cap_yi:desc" },
  { label: "按 ROE 降序", value: "roe:desc" },
  { label: "按 PE(TTM) 升序", value: "pe_ttm:asc" },
  { label: "按股息率降序", value: "dv_ratio:desc" },
  { label: "按净现比降序", value: "ocf_to_net_profit:desc" },
  { label: "按涨跌幅降序", value: "change_percent:desc" },
];

export function CompanyScreenerPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { colors } = useTheme();
  const [keyword, setKeyword] = useState("");
  const [debouncedKeyword, setDebouncedKeyword] = useState("");
  const [swL1, setSwL1] = useState<string>(() => searchParams.get("sw_l1") || "ALL");
  const [excludeRedFlags, setExcludeRedFlags] = useState(false);
  const [qualityOnly, setQualityOnly] = useState(false);
  const [noUpcomingUnlock, setNoUpcomingUnlock] = useState(false);
  const [sortPair, setSortPair] = useState("market_cap_yi:desc");
  const [page, setPage] = useState(1);
  const [selectedSymbols, setSelectedSymbols] = useState<string[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);

  useEffect(() => {
    const paramSw = searchParams.get("sw_l1") || "ALL";
    setSwL1((prev) => {
      if (prev !== paramSw) setPage(1);
      return paramSw;
    });
  }, [searchParams]);

  const handleSwL1Change = (next: string) => {
    setSwL1(next);
    setPage(1);
    const updated = new URLSearchParams(searchParams);
    if (next === "ALL") updated.delete("sw_l1");
    else updated.set("sw_l1", next);
    setSearchParams(updated, { replace: true });
  };

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const next = keyword.trim();
      setDebouncedKeyword((prev) => {
        if (prev !== next) setPage(1);
        return next;
      });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [keyword]);

  const [sortBy, sortOrder] = sortPair.split(":");
  const screenerQuery = useQuery({
    queryKey: [
      "company-screener",
      debouncedKeyword,
      swL1,
      excludeRedFlags,
      qualityOnly,
      noUpcomingUnlock,
      sortBy,
      sortOrder,
      page,
    ],
    queryFn: () =>
      fetchCompanyScreener({
        keyword: debouncedKeyword || undefined,
        sw_l1: swL1 === "ALL" ? undefined : swL1,
        exclude_red_flags: excludeRedFlags,
        quality_only: qualityOnly,
        no_upcoming_unlock: noUpcomingUnlock,
        sort_by: sortBy,
        sort_order: sortOrder,
        page,
        page_size: 30,
      }),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });

  const compareQuery = useQuery({
    queryKey: ["company-compare", selectedSymbols.join(",")],
    queryFn: () => fetchCompanyCompare(selectedSymbols),
    enabled: compareOpen && selectedSymbols.length >= 2,
  });

  const data = screenerQuery.data;
  const items = data?.items ?? [];
  const swOptions = useMemo(
    () => [
      { label: "全部申万一级", value: "ALL" },
      ...(data?.sw_l1_options ?? []).map((n) => ({ label: n, value: n })),
    ],
    [data?.sw_l1_options]
  );

  const highRiskOnPage = useMemo(
    () => items.filter((it) => it.red_flag_high_count > 0).length,
    [items]
  );
  const workbenchOnPage = useMemo(
    () => items.filter((it) => Boolean(it.industry_workbench_key)).length,
    [items]
  );

  const columns: ColumnsType<CompanyScreenerItem> = [
    {
      title: "标的",
      key: "name",
      fixed: "left",
      width: 175,
      render: (_, r) => (
        <Space size={6}>
          <Typography.Link
            strong
            onClick={(e) => {
              e.stopPropagation();
              navigate(`/company/${r.symbol}`);
            }}
          >
            {r.name}
          </Typography.Link>
          <span className="num" style={{ fontSize: 12, color: colors.textSecondary }}>
            {r.symbol}
          </span>
          {r.industry_workbench_key && (
            <Tag color="blue" style={{ marginInlineEnd: 0, fontSize: 10 }}>
              工作台
            </Tag>
          )}
        </Space>
      ),
    },
    {
      title: "申万分类",
      key: "sw",
      width: 150,
      ellipsis: true,
      render: (_, r) => (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {r.sw_l3 || r.sw_l2 || r.sw_l1 || "--"}
        </Typography.Text>
      ),
    },
    {
      title: "排雷灯",
      key: "redflags",
      width: 108,
      align: "center",
      render: (_, r) =>
        r.red_flag_high_count > 0 ? (
          <Tag color="error">{r.red_flag_high_count} 高危</Tag>
        ) : r.red_flag_medium_count > 0 ? (
          <Tag color="warning">{r.red_flag_medium_count} 关注</Tag>
        ) : (
          <Tag color="success">清洁</Tag>
        ),
    },
    {
      title: "最新价",
      dataIndex: "latest_price",
      width: 90,
      align: "right",
      render: (v: number | null) => <span className="num">{fmtFixed(v, 2)}</span>,
    },
    {
      title: "涨跌幅",
      dataIndex: "change_percent",
      width: 92,
      align: "right",
      render: (v: number | null) => <ChangeText value={v} />,
    },
    {
      title: "总市值",
      dataIndex: "market_cap_yi",
      width: 100,
      align: "right",
      render: (v: number | null) => <span className="num">{fmtYi(v, 1)}</span>,
    },
    {
      title: "PE(TTM)",
      dataIndex: "pe_ttm",
      width: 88,
      align: "right",
      render: (v: number | null) => <span className="num">{fmtMultiple(v, 1)}</span>,
    },
    {
      title: "PB",
      dataIndex: "pb",
      width: 76,
      align: "right",
      render: (v: number | null) => <span className="num">{fmtMultiple(v, 2)}</span>,
    },
    {
      title: "ROE",
      dataIndex: "roe",
      width: 86,
      align: "right",
      render: (v: number | null) => <span className="num">{fmtFixed(v, 1, "%")}</span>,
    },
    {
      title: "营收 / 净利同比",
      key: "growth",
      width: 148,
      align: "right",
      render: (_, r) => (
        <Space size={4}>
          <ChangeText value={r.revenue_yoy} style={{ fontSize: 12 }} />
          <span style={{ color: colors.textSecondary }}>/</span>
          <ChangeText value={r.profit_yoy} style={{ fontSize: 12 }} />
        </Space>
      ),
    },
    {
      title: "净现比",
      dataIndex: "ocf_to_net_profit",
      width: 82,
      align: "right",
      render: (v: number | null) => (
        <span
          className="num"
          style={{
            color:
              v == null
                ? colors.textSecondary
                : v < 0.8
                  ? colors.up
                  : colors.down,
          }}
        >
          {fmtRatioX(v, 2)}
        </span>
      ),
    },
    {
      title: "90日解禁",
      dataIndex: "upcoming_float_90d_ratio",
      width: 90,
      align: "right",
      render: (v: number | null) =>
        v != null && v > 0 ? (
          <Tag color={v >= 5 ? "error" : "warning"}>{fmtFixed(v, 2, "%")}</Tag>
        ) : (
          <Typography.Text type="secondary">--</Typography.Text>
        ),
    },
  ];

  const compareRows = useMemo(() => {
    const peers: PeerMetricItem[] = compareQuery.data?.items ?? [];
    if (!peers.length) return [];
    const defs: Array<[string, (p: PeerMetricItem) => string]> = [
      ["最新价", (p) => fmtFixed(p.latest_price, 2)],
      ["总市值", (p) => fmtYi(p.market_cap_yi, 1)],
      ["企业价值 EV", (p) => fmtYi(p.ev_yi, 1)],
      ["PE(TTM)", (p) => fmtMultiple(p.pe_ttm, 1)],
      ["PB", (p) => fmtMultiple(p.pb, 2)],
      ["PS(TTM)", (p) => fmtMultiple(p.ps_ttm, 2)],
      ["ROE", (p) => fmtFixed(p.roe, 1, "%")],
      ["毛利率", (p) => fmtFixed(p.gross_margin, 1, "%")],
      ["净利率", (p) => fmtFixed(p.net_margin, 1, "%")],
      ["营收同比", (p) => fmtFixed(p.revenue_yoy, 1, "%")],
      ["净利润同比", (p) => fmtFixed(p.profit_yoy, 1, "%")],
      ["净现比 (OCF/NP)", (p) => fmtRatioX(p.ocf_to_net_profit, 2)],
    ];
    return defs.map(([label, read]) => {
      const row: Record<string, string> = { key: label, metric: label };
      for (const p of peers) row[p.symbol] = read(p);
      return row;
    });
  }, [compareQuery.data]);

  return (
    <div data-testid="company-screener-page" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Row gutter={[12, 12]}>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="覆盖标的池" value={data?.total ?? 0} suffix="家" />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="当前页红线预警"
              value={highRiskOnPage}
              suffix="家"
              valueStyle={{ color: highRiskOnPage > 0 ? colors.up : colors.down }}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="行业工作台联动"
              value={workbenchOnPage}
              suffix="家"
              prefix={<FundOutlined />}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="数据截至"
              value={data?.as_of ? formatCnDate(data.as_of) : "--"}
              valueStyle={{ fontSize: 18 }}
            />
          </Card>
        </Col>
      </Row>

      <Card
        size="small"
        title={
          <Space>
            <span>公司覆盖池与买方排雷筛选</span>
            <Typography.Text type="secondary" style={{ fontSize: 12, fontWeight: 400 }}>
              点击任一行进入「1 总览 + 9 维尽调」公司深度分析台
            </Typography.Text>
          </Space>
        }
        extra={
          <Badge count={selectedSymbols.length} size="small">
            <Button
              type="primary"
              size="small"
              icon={<SwapOutlined />}
              disabled={selectedSymbols.length < 2}
              onClick={() => setCompareOpen(true)}
            >
              横向对比 Comps
            </Button>
          </Badge>
        }
      >
        <div className="company-screener-filters">
          <Input
            allowClear
            prefix={<SearchOutlined />}
            placeholder="搜索代码 / 简称 / 申万行业"
            style={{ width: 230 }}
            value={keyword}
            onChange={(e) => {
              setKeyword(e.target.value);
            }}
          />
          <Select
            style={{ width: 150 }}
            options={swOptions}
            value={swL1}
            onChange={handleSwL1Change}
          />
          <Select
            style={{ width: 160 }}
            options={SORT_OPTIONS}
            value={sortPair}
            onChange={(v) => {
              setSortPair(v);
              setPage(1);
            }}
          />
          <Button
            size="small"
            type={excludeRedFlags ? "primary" : "default"}
            icon={<SafetyCertificateOutlined />}
            onClick={() => {
              setExcludeRedFlags((v) => !v);
              setPage(1);
            }}
          >
            排除高危红线
          </Button>
          <Button
            size="small"
            type={qualityOnly ? "primary" : "default"}
            onClick={() => {
              setQualityOnly((v) => !v);
              setPage(1);
            }}
          >
            ROE为正 + 净现比≥0.8
          </Button>
          <Button
            size="small"
            type={noUpcomingUnlock ? "primary" : "default"}
            onClick={() => {
              setNoUpcomingUnlock((v) => !v);
              setPage(1);
            }}
          >
            排除90日大额解禁
          </Button>
        </div>

        {screenerQuery.isError && (
          <Alert
            type="error"
            showIcon
            style={{ marginBottom: 12 }}
            message="标的覆盖池加载失败"
            action={
              <Button size="small" onClick={() => screenerQuery.refetch()}>
                重试
              </Button>
            }
          />
        )}

        <div style={{ minHeight: 520 }}>
          <Table<CompanyScreenerItem>
            rowKey="symbol"
            size="small"
            loading={{ spinning: screenerQuery.isFetching, delay: 120 }}
            columns={columns}
            dataSource={items}
            scroll={{ x: "max-content" }}
            rowSelection={{
              selectedRowKeys: selectedSymbols,
              onChange: (keys) => setSelectedSymbols(keys.map(String).slice(0, 8)),
            }}
            onRow={(record) => ({
              onClick: () => navigate(`/company/${record.symbol}`),
              style: { cursor: "pointer" },
            })}
            pagination={{
              current: page,
              pageSize: 30,
              total: data?.total ?? 0,
              showSizeChanger: false,
              showTotal: (t) => `共 ${t} 家公司`,
              onChange: (p) => setPage(p),
            }}
          />
        </div>
      </Card>

      <Modal
        title={`多标的横向对比 Comps（${selectedSymbols.length} 家）`}
        open={compareOpen}
        onCancel={() => setCompareOpen(false)}
        footer={null}
        width={880}
      >
        <Table
          size="small"
          loading={compareQuery.isLoading}
          pagination={false}
          dataSource={compareRows}
          scroll={{ x: "max-content" }}
          columns={[
            { title: "对比维度", dataIndex: "metric", key: "metric", fixed: "left", width: 150 },
            ...(compareQuery.data?.items ?? []).map((p) => ({
              title: (
                <Space size={4}>
                  <span>{p.name}</span>
                  <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                    {p.symbol}
                  </Typography.Text>
                </Space>
              ),
              dataIndex: p.symbol,
              key: p.symbol,
              align: "right" as const,
              render: (v: string) => <span className="num">{v}</span>,
            })),
          ]}
        />
      </Modal>
    </div>
  );
}
