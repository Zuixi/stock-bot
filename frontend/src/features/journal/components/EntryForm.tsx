import { useEffect, useRef, useState, type ReactNode } from "react";
import { Button, DatePicker, Input, InputNumber, Radio, Select, Space, Typography, message } from "antd";
import { useMutation } from "@tanstack/react-query";
import type { Dayjs } from "dayjs";
import {
  createJournalEntry,
  type JournalBetType, type JournalEntry, type JournalEntryCreate,
  type JournalHorizon, type JournalInvalidationKind, type JournalKind, type JournalPositionSize,
} from "@/shared/api/journal";
import { KIND_META, KIND_ORDER } from "../kinds";
import { POSITION_SIZE_META, POSITION_SIZE_ORDER } from "../sizes";
import { PeerHistoryCard } from "./PeerHistoryCard";

const { Text } = Typography;
const KIND_OPTIONS = KIND_ORDER.map((value) => ({ value, label: KIND_META[value].label }));
const POSITION_SIZE_OPTIONS = POSITION_SIZE_ORDER.map((value) => ({ value, label: POSITION_SIZE_META[value].label }));
const BET_TYPE_OPTIONS: { value: JournalBetType; label: string }[] = [
  { value: "direction", label: "方向" }, { value: "relative", label: "跑赢同行" }, { value: "market", label: "市场级" },
];
const INVALIDATION_OPTIONS: { value: JournalInvalidationKind; label: string }[] = [
  { value: "price_below", label: "跌破某价格" },
  { value: "price_above", label: "涨破某价格" },
  { value: "date_only", label: "只看日期（到期即算触发）" },
];
const CONFIDENCE_OPTIONS = [1, 2, 3, 4, 5].map((value) => ({ value, label: `${value} 分` }));
const HORIZON_OPTIONS: { value: JournalHorizon; label: string }[] = ([7, 30, 90] as const).map((d) => ({ value: d, label: `${d} 天` }));

function FormRow({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <div className="journal-form__row">
      <Text className="journal-form__label">{label}</Text>
      {children}
      {hint && (typeof hint === "string" ? <Text className="journal-form__hint">{hint}</Text> : hint)}
    </div>
  );
}

function RadioRow<T extends string | number>({ label, hint, testId, value, onChange, options }: {
  label: string; hint: string; testId: string; value: T | undefined; onChange: (v: T) => void; options: { value: T; label: string }[];
}) {
  return (
    <FormRow label={label} hint={hint}>
      <Radio.Group data-testid={testId} value={value} onChange={(e) => onChange(e.target.value as T)}>
        {options.map((o) => <Radio.Button key={String(o.value)} value={o.value}>{o.label}</Radio.Button>)}
      </Radio.Group>
    </FormRow>
  );
}

interface EntryFormProps {
  onCreated: () => void;
  defaultSymbol?: string;
  prefillSymbol?: string;
  fromTriage?: boolean;
}

