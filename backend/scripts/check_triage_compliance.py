#!/usr/bin/env python3
"""扫「自选体检」文案面，命中禁用词或目标缺失即非零退出（spec §S8.5）。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import triage_compliance as tc  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
TARGETS: tuple[str, ...] = (
    "frontend/src/features/triage",
    "frontend/src/features/journal",
    "frontend/src/shared/api/journal.ts",
    "frontend/src/pages/me/index.tsx",
    "frontend/e2e/watchlistTriage.spec.ts",
    "frontend/e2e/decisionJournal.spec.ts",
    "backend/app/api/v1/journal.py",
    "backend/app/services/journal_service.py",
    "backend/app/api/v1/watchlist_triage.py",
    "backend/app/services/triage_detectors.py",
)


def main() -> int:
    print(f"禁用词表 {len(tc.BANNED_WORDS)} 个（下限 {tc.MIN_WORDS}）· 扫描 {len(TARGETS)} 个目标")
    if missing := tc.missing_targets(REPO_ROOT, TARGETS):
        print("扫描目标不存在：\n  - " + "\n  - ".join(missing), file=sys.stderr)
        return 1
    report = tc.scan_paths(REPO_ROOT, TARGETS)
    print(f"实际扫描 {report.files} 个文件；豁免 {len(report.allowed_lines)} 处")
    if not report.ok:
        print(f"命中禁用词 {len(report.hits)} 处：", file=sys.stderr)
        for hit in report.hits:
            print(f"  {hit}", file=sys.stderr)
        return 1
    print("0 命中：体检文案无判断词")
    return 0


if __name__ == "__main__":
    sys.exit(main())
