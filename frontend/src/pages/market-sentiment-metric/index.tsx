import { useMemo } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Breadcrumb, Button, Collapse, Empty, Result, Segmented, Skeleton, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { ArrowLeftOutlined } from "@ant-design/icons";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ProvenanceLink } from "@/features/provenance/ProvenanceLink";
import { EChart } from "@/shared/ui/EChart";
import { qualityBadgeText, useIsNarrowViewport } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import {
  fetchSentimentMetric,
  isSentimentMetricKey,
  type SentimentMetricDetail,
  type SentimentMetricKey,
  type SentimentMetricUnit,
} from "@/shared/api/limitUp";
import {
  formatMetricCompact,
  formatMetricDelta,
  formatMetricDisplay,
  metricAxisSuffix,
  metricAxisValue,
  metricUnitSuffix,
} from "@/features/sentiment/metricDetailFormat";
import { regimeBandData } from "@/features/sentiment/regimeStyle";
import "@/pages/market-sentiment-metric/metric-detail.css";

const RANGES = [20, 60, 120, 250] as const;
type RangeDays = (typeof RANGES)[number];
const TABLE_ROWS = 20;
const GROUP_LABEL: Record<string, string> = { breadth: "市场宽度", money: "赚钱效应", promotion: "接力强度", space: "空间高度" };

const signedClass = (v: number | null, hotterWhen: "high" | "low") =>
  v == null || v === 0 ? "smd-delta--flat" : (v > 0) === (hotterWhen === "high") ? "smd-delta--hot" : "smd-delta--cold";

const valueTone = (v: number | null, unit: SentimentMetricUnit) =>
  v == null ? "smd-value--muted" : unit === "pct" ? (v > 0 ? "smd-value--hot" : v < 0 ? "smd-value--cold" : "") : "";

const binLabel = (from: number, to: number, unit: SentimentMetricUnit) =>
  `${formatMetricCompact(from, unit)}~${formatMetricCompact(to, unit)}`;

const lowSampleScatter = (data: Array<number | null>, borderColor: string, size: number, borderWidth: number) => ({
  type: "scatter",
  data,
  symbolSize: size,
  itemStyle: { color: "transparent", borderColor, borderWidth },
  z: 4,
});

