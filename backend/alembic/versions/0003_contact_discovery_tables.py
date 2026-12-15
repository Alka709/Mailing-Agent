"""Contact Discovery tables

Revision ID: 0003_contact_discovery
Revises: 0002_research_agent
Create Date: 2026-12-15

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0003_contact_discovery"
down_revision: Union[str, None] = "0002_research_agent"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "company_contacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=True),
        sa.Column("job_title", sa.String(length=255), nullable=True),
        sa.Column("department", sa.String(length=128), nullable=True),
        sa.Column("seniority", sa.String(length=64), nullable=True),
        sa.Column(
            "is_selected",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_company_contacts_company_id", "company_contacts", ["company_id"], unique=False)
    op.create_index("ix_company_contacts_is_selected", "company_contacts", ["is_selected"], unique=False)

    op.create_table(
        "contact_emails",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("email_type", sa.String(length=32), nullable=True),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=True),
        sa.Column("provenance", sa.JSON(), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["contact_id"], ["company_contacts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_contact_emails_email"),
    )
    op.create_index("ix_contact_emails_contact_id", "contact_emails", ["contact_id"], unique=False)
    op.create_index("ix_contact_emails_email", "contact_emails", ["email"], unique=False)
    op.create_index(
        "ix_contact_emails_verification_status",
        "contact_emails",
        ["verification_status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_contact_emails_verification_status", table_name="contact_emails")
    op.drop_index("ix_contact_emails_email", table_name="contact_emails")
    op.drop_index("ix_contact_emails_contact_id", table_name="contact_emails")
    op.drop_table("contact_emails")

    op.drop_index("ix_company_contacts_is_selected", table_name="company_contacts")
    op.drop_index("ix_company_contacts_company_id", table_name="company_contacts")
    op.drop_table("company_contacts")
