import { useMemo, useState, type ReactNode } from "react";
import { Alert, Card, Col, Empty, Row, Statistic, Table, Tag, Typography } from "antd";
import type { ColumnsType, TableProps } from "antd/es/table";
import { ChangeText, DegradedNotice, NumberText, formatCnDate } from "@/shared/ui";
import type { NewStockItem, NewStocksResponse } from "@/shared/api/concept";

interface Props { data?: NewStocksResponse; degraded?: boolean }
type SortKey = "listed_trade_days" | "pct_chg" | "turnover_rate" | "streak" | "amount";
type SortOrder = "ascend" | "descend";

function compareRows(a: NewStockItem, b: NewStockItem, key: SortKey, order: SortOrder): number {
  const av = a[key], bv = b[key];
  if (av == null && bv == null) return 0;
  if (av == null) return 1;
  if (bv == null) return -1;
  return av === bv ? 0 : (av > bv ? 1 : -1) * (order === "ascend" ? 1 : -1);
}

const KpiTile = ({ title, children, note }: { title: string; children: ReactNode; note?: string }) => (
  <Col xs={12} md={6}>
    <Card size="small" style={{ height: "100%" }}>
      <Statistic title={title} valueRender={() => children} />
      {note ? <Typography.Text type="secondary" style={{ fontSize: 12 }}>{note}</Typography.Text> : null}
    </Card>
  </Col>
);

const CountVal = ({ value }: { value: number | null }) =>
  value == null ? <span>--</span> : <span>{value}<span style={{ fontSize: 14, marginLeft: 4 }}>家</span></span>;

export function NewStockBoard({ data, degraded = false }: Props) {
  const [onlyLimitUp, setOnlyLimitUp] = useState(false);
  const [sort, setSort] = useState<{ key: SortKey; order: SortOrder }>({ key: "pct_chg", order: "descend" });
  const items = useMemo(() => data?.items ?? [], [data?.items]);

  const kpi = useMemo(() => {
    const priced = items.filter((i) => i.pct_chg != null);
    const judged = items.filter((i) => i.never_broken != null);
    const aboveJudged = items.filter((i) => i.above_first_open != null);
    return {
      limitUp: items.filter((i) => i.is_lu).length,
      unbroken: judged.length ? items.filter((i) => i.never_broken === true).length : null,
      unbrokenJudged: judged.length,
      aboveFirstOpen: aboveJudged.length ? items.filter((i) => i.above_first_open === true).length : null,
      aboveFirstOpenJudged: aboveJudged.length,
      avgPct: priced.length ? priced.reduce((a, i) => a + (i.pct_chg ?? 0), 0) / priced.length : null,
      pricedCount: priced.length,
    };
  }, [items]);

  const rows = useMemo(() => {
    const filtered = onlyLimitUp ? items.filter((i) => (i.streak ?? 0) >= 1) : items;
    return [...filtered].sort((a, b) => compareRows(a, b, sort.key, sort.order));
  }, [items, onlyLimitUp, sort]);

  const onTableChange: TableProps<NewStockItem>["onChange"] = (_p, _f, s) => {
    if (!Array.isArray(s) && s.field) {
      setSort({ key: s.field as SortKey, order: s.order === "ascend" ? "ascend" : "descend" });
    }
  };

  if (degraded || data?.degraded_reason) {
    return (
      <div data-testid="new-stock-board">
        {data?.degraded_reason ? (
          <DegradedNotice reason={data.degraded_reason} />
        ) : (
          <Typography.Text type="secondary" style={{ display: "block", padding: "24px 0", textAlign: "center" }}>
            数据不完整，暂不展示次新股
          </Typography.Text>
        )}
      </div>
    );
  }
  if (!items.length) {
    return (
      <div data-testid="new-stock-board">
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="成分数据每日 18:20 刷新" />
      </div>
    );
  }

  const sortCol = (key: SortKey) => ({
    align: "right" as const,
    sorter: true,
    sortOrder: sort.key === key ? sort.order : undefined,
  });

  const columns: ColumnsType<NewStockItem> = [
    { title: "名称", dataIndex: "name", width: 100 },
    { title: "上市日", dataIndex: "list_date", width: 96, render: (_, r) => (r.list_date ? formatCnDate(r.list_date) : "--") },
    { title: "交易日数", dataIndex: "listed_trade_days", width: 88, ...sortCol("listed_trade_days"), render: (_, r) => r.listed_trade_days ?? "--" },
    { title: "涨跌幅", dataIndex: "pct_chg", width: 90, ...sortCol("pct_chg"), render: (_, r) => <ChangeText value={r.pct_chg} /> },
    { title: "换手率", dataIndex: "turnover_rate", width: 90, ...sortCol("turnover_rate"), render: (_, r) => (r.turnover_rate == null ? "--" : `${r.turnover_rate.toFixed(2)}%`) },
    { title: "连板", dataIndex: "streak", width: 72, ...sortCol("streak"), render: (_, r) => (r.streak == null ? "--" : `${r.streak}板`) },
    { title: "成交额", dataIndex: "amount", width: 100, ...sortCol("amount"), render: (_, r) => <NumberText value={r.amount == null ? null : r.amount * 1e3} unit="cap" /> },
  ];

  const judgedSuffix = (n: number) => (n < items.length ? ` · n=${n} 可判家数` : "");

  return (
    <div data-testid="new-stock-board">
      {data?.unresolved_count ? (
        <Alert
          type="warning"
          showIcon
          data-testid="new-stock-unresolved"
          style={{ marginBottom: 8 }}
          message={`另有 ${data.unresolved_count} 只成分股未收录（名录待刷新），未参与统计`}
        />
      ) : null}
      <Row gutter={[8, 8]}>
        <KpiTile title="次新涨停" note="口径同连板梯队"><CountVal value={kpi.limitUp} /></KpiTile>
        <KpiTile title="未开板" note={`限价缺失不可判 → --${judgedSuffix(kpi.unbrokenJudged)}`}><CountVal value={kpi.unbroken} /></KpiTile>
        <KpiTile title="平均涨跌幅" note={`n=${kpi.pricedCount} 有行情家数`}><ChangeText value={kpi.avgPct} /></KpiTile>
        <KpiTile title="现价高于首日开盘" note={`替代破发口径${judgedSuffix(kpi.aboveFirstOpenJudged)}`}><CountVal value={kpi.aboveFirstOpen} /></KpiTile>
      </Row>
      <div style={{ display: "flex", alignItems: "center", gap: 8, margin: "12px 0 8px" }}>
        <Tag.CheckableTag checked={onlyLimitUp} onChange={setOnlyLimitUp}>仅看连板</Tag.CheckableTag>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>{rows.length} / {items.length} 家</Typography.Text>
      </div>
      <Table<NewStockItem>
        rowKey="symbol"
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={{ pageSize: 10, size: "small", hideOnSinglePage: true, showSizeChanger: false }}
        scroll={{ x: 700 }}
        locale={{ emptyText: onlyLimitUp ? "当前筛选下无连板次新股" : "无次新股样本" }}
        onChange={onTableChange}
      />
      <div style={{ marginTop: 8 }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          次新股 = 概念板块 BK0501 成分（上市 ≤1 年滚动）；「高于首日开盘」为替代口径，非破发（发行价未采集）；成分每日 18:20 刷新
        </Typography.Text>
        <br />
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          平均涨跌幅为成分均值（n={kpi.pricedCount} 有行情家数），非板块指数涨跌幅
          {data?.membership_as_of ? ` · 成分截至 ${formatCnDate(data.membership_as_of)}` : ""}
        </Typography.Text>
      </div>
    </div>
  );
}
