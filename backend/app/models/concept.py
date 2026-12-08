"""Concept board and member ORM models."""

from __future__ import annotations

from sqlalchemy import Boolean, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class ConceptBoard(Base):
    __tablename__ = "concept_boards"
    __table_args__ = t.tbl("u:uq_concept_boards_code:board_code")
    id: Mapped[t.BigIntPK]
    board_code: Mapped[t.Str16]
    board_name: Mapped[t.Str32]
    source: Mapped[str] = t.src("em_clist", 16)
    member_count: Mapped[t.OptInt]
    first_seen_at: Mapped[t.CreatedAt]
    last_seen_at: Mapped[t.CreatedAt]
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )


class ConceptMember(Base):
    __tablename__ = "concept_members"
    __table_args__ = t.tbl(
        "u:uq_concept_member_board_symbol:board_code,symbol "
        "i:idx_concept_members_symbol:symbol i:idx_concept_members_stock_id:stock_id"
    )
    id: Mapped[t.BigIntPK]
    board_code: Mapped[t.Str16]
    symbol: Mapped[t.Str12]
    stock_name: Mapped[t.Str32]
    stock_id: Mapped[t.OptInt]
    first_seen_on: Mapped[t.DateCol]
    last_seen_on: Mapped[t.DateCol]


class ConceptMemberChange(Base):
    __tablename__ = "concept_member_changes"
    __table_args__ = t.tbl(
        "u:uq_concept_change_row:observed_on,board_code,symbol,change_type "
        "i:idx_concept_changes_board_date:board_code,observed_on"
    )
    id: Mapped[t.BigIntPK]
    observed_on: Mapped[t.DateCol]
    board_code: Mapped[t.Str16]
    symbol: Mapped[t.Str12]
    stock_name: Mapped[t.OptStr32]
    change_type: Mapped[t.Str8]
