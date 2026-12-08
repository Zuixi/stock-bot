"""S1.3 验收脚本：全球标的五要素非空 + 市场覆盖数 + IXIC≠NDX 回归（只读）。"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter
from zoneinfo import ZoneInfo

from app.services.market_data_service import GLOBAL_INDICES, get_global_index_cards

FIELDS = ("name", "ts_code", "session", "timezone", "currency")
PAIR, EXPECTED_MARKET_COUNTS = ("IXIC", "NDX"), {"US": 6, "HK": 2}


def check_registry() -> int:
    fails = 0
    for g in GLOBAL_INDICES:
        if miss := [f for f in FIELDS if not str(g.get(f) or "").strip()]:
            fails += 1
            print(f"FAIL {g.get('ts_code')}: 缺 {miss}")
            continue
        try:
            ZoneInfo(g["timezone"])
        except Exception as exc:  # noqa: BLE001
            fails += 1
            print(f"FAIL {g['ts_code']}: 时区非法 {g['timezone']!r} ({exc})")
            continue
        print(f"PASS {g['market']:2s} {g['ts_code']:10s} {g['name']:10s} {g['currency']}")
    counts = Counter(g["market"] for g in GLOBAL_INDICES)
    for m, exp in EXPECTED_MARKET_COUNTS.items():
        ok = counts.get(m, 0) == exp
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'} {m} 标的数={counts.get(m, 0)}（期望 {exp}）")
    return fails


async def check_live() -> int:
    by = {c["ts_code"]: c for c in await get_global_index_cards(cache=None)}
    for code in PAIR:
        if (c := by.get(code)) is None:
            print(f"FAIL {code} 缺失")
            return 1
        print(f"{code:6s} price={c['price']!r} pct={c['pct_change']!r} src={c['price_source']}")
    a, b = by[PAIR[0]]["price"], by[PAIR[1]]["price"]
    if a is None or b is None or a == b:
        print(f"FAIL IXIC={a!r}, NDX={b!r}（空价或串号）")
        return 1
    print(f"PASS IXIC({a}) != NDX({b})")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true")
    failed = check_registry() + (asyncio.run(check_live()) if p.parse_args().live else 0)
    print(f"\n{'验收未通过：' + str(failed) + ' 项' if failed else '验收通过'}")
    sys.exit(1 if failed else 0)
