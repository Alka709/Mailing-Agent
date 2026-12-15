"""SQLAlchemy ORM models for the Research Agent module."""

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class ResearchTarget(Base):
    """Company website submitted for independent deep research."""

    __tablename__ = "research_targets"
    __table_args__ = (
        UniqueConstraint("normalized_domain", name="uq_research_targets_normalized_domain"),
        Index("ix_research_targets_company_id", "company_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    company_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="SET NULL"),
        nullable=True,
    )
    company_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    website: Mapped[str] = mapped_column(String(512), nullable=False)
    normalized_domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )

    jobs: Mapped[list["ResearchJob"]] = relationship(
        back_populates="target",
        cascade="all, delete-orphan",
    )
    reports: Mapped[list["CompanyResearch"]] = relationship(
        back_populates="target",
        cascade="all, delete-orphan",
    )


class ResearchJob(Base):
    """Execution status and error tracking for a single target's research run."""

    __tablename__ = "research_jobs"
    __table_args__ = (
        Index("ix_research_jobs_target_id", "target_id"),
        Index("ix_research_jobs_status", "status"),
        Index("ix_research_jobs_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    target_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Pending")
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )

    target: Mapped[ResearchTarget] = relationship(back_populates="jobs")
    research_report: Mapped[Optional["CompanyResearch"]] = relationship(
        back_populates="job",
        uselist=False,
    )


class CompanyResearch(Base):
    """Structured research report generated from Firecrawl, Tavily, and LLM analysis."""

    __tablename__ = "company_research"
    __table_args__ = (
        Index("ix_company_research_target_id", "target_id"),
        Index("ix_company_research_research_date", "research_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    target_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    job_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_jobs.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )
    company_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    company_overview: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    business_activities: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    products_services: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    industries_served: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    geographic_markets: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    projects_and_developments: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    key_clients_partnerships: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    business_challenges: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    potential_opportunities: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    outreach_findings: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    research_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )

    target: Mapped[ResearchTarget] = relationship(back_populates="reports")
    job: Mapped[Optional[ResearchJob]] = relationship(back_populates="research_report")
    sources: Mapped[list["ResearchSource"]] = relationship(
        back_populates="research",
        cascade="all, delete-orphan",
    )


class ResearchSource(Base):
    """Credible supporting URLs gathered during Firecrawl and Tavily steps."""

    __tablename__ = "research_sources"
    __table_args__ = (
        Index("ix_research_sources_research_id", "research_id"),
        Index("ix_research_sources_source_type", "source_type"),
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
    source_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    source_title: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )

    research: Mapped[CompanyResearch] = relationship(back_populates="sources")
