"""从文本解析 A 股实体（代码优先 + 名称最长匹配，纯函数）。"""

from __future__ import annotations

import re
from collections.abc import Mapping

_CODE_RE = re.compile(r"(?<!\d)((?:60|68|00|30|43|83|87|92)\d{4})(?!\d)")
Span = tuple[int, int]


def resolve_stock_entities(text: str, name_to_symbol: Mapping[str, str]) -> list[tuple[str, str]]:
    """Return deduplicated [("stock", symbol)] for A-share codes/names in text."""
    if not text:
        return []
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for m in _CODE_RE.finditer(text):
        if (sym := m.group(1)) not in seen:
            seen.add(sym)
            found.append(("stock", sym))

    taken: list[Span] = []
    for name in sorted(name_to_symbol, key=lambda n: (-len(n), n)):
        if len(name) < 2:
            continue
        pos = text.find(name)
        while pos != -1:
            end = pos + len(name)
            if not any(pos < te and ts < end for ts, te in taken):
                taken.append((pos, end))
                if (sym := name_to_symbol[name]) not in seen:
                    seen.add(sym)
                    found.append(("stock", sym))
            pos = text.find(name, pos + 1)
    return found