export default function SentimentMetricPage() {
  const { metric } = useParams<{ metric: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const rawDays = Number(searchParams.get("days"));
  const days: RangeDays = (RANGES as readonly number[]).includes(rawDays) ? (rawDays as RangeDays) : 250;
  const valid = isSentimentMetricKey(metric);
  const metricKey: SentimentMetricKey = valid ? metric : "zt_count";

  const query = useQuery({
    queryKey: ["sentiment", "metric", metricKey, days],
    queryFn: () => fetchSentimentMetric(metricKey, days),
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: true,
    retry: 1,
    enabled: valid,
    placeholderData: keepPreviousData,
  });

  if (!valid) {
    return (
      <div className="smd">
        <Result
          status="404"
          title="未知的情绪指标"
          subTitle={`/market/sentiment/${metric ?? ""} 不在 9 个情绪指标里。`}
          extra={<Link to="/market?tab=sentiment"><Button type="primary">返回短线情绪</Button></Link>}
        />
      </div>
    );
  }

  if (query.isError) {
    return (
      <div className="smd">
        <Result
          status="error"
          title="指标历史读取失败"
          subTitle="后端 /api/v1/market/sentiment/metrics 未取到。缺失不补 0，本页不显示任何估算值。"
          extra={
            <div className="smd-actions">
              <Button type="primary" onClick={() => void query.refetch()}>重试</Button>
              <Link to="/market?tab=sentiment"><Button>返回短线情绪</Button></Link>
            </div>
          }
        />
      </div>
    );
  }

  const data = query.data;
  const activeKey = data?.metric.key ?? metricKey;
  const badge = data ? qualityBadgeText(data.asOfQuality) : null;

  return (
    <div className="smd">
      <Breadcrumb
        className="smd-crumb"
        items={[
          { title: <Link to="/market">行情中心</Link> },
          { title: <Link to="/market?tab=sentiment">短线情绪</Link> },
          { title: data?.metric.label ?? "指标详情" },
        ]}
      />

      <header className="smd-head">
        <Link className="smd-back" to="/market?tab=sentiment" aria-label="返回短线情绪">
          <ArrowLeftOutlined /><span>短线情绪</span>
        </Link>
        <div className="smd-head__main">
          <Typography.Title level={4} className="smd-head__title">
            {data?.metric.label ?? "情绪指标"} <span className="smd-head__tail">历史追踪</span>
            {data?.metric.key && <ProvenanceLink metricKey={data.metric.key} asOf={data.asOf ?? null} label="查看该指标的数据溯源" />}
          </Typography.Title>
          <div className="smd-meta">
            {data ? (
              <>
                <span className="smd-meta__chip">情绪温度计</span>
                <span className="smd-meta__chip">{GROUP_LABEL[data.metric.group] ?? data.metric.group}</span>
                <span className="smd-meta__sep" aria-hidden="true" />
                <span className="smd-meta__item">数据截至 <b className="num">{data.asOf ?? "--"}</b></span>
                {badge && <Tag className="smd-meta__quality" bordered={false}>{badge}</Tag>}
                <span className="smd-meta__item">
                  有效样本 <b className="num">{data.stats?.sampleCount ?? 0}</b> / 窗口 <b className="num">{data.window.samples}</b>
                </span>
              </>
            ) : "正在读取历史序列。"}
          </div>
        </div>
      </header>

      <div className="smd-range">
        <span className="smd-range__label">窗口</span>
        <Segmented<RangeDays>
          size="small"
          value={days}
          onChange={(value) => {
            const next = new URLSearchParams(searchParams);
            next.set("days", String(value));
            setSearchParams(next, { replace: true });
          }}
          options={RANGES.map((r) => ({ label: `${r}D`, value: r }))}
        />
        <span className="smd-range__hint">统计/分位随窗口重算；阶段背景带恒用 250 日 PIT</span>
      </div>

      {data && query.isFetching && <div className="smd-loading" role="progressbar" aria-label="正在切换指标" />}

      {query.isPending || !data ? (
        <div className="smd-card"><Skeleton active paragraph={{ rows: 6 }} /></div>
      ) : (
        <>
          <Hero data={data} />
          <nav className="smd-switch" aria-label="切换情绪指标">
            {data.peers.map((peer) => {
              const active = peer.key === activeKey;
              return (
                <Link
                  key={peer.key}
                  to={`/market/sentiment/${peer.key}`}
                  replace
                  className={`smd-switch__item${active ? " smd-switch__item--active" : ""}`}
                  aria-current={active ? "page" : undefined}
                >
                  <span className="smd-switch__label">{peer.label}</span>
                  <span className="smd-switch__value num">
                    {formatMetricDisplay(peer.latestValue, peer.unit)}
                    {peer.lowSample && <span className="smd-switch__warn">*</span>}
                  </span>
                </Link>
              );
            })}
          </nav>
          <TrendCard data={data} />
          <div className="smd-grid">
            <DistributionCard data={data} />
            <StatsCard data={data} />
          </div>
          <RecentTrend data={data} />
          <section className="smd-caliber">
            <h2>口径与缺失</h2>
            <p>{data.metric.caliber}</p>
            <p>
              本页所有统计量、分位与直方图都由后端按<strong>有效样本</strong>计算（NULL
              的日子既不进样本也不计 0）；样本不足时整块显示「不给分位 / 不画分布」，而不是给一个看起来像事实的数字。
            </p>
            <p>
              窗口 = `market_sentiment_daily` 最近 {data.window.days} 行（实际 {data.window.samples} 个交易日），不插值、不补缺日；数据在盘后任务落库后才会前进到当日。
            </p>
          </section>
        </>
      )}
    </div>
  );
}

function Hero({ data }: { data: SentimentMetricDetail }) {
  const { unit, hotterWhen, label } = data.metric;
  const latest = data.latest?.value ?? null;
  const lowSample = data.latest?.lowSample ?? false;
  const { percentileRank: rank, streak } = data;
  return (
    <section className="smd-hero" data-testid="sentiment-metric-hero">
      <div className="smd-hero__value">
        <span className={`smd-value num ${valueTone(latest, unit)}`}>{formatMetricDisplay(latest, unit)}</span>
        {(unit === "count" || unit === "board") && <span className="smd-value__unit">{metricUnitSuffix(unit)}</span>}
        {lowSample ? (
          <Tag className="smd-low-sample" bordered={false}>样本不足</Tag>
        ) : (
          <span className={`smd-delta num ${signedClass(data.delta, hotterWhen)}`}>
            {formatMetricDelta(data.delta, unit)}<span className="smd-delta__cap">较前值</span>
          </span>
        )}
      </div>
      <p
        className="smd-hero__sub num"
        title={data.latestInterval ? `Wilson 95% 区间（n=${data.latestInterval.n}）` : "该指标没有二项比例区间"}
      >
        {data.latestInterval
          ? `95% 区间 [${formatMetricCompact(data.latestInterval.low, unit)}, ${formatMetricCompact(data.latestInterval.high, unit)}] · n=${data.latestInterval.n}`
          : unit === "ratio" ? "样本不足，无区间" : unit === "pct" ? "均值型指标，无比例区间" : "计数型指标，无比例区间"}
      </p>
      <p className="smd-hero__rank">
        {lowSample ? (
          <span className="smd-warn">
            当日样本 n={data.latest?.n ?? "--"} &lt; {data.sampleGate?.minN ?? 5}，原始值仍展示，但不参与统计量与分位 —— 小样本的百分比不是信号。
          </span>
        ) : data.insufficientHistory || rank == null ? (
          <span className="smd-warn">
            历史样本不足（有效样本 {data.stats?.sampleCount ?? 0} &lt; 60），本页不给分位 —— 不给假位置。
          </span>
        ) : (
          <>
            当前值位于近 <b className="num">{data.window.samples}</b> 个交易日的 <b className="num">{rank.toFixed(1)}%</b> 分位（{label}在 <b className="num">{data.window.from}</b> → <b className="num">{data.window.to}</b> 的窗口里）。
          </>
        )}
      </p>
      <p className="smd-hero__hint">
        {hotterWhen === "high" ? "数值越高 = 情绪越热" : "数值越高 = 情绪越冷"}
        {streak.side != null && streak.days > 0 ? (
          <> · 已连续 <b className="num">{streak.days}</b> 个交易日{streak.side === "above" ? "高于" : "低于"}窗口中位数<b className="num"> {formatMetricDisplay(streak.median, unit)}</b></>
        ) : " · 最新一日没有可判定的连续方向"}
        {data.latest?.n != null && <> · 当日样本 <b className={`num${lowSample ? " smd-warn" : ""}`}>{data.latest.n}</b></>}
      </p>
    </section>
  );
}

function TrendCard({ data }: { data: SentimentMetricDetail }) {
  const { colors, mode } = useTheme();
  const narrow = useIsNarrowViewport();
  const { unit } = data.metric;
  const refPairs = ([["P25", data.stats?.p25], ["P50", data.stats?.median], ["P75", data.stats?.p75]] as Array<[string, number | null | undefined]>)
    .filter((r): r is [string, number] => r[1] != null);
  const refText = refPairs.map(([n, v]) => `${n} ${formatMetricDisplay(v, unit)}`).join(" · ");

  const option = useMemo(() => {
    const dates = data.series.map((p) => p.tradeDate);
    return {
      animation: false,
      legend: { show: false },
      grid: { left: 56, right: 44, top: 24, bottom: 64 },
      tooltip: {
        trigger: "axis",
        formatter: (params: unknown) => {
          const p = data.series[(params as Array<{ dataIndex: number }>)?.[0]?.dataIndex ?? -1];
          if (!p) return "";
          return `<b>${p.tradeDate}</b><br/>${data.metric.label}：${p.value == null ? "--" : formatMetricDisplay(p.value, unit)}${p.n == null ? "" : `<br/>样本 n=${p.n}`}`;
        },
      },
      xAxis: {
        type: "category", data: dates, boundaryGap: false,
        axisLabel: {
          formatter: (v: string) => v.slice(5),
          interval: (i: number) => i === dates.length - 1 || i % Math.max(1, Math.ceil(dates.length / 6)) === 0,
          hideOverlap: true,
        },
      },
      yAxis: { type: "value", scale: true, axisLabel: { formatter: `{value}${metricAxisSuffix(unit)}` } },
      dataZoom: [{ type: "inside", start: 0, end: 100 }, { type: "slider", height: 18, bottom: 8 }],
      series: [
        {
          type: "line",
          data: data.series.map((p) => (p.value == null || p.lowSample ? null : metricAxisValue(p.value, unit))),
          connectNulls: true, showSymbol: false, smooth: false,
          lineStyle: { width: 1.8, color: colors.accent },
          itemStyle: { color: colors.accent },
          markArea: { silent: true, label: { show: false }, data: regimeBandData(data.regime?.segments ?? [], dates, colors, mode === "dark" ? 0.03 : 0.05) },
          areaStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: `${colors.accent}33` }, { offset: 1, color: `${colors.accent}00` }] } },
          markLine: {
            silent: true, symbol: "none", label: { show: false },
            lineStyle: { type: "dashed", width: 1, color: colors.border },
            data: refPairs.map(([name, value]) => ({
              name: `${name} ${formatMetricCompact(value, unit)}`,
              yAxis: metricAxisValue(value, unit),
              lineStyle: { type: "dashed", color: colors.border },
            })),
          },
        },
        lowSampleScatter(data.series.map((p) => (p.lowSample && p.value != null ? metricAxisValue(p.value, unit) : null)), colors.textSecondary, 5, 1.3),
      ],
    };
  }, [colors, data, mode, refPairs, unit]);

  return (
    <section className="smd-card" data-testid="sentiment-metric-trend">
      <header className="smd-card__head">
        <h2>近 {data.window.samples} 个交易日走势</h2>
        <span className="smd-card__note">背景带 = 周期阶段 · 虚线 = 窗口分位 · 空心 = 样本不足</span>
      </header>
      <EChart option={option} height={narrow ? 260 : 330} />
      <div className="smd-card__footrow">
        {refText && <p className="smd-card__refs">分位参考：{refText}</p>}
        {data.regime?.current && (
          <p className="smd-card__refs smd-regime-key">
            阶段：<i className="smd-key smd-key--cold" />冰点/退潮<i className="smd-key smd-key--neutral" />修复/分歧<i className="smd-key smd-key--hot" />发酵<i className="smd-key smd-key--extreme" />高潮
          </p>
        )}
      </div>
    </section>
  );
}

