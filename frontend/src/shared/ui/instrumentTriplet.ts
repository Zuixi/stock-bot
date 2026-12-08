export const TRIPLET_WIDTH = { price: 72, change: 62, pct: 66 } as const;
export type TripletMember = keyof typeof TRIPLET_WIDTH;
export const TRIPLET_ORDER = ["price", "change", "pct"] as const satisfies readonly TripletMember[];
export const TRIPLET_LABEL: Record<TripletMember, string> = { price: "最新价", change: "涨跌额", pct: "涨跌幅" };
export const TRIPLET_COLUMNS_WIDTH = TRIPLET_WIDTH.price + TRIPLET_WIDTH.change + TRIPLET_WIDTH.pct;
export const TRIPLET_GRID_TEMPLATE = `${TRIPLET_WIDTH.price}px ${TRIPLET_WIDTH.change}px ${TRIPLET_WIDTH.pct}px`;
export const INSTRUMENT_COL_WIDTH = { identity: 110, extra: 92 } as const;
