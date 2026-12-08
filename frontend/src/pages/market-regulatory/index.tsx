import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Alert, Breadcrumb, Button, Checkbox, DatePicker, Empty, Input,
  Segmented, Select, Space, Spin, Table, Tag, Tooltip, Typography,
} from "antd";
import { CopyOutlined, ReloadOutlined, SearchOutlined } from "@ant-design/icons";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import dayjs from "dayjs";
import type { ColumnsType } from "antd/es/table";
import { ChangeText, NumberText, SectionCard, StateWrapper, formatAsOfDate, formatCnDate, qualityBadgeText } from "@/shared/ui";
import { fetchRegulatoryRadar, type RegulatoryItem, type RegulatoryRadar } from "@/shared/api/regulatory";
import "./regulatory.css";

const { Paragraph } = Typography;

const DEGRADED_TEXT: Record<string, string> = {
  no_quotes: "库里还没有行情数据，无法计算监管异动。",
  not_a_trade_day: "所选日期没有行情（非交易日或数据尚未入库）。",
  price_limits_missing: "当日缺少交易所涨跌停价：涨停/跌停股可能漏列，明日触发价按板块固定限幅估算。",
  benchmark_missing: "基准指数日线缺日：3 日偏离值算不出来，下面各行的状态与 KPI 不可当“没有异动”读。",
};

const QUALITY_TEXT: Record<string, string> = {
  complete: qualityBadgeText("complete") ?? "收盘",
  partial: qualityBadgeText("partial") ?? "未完整",
  fallback: qualityBadgeText("fallback") ?? "按最近完整日",
  requested: "指定日期",
};

const EXCHANGE_TEXT: Record<string, string> = {
  Shanghai_Stocks: "沪市", Shenzen_Stocks: "深市", Beijing_Stocks: "北交所",
};

const statusTag = (item: RegulatoryItem) => {
  const dir = item.direction === "down" ? "（跌）" : "";
  if (item.status === "triggered") return <Tag color={item.direction === "up" ? "red" : "green"} className="reg-status">已达线{dir}</Tag>;
  if (item.status === "near") return <Tag color="orange" className="reg-status">临近{dir}</Tag>;
  return <Tag className="reg-status">观察{dir}</Tag>;
};

const ladderText = (item: RegulatoryItem) =>
  item.streak != null && item.streak > 0 ? `${item.streak} 连板`
  : item.boardsInWindow != null && item.boardsInWindow >= 2 ? `${item.daysSpan != null ? `${item.daysSpan} 天 ` : ""}${item.boardsInWindow} 板`
  : item.limitUp ? "首板" : item.limitDown ? "跌停" : "--";

const Dev3Cell = ({ item }: { item: RegulatoryItem }) =>
  item.dev3Pct == null ? (
    <Tooltip title="3 日窗口不完整：个股停牌 / 上市不足 3 个交易日 / 基准指数缺日">
      <span className="reg-muted">--（窗口缺行）</span>
    </Tooltip>
  ) : (
    <span className="reg-dev">
      <b className={Math.abs(item.dev3Pct) >= item.thresholdPct ? "reg-dev--hit" : undefined}>{item.dev3Pct.toFixed(2)}%</b>
      <span className="reg-muted"> / {item.thresholdPct.toFixed(0)}%</span>
    </span>
  );

const TriggerCell = ({ item }: { item: RegulatoryItem }) => {
  const t = item.nextTrigger;
  if (item.status === "triggered") return <span className="reg-muted">已触发</span>;
  if (!t) return <span className="reg-muted">--</span>;
  const up = item.direction === "up";
  if (up ? t.neededPct <= 0 : t.neededPct >= 0) return <span className="reg-trigger--hit">持平即触发</span>;
  if (!t.feasible) {
    return (
      <Tooltip title={`明日涨跌幅上限约 ${t.limitPct.toFixed(1)}%，所需幅度超过上限`}>
        <span className="reg-muted">涨跌停也难触发</span>
      </Tooltip>
    );
  }
  return (
    <span className="reg-trigger">
      <b>{up ? "≥" : "≤"} {t.price.toFixed(2)}</b>
      <span className="reg-muted"> 需 {up ? "+" : "-"}{Math.abs(t.neededPct).toFixed(2)}%</span>
    </span>
  );
};

