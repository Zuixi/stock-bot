"""add company dossier phase 2 tables

Revision ID: d2e3f4a5b6c7
Revises: c1d2e3f4a5b7
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d2e3f4a5b6c7"
down_revision: str | None = "c1d2e3f4a5b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_dossier_sync_state",
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column(
            "synced_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("goodwill_yi", sa.Float(), nullable=True),
        sa.Column("goodwill_period", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("stock_id"),
    )
    op.create_index(
        "ix_company_dossier_sync_state_synced_at",
        "company_dossier_sync_state",
        ["synced_at"],
    )

    op.create_table(
        "company_main_business",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("bz_type", sa.String(length=4), nullable=False),
        sa.Column("bz_item", sa.String(length=200), nullable=False),
        sa.Column("bz_sales", sa.Float(), nullable=True),
        sa.Column("bz_profit", sa.Float(), nullable=True),
        sa.Column("bz_cost", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "stock_id", "end_date", "bz_type", "bz_item", name="uq_company_main_bz_key"
        ),
    )
    op.create_index(
        "ix_company_main_bz_stock_date", "company_main_business", ["stock_id", "end_date"]
    )

    op.create_table(
        "company_executives",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("lev", sa.String(length=40), nullable=True),
        sa.Column("gender", sa.String(length=16), nullable=True),
        sa.Column("edu", sa.String(length=64), nullable=True),
        sa.Column("birthday", sa.String(length=20), nullable=True),
        sa.Column("begin_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("reward_wan", sa.Float(), nullable=True),
        sa.Column("hold_vol", sa.Float(), nullable=True),
        sa.Column("reward_period", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stock_id", "name", "title", name="uq_company_exec_stock_name_title"),
    )
    op.create_index("ix_company_exec_stock", "company_executives", ["stock_id"])

    op.create_table(
        "company_dividends",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("ann_date", sa.Date(), nullable=True),
        sa.Column("ann_date_key", sa.String(length=16), nullable=False),
        sa.Column("div_proc", sa.String(length=32), nullable=False),
        sa.Column("cash_div_tax", sa.Float(), nullable=True),
        sa.Column("cash_div", sa.Float(), nullable=True),
        sa.Column("stk_div", sa.Float(), nullable=True),
        sa.Column("record_date", sa.Date(), nullable=True),
        sa.Column("ex_date", sa.Date(), nullable=True),
        sa.Column("pay_date", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "stock_id",
            "end_date",
            "div_proc",
            "ann_date_key",
            name="uq_company_div_stock_period_proc",
        ),
    )
    op.create_index("ix_company_div_stock_date", "company_dividends", ["stock_id", "end_date"])

    op.create_table(
        "company_top_holders",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("holder_kind", sa.String(length=16), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("ann_date", sa.Date(), nullable=True),
        sa.Column("holder_name", sa.String(length=240), nullable=False),
        sa.Column("holder_type", sa.String(length=64), nullable=True),
        sa.Column("hold_amount", sa.Float(), nullable=True),
        sa.Column("hold_ratio", sa.Float(), nullable=True),
        sa.Column("hold_float_ratio", sa.Float(), nullable=True),
        sa.Column("hold_change", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "stock_id", "holder_kind", "end_date", "holder_name", name="uq_company_top_holder_key"
        ),
    )
    op.create_index(
        "ix_company_top_holder_stock_kind_date",
        "company_top_holders",
        ["stock_id", "holder_kind", "end_date"],
    )

    op.create_table(
        "company_holder_numbers",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("ann_date", sa.Date(), nullable=True),
        sa.Column("holder_num", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stock_id", "end_date", name="uq_company_holder_num_stock_date"),
    )

    op.create_table(
        "company_holder_trades",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("ann_date", sa.Date(), nullable=False),
        sa.Column("holder_name", sa.String(length=240), nullable=False),
        sa.Column("holder_type", sa.String(length=16), nullable=True),
        sa.Column("in_de", sa.String(length=8), nullable=False),
        sa.Column("change_vol", sa.Float(), nullable=True),
        sa.Column("change_ratio", sa.Float(), nullable=True),
        sa.Column("after_share", sa.Float(), nullable=True),
        sa.Column("after_ratio", sa.Float(), nullable=True),
        sa.Column("avg_price", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "stock_id", "ann_date", "holder_name", "in_de", name="uq_company_holder_trade_key"
        ),
    )
    op.create_index(
        "ix_company_holder_trade_stock_date", "company_holder_trades", ["stock_id", "ann_date"]
    )

    op.create_table(
        "company_pledge_stats",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("pledge_count", sa.Integer(), nullable=True),
        sa.Column("unrest_pledge", sa.Float(), nullable=True),
        sa.Column("rest_pledge", sa.Float(), nullable=True),
        sa.Column("total_share", sa.Float(), nullable=True),
        sa.Column("pledge_ratio", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stock_id", "end_date", name="uq_company_pledge_stock_date"),
    )

    op.create_table(
        "company_audit_opinions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("ann_date", sa.Date(), nullable=True),
        sa.Column("audit_result", sa.String(length=80), nullable=False),
        sa.Column("audit_fees", sa.Float(), nullable=True),
        sa.Column("audit_agency", sa.String(length=160), nullable=True),
        sa.Column("audit_sign", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stock_id", "end_date", name="uq_company_audit_stock_date"),
    )

    op.create_table(
        "company_earnings_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("stock_id", sa.Integer(), nullable=False),
        sa.Column("event_kind", sa.String(length=16), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("ann_date", sa.Date(), nullable=False),
        sa.Column("event_type", sa.String(length=40), nullable=True),
        sa.Column("p_change_min", sa.Float(), nullable=True),
        sa.Column("p_change_max", sa.Float(), nullable=True),
        sa.Column("net_profit_min_yi", sa.Float(), nullable=True),
        sa.Column("net_profit_max_yi", sa.Float(), nullable=True),
        sa.Column("revenue_yi", sa.Float(), nullable=True),
        sa.Column("eps", sa.Float(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["stock_id"], ["stocks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "stock_id",
            "event_kind",
            "end_date",
            "ann_date",
            name="uq_company_earnings_event_key",
        ),
    )
    op.create_index(
        "ix_company_earnings_event_stock_date",
        "company_earnings_events",
        ["stock_id", "ann_date"],
    )


def downgrade() -> None:
    op.drop_table("company_earnings_events")
    op.drop_table("company_audit_opinions")
    op.drop_table("company_pledge_stats")
    op.drop_table("company_holder_trades")
    op.drop_table("company_holder_numbers")
    op.drop_table("company_top_holders")
    op.drop_table("company_dividends")
    op.drop_table("company_executives")
    op.drop_table("company_main_business")
    op.drop_table("company_dossier_sync_state")
