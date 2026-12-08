#!/usr/bin/env python3
"""自选体检合规词表（spec §S8.5，唯一真相，≥20 词、只增不删）与扫描函数。"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

BANNED_WORDS: tuple[str, ...] = tuple(
    "买入 卖出 推荐 建议关注 看好 目标价 必涨 稳赚 抄底 翻倍 满仓 保本 "
    "上车 跟上 牛股 黑马 止盈 目标位 机会 布局 加仓 减仓 建仓 清仓".split()
)
ALLOW_MARKER, MIN_WORDS = "compliance-allow", 20
if len(BANNED_WORDS) < MIN_WORDS or len(set(BANNED_WORDS)) != len(BANNED_WORDS):
    raise RuntimeError(f"禁用词表异常（count={len(BANNED_WORDS)}, min={MIN_WORDS}）")


@dataclass(frozen=True)
class Hit:
    path: str
    line_no: int
    word: str
    line: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line_no}: 命中禁用词「{self.word}」\n    {self.line[:120]}"


@dataclass(frozen=True)
class ScanReport:
    files: int
    hits: tuple[Hit, ...]
    allowed_lines: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.hits


def scan_text(text: str, *, path: str = "<text>") -> tuple[list[Hit], list[str]]:
    hits, allowed = [], []
    for i, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARKER in line:
            allowed.append(f"{path}:{i}")
        else:
            hits.extend(Hit(path, i, w, line.strip()) for w in BANNED_WORDS if w in line)
    return hits, allowed


def scan_paths(root: Path, targets: tuple[str, ...]) -> ScanReport:
    exts, files, hits, allowed = {".ts", ".tsx", ".css", ".py"}, [], [], []
    for t in targets:
        p = root / t
        if p.is_dir():
            files.extend(sorted(x for x in p.rglob("*") if x.is_file() and x.suffix in exts))
        elif p.is_file():
            files.append(p)
    for p in files:
        fh, fa = scan_text(p.read_text(encoding="utf-8"), path=str(p.relative_to(root)))
        hits.extend(fh)
        allowed.extend(fa)
    return ScanReport(len(files), tuple(hits), tuple(allowed))


def missing_targets(root: Path, targets: tuple[str, ...]) -> list[str]:
    return [t for t in targets if not (root / t).exists()]


if __name__ == "__main__":  # pragma: no cover
    print(f"禁用词 {len(BANNED_WORDS)} 个：" + " / ".join(BANNED_WORDS))
    sys.exit(0)