const ITEM_COLUMNS: ColumnsType<RegulatoryItem> = [
  { title: "状态", key: "status", width: 96, render: (_, item) => statusTag(item) },
  {
    title: "股票", key: "name", width: 190,
    render: (_, item) => (
      <Space direction="vertical" size={0}>
        <Link to={`/company/${item.symbol}`} className="reg-name">{item.name}</Link>
        <span className="reg-muted reg-code">{item.symbol} · {item.board}{item.isSt ? " · ST" : ""}</span>
      </Space>
    ),
  },
  {
    title: "板数", key: "ladder", width: 96,
    sorter: (a, b) => (a.streak ?? a.boardsInWindow ?? -1) - (b.streak ?? b.boardsInWindow ?? -1),
    render: (_, item) => <span className="reg-ladder">{ladderText(item)}</span>,
  },
  { title: "收盘", dataIndex: "close", key: "close", width: 84, align: "right", sorter: (a, b) => a.close - b.close, render: (v: number) => <NumberText value={v} /> },
  { title: "今日", key: "day", width: 84, align: "right", sorter: (a, b) => (a.dayPct ?? -Infinity) - (b.dayPct ?? -Infinity), render: (_, item) => <ChangeText value={item.dayPct} /> },
  { title: "3 日偏离 / 阈值", key: "dev3", width: 150, sorter: (a, b) => (a.dev3Pct ?? -Infinity) - (b.dev3Pct ?? -Infinity), render: (_, item) => <Dev3Cell item={item} /> },
  { title: "10 日异动", dataIndex: "events10d", key: "events", width: 92, align: "right", sorter: (a, b) => a.events10d - b.events10d, render: (n: number) => <span className="num">{n} 次</span> },
  {
    title: "严重异常", key: "severe", width: 160,
    render: (_, item) => item.severeFlags.length ? (
      <Space size={4} wrap>{item.severeFlags.map((f) => <Tag key={f} color="volcano">{f}</Tag>)}</Space>
    ) : <span className="reg-muted">--</span>,
  },
  {
    title: "明日触发", key: "trigger", width: 150,
    sorter: (a, b) => (a.nextTrigger?.neededPct ?? Infinity) - (b.nextTrigger?.neededPct ?? Infinity),
    render: (_, item) => <TriggerCell item={item} />,
  },
  {
    title: "基准", key: "benchmark", width: 88,
    render: (_, item) => (
      <Tooltip title={`${item.benchmarkCode} · 阈值 ${item.thresholdPct.toFixed(0)}%`}>
        <span className="reg-muted">{item.benchmarkName}</span>
      </Tooltip>
    ),
  },
];

const PREVIEW_COLUMNS: ColumnsType<RegulatoryItem> = [
  { title: "股票", key: "name", render: (_, item) => <Space size={6}><Link to={`/company/${item.symbol}`}>{item.name}</Link><span className="reg-muted reg-code">{item.symbol}</span></Space> },
  { title: "状态", key: "status", width: 104, render: (_, item) => statusTag(item) },
  { title: "收盘", dataIndex: "close", key: "close", width: 84, align: "right", sorter: (a, b) => a.close - b.close, render: (v: number) => <NumberText value={v} /> },
  { title: "触发价 ≥", key: "price", width: 96, align: "right", render: (_, item) => <b className="num">{item.nextTrigger?.price.toFixed(2) ?? "--"}</b> },
  { title: "还需涨", key: "needed", width: 96, align: "right", render: (_, item) => item.nextTrigger ? <ChangeText value={item.nextTrigger.neededPct} /> : "--" },
  { title: "明日限幅", key: "limit", width: 96, align: "right", render: (_, item) => item.nextTrigger ? <span className="num reg-muted">±{item.nextTrigger.limitPct.toFixed(1)}%</span> : "--" },
  { title: "基准", key: "benchmark", width: 90, render: (_, item) => <span className="reg-muted">{item.benchmarkName}</span> },
];

const ThresholdTable = ({ thresholds }: { thresholds: RegulatoryRadar["thresholds"] }) => (
  <table className="reg-thresholds">
    <thead>
      <tr><th>板块</th><th>一般异动阈值（3 日累计偏离）</th><th>ST 阈值</th><th>日涨跌幅限制</th><th>基准指数</th></tr>
    </thead>
    <tbody>
      {thresholds.map((t) => (
        <tr key={`${t.exchange}-${t.board}`}>
          <td>{t.board}<span className="reg-muted"> · {EXCHANGE_TEXT[t.exchange] ?? t.exchange}</span></td>
          <td className="num">±{t.thresholdPct.toFixed(0)}%</td>
          <td className="num">{t.stThresholdPct != null ? `±${t.stThresholdPct.toFixed(0)}%` : "--"}</td>
          <td className="num">{t.stPriceLimitPct != null ? `${t.priceLimitPct.toFixed(0)}%（ST ${t.stPriceLimitPct.toFixed(0)}%）` : `${t.priceLimitPct.toFixed(0)}%`}</td>
          <td>{t.benchmarkName} <span className="reg-muted">{t.benchmarkCode}</span></td>
        </tr>
      ))}
    </tbody>
  </table>
);

