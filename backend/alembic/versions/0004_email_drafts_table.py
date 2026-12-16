"""Email drafts table

Revision ID: 0004_email_drafts
Revises: 0003_contact_discovery
Create Date: 2026-12-15

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004_email_drafts"
down_revision: Union[str, None] = "0003_contact_discovery"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "email_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("research_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_name", sa.String(length=255), nullable=False),
        sa.Column("recipient_first_name", sa.String(length=100), nullable=True),
        sa.Column("recipient_job_title", sa.String(length=150), nullable=True),
        sa.Column("subject", sa.String(length=512), nullable=False),
        sa.Column("email_body", sa.Text(), nullable=False),
        sa.Column("personalization_hook", sa.Text(), nullable=True),
        sa.Column("selected_service", sa.String(length=512), nullable=True),
        sa.Column("proof_point", sa.Text(), nullable=True),
        sa.Column("quality_check", sa.JSON(), nullable=True),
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
        sa.ForeignKeyConstraint(["research_id"], ["company_research.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_email_drafts_research_id", "email_drafts", ["research_id"], unique=False)
    op.create_index("ix_email_drafts_updated_at", "email_drafts", ["updated_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_email_drafts_updated_at", table_name="email_drafts")
    op.drop_index("ix_email_drafts_research_id", table_name="email_drafts")
    op.drop_table("email_drafts")
