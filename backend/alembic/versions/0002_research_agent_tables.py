"""Research Agent tables

Revision ID: 0002_research_agent
Revises: 0001_initial
Create Date: 2026-12-14

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002_research_agent"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "research_targets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("company_name", sa.String(length=255), nullable=True),
        sa.Column("website", sa.String(length=512), nullable=False),
        sa.Column("normalized_domain", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("normalized_domain", name="uq_research_targets_normalized_domain"),
    )
    op.create_index("ix_research_targets_company_id", "research_targets", ["company_id"], unique=False)
    op.create_index(
        "ix_research_targets_normalized_domain",
        "research_targets",
        ["normalized_domain"],
        unique=False,
    )

    op.create_table(
        "research_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["target_id"], ["research_targets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_research_jobs_target_id", "research_jobs", ["target_id"], unique=False)
    op.create_index("ix_research_jobs_status", "research_jobs", ["status"], unique=False)
    op.create_index("ix_research_jobs_created_at", "research_jobs", ["created_at"], unique=False)

    op.create_table(
        "company_research",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("company_name", sa.String(length=255), nullable=True),
        sa.Column("company_overview", sa.Text(), nullable=True),
        sa.Column("business_activities", sa.Text(), nullable=True),
        sa.Column("products_services", sa.Text(), nullable=True),
        sa.Column("industries_served", sa.Text(), nullable=True),
        sa.Column("geographic_markets", sa.Text(), nullable=True),
        sa.Column("projects_and_developments", sa.Text(), nullable=True),
        sa.Column("key_clients_partnerships", sa.Text(), nullable=True),
        sa.Column("business_challenges", sa.Text(), nullable=True),
        sa.Column("potential_opportunities", sa.Text(), nullable=True),
        sa.Column("outreach_findings", sa.Text(), nullable=True),
        sa.Column(
            "research_date",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["job_id"], ["research_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["target_id"], ["research_targets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id"),
    )
    op.create_index("ix_company_research_target_id", "company_research", ["target_id"], unique=False)
    op.create_index("ix_company_research_research_date", "company_research", ["research_date"], unique=False)

    op.create_table(
        "research_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("research_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_url", sa.String(length=1024), nullable=False),
        sa.Column("source_title", sa.String(length=512), nullable=True),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column(
            "retrieved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["research_id"], ["company_research.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_research_sources_research_id", "research_sources", ["research_id"], unique=False)
    op.create_index("ix_research_sources_source_type", "research_sources", ["source_type"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_research_sources_source_type", table_name="research_sources")
    op.drop_index("ix_research_sources_research_id", table_name="research_sources")
    op.drop_table("research_sources")

    op.drop_index("ix_company_research_research_date", table_name="company_research")
    op.drop_index("ix_company_research_target_id", table_name="company_research")
    op.drop_table("company_research")

    op.drop_index("ix_research_jobs_created_at", table_name="research_jobs")
    op.drop_index("ix_research_jobs_status", table_name="research_jobs")
    op.drop_index("ix_research_jobs_target_id", table_name="research_jobs")
    op.drop_table("research_jobs")

    op.drop_index("ix_research_targets_normalized_domain", table_name="research_targets")
    op.drop_index("ix_research_targets_company_id", table_name="research_targets")
    op.drop_table("research_targets")
