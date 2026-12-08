import { useState, type ReactNode } from "react";
import { Alert, Button, Descriptions, Drawer, Empty, Popconfirm, Skeleton, Tag } from "antd";
import { DeleteOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { fetchTriage, fetchTriageRules, type TriageItem, type TriageResponse, type TriageRule, type TriageSeverity } from "@/shared/api/triage";
import { fetchJournalSummary, summaryCount } from "@/shared/api/journal";
import { formatAsOfDate } from "@/shared/ui/date";
import { useWatchlist } from "@/features/watchlist/useWatchlist";
import { RegimeLine } from "./RegimeLine";
import "./TriagePanel.css";

const SEVERITY_ORDER: readonly TriageSeverity[] = ["risk", "event", "attention", "background"];
const SEVERITY_LABEL: Record<TriageSeverity, string> = { risk: "风险", event: "事件", attention: "关注", background: "背景" };
const formatSignedPct = (v: number | null | undefined) => (v == null || Number.isNaN(v) ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}%`);
const verifyHref = (item: TriageItem) => (item.verify === "announcement" ? "/news" : `/stock/${encodeURIComponent(item.symbol)}`);
const journalHref = (item: TriageItem) => `/me?${new URLSearchParams({ tab: "journal", symbol: item.symbol, from: "triage" })}`;

function TriageCard({ item, onOpenRule, onRemove }: { item: TriageItem; onOpenRule: () => void; onRemove: (s: string) => void }) {
  return (
    <li className={`triage__card triage__card--${item.severity}`} data-testid="triage-item">
      <div className="triage__card-head">
        <Tag className={`triage__tag triage__tag--${item.severity}`}>{SEVERITY_LABEL[item.severity] ?? SEVERITY_LABEL.background}</Tag>
        <span className="triage__name">{item.name}</span>
        <span className="triage__symbol num">{item.symbol}</span>
        <Popconfirm title={`从自选移除 ${item.symbol}？`} okText="移除" cancelText="取消" onConfirm={() => onRemove(item.symbol)}>
          <Button className="triage__remove" type="text" size="small" danger aria-label={`从自选移除 ${item.symbol}`} icon={<DeleteOutlined />} />
        </Popconfirm>
      </div>
      <p className="triage__headline">{item.headline}</p>
      {item.facts.length > 0 && (
        <dl className="triage__facts">
          {item.facts.map((f, i) => (
            <div className="triage__fact" key={`${f.label}-${i}`}>
              <dt className="triage__fact-label">{f.label}</dt>
              <dd className="triage__fact-value num">{`${f.value}${f.unit}`}</dd>
            </div>
          ))}
        </dl>
      )}
      <div className="triage__rule" data-testid="triage-rule">
        <span className="triage__rule-text">{`规则：${item.rule_text} · ${item.rule_version} · 数据 ${item.source_table}`}</span>
        <Button type="link" size="small" className="triage__rule-open" data-testid="triage-rule-open" onClick={onOpenRule}>规则说明</Button>
      </div>
      <div className="triage__card-foot">
        <span className="triage__asof">数据截至 {formatAsOfDate(item.as_of)}</span>
        <span className="triage__actions">
          <Link className="triage__journal" data-testid="triage-journal" to={journalHref(item)}>记一笔</Link>
          {item.detector === "regulatory_anomaly" && (
            <Link className="triage__verify" data-testid="triage-regulatory" to={`/market/regulatory?symbol=${encodeURIComponent(item.symbol)}`}>异动雷达</Link>
          )}
          <Link className="triage__verify" to={verifyHref(item)}>复核</Link>
        </span>
      </div>
    </li>
  );
}

const RuleSection = ({ title, testId, children }: { title: string; testId?: string; children: ReactNode }) => (
  <section className="triage-rules__section" data-testid={testId}>
    <h4 className="triage-rules__section-title">{title}</h4>
    {children}
  </section>
);

function TriageRuleDetail({ rule }: { rule: TriageRule }) {
  const thresholds = Object.entries(rule.thresholds ?? {});
  const s = rule.stats;
  return (
    <div className="triage-rules__body">
      <RuleSection title="定义">
        <p className="triage-rules__definition">{rule.definition}</p>
        <p className="triage-rules__rule-text">{`规则：${rule.rule_text}`}</p>
      </RuleSection>
      <RuleSection title="阈值">
        {thresholds.length === 0 ? <p className="triage-rules__muted">该规则没有可展示的阈值。</p> : (
          <Descriptions column={1} size="small" bordered>
            {thresholds.map(([k, v]) => <Descriptions.Item key={k} label={k}>{String(v)}</Descriptions.Item>)}
          </Descriptions>
        )}
      </RuleSection>
      <RuleSection title="数据来源">
        <p className="triage-rules__rule-text">{rule.source_tables.length ? rule.source_tables.join("、") : "—"}</p>
        {rule.update_note && <p className="triage-rules__note">{rule.update_note}</p>}
      </RuleSection>
      <RuleSection title="已知失效场景">
        {rule.failure_modes.length === 0 ? <p className="triage-rules__muted">该规则暂无已知失效场景。</p> : (
          <ul className="triage-rules__failure">{rule.failure_modes.map((m) => <li key={m}>{m}</li>)}</ul>
        )}
      </RuleSection>
      <RuleSection title="历史统计" testId="triage-rule-stats">
        {s ? (
          <>
            <Descriptions className="triage-rules__stats-table" column={1} size="small" bordered>
              {[
                ["信号次数", s.signals],
                ["覆盖交易日", s.days],
                ["日均条数", `每日约 ${s.per_day} 条`],
                ["1 日超额中位", formatSignedPct(s.t1_excess_med)],
                ["5 日超额中位", formatSignedPct(s.t5_excess_med)],
                ["20 日超额中位", formatSignedPct(s.t20_excess_med)],
                ["5 日最差 5% 分位", formatSignedPct(s.t5_p05)],
              ].map(([label, val]) => <Descriptions.Item key={String(label)} label={label}>{val}</Descriptions.Item>)}
            </Descriptions>
            {s.basis && <p className="triage-rules__basis">{`口径：${s.basis}`}</p>}
            <p className="triage-rules__stats-foot">{`统计截至 ${formatAsOfDate(s.as_of)}，样本 ${s.signals} 次；历史统计不代表未来表现。`}</p>
          </>
        ) : (
          <p className="triage-rules__muted" data-testid="triage-rule-stats-note">{rule.stats_note || "该规则暂不统计。"}</p>
        )}
      </RuleSection>
    </div>
  );
}

function TriageRuleDrawer({ item, onClose }: { item: TriageItem | null; onClose: () => void }) {
  const { data, isLoading } = useQuery({ queryKey: ["triage", "rules"], queryFn: fetchTriageRules, enabled: item !== null, staleTime: 5 * 60_000 });
  const rule = item && data ? (data.rules.find((r) => r.key === item.detector) ?? null) : null;
  return (
    <Drawer title={rule ? `${rule.label} · ${rule.version}` : "规则说明"} placement="right" width={520} open={item !== null} onClose={onClose}>
      <div className="triage-rules" data-testid="triage-rule-drawer">
        {isLoading && <Skeleton active paragraph={{ rows: 5 }} />}
        {!isLoading && rule && <TriageRuleDetail rule={rule} />}
        {!isLoading && !rule && <p className="triage-rules__muted" data-testid="triage-rule-unavailable">规则说明暂不可用</p>}
      </div>
    </Drawer>
  );
}

function TriageEmpty({ data }: { data: TriageResponse }) {
  if (data.state === "no_watchlist") {
    return (
      <Empty className="triage__empty" description={<span>还没有自选股，先添加自选，这里会列出每天需要知道的事实。<Link className="triage__add" to="/me?tab=watchlist">添加自选</Link></span>} />
    );
  }
  const desc = data.state === "no_data"
    ? "最近一个完整交易日的数据还没就绪，今天暂时无法体检——这不等于你的自选没有情况。"
    : data.quiet_count > 0 ? `今天你的自选都平静（${data.quiet_count} 只）`
    : "今天还没能判定你的自选（行情未覆盖），这不等于没有情况。";
  return <Empty className="triage__empty" description={desc} />;
}

function TriageBody() {
  const { remove } = useWatchlist();
  const [ruleItem, setRuleItem] = useState<TriageItem | null>(null);
  const { data, isLoading, isError } = useQuery({ queryKey: ["triage"], queryFn: fetchTriage, staleTime: 30_000 });

  if (isLoading) return <Skeleton active paragraph={{ rows: 6 }} />;
  if (isError || !data) {
    return <Alert className="triage__error" type="warning" showIcon message="体检数据暂不可用" description="接口暂时没能返回数据，请稍后刷新重试；这不代表今天没有需要知道的事。" />;
  }
  const hasItems = data.items.length > 0;
  const hasData = data.state === "ok";
  return (
    <>
      {hasData && (
        <div className="triage__meta">
          <span>数据截至 {formatAsOfDate(data.as_of)}</span>
          {data.quiet_count > 0 && <span className="triage__quiet">今日平静 {data.quiet_count} 只</span>}
          {data.folded > 0 && <span className="triage__folded">另有 {data.folded} 项未展示</span>}
        </div>
      )}
      {hasData && data.unavailable.length > 0 && (
        <Alert
          className="triage__unavailable" type="info" showIcon
          message={`${data.unavailable.length} 项检查因数据暂缺未执行：${data.unavailable.join("、")}`}
          description="这些检查今天没有取到数据，相关事实可能不完整——不等于「没有发生」。"
        />
      )}
      {!hasItems && <TriageEmpty data={data} />}
      {hasItems && SEVERITY_ORDER.map((severity) => {
        const group = data.items.filter((i) => i.severity === severity);
        if (!group.length) return null;
        return (
          <section className="triage__group" key={severity} aria-label={SEVERITY_LABEL[severity]}>
            <h3 className="triage__group-title">
              {SEVERITY_LABEL[severity]}<span className="triage__group-count">{group.length}</span>
            </h3>
            <ul className="triage__list">
              {group.map((item) => <TriageCard item={item} key={`${item.symbol}-${item.detector}`} onOpenRule={() => setRuleItem(item)} onRemove={remove} />)}
            </ul>
          </section>
        );
      })}
      {data.disclaimer && <p className="triage__disclaimer">{data.disclaimer}</p>}
      <TriageRuleDrawer item={ruleItem} onClose={() => setRuleItem(null)} />
    </>
  );
}

function TriageDueHint() {
  const { data } = useQuery({ queryKey: ["journal", "summary"], queryFn: fetchJournalSummary, staleTime: 60_000, retry: false });
  const due = summaryCount(data, "due");
  if (due === null || due <= 0) return null;
  return <Link className="triage__due-hint" data-testid="triage-due-hint" to="/me?tab=journal&status=due">{`有 ${due} 条判断今日到期 → 去复盘`}</Link>;
}

export function TriagePanel() {
  return <div className="triage"><TriageDueHint /><RegimeLine /><TriageBody /></div>;
}
