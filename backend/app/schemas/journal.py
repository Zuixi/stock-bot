"""Decision journal request/response schemas (append-only, immutable)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import OrmModel

JournalKind = Literal["watch", "buy", "sell", "pass", "hold"]
HorizonDays = Literal[7, 30, 90]
BetType = Literal["direction", "relative", "market"]
PositionSize = Literal["none", "light", "normal", "heavy"]
INVALIDATION_KINDS: tuple[str, ...] = ("price_below", "price_above", "date_only")
INVALIDATION_GUIDANCE = (
    "失效条件必须是可观测的形态：price_below / price_above / date_only。"
    "请给一个价格或日期，或改用备注（note）写理由。"
)
PASS_POSITION_GUIDANCE = "我决定不动 = 只观察，不能同时选仓位"
Verdict = Literal[
    "thesis_wrong", "timing_wrong", "discipline_break", "right_for_wrong_reason", "luck"
]
EntryStatus = Literal["open", "due", "reviewed"]


class PriceInvalidation(BaseModel):
    kind: Literal["price_below", "price_above"]
    value: float = Field(gt=0)

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "value": self.value}


class DateInvalidation(BaseModel):
    kind: Literal["date_only"]
    value: date

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "value": self.value.isoformat()}


Invalidation = Annotated[PriceInvalidation | DateInvalidation, Field(discriminator="kind")]


class JournalEntryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    symbol: str | None = Field(default=None, max_length=16)
    kind: JournalKind = "watch"
    bet_type: BetType = "direction"
    position_size: PositionSize = "none"
    confidence: int | None = Field(default=None, ge=1, le=5)
    thesis: str = Field(min_length=1, max_length=200)
    invalidation: Invalidation
    horizon_days: HorizonDays

    @field_validator("symbol")
    @classmethod
    def _blank_symbol_is_none(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("invalidation", mode="before")
    @classmethod
    def _observable_invalidation_only(cls, value: Any) -> Any:
        kind = value.get("kind") if isinstance(value, dict) else getattr(value, "kind", None)
        if kind not in INVALIDATION_KINDS:
            raise ValueError(f"{INVALIDATION_GUIDANCE}（收到 kind={kind!r}）")
        return value

    @model_validator(mode="after")
    def _pass_means_no_position(self) -> JournalEntryCreate:
        if self.kind == "pass" and self.position_size != "none":
            raise ValueError(PASS_POSITION_GUIDANCE)
        return self


class JournalReviewCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    verdict: Verdict
    note: str | None = Field(default=None, max_length=500)


class JournalReviewOut(OrmModel):
    id: int
    entry_id: int
    reviewed_at: datetime
    outcome_pct: float
    bench_pct: float
    excess_pct: float
    invalidation_hit: bool
    verdict: str
    note: str | None = None


class JournalEvaluationOut(BaseModel):
    due_on: date
    price_as_of: date
    outcome_pct: float | None = None
    bench_pct: float | None = None
    excess_pct: float | None = None
    net_outcome_pct: float | None = None
    net_excess_pct: float | None = None
    invalidation_hit: bool | None = None
    mae_pct: float | None = None
    first_touch_invalidation: date | None = None
    touched_then_reversed: bool = False
    days_to_invalidation: int | None = None
    earnings_in_window: bool | None = None
    earnings_note: str = ""
    unlock_in_window: bool | None = None
    unlock_note: str = ""
    bench_basis_note: str = ""
    bench_fallback: bool = False
    invalidation_observable: bool = True
    missing_reason: dict[str, str] = Field(default_factory=dict)


class JournalEntryOut(BaseModel):
    id: int
    symbol: str | None
    kind: str
    bet_type: str = "direction"
    position_size: str = "none"
    confidence: int | None = None
    reviewable: bool = True
    thesis: str
    invalidation: dict[str, Any]
    horizon_days: int
    snapshot: dict[str, Any]
    created_at: datetime
    due_on: date
    status: str
    snapshot_summary: str = ""
    review: JournalReviewOut | None = None
    evaluation: JournalEvaluationOut | None = None
    peer_history: dict[str, Any] | None = None


class JournalListOut(BaseModel):
    items: list[JournalEntryOut]
    snapshot_summary: dict[str, int]
    truncated: bool
    status: str | None
    disclaimer: str


class JournalSummaryOut(BaseModel):
    open: int
    due: int
    reviewed: int


class WilsonIntervalOut(BaseModel):
    n: int
    successes: int
    ci_low: float
    ci_high: float


class JournalCalibrationBinOut(BaseModel):
    confidence: int
    p: float
    n: int
    hit_rate: float
    sufficient: bool


class JournalCalibrationOut(BaseModel):
    n: int
    bins: list[JournalCalibrationBinOut] = Field(default_factory=list)
    brier: float | None = None


class JournalKindMedianOut(BaseModel):
    count: int
    median_net_excess_pct: float | None = None


class JournalConsistencyOut(BaseModel):
    n: int
    consistent: int
    share: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    note: str


class JournalStatsOut(BaseModel):
    n: int
    reviewed_n: int
    pending_n: int
    by_verdict: dict[str, int]
    by_attribution: dict[str, int]
    by_kind: dict[str, int] = Field(default_factory=dict)
    avg_excess_pct: float | None = None
    avg_net_excess_pct: float | None = None
    discipline_break_share: float | None = None
    min_reviewed_for_share: int
    sample_sufficient: bool
    share_ci: dict[str, WilsonIntervalOut | None] = Field(default_factory=dict)
    net_cost_bps: int = 0
    multiple_comparison_note: str = ""
    by_size: dict[str, int] = Field(default_factory=dict)
    avg_weighted_excess_pct: float | None = None
    by_kind_median: dict[str, JournalKindMedianOut] = Field(default_factory=dict)
    calibration: JournalCalibrationOut | None = None
    calibration_note: str | None = None
    export_hint: str = ""
    exclusion_note: str = ""
    consistency: JournalConsistencyOut | None = None
