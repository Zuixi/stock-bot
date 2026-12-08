"""连板/情绪策略纯函数（无 DB/网络/时钟依赖）。"""

from __future__ import annotations

from datetime import date

from app.services._market_common import Row, Rows, kv

LOOKBACK_TRADE_DAYS, PARTIAL_QUOTE_FLOOR, NOISY_PROMOTION_N = 10, 4000, 5
_SEC_K = (
    "l3_code l3_name l1_code l1_name max_streak leader_symbol leader_name leader_streak zt_count"
)
_YZT_K = (
    "symbol name prev_streak sw_l3_name missing_days today_pct today_open_premium "
    "today_streak is_lu touched broken suspended"
)
_KPI_K = (
    "zt_count dt_count zb_count broken_rate yzt_avg_pct yzt_avg_open_premium yzt_n "
    "promo_1to2 promo_1to2_n promo_1to2_noisy promo_2to3 promo_2to3_n promo_2to3_noisy max_streak"
)


def _today_rows(w: Rows, as_of: date) -> dict[int, Row]:
    return {r["stock_id"]: r for r in w if r["trade_date"] == as_of}


def _limit_up_rows(w: Rows, d: date) -> Rows:
    return [r for r in w if r["trade_date"] == d and r["is_lu"]]


def missing_days(window_rows: Rows, stock_id: int, market_days: list[date]) -> int:
    have = {r["trade_date"] for r in window_rows if r["stock_id"] == stock_id}
    return sum(1 for d in market_days if d not in have)


def n_day_m_board(
    window_rows: Rows,
    stock_id: int,
    as_of: date,
    market_days: list[date],
    lookback: int = LOOKBACK_TRADE_DAYS,
) -> tuple[int, int]:
    allowed = set([d for d in market_days if d <= as_of][-lookback:])
    lu = [
        r["trade_date"]
        for r in window_rows
        if r["stock_id"] == stock_id and r["is_lu"] and r["trade_date"] in allowed
    ]
    if not lu:
        return (0, 0)
    first = min(lu)
    return (sum(1 for d in market_days if first <= d <= as_of), len(lu))


def ladder(window_rows: Rows, as_of: date) -> Rows:
    bkt: dict[int, Rows] = {}
    for r in _limit_up_rows(window_rows, as_of):
        bkt.setdefault(int(r["streak_upto"]), []).append(r)
    return [
        {
            "streak": s,
            "label": "首板" if s <= 1 else f"{s}连板",
            "stocks": [
                {**r, "streak": int(r["streak_upto"])}
                for r in sorted(bkt[s], key=lambda x: (-(x["amount"] or 0.0), x["symbol"]))
            ],
        }
        for s in sorted(bkt, reverse=True)
    ]


def sector_ladder(window_rows: Rows, as_of: date) -> Row:
    grps: dict[str, Rows] = {}
    unclassified = 0
    for r in _limit_up_rows(window_rows, as_of):
        if (code := r["sw_l3_code"]) is None:
            unclassified += 1
        else:
            grps.setdefault(code, []).append(r)
    items: Rows = []
    for code, mem in grps.items():
        ldr = min(mem, key=lambda r: (-int(r["streak_upto"]), -(r["amount"] or 0.0), r["symbol"]))
        ls, m0 = int(ldr["streak_upto"]), mem[0]
        v1 = (code, m0["sw_l3_name"], m0["sw_l1_code"], m0["sw_l1_name"], ls)
        items.append(kv(_SEC_K, (*v1, ldr["symbol"], ldr["name"], ls, len(mem))))
    items.sort(key=lambda i: (-i["max_streak"], -i["zt_count"], i["l3_code"]))
    return {"items": items, "unclassified_count": unclassified}


def promotion_rate(window_rows: Rows, as_of_prev: date, as_of: date, level: int) -> Row:
    prev = {
        r["stock_id"]
        for r in window_rows
        if r["trade_date"] == as_of_prev and r["is_lu"] and int(r["streak_upto"]) == level
    }
    today = _today_rows(window_rows, as_of)
    prom = sum(
        1
        for s in prev
        if (t := today.get(s)) is not None and t["is_lu"] and int(t["streak_upto"]) == level + 1
    )
    n = len(prev)
    return {"rate": (prom / n) if n else None, "n": n, "noisy": n < NOISY_PROMOTION_N}


def yesterday_limit_up(
    window_rows: Rows, as_of_prev: date, as_of: date, market_days: list[date]
) -> Row:
    prev, today = _limit_up_rows(window_rows, as_of_prev), _today_rows(window_rows, as_of)
    items: Rows = []
    pcts: list[float] = []
    prems: list[float] = []
    for p in prev:
        t = today.get(p["stock_id"])
        pre = None if t is None or t["pre_close"] is None else float(t["pre_close"])
        md = missing_days(window_rows, p["stock_id"], market_days)
        v1 = (p["symbol"], p["name"], int(p["streak_upto"]), p["sw_l3_name"], md)
        it = kv(_YZT_K, (*v1, None, None, None, False, False, False, t is None))
        if t is not None and pre is not None:
            cl = float(t["close"]) if t["close"] is not None else None
            op = float(t["open"]) if t["open"] is not None else None
            tp = None if cl is None else round((cl - pre) / pre * 100, 4)
            op_p = None if op is None else round((op - pre) / pre * 100, 4)
            lu, tch = bool(t["is_lu"]), bool(t["touched"])
            it.update(
                today_pct=tp,
                today_open_premium=op_p,
                today_streak=int(t["streak_upto"]) if lu else 0,
                is_lu=lu,
                touched=tch,
                broken=tch and not lu,
            )
            if tp is not None:
                pcts.append(tp)
            if op_p is not None:
                prems.append(op_p)
        items.append(it)
    items.sort(
        key=lambda i: (
            -i["prev_streak"],
            -(i["today_pct"] if i["today_pct"] is not None else -999.0),
            i["symbol"],
        )
    )
    ap = round(sum(pcts) / len(pcts), 4) if pcts else None
    ao = round(sum(prems) / len(prems), 4) if prems else None
    kpis = kv("n measured yzt_avg_pct yzt_avg_open_premium", (len(prev), len(pcts), ap, ao))
    return {"kpis": kpis, "items": items}


def sentiment_kpis(
    breadth: dict[str, int], yzt: Row, p12: Row, p23: Row, ladder_items: Rows
) -> Row:
    zt, zb = breadth["zt_count"], breadth["zb_count"]
    br = round(zb / (zt + zb), 4) if (zt + zb) else None
    v1 = (
        zt,
        breadth["dt_count"],
        zb,
        br,
        yzt["yzt_avg_pct"],
        yzt["yzt_avg_open_premium"],
        yzt["n"],
    )
    v2 = (p12["rate"], p12["n"], p12["noisy"], p23["rate"], p23["n"], p23["noisy"])
    return kv(_KPI_K, (*v1, *v2, max((b["streak"] for b in ladder_items), default=0)))


def is_partial(breadth: dict[str, int]) -> bool:
    return breadth["quoted"] < PARTIAL_QUOTE_FLOOR
