"""Email sequences tables

Revision ID: 0006_email_sequences
Revises: 0005_campaign_focus
Create Date: 2026-12-18

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0006_email_sequences"
down_revision: Union[str, None] = "0005_campaign_focus"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "email_sequences",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("research_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_name", sa.String(length=255), nullable=False),
        sa.Column("campaign_focus", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("email_count", sa.Integer(), nullable=False),
        sa.Column("angle_plan", sa.JSON(), nullable=True),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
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
    op.create_index("ix_email_sequences_research_id", "email_sequences", ["research_id"], unique=False)
    op.create_index("ix_email_sequences_status", "email_sequences", ["status"], unique=False)
    op.create_index("ix_email_sequences_updated_at", "email_sequences", ["updated_at"], unique=False)

    op.create_table(
        "sequence_emails",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step_number", sa.Integer(), nullable=False),
        sa.Column("email_type", sa.String(length=32), nullable=False),
        sa.Column("subject", sa.String(length=512), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("original_subject", sa.String(length=512), nullable=False),
        sa.Column("original_body", sa.Text(), nullable=False),
        sa.Column("send_day_min", sa.Integer(), nullable=False),
        sa.Column("send_day_max", sa.Integer(), nullable=False),
        sa.Column("personalization_angle", sa.Text(), nullable=True),
        sa.Column("selected_service", sa.String(length=512), nullable=True),
        sa.Column("factual_trigger", sa.Text(), nullable=True),
        sa.Column("proof_point", sa.Text(), nullable=True),
        sa.Column("why_proof_applies", sa.Text(), nullable=True),
        sa.Column("quality_check", sa.JSON(), nullable=True),
        sa.Column("may_be_outdated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("draft_status", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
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
        sa.ForeignKeyConstraint(["sequence_id"], ["email_sequences.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sequence_id", "step_number", name="uq_sequence_emails_seq_step"),
    )
    op.create_index("ix_sequence_emails_sequence_id", "sequence_emails", ["sequence_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sequence_emails_sequence_id", table_name="sequence_emails")
    op.drop_table("sequence_emails")

    op.drop_index("ix_email_sequences_updated_at", table_name="email_sequences")
    op.drop_index("ix_email_sequences_status", table_name="email_sequences")
    op.drop_index("ix_email_sequences_research_id", table_name="email_sequences")
    op.drop_table("email_sequences")
