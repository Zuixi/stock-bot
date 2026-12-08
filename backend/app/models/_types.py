"""Shared SQLAlchemy 2.0 Annotated column aliases and table-arg helpers."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import mapped_column as mc


def tbl(spec: str, *extra: Any) -> tuple[Any, ...]:
    """Build __table_args__ from space-separated 'u:name:c1,c2' / 'i:name:c1,c2' tokens."""
    out: list[Any] = []
    for tok in spec.split():
        kind, name, cols = tok.split(":", 2)
        cs = cols.split(",")
        out.append(sa.UniqueConstraint(*cs, name=name) if kind == "u" else sa.Index(name, *cs))
    out.extend(extra)
    return tuple(out)


def ck(name: str, sql: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(sql, name=name)


def src(default: str, n: int = 32, *, sdef: bool = False) -> Any:
    kw: dict[str, Any] = {"nullable": False, "default": default}
    if sdef:
        kw["server_default"] = default
    return mc(sa.String(n), **kw)


def sdef(default: str, n: int = 16) -> Any:
    return mc(sa.String(n), nullable=False, server_default=default)


def fk(
    target: str, *, cascade: bool = True, big: bool = False, pk: bool = False, null: bool = False
) -> Any:
    f = sa.ForeignKey(target, ondelete="CASCADE") if cascade else sa.ForeignKey(target)
    args = (sa.BigInteger, f) if big else (f,)
    return mc(*args, primary_key=True) if pk else mc(*args, nullable=null)


IntPK = Annotated[int, mc(primary_key=True, autoincrement=True)]
BigIntPK = Annotated[int, mc(sa.BigInteger, primary_key=True, autoincrement=True)]
UuidPK = Annotated[uuid.UUID, mc(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)]
UuidCol = Annotated[uuid.UUID, mc(UUID(as_uuid=True), nullable=False)]
OptUuid = Annotated[uuid.UUID | None, mc(UUID(as_uuid=True), nullable=True)]

CreatedAt = Annotated[datetime, mc(sa.DateTime(timezone=True), server_default=sa.func.now())]
UpdatedAt = Annotated[
    datetime, mc(sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now())
]
DtTZ = Annotated[datetime, mc(sa.DateTime(timezone=True), nullable=False)]
OptDtTZ = Annotated[datetime | None, mc(sa.DateTime(timezone=True))]
DateCol = Annotated[date, mc(sa.Date, nullable=False)]
OptDate = Annotated[date | None, mc(sa.Date)]

OptFloat = Annotated[float | None, mc(sa.Float)]
OptInt = Annotated[int | None, mc(sa.Integer)]
ReqInt = Annotated[int, mc(nullable=False)]
ReqBool = Annotated[bool, mc(nullable=False)]
Int0 = Annotated[int, mc(sa.Integer, nullable=False, default=0)]
Int0S = Annotated[int, mc(nullable=False, default=0, server_default="0")]
ReqText = Annotated[str, mc(sa.Text, nullable=False)]
OptText = Annotated[str | None, mc(sa.Text)]
ReqJson = Annotated[dict[str, Any], mc(JSONB, nullable=False)]
OptJson = Annotated[dict[str, Any] | None, mc(JSONB)]

Num20_2 = Annotated[float | None, mc(sa.Numeric(20, 2))]
Num20_4 = Annotated[float | None, mc(sa.Numeric(20, 4))]
Num20_6 = Annotated[float | None, mc(sa.Numeric(20, 6))]
Dec20_4 = Annotated[Decimal | None, mc(sa.Numeric(20, 4))]
Num18_4 = Annotated[float | None, mc(sa.Numeric(18, 4))]
Num16_4 = Annotated[float | None, mc(sa.Numeric(16, 4))]
Num16_6 = Annotated[float | None, mc(sa.Numeric(16, 6))]
Num12_4 = Annotated[float | None, mc(sa.Numeric(12, 4))]
ReqNum12_4 = Annotated[float, mc(sa.Numeric(12, 4), nullable=False)]
ReqNum10_4 = Annotated[float, mc(sa.Numeric(10, 4), nullable=False)]
Num12_6 = Annotated[float | None, mc(sa.Numeric(12, 6))]
Num8_4 = Annotated[float | None, mc(sa.Numeric(8, 4))]

Str8 = Annotated[str, mc(sa.String(8), nullable=False)]
Str10 = Annotated[str, mc(sa.String(10), nullable=False)]
Str12 = Annotated[str, mc(sa.String(12), nullable=False)]
Str16 = Annotated[str, mc(sa.String(16), nullable=False)]
Str24 = Annotated[str, mc(sa.String(24), nullable=False)]
Str32 = Annotated[str, mc(sa.String(32), nullable=False)]
Str48 = Annotated[str, mc(sa.String(48), nullable=False)]
Str64 = Annotated[str, mc(sa.String(64), nullable=False)]
OptStr8 = Annotated[str | None, mc(sa.String(8))]
OptStr10 = Annotated[str | None, mc(sa.String(10))]
OptStr12 = Annotated[str | None, mc(sa.String(12))]
OptStr16 = Annotated[str | None, mc(sa.String(16))]
OptStr24 = Annotated[str | None, mc(sa.String(24))]
OptStr32 = Annotated[str | None, mc(sa.String(32))]
OptStr64 = Annotated[str | None, mc(sa.String(64))]
OptStr128 = Annotated[str | None, mc(sa.String(128))]
BoolCol = Annotated[bool, mc(sa.Boolean, nullable=False)]
