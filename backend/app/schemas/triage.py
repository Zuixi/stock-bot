"""Watchlist triage response schemas (read-only)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.common import SymbolName

TriageSeverity = Literal["risk", "event", "attention", "background"]
TriageState = Literal["ok", "no_data", "no_watchlist"]


class FactOut(BaseModel):
    label: str
    value: float | str
    unit: str = ""


class TriageItemOut(SymbolName):
    detector: str
    severity: TriageSeverity
    headline: str
    facts: list[FactOut]
    as_of: date
    source: str
    verify: str
    rule_text: str
    rule_version: str
    source_table: str


class TriageOut(BaseModel):
    as_of: date
    state: TriageState
    quiet_count: int
    folded: int
    items: list[TriageItemOut]
    unavailable: list[str]
    unavailable_keys: list[str]
    disclaimer: str


class TriageStatsOut(BaseModel):
    as_of: date
    window_months: int
    signals: int
    days: int
    per_day: float
    t1_excess_med: float | None
    t5_excess_med: float | None
    t20_excess_med: float | None
    t5_p05: float | None
    basis: str


class TriageRuleOut(BaseModel):
    key: str
    label: str
    severity: TriageSeverity
    version: str
    rule_text: str
    definition: str
    thresholds: dict[str, float]
    source_tables: list[str]
    update_note: str
    failure_modes: list[str]
    stats: TriageStatsOut | None = None
    stats_note: str | None = None


class TriageRulesOut(BaseModel):
    rules: list[TriageRuleOut]