export default function MarketRegulatoryPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [copied, setCopied] = useState(false);
  const dateParam = searchParams.get("date");

  const { data, isLoading, isFetching, isPlaceholderData, error, refetch } = useQuery({
    queryKey: ["market", "regulatory-anomalies", dateParam ?? "latest"],
    queryFn: () => fetchRegulatoryRadar({ date: dateParam ?? undefined, historyDays: 10 }),
    placeholderData: keepPreviousData,
    staleTime: dateParam ? Number.POSITIVE_INFINITY : 120_000,
    refetchInterval: dateParam ? false : 120_000,
  });

  const tab: "up" | "down" = searchParams.get("tab") === "down" ? "down" : "up";
  const statusParam = searchParams.get("status");
  const statusFilter: "all" | "triggered" | "near" = statusParam === "triggered" || statusParam === "near" ? statusParam : "all";
  const boardFilter = searchParams.get("board") ?? undefined;
  const query = searchParams.get("q") ?? "";
  const focusSymbol = searchParams.get("symbol");
  const ladderOnly = searchParams.get("ladder") === "1";

  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(searchParams);
    if (value) next.set(key, value);
    else next.delete(key);
    setSearchParams(next, { replace: true });
  };

  const clearFilters = () => {
    const next = new URLSearchParams(searchParams);
    ["q", "status", "board", "ladder", "symbol"].forEach((k) => next.delete(k));
    setSearchParams(next, { replace: true });
  };

  const directionItems = useMemo(() => (data?.items ?? []).filter((i) => i.direction === tab), [data, tab]);
  const scopedItems = useMemo(() => {
    const kw = query.trim().toLowerCase();
    return directionItems.filter((i) => {
      if (boardFilter && i.board !== boardFilter) return false;
      if (kw && !`${i.symbol} ${i.name}`.toLowerCase().includes(kw)) return false;
      if (ladderOnly && !(i.limitUp || i.limitDown || (i.boardsInWindow ?? 0) >= 2 || (i.streak ?? 0) > 0)) return false;
      return true;
    });
  }, [directionItems, boardFilter, query, ladderOnly]);

  const counts = useMemo(() => ({
    all: scopedItems.length,
    triggered: scopedItems.filter((i) => i.status === "triggered").length,
    near: scopedItems.filter((i) => i.status === "near").length,
  }), [scopedItems]);

  const items = useMemo(() => (statusFilter === "all" ? scopedItems : scopedItems.filter((i) => i.status === statusFilter)), [scopedItems, statusFilter]);
  const boardOptions = useMemo(() => Array.from(new Set(directionItems.map((i) => i.board))).sort((a, b) => a.localeCompare(b, "zh-CN")).map((b) => ({ label: b, value: b })), [directionItems]);

  const scrolledFor = useRef<string | null>(null);
  useEffect(() => {
    if (!focusSymbol || typeof document === "undefined" || scrolledFor.current === focusSymbol) return;
    const target = document.querySelector(`tr[data-row-key="${CSS.escape(focusSymbol)}"]`) ?? document.getElementById(`reg-turnover-${focusSymbol}`);
    if (!target) return;
    target.scrollIntoView({ block: "center", behavior: "smooth" });
    scrolledFor.current = focusSymbol;
  }, [focusSymbol, items]);

  const switchingDate = isFetching && isPlaceholderData;
  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard unavailable */ }
  };

  const preview = useMemo(() => (data?.items ?? [])
    .filter((i) => i.direction === "up" && i.status !== "triggered" && i.nextTrigger != null && i.nextTrigger.neededPct > 0)
    .sort((a, b) => (a.nextTrigger?.neededPct ?? 0) - (b.nextTrigger?.neededPct ?? 0)), [data]);

  const s = data?.summary;
  const kpis: Array<[string, number, string?]> = [
    ["涨向已达线", s?.upTriggered ?? 0, "up"], ["涨向临近", s?.upNear ?? 0, "warn"],
    ["跌向已达线", s?.downTriggered ?? 0, "down"], ["严重异常命中", s?.severe ?? 0, "warn"],
    ["今日涨停", s?.limitUp ?? 0], ["今日跌停", s?.limitDown ?? 0],
  ];
  const cardQuality = data && data.asOfQuality !== "requested" ? data.asOfQuality : null;

  return (
    <div className="reg-page">
      <Breadcrumb items={[{ title: <Link to="/market">市场</Link> }, { title: "监管异动雷达" }]} />

      <div className="reg-hero">
        <div>
          <h1>监管异动雷达</h1>
          <Paragraph className="reg-sub">
            按交易所《交易规则》口径，用收盘价测算「连续 3 个交易日收盘价涨跌幅偏离值累计」：已达线 / 临近 / 明日再涨多少触发。换手率口径（3 日均换手 ≥ 前 5 日 30 倍且累计 ≥ 20%）另列「仅换手率达标」旁路，不与价格口径合并成一个数字。不构成投资建议。
          </Paragraph>
        </div>
        <div className="reg-asof">
          <div>
            {data?.asOf ? formatAsOfDate(data.asOf) : "--"}
            {data && <Tag className="reg-quality">{QUALITY_TEXT[data.asOfQuality] ?? data.asOfQuality}</Tag>}
          </div>
          <Space size={6} wrap>
            <DatePicker
              size="small" allowClear placeholder="最新交易日"
              value={dateParam ? dayjs(dateParam) : null}
              disabledDate={(c) => c.isAfter(dayjs(), "day")}
              onChange={(v) => setParam("date", v ? v.format("YYYY-MM-DD") : null)}
            />
            {dateParam && <Button size="small" type="link" onClick={() => setParam("date", null)}>回到最新</Button>}
            <span className="reg-fetching" aria-live="polite">{switchingDate && <Spin size="small" />}</span>
            <span className="reg-muted">{dateParam ? "历史日期 · 不轮询" : "每 120 秒按缓存刷新"} · 价格口径 + 换手率旁路</span>
          </Space>
        </div>
      </div>

      <StateWrapper
        loading={isLoading}
        error={error as Error | null}
        empty={!data || data.asOf == null}
        emptyText={data?.degradedReason ? (DEGRADED_TEXT[data.degradedReason] ?? data.degradedReason) : "所选交易日没有可计算的行情"}
        onRetry={() => void refetch()}
      >
        {data && (
          <>
            {data.degradedReason && <Alert type="warning" showIcon className="reg-alert" message={DEGRADED_TEXT[data.degradedReason] ?? data.degradedReason} />}

            <div className="reg-kpis">
              {kpis.map(([label, value, tone]) => (
                <div key={label} className={`reg-kpi${tone ? ` reg-kpi--${tone}` : ""}`}>
                  <div className="reg-kpi__value num">{value}</div>
                  <div className="reg-kpi__label">{label}</div>
                </div>
              ))}
            </div>

            <SectionCard title="今日梯队" asof={data.asOf} quality={cardQuality} staleDays={data.staleDays} note={tab === "up" ? "涨向" : "跌向"}>
              <div className="reg-toolbar">
                <Space wrap size={8}>
                  <Segmented
                    value={tab}
                    onChange={(v) => setParam("tab", v === "down" ? "down" : null)}
                    options={[
                      { label: `涨向 ${s?.upTriggered ?? 0} / ${s?.upNear ?? 0}`, value: "up" },
                      { label: `跌向 ${s?.downTriggered ?? 0} / ${s?.downNear ?? 0}`, value: "down" },
                    ]}
                  />
                  <Segmented
                    value={statusFilter}
                    onChange={(v) => setParam("status", v === "all" ? null : String(v))}
                    options={[
                      { label: `全部 ${counts.all}`, value: "all" },
                      { label: `已达线 ${counts.triggered}`, value: "triggered" },
                      { label: `临近 ${counts.near}`, value: "near" },
                    ]}
                  />
                  <Select allowClear size="small" className="reg-board-select" placeholder="板块" value={boardFilter} onChange={(v) => setParam("board", v ?? null)} options={boardOptions} />
                  <Input allowClear size="small" className="reg-search" prefix={<SearchOutlined />} placeholder="代码 / 名称" aria-label="按代码或名称搜索" value={query} onChange={(e) => setParam("q", e.target.value)} />
                  <Checkbox checked={ladderOnly} onChange={(e) => setParam("ladder", e.target.checked ? "1" : null)}>只看涨停/梯队</Checkbox>
                </Space>
                <Space wrap size={8}>
                  <span className="reg-muted">共 {items.length} 只 · 状态：已达线 = 3 日偏离 ≥ 阈值；临近 = ≥ 阈值 80%</span>
                  <Button size="small" type="text" icon={<ReloadOutlined />} onClick={() => void refetch()}>刷新</Button>
                  <Button size="small" type="text" icon={<CopyOutlined />} onClick={() => void copyLink()}>{copied ? "已复制" : "复制链接"}</Button>
                </Space>
              </div>
              <Table<RegulatoryItem>
                rowKey="symbol" size="small" sticky={{ offsetHeader: 64 }} columns={ITEM_COLUMNS} dataSource={items}
                loading={switchingDate} pagination={{ pageSize: 20, hideOnSinglePage: true, showSizeChanger: false }} scroll={{ x: 1180 }}
                rowClassName={(i) => [i.status === "triggered" && "reg-row--hot", i.symbol === focusSymbol && "reg-row--focus"].filter(Boolean).join(" ")}
                locale={{
                  emptyText: (
                    <Empty description={items.length === 0 && scopedItems.length > 0 ? "没有符合状态筛选的票" : tab === "up" ? "今日没有涨向的涨停/梯队异动股" : "今日没有跌向的异动股"}>
                      <Button size="small" onClick={clearFilters}>清除筛选</Button>
                    </Empty>
                  ),
                }}
              />
              {data.turnoverOnly.length > 0 ? (
                <div className="reg-turnover" data-testid="reg-turnover-only">
                  <div className="reg-turnover__head">
                    仅换手率达标<span className="reg-muted">价格未达线 · 3 日日均换手 ≥ 前 5 日 30 倍且 3 日累计 ≥ 20%</span>
                  </div>
                  <div className="reg-turnover__chips">
                    {data.turnoverOnly.map((i) => (
                      <Tooltip key={i.symbol} title={`3日累计 ${i.turnover3dPct.toFixed(2)}% · 3日均 ${i.turnover3dAvgPct.toFixed(2)}% / 前5日均 ${i.turnoverPrev5AvgPct.toFixed(2)}% · ${i.turnoverRatio.toFixed(1)} 倍`}>
                        <Link id={`reg-turnover-${i.symbol}`} className="reg-chip reg-chip--turnover" to={`/company/${i.symbol}`}>
                          {i.name}<b>{i.turnoverRatio.toFixed(0)}×</b>
                        </Link>
                      </Tooltip>
                    ))}
                  </div>
                </div>
              ) : data.turnoverAvailable === false ? (
                <div className="reg-muted reg-turnover__missing" data-testid="reg-turnover-missing">
                  换手率口径数据未更新（截至 {data.turnoverAsOf ? formatAsOfDate(data.turnoverAsOf) : "--"}），本段暂不判定。
                </div>
              ) : null}
            </SectionCard>

            <SectionCard title="明日触发预告" note="最近 2 日 + 明日" asof={data.asOf} quality={cardQuality} staleDays={data.staleDays}>
              <Paragraph className="reg-note">明日 3 日窗口 = 最近 2 个已知交易日 + 明日；触发价按「基准指数明日不涨不跌」估算，基准实际涨跌会等额移动触发价。</Paragraph>
              <Table<RegulatoryItem>
                rowKey="symbol" size="small" columns={PREVIEW_COLUMNS} dataSource={preview.slice(0, 15)}
                pagination={false} scroll={{ x: 760 }} locale={{ emptyText: <Empty description="明日没有落在触发区间内的梯队股" /> }}
              />
              {preview.length > 15 && <div className="reg-muted reg-more">共 {preview.length} 只，按「还需涨幅」升序展示前 15 只。</div>}
            </SectionCard>

            <SectionCard title="近 10 个交易日异动" note="按首次越过阈值日">
              {data.history.length === 0 ? (
                <Empty description="近 10 个交易日没有股票越过阈值" />
              ) : (
                <div className="reg-history">
                  {data.history.map((day) => (
                    <div className="reg-history__day" key={day.tradeDate}>
                      <div className="reg-history__date">{formatCnDate(day.tradeDate)}<span className="reg-muted"> · {day.items.length} 只</span></div>
                      <div className="reg-history__chips">
                        {day.items.map((i) => (
                          <Tooltip key={`${day.tradeDate}-${i.symbol}`} title={`${i.board} · 3 日偏离 ${i.dev3Pct.toFixed(2)}%`}>
                            <Link to={`/company/${i.symbol}`} className={`reg-chip reg-chip--${i.direction}`}>
                              {i.name}<b>{i.direction === "up" ? "+" : ""}{i.dev3Pct.toFixed(2)}%</b>
                            </Link>
                          </Tooltip>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </SectionCard>

            <SectionCard title="口径与已知失效场景">
              <div className="reg-docs">
                <div><h4>阈值与基准</h4><ThresholdTable thresholds={data.thresholds} /></div>
                <div><h4>这个页面不保证什么</h4><ul className="reg-caveats">{data.caveats.map((c) => <li key={c}>{c}</li>)}</ul></div>
              </div>
            </SectionCard>
          </>
        )}
      </StateWrapper>
    </div>
  );
}
