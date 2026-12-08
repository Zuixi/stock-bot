"""S1.4 · 申万成分对账：本地 own-level 当前成分计数 vs 上游 TuShare `index_member`。"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text  # noqa: E402

import scripts._common as c  # noqa: E402
from app.core.database import async_session_factory  # noqa: E402
from app.services.sw_member_scd2_service import parse_sw_index_mapping  # noqa: E402

_LOCAL_SQL = text(
    "SELECT count(*) FROM sw_industry_member_periods WHERE industry_code = :code AND is_current"
)


async def main() -> int:
    from app.core.providers.tushare_client import TuShareClient

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--levels", default="1")
    levels = {int(x) for x in p.parse_args().levels.split(",") if x.strip()}
    if not (refs := [r for r in parse_sw_index_mapping() if r.level in levels]):
        raise SystemExit(f"[FATAL] levels={levels} 无条目")
    client, mismatches, failed = TuShareClient(c.ensure_tushare_token(require=True)), 0, 0
    print(f"{'代码':<8} {'名称':<12} {'local':>6} {'upstream':>9}  一致")
    async with async_session_factory() as db:
        for ref in refs:
            try:
                up = len(await client.fetch_index_member(index_code=ref.index_code))
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"[FETCH-FAIL] {ref.index_code}: {exc}")
                continue
            loc = int((await db.execute(_LOCAL_SQL, {"code": ref.industry_code})).scalar_one())
            mismatches += loc != up
            mark = "✓" if loc == up else "✗"
            print(f"{ref.industry_code:<8} {ref.industry_name:<12} {loc:>6} {up:>9}  {mark}")
    print(f"\n[SUMMARY] 对账 {len(refs) - failed}/{len(refs)}；不一致 {mismatches}；失败 {failed}")
    return 2 if failed else (1 if mismatches else 0)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
