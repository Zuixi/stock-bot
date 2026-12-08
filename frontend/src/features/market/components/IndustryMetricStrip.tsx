import type { ReactNode } from "react";
import { DatePicker, Space, Tag, Tooltip, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { DeltaText } from "@/shared/ui/DeltaText";
import { formatCnDate } from "@/shared/ui/date";
import type { IndustryQuote, Scd2Coverage } from "@/shared/api/swDrilldown";
import "./marketCommon.css";

const fmt2 = (v: number | null) => (v == null ? "--" : v.toFixed(2));
const fmtVolume = (v: number | null) =>
  v == null ? "--" : Math.abs(v) >= 1e8 ? `${(v / 1e8).toFixed(2)}亿股` : Math.abs(v) >= 1e4 ? `${(v / 1e4).toFixed(2)}万股` : `${v.toFixed(0)}股`;
const fmtAmountYuan = (v: number | null) =>
  v == null ? "--" : Math.abs(v) >= 1e12 ? `${(v / 1e12).toFixed(2)}万亿` : Math.abs(v) >= 1e8 ? `${(v / 1e8).toFixed(2)}亿` : Math.abs(v) >= 1e4 ? `${(v / 1e4).toFixed(2)}万` : v.toFixed(0);
const covTip = (field: string, covered: number, total: number, extra = "") =>
  `${field}非空 ${covered}/${total} 只成分股${covered < total ? "（缺数不填 0）" : ""}${extra}`;

export function IndustryMetricStrip({ metrics, compact = false }: { metrics: IndustryQuote | null; compact?: boolean }) {
  if (!metrics) return <Typography.Text type="secondary">暂无该行业聚合数据</Typography.Text>;
  const total = metrics.member_count;
  const k = metrics.kline_median;
  const cells: Array<[string, string, string, ReactNode]> = [
    ["kline", "K 线 开/高/低/收", `成分股 OHLC 的**中位数**（不是行业指数点位）：${k.quoted_count} 只参与`,
      <Typography.Text>{fmt2(k.open)} / {fmt2(k.high)} / {fmt2(k.low)} / <b>{fmt2(k.close)}</b></Typography.Text>],
    ["pct", "涨跌幅", covTip("涨跌幅", metrics.pct_chg_covered, total, "；成交额加权"), <DeltaText value={metrics.pct_chg_weighted} />],
    ["turnover", "换手率", covTip("换手率", metrics.turnover_rate_covered, total), <Typography.Text>{fmt2(metrics.turnover_rate_weighted)}%</Typography.Text>],
    ["volume", "成交量", covTip("成交量", metrics.volume_covered, total), <Typography.Text>{fmtVolume(metrics.volume)}</Typography.Text>],
    ["volume_ratio", "量比", covTip("量比", metrics.volume_ratio_covered, total, "；成交量加权"), <Typography.Text>{fmt2(metrics.volume_ratio_weighted)}</Typography.Text>],
    ["amplitude", "振幅", covTip("振幅", metrics.amplitude_covered, total, "；(高−低)/昨收 的成分股均值"), <Typography.Text>{fmt2(metrics.amplitude)}%</Typography.Text>],
    ["amount", "成交额", covTip("成交额", metrics.amount_covered, total, "；单位元"), <Typography.Text strong>{fmtAmountYuan(metrics.amount)}</Typography.Text>],
  ];

  return (
    <Space wrap size={compact ? 8 : 16} data-testid="industry-metric-strip" className="industry-strip">
      {cells.map(([key, label, tip, node]) => (
        <Tooltip key={key} title={tip}>
          <Space direction="vertical" size={0} className="industry-strip__cell">
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>{label}</Typography.Text>
            {node}
          </Space>
        </Tooltip>
      ))}
      <Tooltip title={`成分股 ${total} 只，当日真有行情 ${metrics.quoted_count} 只；上涨 ${metrics.up_count} / 下跌 ${metrics.down_count}`}>
        <Tag color="blue">{total} 只</Tag>
      </Tooltip>
      {metrics.member_source === "rollup" ? (
        <Tooltip title={metrics.member_source_note ?? "上卷估算，与上游不等价"}>
          <Tag color="red" data-testid="rollup-tag">上卷估算</Tag>
        </Tooltip>
      ) : null}
    </Space>
  );
}

const QUALITY_LABEL: Record<string, string> = { complete: "完整", fallback: "回退日", partial: "不完整" };

export function IndustryAsOfBar({
  asOf, asOfQuality, asOfReason, scd2AsOf, scd2Available, scd2Note, scd2Coverage, onPickDay,
}: {
  asOf: string | null; asOfQuality: string; asOfReason: string | null;
  scd2AsOf: string | null; scd2Available: boolean; scd2Note: string | null;
  scd2Coverage?: Scd2Coverage | null; onPickDay?: (day: string | null) => void;
}) {
  return (
    <Space wrap size={8} data-testid="industry-asof-bar">
      <Tag color={asOfQuality === "complete" ? "green" : "orange"}>
        行情口径日 {asOf ? formatCnDate(asOf) : "--"}（{QUALITY_LABEL[asOfQuality] ?? asOfQuality}）
      </Tag>
      <Tooltip title={scd2Note ?? "分类归属按 SCD2 区间还原（effective_from / effective_to）"}>
        <Tag color={scd2Available ? "geekblue" : "red"} data-testid="scd2-asof-tag">
          分类归属口径日 {scd2AsOf ? formatCnDate(scd2AsOf) : "无数据"}
        </Tag>
      </Tooltip>
      {scd2Coverage ? (
        <Tooltip title={scd2Coverage.detail ?? "最近一次成分 ingest 的逐层覆盖与下界断言结果"}>
          <Tag color={scd2Coverage.last_run_status === "ok" && scd2Coverage.fully_ingested ? "green" : "red"} data-testid="scd2-coverage-tag">
            成分覆盖 {scd2Coverage.index_codes} 指数{scd2Coverage.fully_ingested ? "（完整）" : "（不完整）"}
            {scd2Coverage.zero_row_indices > 0 ? ` · 0 行 ${scd2Coverage.zero_row_indices}` : ""}
          </Tag>
        </Tooltip>
      ) : null}
      {onPickDay ? (
        <DatePicker
          size="small" allowClear placeholder="历史口径日"
          value={asOf ? dayjs(asOf) : null}
          onChange={(d: Dayjs | null) => onPickDay(d ? d.format("YYYY-MM-DD") : null)}
          data-testid="asof-picker"
        />
      ) : null}
      {asOfReason ? <Typography.Text type="secondary" style={{ fontSize: 12 }}>{asOfReason}</Typography.Text> : null}
    </Space>
  );
}
