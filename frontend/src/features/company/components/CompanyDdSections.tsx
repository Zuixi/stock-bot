import { useMemo } from "react";
import { Link } from "react-router-dom";
import { Alert, Button, Card, Col, Descriptions, Empty, Row, Space, Statistic, Table, Tag, Typography } from "antd";
import type { CompanyAnalysis, UpcomingFloatItem } from "@/shared/api/company";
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

/** 5. 商业模式分析（Phase 1 定量骨架先行） */
export function BusinessModelSection({ analysis }: { analysis?: CompanyAnalysis }) {
  const biz = analysis?.business_profile;
  const eq = analysis?.earnings_quality;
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
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>专利/土地/商誉线索</Typography.Text>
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
            <Statistic title="投资支出 / OCF" value={fmtRatioX(biz?.capex_to_ocf, 2)} />
            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
              {biz?.capex_to_ocf != null && biz.capex_to_ocf < 0.5 ? "现金收割期特征" : "再投资强度"}
            </Typography.Text>
          </Col>
        </Row>
      </Card>
      <Alert
        type="info"
        showIcon
        message="收现与主营结构"
        description={`TTM 营收收现比 ${fmtRatioX(eq?.cash_to_revenue, 2)}，经营现金流 ${fmtYi(eq?.ocf_yi, 2)}。主营产品/地区收入毛利拆分（TuShare fina_mainbz）将在 Phase 2 增量接入并自动展示在此处。`}
      />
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

/** 7. 管理层分析（资本配置计分卡 Capital Allocation） */
export function ManagementSection({ stock, analysis }: { stock: StockRecord; analysis?: CompanyAnalysis }) {
  const ev = analysis?.enterprise_value;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Card size="small" title="7. 管理层分析 · 资本配置计分卡（Capital Allocation）">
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
        <Descriptions size="small" bordered column={{ xs: 1, sm: 2 }} style={{ marginTop: 16 }}>
          <Descriptions.Item label="实际控制人">{stock.actName ?? "--"}</Descriptions.Item>
          <Descriptions.Item label="投资开支 / 经营现金流">
            <span className="num">{fmtRatioX(analysis?.business_profile.capex_to_ocf, 2)}</span>
          </Descriptions.Item>
        </Descriptions>
      </Card>
      <Alert
        type="info"
        showIcon
        message="管理层激励与历年分红扩展"
        description="现有面板已接入股份回购（stock_repurchases）、股息率（daily_basic）与资本开支纪律；高管变动与历年分红/再融资总额表将在 Phase 2 补齐。"
      />
    </div>
  );
}

/** 8. 股东股权（自由流通、限售解禁排期、近90日大宗折价） */
export function EquitySection({ stock, analysis }: { stock: StockRecord; analysis?: CompanyAnalysis }) {
  const ev = analysis?.enterprise_value;
  const floats = analysis?.upcoming_floats ?? [];
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Row gutter={[16, 16]}>
        <Col xs={12} sm={6}>
          <Card size="small"><Statistic title="自由流通股占比" value={fmtFixed(ev?.free_float_pct, 1, "%")} /></Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small"><Statistic title="未来90天解禁占比" value={fmtFixed(analysis?.upcoming_floats_90d_ratio, 2, "%")} /></Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small"><Statistic title="近90日大宗成交额" value={fmtYi(analysis?.block_trade_90d_amount_yi, 2)} /></Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small"><Statistic title="大宗加权折溢价" value={fmtSigned(analysis?.block_trade_90d_discount_pct, 2, "%")} /></Card>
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

/** 9. 事件驱动（未来解禁催化 + 历史事件全表 + 股性筹码） */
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
      <CharacterFacts stats={character} />
      <RelatedEvents events={events} kind={eventKind} onKindChange={onEventKindChange} onSelectDate={onSelectDate} />
    </div>
  );
}
