import { useState, type ReactNode } from "react";
import { Alert, Button, Empty, Skeleton, Tag, Typography } from "antd";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { fetchJournalEntries, fetchJournalStats, journalExportUrl, type JournalEntry, type JournalStats } from "@/shared/api/journal";
import { formatAsOfDate } from "@/shared/ui/date";
import { EntryForm } from "./EntryForm";
import { ReviewModal } from "./ReviewModal";
import { VERDICT_META, VERDICT_ORDER, verdictLabel } from "../verdicts";
import { KIND_META, KIND_ORDER, kindCountsOutcome } from "../kinds";
import { POSITION_SIZE_META, POSITION_SIZE_ORDER, positionSizeLabel, positionSizeOf } from "../sizes";
import {
  GROSS_FALLBACK_LABEL, formatBrier, formatCalibrationRate, formatConsistency, formatShare,
  formatShareOrSample, formatSignedPct, hasCalibrationCurve, isEvaluationReady, netBasisLabel,
  netExcessOf, pickBasisValue,
} from "../metrics";
import "./JournalPanel.css";

const { Text } = Typography;

function snapshotLine(entry: JournalEntry): string {
  if (entry.snapshot_summary) return entry.snapshot_summary;
  const s = entry.snapshot;
  if (!s) return "创建时没有取到快照";
  const parts = [
    s.price != null && `价格 ${s.price.toFixed(2)} 元`,
    s.pct_chg != null && `当日 ${formatSignedPct(s.pct_chg)}`,
    s.sentiment_percentile != null && `情绪分位 ${Math.round(s.sentiment_percentile)}`,
    s.events?.length && `当日事件 ${s.events.length} 条`,
  ].filter(Boolean) as string[];
  return parts.length ? parts.join(" · ") : "创建时没有取到快照";
}

function EntryOutcome({ entry }: { entry: JournalEntry }) {
  if (!kindCountsOutcome(entry.kind)) {
    return (
      <span className="journal-entry__outcome" data-testid="journal-entry-outcome">
        <span className="journal-entry__excess num">{"收益 —（不计收益）"}</span>
      </span>
    );
  }
  if (entry.status !== "reviewed") return null;
  const excess = netExcessOf(entry.evaluation ?? entry.review ?? null);
  return (
    <span className="journal-entry__outcome" data-testid="journal-entry-outcome">
      <span className="journal-entry__excess num" data-testid="journal-reviewed-excess">{`超额 ${formatSignedPct(excess.value)}`}</span>
      <span className="journal-entry__basis">
        {excess.basis === "net" ? netBasisLabel(null) : excess.basis === "gross" ? GROSS_FALLBACK_LABEL : null}
      </span>
    </span>
  );
}

function EntryRow({ entry, onReview, onRecheck }: { entry: JournalEntry; onReview?: (e: JournalEntry) => void; onRecheck?: () => void }) {
  const reviewed = entry.status === "reviewed";
  const size = positionSizeOf(entry.position_size);
  const ready = isEvaluationReady(entry.evaluation);
  const testId = reviewed ? "journal-reviewed-item" : entry.status === "due" ? "journal-due-item" : "journal-open-item";

  return (
    <li className="journal-entry" data-testid={testId}>
      <div className="journal-entry__head">
        {reviewed ? (
          <Tag className="journal-entry__verdict" data-testid="journal-reviewed-verdict">{entry.review ? verdictLabel(entry.review.verdict) : "已复盘"}</Tag>
        ) : (
          <Tag className={entry.status === "due" ? "journal-entry__status--due" : "journal-entry__status--open"}>
            {entry.status === "due" ? "待复盘" : "未到期"}
          </Tag>
        )}
        <span className="journal-entry__symbol num">{entry.symbol ?? "市场"}</span>
        {size && <Tag className="journal-entry__size" data-testid="journal-entry-size">{`仓位：${positionSizeLabel(size)}`}</Tag>}
        <span className="journal-entry__due-on">{`到期 ${formatAsOfDate(entry.due_on)}`}</span>
        <EntryOutcome entry={entry} />
      </div>
      <p className="journal-entry__thesis">{entry.thesis.split(/\r?\n/)[0] ?? ""}</p>
      <p className="journal-entry__snapshot">{`快照：${snapshotLine(entry)}`}</p>
      {reviewed && entry.review?.note && <p className="journal-entry__note">{`你的备注：${entry.review.note}`}</p>}
      {onReview && entry.status === "due" && (
        <div className="journal-entry__actions">
          {entry.reviewable !== false ? (
            <>
              <Button type="primary" size="small" data-testid="journal-review-open" disabled={!ready} onClick={() => onReview(entry)}>复盘</Button>
              {!ready && (
                <>
                  <span className="journal-entry__not-ready" data-testid="journal-review-not-ready">结果未就绪（缺行情/基准），数据到位后即可复盘</span>
                  <Button size="small" data-testid="journal-recheck" onClick={onRecheck}>重新检查</Button>
                </>
              )}
            </>
          ) : (
            <span className="journal-entry__not-reviewable" data-testid="journal-not-reviewable">不可复盘（失效条件不可观测）</span>
          )}
        </div>
      )}
    </li>
  );
}

