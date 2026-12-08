"""盘中实时情绪快照——东财涨停池 → 与 limit_up_service.get_snapshot 同构的 payload。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from app.core.providers.eastmoney_client import get_eastmoney_client
from app.services._market_common import Row, Rows, kv

_KPI_NULLS = dict.fromkeys(
    "broken_rate yzt_avg_pct yzt_avg_open_premium promo_1to2 promo_2to3".split()
)
_STK_NULLS = dict.fromkeys(
    "stock_id days_span boards_in_window missing_days sw_l1_name sw_l3_name".split()
)
_SW_NULL = dict.fromkeys(("l3_code", "l3_name", "l1_code", "l1_name"))
_SNAP_K = (
    "as_of as_of_prev as_of_quality source limits_present is_partial "
    "sw_coverage degraded_reason market_days yesterday as_of_label"
)
_KPI_K = (
    "zt_count dt_count zb_count yzt_n promo_1to2_n promo_1to2_noisy "
    "promo_2to3_n promo_2to3_noisy max_streak"
)


def _base_snap(as_of: date, label: str, days: list[date], **extra: object) -> Row:
    v1 = (as_of, None, "partial", "eastmoney_intraday", False, False)
    return kv(_SNAP_K, (*v1, None, None, days, None, label), **extra)


def _kpis(zt: int = 0, max_streak: int = 0) -> Row:
    return {**_KPI_NULLS, **kv(_KPI_K, (zt, 0, 0, 0, 0, True, 0, True, max_streak))}


def build_intraday_snapshot(pool_rows: Rows, *, as_of: date, captured_at: datetime) -> Row:
    label, days = f"盘中 {captured_at:%H:%M}", [as_of]
    if not pool_rows:
        b0 = dict.fromkeys(("zt_count", "dt_count", "zb_count", "quoted"), 0)
        return _base_snap(
            as_of,
            label,
            days,
            degraded_reason="no_limit_up_rows",
            breadth=b0,
            kpis=_kpis(),
            echelons=[],
            sectors={"items": [], "unclassified_count": 0},
        )
    buckets: dict[int, Rows] = {}
    groups: dict[str, Rows] = {}
    unclassified = 0
    for r in pool_rows:
        buckets.setdefault(max(1, int(r.get("streak") or 0)), []).append(r)
        if name := r.get("board_name"):
            groups.setdefault(name, []).append(r)
        else:
            unclassified += 1
    sk = "symbol name streak seal_time seal_fund break_count"
    echelons: Rows = []
    for s in sorted(buckets, reverse=True):
        stks = sorted(buckets[s], key=lambda x: (-float(x.get("amount") or 0.0), x["symbol"]))
        out_s: Rows = []
        for r in stks:
            v = (
                r["symbol"],
                r.get("name"),
                int(r.get("streak") or 0),
                r.get("seal_time"),
                r.get("seal_fund"),
                r.get("break_count"),
            )
            out_s.append({**_STK_NULLS, **kv(sk, v)})
        echelons.append({"streak": s, "label": f"{s}连板", "stocks": out_s})
    sec_items: Rows = []
    lk = "board_name max_streak leader_symbol leader_name leader_streak zt_count"
    for name, mem in groups.items():
        ldr = min(
            mem,
            key=lambda r: (-int(r.get("streak") or 0), -float(r.get("amount") or 0.0), r["symbol"]),
        )
        ls = int(ldr.get("streak") or 0)
        sec_items.append(
            {**_SW_NULL, **kv(lk, (name, ls, ldr["symbol"], ldr.get("name"), ls, len(mem)))}
        )
    sec_items.sort(key=lambda i: (-i["max_streak"], -i["zt_count"], i["board_name"] or ""))
    max_s = max((int(r.get("streak") or 0) for r in pool_rows), default=0)
    n = len(pool_rows)
    return _base_snap(
        as_of,
        label,
        days,
        limits_present=True,
        breadth={"zt_count": n, "dt_count": 0, "zb_count": 0, "quoted": n},
        kpis=_kpis(n, max_s),
        echelons=echelons,
        sectors={"items": sec_items, "unclassified_count": unclassified},
    )


async def fetch_intraday_pool(trade_date: str) -> Rows:
    return await get_eastmoney_client().fetch_limit_up_pool(trade_date)


def build_enriched_rows(pool_rows: Rows) -> Rows:
    out: Rows = []
    for r in pool_rows:
        if not (sym := r.get("symbol")):
            continue
        sf, bc = r.get("seal_fund"), r.get("break_count")
        v = (
            str(sym),
            r.get("seal_time"),
            None if sf is None else Decimal(str(sf)),
            None if bc is None else int(bc),
        )
        out.append(kv("symbol seal_time seal_fund break_count", v))
    return out
