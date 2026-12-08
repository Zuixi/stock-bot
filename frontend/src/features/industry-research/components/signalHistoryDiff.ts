export interface SignalChange {
  kind: "changed" | "value";
  text: string;
  from?: string;
}

export interface SignalDiffEntry {
  effectiveDate: string;
  isFirst: boolean;
  full: string[];
  changes: SignalChange[];
}

export interface SignalHistoryRow {
  kind: "signal" | "collapsed";
  effectiveDate: string;
  entries: number;
  untilDate: string;
  changes: SignalChange[];
  unchanged: boolean;
  signalType: string;
}

export interface SignalLike {
  signalType: string;
  effectiveDate: string;
  reason: string | null;
}

const numbersOf = (text: string) => text.match(/-?\d+(?:\.\d+)?/g) ?? [];
const skeletonOf = (text: string) => text.replace(/-?\d+(?:\.\d+)?/g, "#").trim();

function commonPrefix(a: string, b: string) {
  const n = Math.min(a.length, b.length);
  let i = 0;
  while (i < n && a[i] === b[i]) i += 1;
  const last = i > 0 ? a[i - 1] : "";
  return { len: i, endsNonDigit: last !== "" && !/\d/.test(last) };
}

export function splitReason(reason: string | null | undefined): string[] {
  return reason ? reason.split("；").map((s) => s.trim()).filter(Boolean) : [];
}

export function diffReason(baseline: string | null, current: string | null): SignalChange[] {
  const curSegs = splitReason(current);
  if (!curSegs.length) return [];
  const baseSegs = splitReason(baseline);
  if (!baseSegs.length) return curSegs.map((text) => ({ kind: "changed" as const, text }));

  const taken = new Array<boolean>(baseSegs.length).fill(false);
  const out: SignalChange[] = [];

  for (const seg of curSegs) {
    const exact = baseSegs.findIndex((b, i) => !taken[i] && b === seg);
    if (exact >= 0) { taken[exact] = true; continue; }

    const sk = skeletonOf(seg);
    const bySkeleton = baseSegs.findIndex((b, i) => !taken[i] && numbersOf(b).length > 0 && skeletonOf(b) === sk);
    if (bySkeleton >= 0) {
      taken[bySkeleton] = true;
      out.push({ kind: "value", text: seg, from: baseSegs[bySkeleton] });
      continue;
    }

    let byPrefix = -1, prefixLen = 0;
    for (let i = 0; i < baseSegs.length; i += 1) {
      if (taken[i] || !numbersOf(baseSegs[i]).length || !numbersOf(seg).length) continue;
      const { len, endsNonDigit } = commonPrefix(seg, baseSegs[i]);
      if (len >= 2 && endsNonDigit && len > prefixLen) { byPrefix = i; prefixLen = len; }
    }
    if (byPrefix >= 0) {
      taken[byPrefix] = true;
      out.push({ kind: "value", text: seg, from: baseSegs[byPrefix] });
      continue;
    }

    out.push({ kind: "changed", text: seg });
  }
  return out;
}

export function buildSignalHistoryRows(history: SignalLike[]): SignalHistoryRow[] {
  if (!history.length) return [];
  const rows: SignalHistoryRow[] = [{
    kind: "signal", effectiveDate: history[0].effectiveDate, entries: 1, untilDate: "",
    changes: [], unchanged: false, signalType: history[0].signalType,
  }];
  const perEntry = history.slice(1).map((sig, i) => ({ sig, changes: diffReason(history[i].reason, sig.reason) }));

  for (let i = 0; i < perEntry.length; ) {
    if (perEntry[i].changes.length > 0) {
      rows.push({
        kind: "signal", effectiveDate: perEntry[i].sig.effectiveDate, entries: 1, untilDate: "",
        changes: perEntry[i].changes, unchanged: false, signalType: perEntry[i].sig.signalType,
      });
      i += 1;
      continue;
    }
    let j = i;
    while (j < perEntry.length && perEntry[j].changes.length === 0) j += 1;
    const run = j - i;
    rows.push(
      run === 1
        ? { kind: "signal", effectiveDate: perEntry[i].sig.effectiveDate, entries: 1, untilDate: "", changes: [], unchanged: true, signalType: perEntry[i].sig.signalType }
        : { kind: "collapsed", effectiveDate: perEntry[i].sig.effectiveDate, entries: run, untilDate: perEntry[j - 1].sig.effectiveDate, changes: [], unchanged: true, signalType: perEntry[j - 1].sig.signalType }
    );
    i = j;
  }
  return rows;
}