function EntryList({ items, emptyText, onReview, onRecheck }: {
  items: JournalEntry[]; emptyText?: string; onReview?: (e: JournalEntry) => void; onRecheck?: () => void;
}) {
  if (!items.length) return emptyText ? <Empty className="journal__empty" description={emptyText} /> : null;
  return (
    <ul className="journal__list">
      {items.map((e) => <EntryRow key={e.id} entry={e} onReview={onReview} onRecheck={onRecheck} />)}
    </ul>
  );
}

function StatsCard({ stats }: { stats: JournalStats }) {
  const { reviewed_n: reviewedN, by_kind: byKind, by_kind_median: byKindMedian, by_size: bySize, consistency, share_ci: shareCi, avg_weighted_excess_pct: weighted } = stats;
  const counts = stats.by_verdict ?? {};
  const consistencyText = formatConsistency(consistency);
  const avgExcess = pickBasisValue(stats.avg_excess_pct, stats.avg_net_excess_pct);

  return (
    <div className="journal-stats" data-testid="journal-stats">
      <div className="journal-stats__head">
        <span className="journal-stats__total">{`共 ${stats.n} 条 · 已复盘 ${reviewedN} 条`}</span>
      </div>
      {reviewedN < 5 ? (
        <p className="journal-stats__insufficient" data-testid="journal-stats-insufficient">{"样本不足（<5 条）"}</p>
      ) : (
        <>
          <ul className="journal-stats__list" data-testid="journal-stats-breakdown">
            {VERDICT_ORDER.map((key) => {
              const count = counts[key] ?? 0;
              return (
                <li className="journal-stats__row" key={key}>
                  <span className="journal-stats__label">{VERDICT_META[key].label}</span>
                  <span className="journal-stats__count num">{count}</span>
                  <span className="journal-stats__share num">{formatShare(reviewedN > 0 ? count / reviewedN : null)}</span>
                </li>
              );
            })}
          </ul>
          <div className="journal-stats__foot">
            <span>
              平均超额
              <span className="journal-stats__basis">{avgExcess.basis === "net" ? "（净）" : avgExcess.basis === "gross" ? "（毛口径）" : ""}</span>
              <span className="num">{` ${formatSignedPct(avgExcess.value)}`}</span>
            </span>
            {typeof weighted === "number" && Number.isFinite(weighted) && (
              <span data-testid="journal-stats-weighted-excess">
                加权超额<span className="journal-stats__basis">（按仓位加权，只观察不计）</span>
                <span className="num">{` ${formatSignedPct(weighted)}`}</span>
              </span>
            )}
            <span data-testid="journal-stats-discipline">
              没按计划执行占比<span className="num">{` ${formatShareOrSample(shareCi?.discipline_break, stats.discipline_break_share)}`}</span>
            </span>
            {shareCi?.win && (
              <span data-testid="journal-stats-win">
                净超额为正<span className="num">{` ${formatShareOrSample(shareCi.win, null)}`}</span>
              </span>
            )}
          </div>
          {avgExcess.basis === "gross" && <p className="journal-stats__basis-note" data-testid="journal-stats-basis-note">{GROSS_FALLBACK_LABEL}</p>}
        </>
      )}

      {byKind && (
        <div className="journal-stats__kinds" data-testid="journal-stats-by-kind">
          {KIND_ORDER.map((key) => (
            <span className="journal-stats__kind" key={key}>
              <span className="journal-stats__kind-label">{KIND_META[key].label}</span>
              <span className="journal-stats__kind-count num">{byKind[key] ?? 0}</span>
              {byKindMedian && (
                <span className="journal-stats__kind-median num" data-testid="journal-stats-kind-median">
                  {formatSignedPct(byKindMedian[key]?.median_net_excess_pct)}
                </span>
              )}
            </span>
          ))}
          <span className="journal-stats__kind-hint">「放弃」= 我决定不动：计入判断，不计入收益</span>
        </div>
      )}
      {consistency && consistencyText && (
        <div className="journal-stats__consistency" data-testid="journal-stats-consistency">
          <span className="journal-stats__label">归因自洽</span>
          <span className="journal-stats__count num" data-testid="journal-stats-consistency-value">{consistencyText}</span>
          {consistency.note && <span className="journal-stats__consistency-note" data-testid="journal-stats-consistency-note">{consistency.note}</span>}
        </div>
      )}
      {bySize && (
        <div className="journal-stats__kinds" data-testid="journal-stats-by-size">
          {POSITION_SIZE_ORDER.map((key) => (
            <span className="journal-stats__kind" key={key}>
              <span className="journal-stats__kind-label">{POSITION_SIZE_META[key].label}</span>
              <span className="journal-stats__kind-count num">{bySize[key] ?? 0}</span>
            </span>
          ))}
          <span className="journal-stats__kind-hint">「只观察」= 只记判断：计入判断，不计入收益</span>
        </div>
      )}
      {stats.exclusion_note && <p className="journal-stats__note" data-testid="journal-stats-exclusion-note">{stats.exclusion_note}</p>}
      {stats.multiple_comparison_note && <p className="journal-stats__note" data-testid="journal-stats-multiple-note">{stats.multiple_comparison_note}</p>}
    </div>
  );
}

