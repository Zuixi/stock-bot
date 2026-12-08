"""Decision journal ORM models (append-only, immutable after creation)."""

from __future__ import annotations

from sqlalchemy import Index, Integer, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t

HORIZON_CHOICES: tuple[int, ...] = (7, 30, 90)
ENTRY_KINDS: tuple[str, ...] = ("watch", "buy", "sell", "pass", "hold")
BET_TYPES: tuple[str, ...] = ("direction", "relative", "market")
POSITION_SIZES: tuple[str, ...] = ("none", "light", "normal", "heavy")
CONFIDENCE_VALUES: tuple[int, ...] = (1, 2, 3, 4, 5)
OBSERVABLE_INVALIDATION_KINDS: tuple[str, ...] = ("price_below", "price_above", "date_only")
VERDICTS: tuple[str, ...] = (
    "thesis_wrong",
    "timing_wrong",
    "discipline_break",
    "right_for_wrong_reason",
    "luck",
)

_CHECKS = (
    t.ck("ck_journal_thesis_len", "char_length(thesis) between 1 and 200"),
    t.ck("ck_journal_horizon", "horizon_days in (7, 30, 90)"),
    t.ck("ck_journal_invalidation_keys", "invalidation ? 'kind' and invalidation ? 'value'"),
    t.ck("ck_journal_kind", "kind in ('watch','buy','sell','pass','hold')"),
    t.ck("ck_journal_bet_type", "bet_type in ('direction','relative','market')"),
    t.ck("ck_journal_position_size", "position_size in ('none','light','normal','heavy')"),
    t.ck("ck_journal_confidence", "confidence between 1 and 5"),
)
_VERDICT_CHECK = t.ck(
    "ck_journal_verdict",
    "verdict in ('thesis_wrong','timing_wrong','discipline_break','right_for_wrong_reason','luck')",
)


class DecisionJournalEntry(Base):
    __tablename__ = "decision_journal_entries"
    __table_args__ = t.tbl(
        "i:idx_journal_entries_user_due:user_id,due_on",
        *_CHECKS,
        Index("idx_journal_entries_user_created", "user_id", text("created_at DESC")),
    )
    id: Mapped[t.BigIntPK]
    user_id: Mapped[t.UuidCol]
    symbol: Mapped[t.OptStr16]
    kind: Mapped[str] = t.sdef("watch")
    bet_type: Mapped[str] = t.src("direction", 16, sdef=True)
    position_size: Mapped[str] = t.src("none", 16, sdef=True)
    confidence: Mapped[t.OptInt]
    thesis: Mapped[t.ReqText]
    invalidation: Mapped[t.ReqJson]
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[t.ReqJson]
    created_at: Mapped[t.CreatedAt]
    due_on: Mapped[t.DateCol]


class DecisionJournalReview(Base):
    __tablename__ = "decision_journal_reviews"
    __table_args__ = t.tbl("u:uq_journal_review_entry:entry_id", _VERDICT_CHECK)
    id: Mapped[t.BigIntPK]
    entry_id: Mapped[int] = t.fk("decision_journal_entries.id", cascade=False, big=True)
    reviewed_at: Mapped[t.CreatedAt]
    outcome_pct: Mapped[t.ReqNum10_4]
    bench_pct: Mapped[t.ReqNum10_4]
    excess_pct: Mapped[t.ReqNum10_4]
    invalidation_hit: Mapped[t.BoolCol]
    verdict: Mapped[t.Str24]
    note: Mapped[t.OptText]
