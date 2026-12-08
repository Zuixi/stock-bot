"""跨页一致性检查（P7）：派生表 vs 底座重算，只读报告不自动覆写。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.universe_ingest import AnyDict, to_float


@dataclass(frozen=True)
class ConsistencyCheck:
    key: str
    label: str
    sql_a: str
    sql_b: str
    tolerance: float = 0.0
    relative: bool = False


_Q = "SELECT count(*)::numeric FROM daily_quotes WHERE trade_date = :day AND "
_LJ = (
    "SELECT count(*)::numeric FROM daily_quotes q JOIN stock_price_limits l "
    "ON l.trade_date = q.trade_date AND l.stock_id = q.stock_id WHERE q.trade_date = :day AND "
)
_B = "SELECT {c}::numeric FROM market_breadth_daily WHERE trade_date = :day"
_P = {
    "Q": _Q,
    "L": _LJ,
    "S": "SELECT sum(amount)::numeric FROM daily_quotes WHERE trade_date = :day",
}
# key|label|breadth_col|prefix|where|tol|rel
_SPEC = (
    "up_count|上涨家数（广度表 vs 行情重算）|up_count|Q|pct_chg >= 1|0|0",
    "down_count|下跌家数（广度表 vs 行情重算）|down_count|Q|pct_chg < 0|0|0",
    "flat_count|平盘家数（广度表 vs 行情重算）|flat_count|Q|pct_chg >= 0 AND pct_chg < 1|0|0",
    "limit_up_count|涨停家数（广度表 vs 限价表重算）|limit_up_count|L|"
    "l.up_limit IS NOT NULL AND q.close >= l.up_limit - 0.005|0|0",
    "limit_down_count|跌停家数（广度表 vs 限价表重算）|limit_down_count|L|"
    "l.down_limit IS NOT NULL AND q.close <= l.down_limit + 0.005|0|0",
    "total_amount|全市场成交额（广度表 vs 行情求和）|amount|S||0.001|1",
)
CHECKS: tuple[ConsistencyCheck, ...] = tuple(
    ConsistencyCheck(k, lbl, _B.format(c=c), _P[p] + w, float(tol), rel == "1")
    for k, lbl, c, p, w, tol, rel in (r.split("|") for r in _SPEC)
)


async def check(db: AsyncSession, *, day: date) -> list[AnyDict]:
    out: list[AnyDict] = []
    for it in CHECKS:
        a = to_float((await db.execute(text(it.sql_a), {"day": day})).scalar_one_or_none())
        b = to_float((await db.execute(text(it.sql_b), {"day": day})).scalar_one_or_none())
        if a is None or b is None:
            st, diff = "missing", None
        else:
            diff = abs(a - b)
            tol = it.tolerance * max(abs(a), abs(b), 1.0) if it.relative else it.tolerance
            st = "ok" if diff <= tol else "mismatch"
        row = {"key": it.key, "label": it.label, "derived": a, "recomputed": b, "diff": diff}
        out.append({**row, "status": st})
    return out
