"""SQLAlchemy ORM model for persisted Email Generation drafts."""

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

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


class EmailSequence(Base):
    """Multi-step B2B cold email sequence linked to a CompanyResearch report."""

    __tablename__ = "email_sequences"
    __table_args__ = (
        Index("ix_email_sequences_research_id", "research_id"),
        Index("ix_email_sequences_status", "status"),
        Index("ix_email_sequences_updated_at", "updated_at"),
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
    campaign_focus: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    email_count: Mapped[int] = mapped_column(Integer, nullable=False)
    angle_plan: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False, default="seq-v1")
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

    emails: Mapped[list["SequenceEmail"]] = relationship(
        back_populates="sequence",
        cascade="all, delete-orphan",
        order_by="SequenceEmail.step_number",
    )


class SequenceEmail(Base):
    """Single step within an EmailSequence with immutable originals and optimistic locking."""

    __tablename__ = "sequence_emails"
    __table_args__ = (
        UniqueConstraint("sequence_id", "step_number", name="uq_sequence_emails_seq_step"),
        Index("ix_sequence_emails_sequence_id", "sequence_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    sequence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("email_sequences.id", ondelete="CASCADE"),
        nullable=False,
    )
    step_number: Mapped[int] = mapped_column(Integer, nullable=False)
    email_type: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str] = mapped_column(String(512), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    original_subject: Mapped[str] = mapped_column(String(512), nullable=False)
    original_body: Mapped[str] = mapped_column(Text, nullable=False)
    send_day_min: Mapped[int] = mapped_column(Integer, nullable=False)
    send_day_max: Mapped[int] = mapped_column(Integer, nullable=False)
    personalization_angle: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    selected_service: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    factual_trigger: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    proof_point: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    why_proof_applies: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    quality_check: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    may_be_outdated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    draft_status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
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

    sequence: Mapped[EmailSequence] = relationship(back_populates="emails")