export function EntryForm({ onCreated, defaultSymbol = "", prefillSymbol = "", fromTriage = false }: EntryFormProps) {
  const lockedSymbol = defaultSymbol.trim();
  const symbolLocked = lockedSymbol !== "";
  const prefill = prefillSymbol.trim();

  const [thesis, setThesis] = useState("");
  const [symbol, setSymbol] = useState(lockedSymbol || prefill);
  const [kind, setKind] = useState<JournalKind>("watch");
  const [betType, setBetType] = useState<JournalBetType>("direction");
  const [invKind, setInvKind] = useState<JournalInvalidationKind | undefined>();
  const [priceValue, setPriceValue] = useState<number | null>(null);
  const [dateValue, setDateValue] = useState<Dayjs | null>(null);
  const [horizon, setHorizon] = useState<JournalHorizon | undefined>(fromTriage ? 30 : undefined);
  const [positionSize, setPositionSize] = useState<JournalPositionSize>("none");
  const [confidence, setConfidence] = useState<number | undefined>();
  const [created, setCreated] = useState<JournalEntry | null>(null);

  const prefillToken = prefill ? `${prefill}|${fromTriage ? "1" : "0"}` : "";
  const appliedPrefill = useRef(prefillToken);
  useEffect(() => {
    if (symbolLocked || !prefillToken || prefillToken === appliedPrefill.current) return;
    appliedPrefill.current = prefillToken;
    setSymbol(prefill);
    if (fromTriage) setHorizon(30);
  }, [symbolLocked, prefillToken, prefill, fromTriage]);

  const mutation = useMutation({
    mutationFn: (payload: JournalEntryCreate) => createJournalEntry(payload),
    onSuccess: (entry) => {
      message.success("已记下这一笔");
      setCreated(entry);
      onCreated();
      setThesis(""); setInvKind(undefined); setPriceValue(null); setDateValue(null);
      setHorizon(undefined); setPositionSize("none"); setConfidence(undefined);
    },
    onError: () => message.error("这一笔没能记下，请稍后重试"),
  });

  const thesisOk = thesis.trim().length > 0 && thesis.length <= 200;
  const invOk = invKind !== undefined && (invKind === "date_only" ? dateValue !== null : priceValue !== null && priceValue > 0);
  const missing = [!thesisOk && "判断依据", !invOk && "失效条件", horizon === undefined && "观察期限"].filter(Boolean) as string[];
  const canSubmit = missing.length === 0 && !mutation.isPending;

  const submit = () => {
    if (!canSubmit || invKind === undefined || horizon === undefined) return;
    const invalidation = invKind === "date_only"
      ? { kind: invKind, value: dateValue ? dateValue.format("YYYY-MM-DD") : "" }
      : { kind: invKind, value: priceValue ?? 0 };
    if (invalidation.value === 0 || invalidation.value === "") return;
    mutation.mutate({
      symbol: symbol.trim() || undefined, kind, bet_type: betType, position_size: positionSize,
      confidence, thesis: thesis.trim(), invalidation, horizon_days: horizon,
    });
  };

  return (
    <form className="journal-form" data-testid="journal-form" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      {fromTriage && prefill && (
        <p className="journal-form__prefill" data-testid="journal-prefill-hint">
          {`从今日体检带入：${prefill}（快照在提交时自动生成）`}
        </p>
      )}
      <FormRow label="判断依据（必填）">
        <Input.TextArea
          className="journal-form__thesis" data-testid="journal-thesis" value={thesis}
          onChange={(e) => setThesis(e.target.value)} placeholder="写下你此刻的判断：看到了什么、为什么这么看"
          maxLength={200} showCount autoSize={{ minRows: 3, maxRows: 6 }}
        />
      </FormRow>
      <FormRow label="失效条件（必填）" hint='写下"什么情况出现就说明这次判断错了"，到期时系统会用它判定是否触发。'>
        <Space wrap size={8} align="start">
          <Select className="journal-form__inv-kind" data-testid="journal-inv-kind" value={invKind} onChange={setInvKind} options={INVALIDATION_OPTIONS} placeholder="选择失效条件" aria-label="失效条件" />
          {(invKind === "price_below" || invKind === "price_above") && (
            <InputNumber
              className="journal-form__inv-price" data-testid="journal-inv-price" value={priceValue} onChange={setPriceValue}
              placeholder={invKind === "price_below" ? "跌破价" : "涨破价"} aria-label="价格阈值" min={0} precision={2} addonAfter="元"
            />
          )}
          {invKind === "date_only" && (
            <DatePicker className="journal-form__inv-date" data-testid="journal-inv-date" value={dateValue} onChange={setDateValue} placeholder="失效日期" aria-label="失效日期" />
          )}
        </Space>
      </FormRow>
      <RadioRow label="观察期限（必填）" hint="到期那天的记录会出现在「待复盘」里。" testId="journal-horizon" value={horizon} onChange={setHorizon} options={HORIZON_OPTIONS} />
      <RadioRow
        label="赌的是什么（选填，默认「方向」；决定用哪个基准）"
        hint="方向 → 沪深300（赌这只/这个行业会涨）；跑赢同行 → 所属行业成分股等权（赌它比同行强）；市场级 → 沪深300。创建时选定，之后不可改。"
        testId="journal-bet-type" value={betType} onChange={setBetType} options={BET_TYPE_OPTIONS}
      />
      <RadioRow
        label="仓位（选填，默认「只观察」）"
        hint="只观察 = 只记判断、不下单（不计入收益统计）；其余三档按粗档加权。"
        testId="journal-position-size" value={positionSize} onChange={setPositionSize} options={POSITION_SIZE_OPTIONS}
      />
      <FormRow
        label="你当时有多大把握（选填，1–5；留空 = 不参与校准）"
        hint="1 = 最没把握，5 = 最有把握；只用于「你的信心与实际结果的对照」，不用于评价你。"
      >
        <Select
          className="journal-form__confidence" data-testid="journal-confidence" value={confidence}
          onChange={(v) => setConfidence(v ?? undefined)} options={CONFIDENCE_OPTIONS} allowClear
          placeholder="留空 = 不参与校准" aria-label="你当时有多大把握"
        />
      </FormRow>
      <FormRow
        label={symbolLocked ? "标的（已锁定为当前股票，不可改）" : "标的（选填，留空 = 市场级判断）"}
        hint={
          kind === "pass"
            ? <Text className="journal-form__pass-hint" data-testid="journal-pass-hint">已标为「我决定不动」：只观察、不计收益（这条计入判断统计，不计入任何收益均值）。</Text>
            : "放弃的判断同样值得记一笔：点「我决定不动」，3 个必填照旧。"
        }
      >
        <Space wrap size={8}>
          <Input
            className="journal-form__symbol" data-testid="journal-symbol" value={symbol}
            onChange={(e) => setSymbol(e.target.value)} placeholder="例如 600519" aria-label="标的代码"
            maxLength={16} disabled={symbolLocked}
          />
          <Button data-testid="journal-pass" onClick={() => setKind("pass")}>我决定不动</Button>
        </Space>
      </FormRow>
      <FormRow label="归档标签（选填，用于统计分栏）">
        <Select className="journal-form__kind" data-testid="journal-kind" value={kind} onChange={setKind} options={KIND_OPTIONS} aria-label="归档标签" />
      </FormRow>
      <div className="journal-form__foot">
        {missing.length > 0
          ? <Text className="journal-form__missing" data-testid="journal-missing">{`还缺：${missing.join("、")}`}</Text>
          : <Text className="journal-form__hint">写下的这三行创建后不可修改。</Text>}
        <Button type="primary" htmlType="submit" data-testid="journal-submit" disabled={!canSubmit} loading={mutation.isPending}>
          记下这一笔
        </Button>
      </div>
      {created && <PeerHistoryCard entry={created} />}
    </form>
  );
}
