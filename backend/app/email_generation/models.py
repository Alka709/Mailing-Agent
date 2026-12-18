"""SQLAlchemy ORM model for persisted Email Generation drafts."""

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class EmailDraft(Base):
    """Saved personalized cold email draft linked to a CompanyResearch report."""

    __tablename__ = "email_drafts"
    __table_args__ = (
        Index("ix_email_drafts_research_id", "research_id"),
        Index("ix_email_drafts_updated_at", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    research_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company_research.id", ondelete="CASCADE"),
        nullable=False,
    )
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    recipient_first_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    recipient_job_title: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    campaign_focus: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    subject: Mapped[str] = mapped_column(String(512), nullable=False)
    email_body: Mapped[str] = mapped_column(Text, nullable=False)
    personalization_hook: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    selected_service: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    proof_point: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    quality_check: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )
