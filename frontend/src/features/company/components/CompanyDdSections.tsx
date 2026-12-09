import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Progress,
  Row,
  Segmented,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from "antd";
import type {
  CompanyAnalysis,
  DividendItem,
  EarningsEventItem,
  ExecutiveItem,
  HolderTradeItem,
  MainBusinessItem,
  TopHolderItem,
  UpcomingFloatItem,
} from "@/shared/api/company";
import type { StockRecord } from "@/shared/types";
import { EChart } from "@/shared/ui/EChart";
import { fmtFixed, fmtRatioX, fmtSigned, fmtYi, formatCnDate } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import { CharacterFacts } from "@/features/stock-detail/components/CharacterFacts";
import { RelatedEvents } from "@/features/stock-detail/components/RelatedEvents";
import type { CharacterStatsState } from "@/features/stock-detail/hooks/useCharacterStats";
import type { EventTab, StockEventsResult } from "@/features/stock-detail/hooks/useStockEvents";
import "../company.css";

export type CompanySectionKey =
  | "overview"
  | "basic"
  | "redflags"
  | "financial"
  | "valuation"
  | "business"
  | "moat"
  | "mgmt"
  | "equity"
  | "events";

/** 9 维尽调速览矩阵（挂在「投行一页纸」底部，点击直达左侧任意维度） */
export function DdNineTileGrid({
  stock,
  analysis,
  onSelect,
}: {
  stock: StockRecord;
  analysis?: CompanyAnalysis;
  onSelect: (key: CompanySectionKey) => void;
}) {
  const ev = analysis?.enterprise_value;
  const eq = analysis?.earnings_quality;
  const biz = analysis?.business_profile;
  const peers = analysis?.peers;
  const highCnt = analysis?.red_flag_high_count ?? 0;
  const medCnt = analysis?.red_flag_medium_count ?? 0;

  const tiles: Array<{ key: CompanySectionKey; title: string; summary: string; tag?: string; tagColor?: string }> = [
    {
      key: "basic",
      title: "1. 基本信息",
      summary: `${stock.area ?? "地区未知"} · ${stock.actName ?? "实控人待补充"}`,
    },
    {
      key: "redflags",
      title: "2. 风险红线",
      summary: highCnt > 0 ? `${highCnt} 项高危 · ${medCnt} 项关注` : medCnt > 0 ? `0 高危 · ${medCnt} 项关注` : "排雷清洁",
      tag: highCnt > 0 ? "红线" : "通过",
      tagColor: highCnt > 0 ? "error" : "success",
    },
    {
      key: "financial",
      title: "3. 财务数据",
      summary: `净现比 ${fmtRatioX(eq?.ocf_to_net_profit, 2)} · FCF ${fmtYi(eq?.approx_fcf_yi, 1)}`,
    },
    {
      key: "valuation",
      title: "4. 估值分析",
      summary: peers?.pe_premium_pct != null ? `PE 相对同行 ${fmtSigned(peers.pe_premium_pct, 1, "%")}` : `EV ${fmtYi(ev?.ev_yi, 1)}`,
    },
    {
      key: "business",
      title: "5. 商业模式",
      summary: `固定资产 ${fmtFixed(biz?.fix_asset_ratio, 1, "%")} · 应收/营收 ${fmtFixed(biz?.ar_to_revenue, 1, "%")}`,
    },
    {
      key: "moat",
      title: "6. 竞争力分析",
      summary: `同行中位毛利率 ${fmtFixed(peers?.median_gross_margin, 1, "%")} · 研发 ${fmtFixed(biz?.rd_to_revenue, 2, "%")}`,
    },
    {
      key: "mgmt",
      title: "7. 管理层分析",
      summary: `5年回购 ${fmtYi(analysis?.repurchase_5y_yi, 1)} · 股息率 ${fmtFixed(ev?.dv_ratio, 2, "%")}`,
    },
    {
      key: "equity",
      title: "8. 股东股权",
      summary: `自由流通 ${fmtFixed(ev?.free_float_pct, 1, "%")} · 90日解禁 ${fmtFixed(analysis?.upcoming_floats_90d_ratio, 2, "%")}`,
    },
    {
      key: "events",
      title: "9. 事件驱动",
      summary: `近90日大宗 ${analysis?.block_trade_90d_count ?? 0} 笔 · 公告/龙虎榜/解禁`,
    },
  ];

  return (
    <Card size="small" title="九维深度尽调速览（点击直达对应分析模块）">
      <div className="company-dim-grid">
        {tiles.map((t) => (
          <div key={t.key} className="company-dim-tile" onClick={() => onSelect(t.key)}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
              <Typography.Text strong style={{ fontSize: 12.5 }}>{t.title}</Typography.Text>
              {t.tag && <Tag color={t.tagColor} style={{ marginInlineEnd: 0, fontSize: 10 }}>{t.tag}</Tag>}
            </div>
            <Typography.Text type="secondary" style={{ fontSize: 11.5 }}>{t.summary}</Typography.Text>
          </div>
        ))}
      </div>
    </Card>
  );
}

/** 1. 基本信息深度档案 */
export function BasicProfileSection({ stock, analysis, onSelect }: { stock: StockRecord; analysis?: CompanyAnalysis; onSelect: (k: CompanySectionKey) => void }) {
  const ev = analysis?.enterprise_value;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Card size="small" title="1. 基本信息 · 公司深度档案">
        <Descriptions size="small" bordered column={{ xs: 1, sm: 2, lg: 3 }}>
          <Descriptions.Item label="公司全称">{stock.fullName ?? stock.name}</Descriptions.Item>
          <Descriptions.Item label="证券代码"><span className="num">{stock.symbol}</span></Descriptions.Item>
          <Descriptions.Item label="所属交易所">{stock.exchange}</Descriptions.Item>
          <Descriptions.Item label="上市日期">{stock.listDate ? formatCnDate(stock.listDate) : "--"}</Descriptions.Item>
          <Descriptions.Item label="所在地区">{stock.area ?? "--"}</Descriptions.Item>
          <Descriptions.Item label="实际控制人">{stock.actName ?? "--"}</Descriptions.Item>
          <Descriptions.Item label="申万分类">
            {(stock.swChain ?? []).map((n) => n.name).join(" › ") || "--"}
          </Descriptions.Item>
          <Descriptions.Item label="总股本 / 流通股">
            <span className="num">{fmtFixed(ev?.total_share_yi, 2, "亿股")} / {fmtFixed(ev?.float_share_yi, 2, "亿股")}</span>
          </Descriptions.Item>
          <Descriptions.Item label="自由流通股占比">
            <span className="num">{fmtFixed(ev?.free_float_pct, 1, "%")}</span>
          </Descriptions.Item>
        </Descriptions>
      </Card>
      <Card size="small" title="研究快捷穿透">
        <Space wrap>
          {analysis?.industry_workbench_key && (
            <Link to={`/industry/${analysis.industry_workbench_key}`}>
              <Button type="primary" ghost>
                进入所属行业工作台（{analysis.industry_workbench_name || analysis.industry_workbench_key}）↗
              </Button>
            </Link>
          )}
          <Button onClick={() => onSelect("valuation")}>查看申万三级同业可比估值 →</Button>
          <Button onClick={() => onSelect("redflags")}>进入风险红线排雷清单 →</Button>
        </Space>
      </Card>
    </div>
  );
}

/** 5. 商业模式分析（资产结构 + 主营产品/地区收入毛利拆分） */
export function BusinessModelSection({ analysis }: { analysis?: CompanyAnalysis }) {
  const { colors } = useTheme();
  const [bzView, setBzView] = useState<"P" | "D">("P");
  const biz = analysis?.business_profile;
  const eq = analysis?.earnings_quality;
  const dossier = analysis?.dossier;
  const bzList: MainBusinessItem[] =
    bzView === "P"
      ? (dossier?.main_business_products ?? [])
      : (dossier?.main_business_regions ?? []);

  const bzOption = useMemo(() => {
    const top = bzList.filter((r) => r.bz_sales_yi != null && r.bz_sales_yi > 0).slice(0, 8);
    if (!top.length) return null;
    const rev = [...top].reverse();
    return {
      tooltip: { trigger: "axis" as const, axisPointer: { type: "shadow" as const } },
      grid: { left: 110, right: 28, top: 16, bottom: 26 },
      xAxis: { type: "value" as const, name: "亿元", axisLabel: { formatter: "{value}" } },
      yAxis: {
        type: "category" as const,
        data: rev.map((r) => (r.bz_item.length > 12 ? `${r.bz_item.slice(0, 12)}…` : r.bz_item)),
      },
      series: [
        {
          name: "营业收入（亿元）",
          type: "bar" as const,
          data: rev.map((r) => r.bz_sales_yi),
          barMaxWidth: 20,
          itemStyle: { color: colors.accent, borderRadius: [0, 4, 4, 0] },
        },
      ],
    };
  }, [bzList, colors.accent]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Card
        size="small"
        title="5. 商业模式分析 · 资产结构与上下游议价（定量画像）"
        extra={biz?.period ? <Tag color="blue">截至 {formatCnDate(biz.period)}</Tag> : null}
      >
        <Row gutter={[16, 16]}>
          <Col xs={12} sm={8} lg={4}>
            <Statistic title="固定资产占比" value={fmtFixed(biz?.fix_asset_ratio, 1, "%")} />
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
              {(biz?.fix_asset_ratio ?? 0) >= 35 ? "偏重资产壁垒型" : "中轻资产运营型"}
            </Typography.Text>
          </Col>
          <Col xs={12} sm={8} lg={4}>
            <Statistic title="无形资产占比" value={fmtFixed(biz?.intan_asset_ratio, 1, "%")} />
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
              商誉 {fmtYi(dossier?.goodwill_yi, 2)}
            </Typography.Text>
          </Col>
          <Col xs={12} sm={8} lg={4}>
            <Statistic title="应收账款 / 营收" value={fmtFixed(biz?.ar_to_revenue, 1, "%")} />
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>越低议价权越强</Typography.Text>
          </Col>
          <Col xs={12} sm={8} lg={4}>
            <Statistic title="存货 / 营收" value={fmtFixed(biz?.inv_to_revenue, 1, "%")} />
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>库存与周转压力</Typography.Text>
          </Col>
          <Col xs={12} sm={8} lg={4}>
            <Statistic title="研发费用率" value={fmtFixed(biz?.rd_to_revenue, 2, "%")} />
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>技术驱动强度</Typography.Text>
          </Col>
          <Col xs={12} sm={8} lg={4}>
            <Statistic title="营收收现比 / 投资比" value={fmtRatioX(eq?.cash_to_revenue, 2)} />
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
              投资/OCF {fmtRatioX(biz?.capex_to_ocf, 2)}
            </Typography.Text>
          </Col>
        </Row>
      </Card>

      <Card
        size="small"
        title="主营业务收入与毛利率拆分"
        extra={
          <Space size={8}>
            {dossier?.main_business_period && (
              <Tag color="blue">报告期 {formatCnDate(dossier.main_business_period)}</Tag>
            )}
            <Segmented
              size="small"
              value={bzView}
              onChange={(v) => setBzView(v as "P" | "D")}
              options={[
                { label: `按产品 (${dossier?.main_business_products.length ?? 0})`, value: "P" },
                { label: `按地区 (${dossier?.main_business_regions.length ?? 0})`, value: "D" },
              ]}
            />
          </Space>
        }
      >
        {bzList.length ? (
          <Row gutter={[16, 16]}>
            <Col xs={24} lg={10}>
              {bzOption ? <EChart option={bzOption} height={260} /> : <Empty description="暂无图表数据" />}
            </Col>
            <Col xs={24} lg={14}>
              <Table<MainBusinessItem>
                size="small"
                rowKey="bz_item"
                pagination={false}
                dataSource={bzList}
                columns={[
                  { title: bzView === "P" ? "主营产品 / 业务" : "销售区域", dataIndex: "bz_item", ellipsis: true },
                  {
                    title: "营业收入",
                    dataIndex: "bz_sales_yi",
                    align: "right",
                    width: 100,
                    render: (v: number | null) => <span className="num">{fmtYi(v, 2)}</span>,
                  },
                  {
                    title: "营收占比",
                    dataIndex: "revenue_share_pct",
                    width: 130,
                    render: (v: number | null) =>
                      v != null ? (
                        <Progress
                          percent={Math.min(100, Math.max(0, v))}
                          size="small"
                          format={() => <span className="num">{fmtFixed(v, 1, "%")}</span>}
                        />
                      ) : (
                        "--"
                      ),
                  },
                  {
                    title: "营业利润",
                    dataIndex: "bz_profit_yi",
                    align: "right",
                    width: 96,
                    render: (v: number | null) => <span className="num">{fmtYi(v, 2)}</span>,
                  },
                  {
                    title: "毛利率",
                    dataIndex: "gross_margin_pct",
                    align: "right",
                    width: 84,
                    render: (v: number | null) => (
                      <strong className="num">{fmtFixed(v, 1, "%")}</strong>
                    ),
                  },
                ]}
              />
            </Col>
          </Row>
        ) : (
          <Empty description="暂无主营构成披露数据（金融类或未披露分部）" />
        )}
      </Card>
    </div>
  );
}

/** 6. 竞争力分析（5年毛利率溢价曲线 + 同行 ROE / 研发对比） */
export function CompetitiveMoatSection({ stock, analysis }: { stock: StockRecord; analysis?: CompanyAnalysis }) {
  const { colors } = useTheme();
  const hist = analysis?.gm_history ?? [];
  const peers = analysis?.peers;
  const selfPeer = peers?.peers.find((p) => p.is_self);

  const gmOption = useMemo(() => {
    if (!hist.length) return null;
    return {
      tooltip: { trigger: "axis" as const },
      legend: { data: [stock.name, `${peers?.industry_name ?? "申万同行"}中位数`] },
      grid: { left: 50, right: 20, top: 36, bottom: 30 },
      xAxis: { type: "category" as const, data: hist.map((h) => h.period) },
      yAxis: { type: "value" as const, scale: true, axisLabel: { formatter: "{value}%" } },
      series: [
        {
          name: stock.name,
          type: "line" as const,
          data: hist.map((h) => h.self_gross_margin),
          itemStyle: { color: colors.accent },
          lineStyle: { width: 2.5 },
        },
        {
          name: `${peers?.industry_name ?? "申万同行"}中位数`,
          type: "line" as const,
          data: hist.map((h) => h.peer_median_gross_margin),
          itemStyle: { color: colors.flat },
          lineStyle: { type: "dashed" as const },
        },
      ],
    };
  }, [hist, stock.name, peers?.industry_name, colors]);

  const gmSpread =
    selfPeer?.gross_margin != null && peers?.median_gross_margin != null
      ? selfPeer.gross_margin - peers.median_gross_margin
      : null;
  const roeSpread =
    selfPeer?.roe != null && peers?.median_roe != null ? selfPeer.roe - peers.median_roe : null;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={14}>
          <Card size="small" title="6. 竞争力分析 · 跨周期毛利率溢价曲线（护城河定量证据）">
            {gmOption ? <EChart option={gmOption} height={260} /> : <Empty description="暂无历年毛利率对比数据" />}
          </Card>
        </Col>
        <Col xs={24} lg={10}>
          <Card size="small" title="相对同行护城河记分卡">
            <Row gutter={[12, 16]}>
              <Col span={12}>
                <Statistic
                  title="毛利率相对同行溢价"
                  value={fmtSigned(gmSpread, 1, " pct")}
                  valueStyle={{ color: gmSpread != null && gmSpread >= 0 ? colors.up : colors.down }}
                />
              </Col>
              <Col span={12}>
                <Statistic
                  title="ROE 相对同行溢价"
                  value={fmtSigned(roeSpread, 1, " pct")}
                  valueStyle={{ color: roeSpread != null && roeSpread >= 0 ? colors.up : colors.down }}
                />
              </Col>
              <Col span={12}>
                <Statistic title="研发费用率 (TTM)" value={fmtFixed(analysis?.business_profile.rd_to_revenue, 2, "%")} />
              </Col>
              <Col span={12}>
                <Statistic title="对比同行样本数" value={peers?.peer_count ?? 0} suffix="家" />
              </Col>
            </Row>
          </Card>
        </Col>
      </Row>
    </div>
  );
}

/** 7. 管理层分析（资本配置 + 核心高管 + 历年分红 + 重要股东/高管增减持） */
export function ManagementSection({ stock, analysis }: { stock: StockRecord; analysis?: CompanyAnalysis }) {
  const ev = analysis?.enterprise_value;
  const dossier = analysis?.dossier;
  const executives = dossier?.executives ?? [];
  const dividends = dossier?.dividends ?? [];
  const holderTrades = dossier?.holder_trades ?? [];
  const audits = dossier?.audits ?? [];
  const latestAudit = audits[0];

  const holderTypeLabel = (t: string | null) =>
    t === "G" ? "高管" : t === "C" ? "公司" : t === "P" ? "个人/机构" : t ?? "--";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Card size="small" title="7. 管理层分析 · 资本配置与治理计分卡（Capital Allocation）">
        <Row gutter={[16, 16]}>
          <Col xs={12} sm={6}>
            <Statistic title="近12月股份回购" value={fmtYi(ev?.buyback_12m_yi, 2)} />
          </Col>
          <Col xs={12} sm={6}>
            <Statistic title="近5年累计回购" value={fmtYi(analysis?.repurchase_5y_yi, 2)} />
          </Col>
          <Col xs={12} sm={6}>
            <Statistic title="当前股息率" value={fmtFixed(ev?.dv_ratio, 2, "%")} />
          </Col>
          <Col xs={12} sm={6}>
            <Statistic title="股东总回报率(股息+回购)" value={fmtFixed(ev?.total_shareholder_yield_pct, 2, "%")} />
          </Col>
        </Row>
        <Descriptions size="small" bordered column={{ xs: 1, sm: 3 }} style={{ marginTop: 16 }}>
          <Descriptions.Item label="实际控制人">{stock.actName ?? "--"}</Descriptions.Item>
          <Descriptions.Item label="投资开支 / 经营现金流">
            <span className="num">{fmtRatioX(analysis?.business_profile.capex_to_ocf, 2)}</span>
          </Descriptions.Item>
          <Descriptions.Item label="最新审计意见">
            {latestAudit ? (
              <Space size={6}>
                <Tag color={latestAudit.audit_result.includes("标准无保留") ? "success" : "error"} style={{ marginInlineEnd: 0 }}>
                  {latestAudit.audit_result}
                </Tag>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {latestAudit.audit_agency ?? ""}
                </Typography.Text>
              </Space>
            ) : (
              "--"
            )}
          </Descriptions.Item>
        </Descriptions>
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={13}>
          <Card size="small" title={`核心高管团队与薪酬持股 (${executives.length})`}>
            {executives.length ? (
              <Table<ExecutiveItem>
                size="small"
                rowKey={(r) => `${r.name}-${r.title}`}
                pagination={{ pageSize: 8, hideOnSinglePage: true, size: "small" }}
                dataSource={executives}
                columns={[
                  { title: "姓名", dataIndex: "name", width: 84, render: (v: string) => <strong>{v}</strong> },
                  { title: "职务", dataIndex: "title", ellipsis: true },
                  { title: "学历", dataIndex: "edu", width: 72, render: (v: string | null) => v ?? "--" },
                  {
                    title: "年薪(万)",
                    dataIndex: "reward_wan",
                    align: "right",
                    width: 84,
                    render: (v: number | null) => <span className="num">{fmtFixed(v, 1)}</span>,
                  },
                  {
                    title: "持股(万股)",
                    dataIndex: "hold_vol_wan",
                    align: "right",
                    width: 90,
                    render: (v: number | null) => <span className="num">{fmtFixed(v, 2)}</span>,
                  },
                  {
                    title: "状态",
                    dataIndex: "end_date",
                    width: 72,
                    align: "center",
                    render: (v: string | null) =>
                      v ? <Tag style={{ marginInlineEnd: 0 }}>离任</Tag> : <Tag color="blue" style={{ marginInlineEnd: 0 }}>在任</Tag>,
                  },
                ]}
              />
            ) : (
              <Empty description="暂无高管数据" />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={11}>
          <Card size="small" title={`历年分红送转记录 (${dividends.length})`}>
            {dividends.length ? (
              <Table<DividendItem>
                size="small"
                rowKey={(r) => `${r.end_date}-${r.div_proc}-${r.ann_date ?? ""}`}
                pagination={{ pageSize: 8, hideOnSinglePage: true, size: "small" }}
                dataSource={dividends}
                columns={[
                  { title: "报告期", dataIndex: "end_date", width: 92, render: (v: string) => <span className="num">{formatCnDate(v)}</span> },
                  {
                    title: "每股派息(税前)",
                    dataIndex: "cash_div_tax",
                    align: "right",
                    width: 108,
                    render: (v: number | null) => <strong className="num">{fmtFixed(v, 3, "元")}</strong>,
                  },
                  {
                    title: "送转",
                    dataIndex: "stk_div",
                    align: "right",
                    width: 68,
                    render: (v: number | null) => <span className="num">{v && v > 0 ? fmtFixed(v, 2) : "--"}</span>,
                  },
                  {
                    title: "除权日",
                    dataIndex: "ex_date",
                    width: 92,
                    render: (v: string | null) => <span className="num">{v ? formatCnDate(v) : "--"}</span>,
                  },
                  {
                    title: "进度",
                    dataIndex: "div_proc",
                    width: 72,
                    render: (v: string) => (
                      <Tag color={v === "实施" ? "success" : "processing"} style={{ marginInlineEnd: 0 }}>
                        {v || "--"}
                      </Tag>
                    ),
                  },
                ]}
              />
            ) : (
              <Empty description="暂无历史分红记录" />
            )}
          </Card>
        </Col>
      </Row>

      <Card size="small" title={`近三年重要股东 / 高管增减持明细 (${holderTrades.length})`}>
        {holderTrades.length ? (
          <Table<HolderTradeItem>
            size="small"
            rowKey={(r) => `${r.ann_date}-${r.holder_name}-${r.in_de}`}
            pagination={{ pageSize: 8, hideOnSinglePage: true, size: "small" }}
            dataSource={holderTrades}
            columns={[
              { title: "公告日", dataIndex: "ann_date", width: 96, render: (v: string) => <span className="num">{formatCnDate(v)}</span> },
              { title: "变动主体", dataIndex: "holder_name", ellipsis: true },
              {
                title: "身份",
                dataIndex: "holder_type",
                width: 84,
                render: (v: string | null) => <Tag style={{ marginInlineEnd: 0 }}>{holderTypeLabel(v)}</Tag>,
              },
              {
                title: "方向",
                dataIndex: "in_de",
                width: 68,
                align: "center",
                render: (v: string) => (
                  <Tag color={v === "IN" ? "error" : "success"} style={{ marginInlineEnd: 0 }}>
                    {v === "IN" ? "增持" : "减持"}
                  </Tag>
                ),
              },
              {
                title: "变动(万股)",
                dataIndex: "change_vol_wan",
                align: "right",
                width: 96,
                render: (v: number | null) => <span className="num">{fmtFixed(v, 2)}</span>,
              },
              {
                title: "占总股本",
                dataIndex: "change_ratio",
                align: "right",
                width: 88,
                render: (v: number | null) => <span className="num">{fmtFixed(v, 3, "%")}</span>,
              },
              {
                title: "均价",
                dataIndex: "avg_price",
                align: "right",
                width: 80,
                render: (v: number | null) => <span className="num">{fmtFixed(v, 2)}</span>,
              },
            ]}
          />
        ) : (
          <Empty description="近三年无重要股东/高管增减持披露" />
        )}
      </Card>
    </div>
  );
}

/** 8. 股东股权（质押警戒 + 股东户数筹码走势 + 十大股东 + 限售解禁） */
export function EquitySection({ stock, analysis }: { stock: StockRecord; analysis?: CompanyAnalysis }) {
  const { colors } = useTheme();
  const [holderTab, setHolderTab] = useState<"top10" | "float10">("top10");
  const ev = analysis?.enterprise_value;
  const floats = analysis?.upcoming_floats ?? [];
  const dossier = analysis?.dossier;
  const pledge = dossier?.pledge_latest;
  const holderNums = dossier?.holder_numbers ?? [];
  const holdersList: TopHolderItem[] =
    holderTab === "top10" ? (dossier?.top10_holders ?? []) : (dossier?.top10_floatholders ?? []);

  const holderNumOption = useMemo(() => {
    if (!holderNums.length) return null;
    return {
      tooltip: { trigger: "axis" as const },
      grid: { left: 58, right: 20, top: 24, bottom: 28 },
      xAxis: { type: "category" as const, data: holderNums.map((p) => formatCnDate(p.end_date)) },
      yAxis: { type: "value" as const, scale: true, name: "户" },
      series: [
        {
          name: "股东户数",
          type: "line" as const,
          smooth: true,
          data: holderNums.map((p) => p.holder_num),
          itemStyle: { color: colors.accent },
          areaStyle: { opacity: 0.14 },
        },
      ],
    };
  }, [holderNums, colors.accent]);

  const holderNumQoqPct =
    holderNums.length >= 2 && holderNums[holderNums.length - 2].holder_num > 0
      ? ((holderNums[holderNums.length - 1].holder_num - holderNums[holderNums.length - 2].holder_num) /
          holderNums[holderNums.length - 2].holder_num) *
        100
      : null;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Row gutter={[16, 16]}>
        <Col xs={12} sm={6} lg={4}>
          <Card size="small"><Statistic title="自由流通股占比" value={fmtFixed(ev?.free_float_pct, 1, "%")} /></Card>
        </Col>
        <Col xs={12} sm={6} lg={4}>
          <Card size="small">
            <Statistic
              title="股权质押比例"
              value={fmtFixed(pledge?.pledge_ratio, 2, "%")}
              valueStyle={{
                color:
                  pledge?.pledge_ratio != null && pledge.pledge_ratio >= 30
                    ? colors.up
                    : pledge?.pledge_ratio != null && pledge.pledge_ratio >= 15
                      ? "#d97706"
                      : undefined,
              }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6} lg={4}>
          <Card size="small">
            <Statistic
              title="最新股东户数"
              value={holderNums.length ? holderNums[holderNums.length - 1].holder_num.toLocaleString("zh-CN") : "--"}
              suffix={
                holderNumQoqPct != null ? (
                  <span style={{ fontSize: 12, color: holderNumQoqPct < 0 ? colors.up : colors.down }}>
                    {fmtSigned(holderNumQoqPct, 1, "%")}
                  </span>
                ) : undefined
              }
            />
          </Card>
        </Col>
        <Col xs={12} sm={6} lg={4}>
          <Card size="small"><Statistic title="未来90天解禁占比" value={fmtFixed(analysis?.upcoming_floats_90d_ratio, 2, "%")} /></Card>
        </Col>
        <Col xs={12} sm={6} lg={4}>
          <Card size="small"><Statistic title="近90日大宗成交额" value={fmtYi(analysis?.block_trade_90d_amount_yi, 2)} /></Card>
        </Col>
        <Col xs={12} sm={6} lg={4}>
          <Card size="small"><Statistic title="大宗加权折溢价" value={fmtSigned(analysis?.block_trade_90d_discount_pct, 2, "%")} /></Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={10}>
          <Card
            size="small"
            title="股东户数趋势（筹码集中度）"
            extra={
              holderNumQoqPct != null ? (
                <Tag color={holderNumQoqPct < 0 ? "error" : "default"} style={{ marginInlineEnd: 0 }}>
                  {holderNumQoqPct < 0 ? "环比趋于集中" : "环比趋于分散"} {fmtSigned(holderNumQoqPct, 1, "%")}
                </Tag>
              ) : null
            }
          >
            {holderNumOption ? <EChart option={holderNumOption} height={260} /> : <Empty description="暂无股东户数历史" />}
          </Card>
        </Col>
        <Col xs={24} lg={14}>
          <Card
            size="small"
            title="前十大股东持股结构"
            extra={
              <Space size={8}>
                {dossier?.top10_period && <Tag color="blue">{formatCnDate(dossier.top10_period)}</Tag>}
                <Segmented
                  size="small"
                  value={holderTab}
                  onChange={(v) => setHolderTab(v as "top10" | "float10")}
                  options={[
                    { label: "十大股东", value: "top10" },
                    { label: "十大流通股东", value: "float10" },
                  ]}
                />
              </Space>
            }
          >
            {holdersList.length ? (
              <Table<TopHolderItem>
                size="small"
                rowKey="holder_name"
                pagination={false}
                dataSource={holdersList}
                columns={[
                  { title: "股东名称", dataIndex: "holder_name", ellipsis: true },
                  {
                    title: "类型",
                    dataIndex: "holder_type",
                    width: 86,
                    ellipsis: true,
                    render: (v: string | null) => <Typography.Text type="secondary" style={{ fontSize: 12 }}>{v ?? "--"}</Typography.Text>,
                  },
                  {
                    title: "持股(万股)",
                    dataIndex: "hold_amount_wan",
                    align: "right",
                    width: 96,
                    render: (v: number | null) => <span className="num">{fmtFixed(v, 2)}</span>,
                  },
                  {
                    title: "占比",
                    dataIndex: "hold_ratio",
                    align: "right",
                    width: 72,
                    render: (v: number | null) => <strong className="num">{fmtFixed(v, 2, "%")}</strong>,
                  },
                  {
                    title: "较上期(万股)",
                    dataIndex: "hold_change_wan",
                    align: "right",
                    width: 102,
                    render: (v: number | null) =>
                      v == null ? (
                        "--"
                      ) : v === 0 ? (
                        <Typography.Text type="secondary">不变</Typography.Text>
                      ) : (
                        <span className="num" style={{ color: v > 0 ? colors.up : colors.down }}>
                          {fmtSigned(v, 2)}
                        </span>
                      ),
                  },
                ]}
              />
            ) : (
              <Empty description="暂无前十大股东数据" />
            )}
          </Card>
        </Col>
      </Row>

      <Card size="small" title={`未来 180 天限售解禁排期 · ${stock.name}`}>
        {floats.length ? (
          <Table<UpcomingFloatItem>
            size="small"
            rowKey={(r) => `${r.float_date}-${r.holder_name ?? ""}-${r.share_type ?? ""}`}
            pagination={false}
            dataSource={floats}
            columns={[
              { title: "解禁日", dataIndex: "float_date", render: (v: string) => <span className="num">{formatCnDate(v)}</span> },
              { title: "解禁占比", dataIndex: "float_ratio", align: "right", render: (v: number | null) => <span className="num">{fmtFixed(v, 2, "%")}</span> },
              { title: "股东名称", dataIndex: "holder_name", ellipsis: true, render: (v: string | null) => v ?? "--" },
              { title: "股份类型", dataIndex: "share_type", ellipsis: true, render: (v: string | null) => v ?? "--" },
            ]}
          />
        ) : (
          <Empty description="未来 180 天无限售解禁记录" />
        )}
      </Card>
    </div>
  );
}

