"""规则来源（provenance）装配层：registry + 静态统计产物 → `/watchlists/triage/rules`。"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, cast

from app.schemas.triage import TriageRuleOut, TriageSeverity, TriageStatsOut
from app.services import triage_detectors as td

STATS_PATH = Path(__file__).with_name("triage_rule_stats.json")
MISSING_NOTE = "统计产物尚未生成（运行 backend/scripts/build_triage_rule_stats.py）"
BROKEN_NOTE = "统计产物无法解析（重新运行 backend/scripts/build_triage_rule_stats.py）"
NO_ENTRY_NOTE = "该规则尚无统计产物（新增规则后需复跑 build_triage_rule_stats.py）"
_OPT_FIELDS = ("t1_excess_med", "t5_excess_med", "t20_excess_med", "t5_p05")


def _read(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, MISSING_NOTE
    except (OSError, json.JSONDecodeError):
        return None, BROKEN_NOTE
    return (loaded, None) if isinstance(loaded, dict) else (None, BROKEN_NOTE)


def _stats_out(meta: tuple[date, int, str], entry: dict[str, Any]) -> TriageStatsOut | None:
    st = entry.get("stats")
    if not isinstance(st, dict):
        return None
    try:
        opts = {k: (None if st.get(k) is None else float(st[k])) for k in _OPT_FIELDS}
        return TriageStatsOut(
            as_of=meta[0],
            window_months=meta[1],
            basis=meta[2],
            signals=int(st["signals"]),
            days=int(st["days"]),
            per_day=float(st["per_day"]),
            **opts,
        )
    except (KeyError, TypeError, ValueError):
        return None


def list_rules(path: Path | None = None) -> list[TriageRuleOut]:
    doc, fallback = _read(STATS_PATH if path is None else path)
    meta: tuple[date, int, str] | None = None
    if doc is not None:
        try:
            meta = (
                date.fromisoformat(str(doc["as_of"])),
                int(doc["window_months"]),
                str(doc["basis"]),
            )
        except (KeyError, TypeError, ValueError):
            doc, fallback = None, BROKEN_NOTE
    raw_entries = doc.get("rules") if doc is not None else None
    entries: dict[str, Any] = raw_entries if isinstance(raw_entries, dict) else {}

    out: list[TriageRuleOut] = []
    for sp in td.TRIAGE_DETECTORS:
        raw = entries.get(sp.key)
        entry: dict[str, Any] = raw if isinstance(raw, dict) else {}
        stats = _stats_out(meta, entry) if meta is not None else None
        rn = entry.get("stats_note")
        note = (
            rn
            if isinstance(rn, str) and rn.strip()
            else (None if stats else (fallback or NO_ENTRY_NOTE))
        )
        out.append(
            TriageRuleOut(
                key=sp.key,
                label=sp.label,
                severity=cast(TriageSeverity, sp.severity),
                version=sp.version,
                rule_text=sp.rule_text,
                definition=sp.definition,
                thresholds=dict(sp.thresholds),
                source_tables=list(sp.source_tables),
                update_note=sp.update_note,
                failure_modes=list(sp.failure_modes),
                stats=stats,
                stats_note=note,
            )
        )
    return out