function CalibrationCard({ stats }: { stats: JournalStats }) {
  const curve = hasCalibrationCurve(stats.calibration) ? stats.calibration : null;
  const note = stats.calibration_note ?? null;
  if (!curve && !note) return null;
  const bins = (curve?.bins ?? []).slice().sort((a, b) => a.confidence - b.confidence);
  const brier = formatBrier(curve?.brier);
  return (
    <div className="journal-calibration" data-testid="journal-calibration">
      <p className="journal-calibration__lead">你的信心与实际结果的对照</p>
      {curve && bins.length > 0 ? (
        <>
          <ul className="journal-calibration__list">
            {bins.map((bin) => (
              <li className="journal-calibration__row" key={bin.confidence} data-testid="journal-calibration-bin">
                <span className="journal-calibration__confidence">{`信心 ${bin.confidence}`}</span>
                <span className="journal-calibration__rate num">{formatCalibrationRate(bin)}</span>
                <span className="journal-calibration__n num">{`n=${bin.n}`}</span>
              </li>
            ))}
          </ul>
          <p className="journal-calibration__foot" data-testid="journal-calibration-foot">
            {`共 ${curve.n} 条已复盘且填了信心`}{brier ? ` · Brier ${brier}` : ""}
          </p>
        </>
      ) : (
        <p className="journal-calibration__note" data-testid="journal-calibration-note">{note ?? "样本不足（已复盘且填了信心的样本太少）"}</p>
      )}
    </div>
  );
}

function JournalSection({ title, count, isLoading, isError, errorDesc, children, testId }: {
  title: string; count?: number; isLoading: boolean; isError: boolean; errorDesc?: string; children: ReactNode; testId?: string;
}) {
  return (
    <section className="journal-section" data-testid={testId}>
      <h2 className="journal-section__title">
        {title}
        {typeof count === "number" && <span className="journal-section__count">{count}</span>}
      </h2>
      {isLoading ? <Skeleton active paragraph={{ rows: 2 }} />
        : isError ? <Alert type="warning" showIcon message={`${title}暂不可用`} description={errorDesc ?? "接口暂时没能返回数据，请稍后刷新重试；这不代表你没有记录。"} />
        : children}
    </section>
  );
}

