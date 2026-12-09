"""Add sw_l1_sentiment_daily pre-aggregated daily sector sentiment table.

Revision ID: d4e5f6a7b8c9
Revises: d2e3f4a5b6c7
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "d2e3f4a5b6c7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sw_l1_sentiment_daily",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("l1_code", sa.String(length=10), nullable=False),
        sa.Column("l1_name", sa.String(length=64), nullable=False),
        sa.Column("member_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column("amount_share_pct", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("advance_ratio", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("above_ma20_ratio", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("avg_turnover_rate", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("pct_chg_avg", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("pe_ttm_median", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("trade_date", "l1_code", name="uq_sw_l1_sentiment_date_code"),
    )
    op.create_index(
        "idx_sw_l1_sentiment_code_date",
        "sw_l1_sentiment_daily",
        ["l1_code", "trade_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_sw_l1_sentiment_code_date", table_name="sw_l1_sentiment_daily")
    op.drop_table("sw_l1_sentiment_daily")
