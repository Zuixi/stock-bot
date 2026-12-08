import type { JournalVerdict } from "@/shared/api/journal";

export interface VerdictMeta {
  label: string;
  hint: string;
}

export const VERDICT_META: Record<JournalVerdict, VerdictMeta> = {
  thesis_wrong: { label: "理由错了", hint: "结果和当初写下的理由都不成立。" },
  timing_wrong: { label: "时机错了", hint: "理由本身还成立，但入场或观察的时点错了。" },
  discipline_break: { label: "没按计划执行", hint: "写的失效条件到了，但当时没有按自己写的做。" },
  right_for_wrong_reason: { label: "结果对、理由不成立", hint: "这次结果是对的，但当初的理由并不成立——赚到不等于看懂。" },
  luck: { label: "运气成分", hint: "结果主要由运气决定，方法本身既没错也没对。" },
};

export const VERDICT_ORDER: readonly JournalVerdict[] = [
  "thesis_wrong",
  "timing_wrong",
  "discipline_break",
  "right_for_wrong_reason",
  "luck",
];

export const verdictLabel = (verdict: string) => VERDICT_META[verdict as JournalVerdict]?.label ?? verdict;
