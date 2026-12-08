import { useEffect, useState, type ReactNode } from "react";
import { Alert, Input, Modal, Radio, Space, Typography, message } from "antd";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { reviewJournalEntry, type JournalEntry, type JournalVerdict } from "@/shared/api/journal";
import { formatAsOfDate } from "@/shared/ui/date";
import { VERDICT_META, VERDICT_ORDER } from "../verdicts";
import { GROSS_FALLBACK_LABEL, formatSignedPct, netBasisLabel, netExcessOf, netOutcomeOf } from "../metrics";

const { Text } = Typography;
const formatHit = (hit: boolean | null | undefined) => (hit === true ? "已触发" : hit === false ? "未触发" : "—");

function ReviewCell({ label, value, testId, num = true, sub }: {
  label: string; value: ReactNode; testId?: string; num?: boolean; sub?: string;
}) {
  return (
    <div className="journal-review__cell">
      <dt>{label}</dt>
      <dd className={num ? "num" : undefined} data-testid={testId}>{value}</dd>
      {sub && <dd className="journal-review__gross num">{sub}</dd>}
    </div>
  );
}

export function ReviewModal({ entry, onClose }: { entry: JournalEntry | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [verdict, setVerdict] = useState<JournalVerdict | undefined>();
  const [note, setNote] = useState("");

  useEffect(() => { if (entry) { setVerdict(undefined); setNote(""); } }, [entry]);

  const mutation = useMutation({
    mutationFn: (p: { id: number; verdict: JournalVerdict; note?: string }) =>
      reviewJournalEntry(p.id, { verdict: p.verdict, note: p.note }),
    onSuccess: () => { message.success("复盘已记录"); queryClient.invalidateQueries({ queryKey: ["journal"] }); onClose(); },
    onError: () => message.error("复盘没能提交，请稍后重试"),
  });

  const ev = entry ? (entry.evaluation ?? entry.review ?? null) : null;
  const outcome = netOutcomeOf(ev);
  const excess = netExcessOf(ev);
  const usesNet = outcome.basis === "net" || excess.basis === "net";
  const benchNote = ev?.bench_basis_note ?? entry?.snapshot?.bench_basis_note ?? null;
  const benchFallback = typeof ev?.bench_fallback === "boolean" ? ev.bench_fallback : entry?.snapshot?.bench_spec?.fallback === true;
  const mae = typeof ev?.mae_pct === "number" ? ev.mae_pct : null;
  const firstTouch = ev?.first_touch_invalidation ?? null;
  const daysTo = typeof ev?.days_to_invalidation === "number" ? ev.days_to_invalidation : null;
  const earningsNote = ev?.earnings_in_window === true ? (ev.earnings_note ?? "").trim() : "";
  const unlockNote = ev?.unlock_in_window === true ? (ev.unlock_note ?? "").trim() : "";

  return (
    <Modal
      open={entry !== null}
      title={entry ? `复盘：${entry.symbol ?? "市场"}` : "复盘"}
      onCancel={onClose}
      destroyOnClose
      width={560}
      okText="确认复盘"
      cancelText="取消"
      okButtonProps={{ disabled: !verdict || mutation.isPending, "data-testid": "journal-review-confirm" }}
      onOk={() => entry && verdict && mutation.mutate({ id: entry.id, verdict, note: note.trim() || undefined })}
    >
      {entry && (
        <div className="journal-review" data-testid="journal-review-modal">
          <p className="journal-review__lead">
            {`到期日 ${formatAsOfDate(entry.due_on)}，以下是系统按到期日收盘价算出的结果（只读）：`}
          </p>
          {ev ? (
            <>
              <dl className="journal-review__result" data-testid="journal-review-result">
                <ReviewCell label={outcome.basis === "net" ? "结果（净）" : "结果"} value={formatSignedPct(outcome.value)} testId="journal-review-outcome" sub={outcome.basis === "net" ? `毛 ${formatSignedPct(ev.outcome_pct)}` : undefined} />
                <ReviewCell label="基准" value={formatSignedPct(ev.bench_pct)} testId="journal-review-bench" />
                <ReviewCell label={excess.basis === "net" ? "超额（净）" : "超额"} value={formatSignedPct(excess.value)} testId="journal-review-excess" sub={excess.basis === "net" ? `毛 ${formatSignedPct(ev.excess_pct)}` : undefined} />
                <ReviewCell label="失效条件" value={formatHit(ev.invalidation_hit)} num={false} />
              </dl>
              <p className="journal-review__basis" data-testid="journal-review-basis">
                {usesNet ? `${netBasisLabel(null)}：结果与超额为净口径，括注为毛口径。` : `${netBasisLabel(null)}：${GROSS_FALLBACK_LABEL}。`}
              </p>
            </>
          ) : (
            <Alert className="journal-review__no-result" type="info" showIcon message="这次没有可展示的自动结果" description="到期后的收盘数据暂不可用，不影响你记录自己的归因。" />
          )}

          {benchNote && <p className="journal-review__bench" data-testid="journal-bench-basis-note">{benchNote}</p>}
          {benchFallback && <p className="journal-review__bench" data-testid="journal-bench-fallback">无行业归属，基准退化为沪深300。</p>}

          {(mae !== null || !!firstTouch || daysTo !== null) && (
            <dl className="journal-review__path" data-testid="journal-review-path">
              {mae !== null && <ReviewCell label="最大不利偏移" value={formatSignedPct(mae)} testId="journal-review-mae" />}
              {firstTouch && <ReviewCell label="首次触达失效" value={formatAsOfDate(firstTouch)} testId="journal-review-first-touch" num={false} />}
              {daysTo !== null && <ReviewCell label="首次触达距入场" value={`第 ${daysTo} 个交易日`} testId="journal-review-days-to" />}
            </dl>
          )}

          {ev?.touched_then_reversed === true && (
            <p className="journal-review__path-hint" data-testid="journal-path-hint">
              你先触发了失效条件，之后才反弹——这更像<strong>纪律</strong>问题
            </p>
          )}
          {earningsNote && <p className="journal-review__earnings" data-testid="journal-earnings-note">{earningsNote}</p>}
          {unlockNote && <p className="journal-review__earnings" data-testid="journal-unlock-note">{unlockNote}</p>}

          <div className="journal-review__section">
            <Text className="journal-review__label">归因（必选，选一个最接近的）</Text>
            <Radio.Group className="journal-review__verdicts" value={verdict} onChange={(e) => setVerdict(e.target.value as JournalVerdict)}>
              <Space direction="vertical" size={6}>
                {VERDICT_ORDER.map((key) => (
                  <Radio key={key} value={key} data-testid={`journal-verdict-${key}`}>
                    <span className="journal-review__verdict-label">{VERDICT_META[key].label}</span>
                    <span className="journal-review__verdict-hint">{VERDICT_META[key].hint}</span>
                  </Radio>
                ))}
              </Space>
            </Radio.Group>
            {!verdict && <Text className="journal-review__warn" data-testid="journal-review-need-verdict">还没有选归因，选完才能确认。</Text>}
          </div>

          <div className="journal-review__section">
            <Text className="journal-review__label">备注（可选，≤500 字）</Text>
            <Input.TextArea
              data-testid="journal-review-note" value={note} onChange={(e) => setNote(e.target.value)}
              placeholder="当时是怎么想的、下次要改什么" maxLength={500} showCount autoSize={{ minRows: 2, maxRows: 5 }}
            />
          </div>
        </div>
      )}
    </Modal>
  );
}