export function JournalPanel() {
  const queryClient = useQueryClient();
  const [reviewing, setReviewing] = useState<JournalEntry | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();

  const openQuery = useQuery({ queryKey: ["journal", "list", "open"], queryFn: () => fetchJournalEntries("open") });
  const dueQuery = useQuery({ queryKey: ["journal", "list", "due"], queryFn: () => fetchJournalEntries("due") });
  const reviewedQuery = useQuery({ queryKey: ["journal", "list", "reviewed"], queryFn: () => fetchJournalEntries("reviewed") });
  const statsQuery = useQuery({ queryKey: ["journal", "stats"], queryFn: fetchJournalStats });

  const openItems = openQuery.data?.items ?? [];
  const dueItems = dueQuery.data?.items ?? [];
  const reviewedItems = reviewedQuery.data?.items ?? [];

  const handleCreated = () => {
    queryClient.invalidateQueries({ queryKey: ["journal"] });
    if (!searchParams.has("symbol") && !searchParams.has("from")) return;
    const next = new URLSearchParams(searchParams);
    next.delete("symbol"); next.delete("from");
    if (!next.has("tab")) next.set("tab", "journal");
    setSearchParams(next, { replace: true });
  };

  return (
    <div className="journal" data-testid="journal-panel">
      <div className="journal__meta">
        <span className="journal__due-count" data-testid="journal-due-count">
          {dueQuery.isLoading ? "待复盘 …" : `待复盘 ${dueItems.length} 条`}
        </span>
        <Text className="journal__hint">写下你自己的判断；到期时系统自动附上结果，由你归类错在哪。</Text>
      </div>

      <section className="journal-section" data-testid="journal-form-section">
        <h2 className="journal-section__title">记一笔</h2>
        <EntryForm onCreated={handleCreated} prefillSymbol={searchParams.get("symbol") ?? ""} fromTriage={searchParams.get("from") === "triage"} />
      </section>

      <JournalSection title="待复盘" count={dueItems.length} isLoading={dueQuery.isLoading} isError={dueQuery.isError} testId="journal-due-section">
        <EntryList items={dueItems} emptyText="还没有到期的记录。到期那天的记录会出现在这里，等你写下归因。" onReview={setReviewing} onRecheck={() => void Promise.all([dueQuery.refetch(), openQuery.refetch()])} />
        {openItems.length > 0 && (
          <div className="journal__open" data-testid="journal-open-section">
            <h3 className="journal__open-title">{`未到期（${openItems.length}）`}</h3>
            <EntryList items={openItems} />
          </div>
        )}
      </JournalSection>

      <JournalSection title="已复盘" count={reviewedItems.length} isLoading={reviewedQuery.isLoading} isError={reviewedQuery.isError} testId="journal-reviewed-section">
        <EntryList items={reviewedItems} emptyText="还没有复盘的记录。到期条目写完归因后会出现在这里。" />
      </JournalSection>

      <JournalSection title="统计" isLoading={statsQuery.isLoading} isError={statsQuery.isError || !statsQuery.data} errorDesc="接口暂时没能返回统计数据，请稍后刷新重试；这不代表你的记录有变化。" testId="journal-stats-section">
        {statsQuery.data && <><StatsCard stats={statsQuery.data} /><CalibrationCard stats={statsQuery.data} /></>}
      </JournalSection>

      <div className="journal__footer" data-testid="journal-footer">
        <a className="journal__export" data-testid="journal-export" href={journalExportUrl(statsQuery.data?.export_hint)}>导出我的日志</a>
        <span className="journal__privacy" data-testid="journal-privacy">日志不提供单条删除，以保证复盘记录不可篡改；如需清除请删除账号</span>
      </div>
      <p className="journal__disclaimer">决策日志记录的是你自己的判断，不构成投资建议；结果统计不代表未来表现。</p>
      <ReviewModal entry={reviewing} onClose={() => setReviewing(null)} />
    </div>
  );
}
