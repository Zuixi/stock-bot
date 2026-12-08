import { apiGetCamel } from "./client";
import type { AsOfQuality } from "./marketEnvelope";

export type StructureState = "broad_rally" | "structured" | "broad_decline" | "concentration";
export type StructureTone = "hot" | "neutral" | "cold" | "extreme";

export interface PanoramaBreadthPoint {
  tradeDate: string; upCount: number; downCount: number; flatCount: number;
  limitUpCount: number | null; limitDownCount: number | null;
  medianPct: number | null; meanPct: number | null; amount: number | null; upRatio: number | null;
}

export interface PanoramaIndustry {
  code: string; name: string; pctChg: number | null;
  upCount: number; downCount: number; flatCount: number; limitUpCount: number | null;
  amount: number | null; breadth: number | null; rank: number; rankDelta: number | null; attribution: string;
}

export interface PanoramaStructurePoint {
  tradeDate: string; upRatio: number | null; top3Share: number | null;
  hhi: number | null; dispersion: number | null;
  state: StructureState; label: string; tone: StructureTone;
}

export interface PanoramaFlowItem {
  code: string; name: string; pctChange: number | null; mainNetInflow: number | null; netRatio: number | null;
}

export interface MarketPanorama {
  asOf: string | null; expectedAsOf: string | null; asOfQuality: AsOfQuality;
  stale: boolean | null; lagDays: number | null;
  window: { days: number; from: string | null; to: string | null; samples: number };
  breadth: { latest: PanoramaBreadthPoint | null; previous: PanoramaBreadthPoint | null; series: PanoramaBreadthPoint[] };
  buckets: Array<{ bucket: string; count: number }>;
  industries: PanoramaIndustry[];
  structure: { current: PanoramaStructurePoint | null; series: PanoramaStructurePoint[] };
  flows: { asOf: string; availableFrom: string | null; topIn: PanoramaFlowItem[]; topOut: PanoramaFlowItem[] } | null;
  freshness: { breadthAsOf: string | null; industryAsOf: string | null; flowAsOf: string | null; flowAvailableFrom: string | null };
}

type RawIndustry = Omit<PanoramaIndustry, "code" | "name"> & { industryCode: string; industryName: string };
type RawFlow = Omit<PanoramaFlowItem, "code" | "name"> & { boardCode: string; boardName: string | null };
type RawPanorama = Omit<MarketPanorama, "industries" | "flows"> & {
  industries: RawIndustry[];
  flows: { asOf: string; availableFrom: string | null; topIn: RawFlow[]; topOut: RawFlow[] } | null;
};

const mapFlow = ({ boardCode, boardName, ...rest }: RawFlow): PanoramaFlowItem => ({
  ...rest, code: boardCode, name: boardName ?? boardCode,
});

export const fetchMarketPanorama = (days = 60): Promise<MarketPanorama> =>
  apiGetCamel<RawPanorama>("/api/v1/market/panorama", { days }).then((p) => ({
    ...p,
    industries: p.industries.map(({ industryCode, industryName, ...rest }) => ({ ...rest, code: industryCode, name: industryName })),
    flows: p.flows ? { ...p.flows, topIn: p.flows.topIn.map(mapFlow), topOut: p.flows.topOut.map(mapFlow) } : null,
  }));

/** 千元 → 亿元（1 亿 = 100000 千元） */
export function formatAmountQianToYi(qian: number | null): string {
  if (qian == null) return "—";
  const yi = qian / 100_000;
  return yi >= 10_000 ? `${(yi / 10_000).toFixed(2)}万亿` : `${yi.toFixed(0)}亿`;
}

/** 元 → 亿元（资金流） */
export const formatYuanToYi = (yuan: number | null): string => (yuan == null ? "—" : `${(yuan / 100_000_000).toFixed(2)}亿`);
