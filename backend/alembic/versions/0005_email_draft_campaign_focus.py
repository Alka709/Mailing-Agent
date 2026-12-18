"""Add campaign_focus to email_drafts

Revision ID: 0005_campaign_focus
Revises: 0004_email_drafts
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0005_campaign_focus"
down_revision: Union[str, None] = "0004_email_drafts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("email_drafts", sa.Column("campaign_focus", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("email_drafts", "campaign_focus")