function DistributionCard({ data }: { data: SentimentMetricDetail }) {
  const { colors } = useTheme();
  const narrow = useIsNarrowViewport();
  const { unit } = data.metric;
  const current = data.latest?.value;
  const showCurrent = current != null && !data.latest?.lowSample;
  const currentIdx = current == null ? -1 : data.distribution.findIndex((b, i) => current >= b.from && (current < b.to || i === data.distribution.length - 1));
  const currentBin = currentIdx >= 0 ? data.distribution[currentIdx] : null;

  const option = useMemo(() => ({
    animation: false,
    grid: { left: 48, right: 18, top: narrow ? 30 : 42, bottom: 56 },
    tooltip: { trigger: "axis" },
    xAxis: { type: "category", data: data.distribution.map((b) => binLabel(b.from, b.to, unit)), axisLabel: { rotate: 40, fontSize: 10, interval: 0 } },
    yAxis: { type: "value", name: narrow ? undefined : "天数", nameLocation: "end", nameGap: 10, nameTextStyle: { fontSize: 10, align: "left" }, minInterval: 1 },
    series: [{
      type: "bar",
      data: data.distribution.map((b) => b.count),
      itemStyle: { color: colors.accent, opacity: 0.55 },
      barMaxWidth: 26,
      markLine: !showCurrent ? undefined : {
        silent: true, symbol: ["none", "none"],
        label: {
          formatter: `当前 ${formatMetricDisplay(current, unit)}`,
          position: "end", distance: 6, align: "center", verticalAlign: "bottom",
          color: colors.up, fontSize: 10, fontWeight: 600,
          backgroundColor: colors.bgPanel, borderColor: colors.up, borderWidth: 1, borderRadius: 3, padding: [2, 5],
        },
        lineStyle: { color: colors.up, type: "solid", width: 1.5 },
        data: [{ xAxis: Math.max(0, Math.min(currentIdx, data.distribution.length - 1)) }],
      },
    }],
  }), [colors, current, currentIdx, data.distribution, narrow, showCurrent, unit]);

  const pctShare = currentBin ? ((currentBin.count / (data.stats?.sampleCount || 1)) * 100).toFixed(1) : "0.0";
  return (
    <section className="smd-card" data-testid="sentiment-metric-distribution">
      <header className="smd-card__head">
        <h2>历史分布</h2>
        <span className="smd-card__note">等宽 10 箱 · 纵轴为天数</span>
      </header>
      {data.distribution.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={`有效样本不足 10 个（当前 ${data.stats?.sampleCount ?? 0}），不画分布`} />
      ) : (
        <>
          <EChart option={option} height={260} />
          <p className="smd-card__foot">
            {current == null || !currentBin
              ? "当日无值，标不出落点。"
              : data.latest?.lowSample
                ? `当日样本 n=${data.latest?.n ?? "--"} < ${data.sampleGate?.minN ?? 5}，未进入分布；该区间在有效样本中 ${currentBin.count} 天（占 ${pctShare}%）。`
                : `当前值 ${formatMetricDisplay(current, unit)} 落在 ${binLabel(currentBin.from, currentBin.to, unit)} 箱：该箱 ${currentBin.count} 天，占有效样本 ${pctShare}%。`}
          </p>
        </>
      )}
    </section>
  );
}

