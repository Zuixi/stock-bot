#!/usr/bin/env python3
"""核对 docs/design/metric-dictionary.md §4.2 真实命名样例表 ↔ industry_registry。"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO / "backend"))
DOC = _REPO / "docs/design/metric-dictionary.md"
EMPTY_UNIT_DOC = "（**空串** = 无量纲比值）"
KEY_RE = re.compile(r"^[a-z][a-z0-9_.]*$")


def _table_rows(text: str, n: int) -> list[list[str]]:
    return [
        cells
        for line in text.splitlines()
        if line.startswith("| `")
        and len(cells := [c.strip() for c in line.strip().strip("|").split("|")]) == n
        and KEY_RE.match(k := cells[0].strip("`"))
        and k != "metric_key"
    ]


def main() -> int:
    from app.services.industry_registry import INDUSTRIES  # noqa: PLC0415

    reg = {m.key: (m.name, m.unit, m.freq) for ind in INDUSTRIES.values() for m in ind.metrics}
    txt = DOC.read_text(encoding="utf-8")
    sec = txt.split("## §4.2", 1)[1].split("## §4.3", 1)[0] if "## §4.2" in txt else ""
    rows = [
        (c[0].strip("`"), c[1], "" if c[2] == EMPTY_UNIT_DOC else c[2], c[3])
        for c in _table_rows(sec, 4)
    ]
    if not rows:
        print("✘ 未在 §4.2 解析到样例表")
        return 1
    bad = 0
    for key, dn, du, df in rows:
        if key not in reg:
            print(f"{key:<28} MISSING IN REGISTRY")
            bad += 1
            continue
        rn, ru, rf = reg[key]
        pairs = (("u", du, ru), ("f", df, rf), ("n", dn, rn))
        diffs = [f"{k}:{a!r}!={b!r}" for k, a, b in pairs if a != b]
        bad += bool(diffs)
        print(f"{key:<28} {'OK' if not diffs else 'MISMATCH ' + '; '.join(diffs)}")
    for k in (misplaced := sorted({c[0].strip("`") for c in _table_rows(sec, 5)} & reg.keys())):
        print(f"✘ {k!r} 已注册却被列进 §4.2「新增提案」表")
    bad += len(misplaced)
    print(
        f"覆盖 {sum(k in reg for k, *_ in rows)}/{len(reg)} | 核对 {len(rows)} 行，MISMATCH {bad}"
    )
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
