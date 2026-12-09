"""Risk management ORM models: portfolios, positions, rule configs, and audit logs."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, Numeric
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import _types as t


class RiskPortfolio(Base):
    __tablename__ = "risk_portfolios"
    __table_args__ = t.tbl(
        "u:uq_risk_portfolio_user_name:user_id,name i:idx_risk_portfolios_user_id:user_id"
    )

    id: Mapped[t.UuidPK]
    user_id: Mapped[t.UuidCol]
    name: Mapped[str] = t.src("主组合", 64)
    cash: Mapped[float] = mapped_column(Numeric(20, 2), nullable=False, default=0)
    peak_nav: Mapped[t.Num20_2]
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[t.CreatedAt]
    updated_at: Mapped[t.UpdatedAt]

    positions: Mapped[list[RiskPosition]] = relationship(
        "RiskPosition",
        back_populates="portfolio",
        cascade="all, delete-orphan",
        order_by="RiskPosition.created_at",
    )


class RiskPosition(Base):
    __tablename__ = "risk_positions"
    __table_args__ = t.tbl(
        "u:uq_risk_position_portfolio_symbol:portfolio_id,symbol "
        "i:idx_risk_positions_portfolio_id:portfolio_id i:idx_risk_positions_symbol:symbol",
        t.ck("ck_risk_position_shares_pos", "shares > 0"),
        t.ck("ck_risk_position_cost_pos", "cost_price > 0"),
    )

    id: Mapped[t.UuidPK]
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("risk_portfolios.id", ondelete="CASCADE"),
        nullable=False,
    )
    symbol: Mapped[t.Str10]
    shares: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    cost_price: Mapped[float] = mapped_column(Numeric(16, 4), nullable=False)
    fixed_stop_pct: Mapped[t.Num8_4]
    atr_multiplier: Mapped[t.Num8_4]
    custom_stop_price: Mapped[t.Num16_4]
    notes: Mapped[t.OptText]
    created_at: Mapped[t.CreatedAt]
    updated_at: Mapped[t.UpdatedAt]

    portfolio: Mapped[RiskPortfolio] = relationship("RiskPortfolio", back_populates="positions")


class RiskRuleConfig(Base):
    __tablename__ = "risk_rule_configs"
    __table_args__ = t.tbl("u:uq_risk_rule_configs_user:user_id")

    id: Mapped[t.UuidPK]
    user_id: Mapped[t.UuidCol]
    rules: Mapped[t.ReqJson]
    updated_at: Mapped[t.UpdatedAt]


class RiskAuditLog(Base):
    __tablename__ = "risk_audit_logs"
    __table_args__ = t.tbl(
        "i:idx_risk_audit_logs_user_created:user_id,created_at "
        "i:idx_risk_audit_logs_user_symbol:user_id,symbol",
        t.ck("ck_risk_audit_severity", "severity in ('crit','warn','info')"),
        t.ck("ck_risk_audit_action", "action in ('executed','overridden','acknowledged')"),
    )

    id: Mapped[t.BigIntPK]
    user_id: Mapped[t.UuidCol]
    portfolio_id: Mapped[t.OptUuid]
    symbol: Mapped[t.OptStr16]
    rule_key: Mapped[t.Str48]
    rule_label: Mapped[t.Str64]
    severity: Mapped[t.Str16]
    breach_detail: Mapped[t.ReqText]
    action: Mapped[t.Str16]
    reason: Mapped[t.OptText]
    trigger_price: Mapped[t.Num16_4]
    trigger_date: Mapped[t.DateCol]
    created_at: Mapped[t.CreatedAt]
