"""add risk management tables

Revision ID: e5f6a7b8c9d0
Revises: d2e3f4a5b6c7
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e5f6a7b8c9d0"
down_revision: str | None = "d2e3f4a5b6c7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "risk_portfolios",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("cash", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("peak_nav", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "name", name="uq_risk_portfolio_user_name"),
    )
    op.create_index("idx_risk_portfolios_user_id", "risk_portfolios", ["user_id"])

    op.create_table(
        "risk_positions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("portfolio_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("symbol", sa.String(length=10), nullable=False),
        sa.Column("shares", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("cost_price", sa.Numeric(precision=16, scale=4), nullable=False),
        sa.Column("fixed_stop_pct", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("atr_multiplier", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("custom_stop_price", sa.Numeric(precision=16, scale=4), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("shares > 0", name="ck_risk_position_shares_pos"),
        sa.CheckConstraint("cost_price > 0", name="ck_risk_position_cost_pos"),
        sa.ForeignKeyConstraint(["portfolio_id"], ["risk_portfolios.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "portfolio_id", "symbol", name="uq_risk_position_portfolio_symbol"
        ),
    )
    op.create_index("idx_risk_positions_portfolio_id", "risk_positions", ["portfolio_id"])
    op.create_index("idx_risk_positions_symbol", "risk_positions", ["symbol"])

    op.create_table(
        "risk_rule_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rules", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_risk_rule_configs_user"),
    )

    op.create_table(
        "risk_audit_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("portfolio_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("symbol", sa.String(length=16), nullable=True),
        sa.Column("rule_key", sa.String(length=48), nullable=False),
        sa.Column("rule_label", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("breach_detail", sa.Text(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("trigger_price", sa.Numeric(precision=16, scale=4), nullable=True),
        sa.Column("trigger_date", sa.Date(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "severity in ('crit','warn','info')", name="ck_risk_audit_severity"
        ),
        sa.CheckConstraint(
            "action in ('executed','overridden','acknowledged')", name="ck_risk_audit_action"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_risk_audit_logs_user_created", "risk_audit_logs", ["user_id", "created_at"]
    )
    op.create_index(
        "idx_risk_audit_logs_user_symbol", "risk_audit_logs", ["user_id", "symbol"]
    )


def downgrade() -> None:
    op.drop_index("idx_risk_audit_logs_user_symbol", table_name="risk_audit_logs")
    op.drop_index("idx_risk_audit_logs_user_created", table_name="risk_audit_logs")
    op.drop_table("risk_audit_logs")
    op.drop_table("risk_rule_configs")
    op.drop_index("idx_risk_positions_symbol", table_name="risk_positions")
    op.drop_index("idx_risk_positions_portfolio_id", table_name="risk_positions")
    op.drop_table("risk_positions")
    op.drop_index("idx_risk_portfolios_user_id", table_name="risk_portfolios")
    op.drop_table("risk_portfolios")
