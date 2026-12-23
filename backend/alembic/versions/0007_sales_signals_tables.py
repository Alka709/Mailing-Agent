"""Sales Signals tables and Crustdata response cache

Revision ID: 0007_sales_signals
Revises: 0006_email_sequences
Create Date: 2026-12-23

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0007_sales_signals"
down_revision: Union[str, None] = "0006_email_sequences"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "crustdata_cache",
        sa.Column("cache_key", sa.String(length=255), nullable=False),
        sa.Column("endpoint", sa.String(length=128), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("credits_used", sa.Float(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("cache_key"),
    )
    op.create_index("ix_crustdata_cache_endpoint_created", "crustdata_cache", ["endpoint", "created_at"], unique=False)

    op.create_table(
        "sales_signal_searches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("result_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("shortlist_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("credits_used", sa.Float(), nullable=False, server_default=sa.text("0")),
        sa.Column("cache_hits", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sales_signal_searches_created_at", "sales_signal_searches", ["created_at"], unique=False)
    op.create_index("ix_sales_signal_searches_status", "sales_signal_searches", ["status"], unique=False)

    op.create_table(
        "sales_signal_prospects",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("search_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("crustdata_company_id", sa.Integer(), nullable=True),
        sa.Column("company_name", sa.String(length=255), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=True),
        sa.Column("website", sa.String(length=512), nullable=True),
        sa.Column("country", sa.String(length=128), nullable=True),
        sa.Column("state", sa.String(length=128), nullable=True),
        sa.Column("city", sa.String(length=128), nullable=True),
        sa.Column("industry", sa.String(length=255), nullable=True),
        sa.Column("employee_count_range", sa.String(length=64), nullable=True),
        sa.Column("employee_count", sa.Integer(), nullable=True),
        sa.Column("shortlisted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("total_score", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("score_breakdown", sa.JSON(), nullable=False),
        sa.Column("why_now", sa.Text(), nullable=False),
        sa.Column("suggested_service_hypothesis", sa.Text(), nullable=False),
        sa.Column("latest_signal_date", sa.String(length=64), nullable=True),
        sa.Column("signal_tags", sa.JSON(), nullable=False),
        sa.Column("signal_statuses", sa.JSON(), nullable=False),
        sa.Column("signals", sa.JSON(), nullable=False),
        sa.Column("technologies", sa.JSON(), nullable=False),
        sa.Column("contacts", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["search_id"], ["sales_signal_searches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sales_signal_prospects_search_score", "sales_signal_prospects", ["search_id", "total_score"], unique=False)
    op.create_index("ix_sales_signal_prospects_crustdata_id", "sales_signal_prospects", ["crustdata_company_id"], unique=False)
    op.create_index("ix_sales_signal_prospects_domain", "sales_signal_prospects", ["domain"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sales_signal_prospects_domain", table_name="sales_signal_prospects")
    op.drop_index("ix_sales_signal_prospects_crustdata_id", table_name="sales_signal_prospects")
    op.drop_index("ix_sales_signal_prospects_search_score", table_name="sales_signal_prospects")
    op.drop_table("sales_signal_prospects")
    op.drop_index("ix_sales_signal_searches_status", table_name="sales_signal_searches")
    op.drop_index("ix_sales_signal_searches_created_at", table_name="sales_signal_searches")
    op.drop_table("sales_signal_searches")
    op.drop_index("ix_crustdata_cache_endpoint_created", table_name="crustdata_cache")
    op.drop_table("crustdata_cache")