/** 9. 事件驱动（业绩预告/快报 + 未来解禁催化 + 历史事件全表 + 股性筹码） */
export function EventsSection({
  analysis,
  character,
  events,
  eventKind,
  onEventKindChange,
  onSelectDate,
}: {
  analysis?: CompanyAnalysis;
  character: CharacterStatsState;
  events: StockEventsResult;
  eventKind: EventTab;
  onEventKindChange: (k: EventTab) => void;
  onSelectDate: (date: string) => void;
}) {
  const earningsEvents = analysis?.dossier?.earnings_events ?? [];

  const eventTagColor = (t: string | null) => {
    if (!t) return "default";
    if (t.includes("增") || t.includes("扭亏") || t.includes("盈")) return "error";
    if (t.includes("减") || t.includes("亏")) return "success";
    return "blue";
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {analysis && (analysis.upcoming_floats.length > 0 || analysis.block_trade_90d_count > 0) && (
        <Card size="small" title="9. 事件驱动 · 近期筹码与催化摘要">
          <Space wrap size={16}>
            <span>未来 90 天解禁：<strong className="num">{fmtFixed(analysis.upcoming_floats_90d_ratio, 2, "%")}</strong></span>
            <span>近 90 天大宗交易：<strong className="num">{analysis.block_trade_90d_count} 笔 / {fmtYi(analysis.block_trade_90d_amount_yi, 2)}</strong></span>
            <span>加权折溢价：<strong className="num">{fmtSigned(analysis.block_trade_90d_discount_pct, 2, "%")}</strong></span>
          </Space>
        </Card>
      )}

      <Card size="small" title={`业绩预告与业绩快报 (${earningsEvents.length})`}>
        {earningsEvents.length ? (
          <Table<EarningsEventItem>
            size="small"
            rowKey={(r) => `${r.event_kind}-${r.end_date}-${r.ann_date}`}
            pagination={{ pageSize: 6, hideOnSinglePage: true, size: "small" }}
            dataSource={earningsEvents}
            columns={[
              { title: "公告日", dataIndex: "ann_date", width: 96, render: (v: string) => <span className="num">{formatCnDate(v)}</span> },
              { title: "报告期", dataIndex: "end_date", width: 96, render: (v: string) => <span className="num">{formatCnDate(v)}</span> },
              {
                title: "类型",
                dataIndex: "event_type",
                width: 96,
                render: (v: string | null, r) => (
                  <Tag color={eventTagColor(v)} style={{ marginInlineEnd: 0 }}>
                    {v ?? (r.event_kind === "express" ? "业绩快报" : "业绩预告")}
                  </Tag>
                ),
              },
              {
                title: "预计净利(亿)",
                key: "np",
                align: "right",
                width: 130,
                render: (_, r) =>
                  r.net_profit_min_yi != null ? (
                    <span className="num">
                      {r.net_profit_max_yi != null && r.net_profit_max_yi !== r.net_profit_min_yi
                        ? `${fmtFixed(r.net_profit_min_yi, 2)} ~ ${fmtFixed(r.net_profit_max_yi, 2)}`
                        : fmtYi(r.net_profit_min_yi, 2)}
                    </span>
                  ) : (
                    "--"
                  ),
              },
              {
                title: "同比变动",
                key: "yoy",
                align: "right",
                width: 120,
                render: (_, r) =>
                  r.p_change_min != null ? (
                    <span className="num">
                      {r.p_change_max != null && r.p_change_max !== r.p_change_min
                        ? `${fmtSigned(r.p_change_min, 1, "%")} ~ ${fmtSigned(r.p_change_max, 1, "%")}`
                        : fmtSigned(r.p_change_min, 1, "%")}
                    </span>
                  ) : (
                    "--"
                  ),
              },
              { title: "业绩摘要", dataIndex: "summary", ellipsis: true, render: (v: string | null) => v ?? "--" },
            ]}
          />
        ) : (
          <Empty description="暂无业绩预告或快报披露" />
        )}
      </Card>

      <CharacterFacts stats={character} />
      <RelatedEvents events={events} kind={eventKind} onKindChange={onEventKindChange} onSelectDate={onSelectDate} />
    </div>
  );
}
