"""生成 `backend/data/sw_index_mapping.csv`（来源 `docs/references/sw/申万行业分类.md`）。"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
_SRC = _BACKEND.parent / "docs" / "references" / "sw" / "申万行业分类.md"
_DEST = _BACKEND / "data" / "sw_index_mapping.csv"
_LEVEL = {"一级行业": 1, "二级行业": 2, "三级行业": 3}


def parse(src: Path = _SRC) -> list[tuple[str, str, int, str]]:
    rows = []
    for line in src.read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if (
                len(cells) >= 7
                and all(re.fullmatch(r"\d{6}", x) for x in cells[:2])
                and (lvl := _LEVEL.get(cells[5])) is not None
            ):
                rows.append((cells[0], f"{cells[1]}.SI", lvl, cells[lvl + 1]))
    return rows


if __name__ == "__main__":
    rows = parse()
    counts = {lvl: sum(r[2] == lvl for r in rows) for lvl in (1, 2, 3)}
    if counts != {1: 31, 2: 134, 3: 346}:
        sys.exit(f"[FAIL] 层级计数不符：{counts}（契约 31/134/346）")
    with _DEST.open("w", encoding="utf-8", newline="") as fh:
        fh.write(
            "# 申万行业代码 → TuShare index_member 指数代码（S1.4 SCD2 ingest 用）\n"
            "# 来源：docs/references/sw/申万行业分类.md（2021 版）\n"
            "# 由 backend/scripts/gen_sw_index_mapping.py 生成（511 行 = L1 31+L2 134+L3 346）\n"
        )
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["industry_code", "index_code", "level", "industry_name"])
        w.writerows(rows)
    print(f"[OK] wrote {_DEST} rows={len(rows)} counts={counts}")