function StatsCard({ data }: { data: SentimentMetricDetail }) {
  const { unit } = data.metric;
  const s = data.stats;
  const rows: Array<[string, number | null | undefined, string]> = [
    ["最小值", s?.min, "窗口内最低"], ["P25", s?.p25, "四分之一分位"], ["中位数", s?.median, "窗口中枢"],
    ["P75", s?.p75, "四分之三分位"], ["最大值", s?.max, "窗口内最高"], ["均值", s?.mean, "算术平均"], ["标准差", s?.std, "总体标准差"],
  ];
  return (
    <section className="smd-card" data-testid="sentiment-metric-stats">
      <header className="smd-card__head">
        <h2>窗口统计</h2>
        <span className="smd-card__note">有效样本 {s?.sampleCount ?? 0} / 窗口 {data.window.samples}</span>
      </header>
      {!s ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="有效样本不足 5 个，不给均值/分位（避免把噪声读成事实）" />
      ) : (
        <>
          <dl className="smd-stats">
            {rows.map(([label, value, hint]) => (
              <div className="smd-stats__item" key={label}>
                <dt>{label}</dt><dd className="num">{formatMetricDisplay(value, unit)}</dd><small>{hint}</small>
              </div>
            ))}
          </dl>
          <p className="smd-card__foot">
            {data.sampleGate ? `样本门槛 n≥${data.sampleGate.minN}：${data.sampleGate.excludedDays} 天被排除（原始值仍在图上）` : "计数型指标：无样本门槛"}
          </p>
        </>
      )}
    </section>
  );
}

