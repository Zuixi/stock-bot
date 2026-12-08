"""S1.4 · 回填 SCD2 申万成分归属（上游 TuShare `index_member`，默认全部三级）。"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.database import async_session_factory  # noqa: E402
from app.services import sw_member_scd2_service as svc  # noqa: E402


async def main() -> int:
    p = argparse.ArgumentParser(description="回填 SCD2 申万成分归属")
    p.add_argument("--levels", default="1,2,3")
    p.add_argument("--limit", type=int, default=None)
    args = p.parse_args()
    levels = tuple(int(x) for x in args.levels.split(",") if x.strip())

    refs = svc.parse_sw_index_mapping()
    lvl = Counter(r.level for r in refs)
    print(f"[MAPPING] {len(refs)} 指数（L1/L2/L3={lvl[1]}/{lvl[2]}/{lvl[3]}）levels={levels}")
    async with async_session_factory() as db:
        res = await svc.ingest_sw_member_periods(db, levels=levels, limit=args.limit)
        as_of = await svc.get_member_as_of(db)
    print(
        f"[RESULT ] status={res.status} as_of={as_of} ok={res.index_codes}/{res.requested_indices}"
        f" ins={res.rows_inserted} upd={res.rows_updated} fail={len(res.failed)}"
    )
    for k, (idx, rows) in sorted(res.coverage_per_level.items()):
        print(f"[COVER  ] L{k}: indices={idx} rows={rows}")
    for code, err in list(res.failed.items())[:10]:
        print(f"[FAIL   ] {code}: {err}")
    return 0 if res.status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
