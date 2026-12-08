#!/usr/bin/env python3
"""对比 pytest-benchmark JSON 基线与当前 median，退化超阈值则 exit 1。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load_medians(path: Path) -> dict[str, float]:
    return {
        b["fullname"]: float(b["stats"]["median"])
        for b in json.loads(path.read_text(encoding="utf-8"))["benchmarks"]
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("current", type=Path)
    p.add_argument("--threshold", type=float, default=0.12)
    p.add_argument("--allow-added", action="store_true")
    a = p.parse_args()
    base, cur = load_medians(a.baseline), load_medians(a.current)
    regressed, added = [], []
    print(f"{'基准':<70} {'基线(s)':>10} {'当前(s)':>10} {'退化':>8}")
    for name, c in sorted(cur.items()):
        if (b := base.get(name)) is None:
            added.append(name)
            print(f"{name:<70} {'-':>10} {c:>10.6f} {'新增':>8}")
            continue
        delta = (c - b) / b if b > 0 else 0.0
        bad = delta > a.threshold
        if bad:
            regressed.append((name, b, c, delta))
        print(f"{name:<70} {b:>10.6f} {c:>10.6f} {delta:>+7.1%}{'  ✘' if bad else ''}")
    if regressed:
        print(f"\n✘ {len(regressed)} 项基准退化超 {a.threshold:.0%}")
        return 1
    if added and not a.allow_added:
        print(f"\n✘ {len(added)} 项新增基准未入基线（跑 bash scripts/bench.sh --save-baseline）")
        return 1
    print(f"\n✔ 基准在阈值 {a.threshold:.0%} 内" + (f"（新增 {len(added)} 项）" if added else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