function RecentTrend({ data }: { data: SentimentMetricDetail }) {
  const { colors } = useTheme();
  const narrow = useIsNarrowViewport();
  const { unit } = data.metric;

  const points = useMemo(() => {
    const start = Math.max(0, data.series.length - TABLE_ROWS);
    return data.series.slice(start).map((p, i) => {
      const prev = data.series[start + i - 1];
      return { ...p, delta: p.value != null && prev?.value != null ? p.value - prev.value : null };
    });
  }, [data.series]);

  const option = useMemo(() => {
    const last = points[points.length - 1];
    return {
      animation: false,
      legend: { show: false },
      grid: { left: 44, right: 52, top: 24, bottom: 26 },
      tooltip: {
        trigger: "axis",
        formatter: (params: unknown) => {
          const p = points[(params as Array<{ dataIndex: number }>)?.[0]?.dataIndex ?? -1];
          if (!p) return "";
          const n = p.n == null ? "" : `<br/>样本 n=${p.n}${p.lowSample ? "（样本小，不参与统计）" : ""}`;
          return `<b>${p.tradeDate}</b><br/>${data.metric.label}：${formatMetricDisplay(p.value, unit)}<br/>较前一日：${p.delta == null ? "--" : formatMetricDelta(p.delta, unit)}${n}`;
        },
      },
      xAxis: { type: "category", data: points.map((p) => p.tradeDate.slice(5)), axisLabel: { fontSize: 10, interval: narrow ? 3 : 1, showMaxLabel: true, hideOverlap: true } },
      yAxis: { type: "value", scale: true, minInterval: 1, splitNumber: 3, axisLabel: { formatter: `{value}${metricAxisSuffix(unit)}` } },
      series: [
        {
          type: "line",
          data: points.map((p) => ({
            value: p.value == null || p.lowSample ? null : metricAxisValue(p.value, unit),
            itemStyle: p.lowSample
              ? { color: colors.bgPanel, borderColor: colors.textSecondary, borderWidth: 1.4 }
              : { color: p.delta == null || p.delta === 0 ? colors.flat : p.delta > 0 ? colors.up : colors.down },
          })),
          connectNulls: true, showSymbol: true, symbolSize: 7,
          lineStyle: { width: 1.6, color: colors.accent },
          endLabel: { show: last?.value != null && !last?.lowSample, formatter: () => formatMetricDisplay(last?.value, unit), color: colors.textPrimary, fontSize: 11, distance: 4 },
        },
        lowSampleScatter(points.map((p) => (p.lowSample && p.value != null ? metricAxisValue(p.value, unit) : null)), colors.textSecondary, 6, 1.4),
      ],
    };
  }, [colors, data.metric.label, narrow, points, unit]);

  const tableRows = useMemo(() => [...points].reverse(), [points]);
  const columns: ColumnsType<(typeof tableRows)[number]> = [
    { title: "交易日", dataIndex: "tradeDate", width: narrow ? 74 : 130, render: (v: string) => <span className="num">{narrow ? v.slice(5) : v}</span> },
    { title: data.metric.label, dataIndex: "value", align: "right", render: (v: number | null) => <span className="num">{formatMetricDisplay(v, unit)}</span> },
    { title: narrow ? "较前值" : "较前一交易日", dataIndex: "delta", align: "right", render: (v: number | null) => <span className={`num ${signedClass(v, data.metric.hotterWhen)}`}>{formatMetricDelta(v, unit)}</span> },
    ...(narrow ? [] : [{
      title: "样本 n", dataIndex: "n" as const, align: "right" as const, width: 90,
      render: (v: number | null, r: { lowSample: boolean }) => <span className={`num ${r.lowSample ? "smd-warn" : "smd-muted"}`}>{v ?? "--"}</span>,
    }]),
  ];

  return (
    <section className="smd-card" data-testid="sentiment-metric-recent">
      <header className="smd-card__head">
        <h2>近 {points.length} 个交易日</h2>
        <span className="smd-card__note">
          点色 = 较前一交易日：<b className="smd-legend smd-legend--hot">红增</b> / <b className="smd-legend smd-legend--cold">绿减</b> · 空心 = 样本不足
        </span>
      </header>
      <EChart option={option} height={narrow ? 180 : 210} />
      <Collapse
        ghost size="small" className="smd-details"
        items={[{
          key: "table",
          label: <span className="smd-details__label">逐日明细（表格）</span>,
          children: <Table size="small" rowKey="tradeDate" pagination={false} columns={columns} dataSource={tableRows} />,
        }]}
      />
    </section>
  );
}
