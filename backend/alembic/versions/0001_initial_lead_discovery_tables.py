"""Initial lead discovery tables

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-13

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("apollo_id", sa.String(length=128), nullable=False),
        sa.Column("company_name", sa.String(length=255), nullable=False),
        sa.Column("website", sa.String(length=512), nullable=True),
        sa.Column("domain", sa.String(length=255), nullable=True),
        sa.Column("industry", sa.String(length=255), nullable=True),
        sa.Column("city", sa.String(length=255), nullable=True),
        sa.Column("country", sa.String(length=255), nullable=True),
        sa.Column("employee_count", sa.Integer(), nullable=True),
        sa.Column("lead_score", sa.Float(), nullable=True),
        sa.Column(
            "discovered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("apollo_id", name="uq_companies_apollo_id"),
        sa.UniqueConstraint("domain", name="uq_companies_domain"),
    )
    op.create_index("ix_companies_apollo_id", "companies", ["apollo_id"], unique=False)
    op.create_index("ix_companies_domain", "companies", ["domain"], unique=False)
    op.create_index("ix_companies_industry", "companies", ["industry"], unique=False)
    op.create_index("ix_companies_country", "companies", ["country"], unique=False)

    op.create_table(
        "discovery_searches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("result_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_discovery_searches_created_at", "discovery_searches", ["created_at"], unique=False)
    op.create_index("ix_discovery_searches_status", "discovery_searches", ["status"], unique=False)

    op.create_table(
        "discovery_search_companies",
        sa.Column("search_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["search_id"], ["discovery_searches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("search_id", "company_id"),
    )
    op.create_index(
        "ix_discovery_search_companies_company_id",
        "discovery_search_companies",
        ["company_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_discovery_search_companies_company_id", table_name="discovery_search_companies")
    op.drop_table("discovery_search_companies")

    op.drop_index("ix_discovery_searches_status", table_name="discovery_searches")
    op.drop_index("ix_discovery_searches_created_at", table_name="discovery_searches")
    op.drop_table("discovery_searches")

    op.drop_index("ix_companies_country", table_name="companies")
    op.drop_index("ix_companies_industry", table_name="companies")
    op.drop_index("ix_companies_domain", table_name="companies")
    op.drop_index("ix_companies_apollo_id", table_name="companies")
    op.drop_table("companies")
