"""add market_limit_down_stock_daily

Revision ID: c1d2e3f4a5b7
Revises: b9c0d1e2f3a4
Create Date: 2026-10-19

个股级跌停事实表（唯一键 trade_date + stock_id），与 market_limit_up_stock_daily 镜像：
判定列（is_dt/touched_down/is_open/prev_is_dt/streak）恒由交易所限价（stock_price_limits.
down_limit）口径写入；缺失恒 NULL、绝不填 0。fact_source = 'backfill' 标记回补可改写的行，
'local_calc' 行永不被回补触碰。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1d2e3f4a5b7"
down_revision: str | None = "b9c0d1e2f3a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "market_limit_down_stock_daily",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=16), nullable=False),
        sa.Column("is_dt", sa.Boolean(), nullable=False),
        sa.Column("touched_down", sa.Boolean(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("prev_is_dt", sa.Boolean(), nullable=False),
        sa.Column("streak", sa.Integer(), nullable=False),
        sa.Column("fact_source", sa.String(length=16), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("trade_date", "stock_id", name="uq_limit_down_stock_daily_date_stock"),
    )


def downgrade() -> None:
    op.drop_table("market_limit_down_stock_daily")
