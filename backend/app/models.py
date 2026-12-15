"""SQLAlchemy ORM models for Lead Discovery."""

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


discovery_search_companies = Table(
    "discovery_search_companies",
    Base.metadata,
    Column(
        "search_id",
        UUID(as_uuid=True),
        ForeignKey("discovery_searches.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "company_id",
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Index("ix_discovery_search_companies_company_id", "company_id"),
)


class Company(Base):
    """Discovered organization persisted from Apollo."""

    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint("apollo_id", name="uq_companies_apollo_id"),
        UniqueConstraint("domain", name="uq_companies_domain"),
        Index("ix_companies_industry", "industry"),
        Index("ix_companies_country", "country"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    apollo_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    website: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    industry: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    employee_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    lead_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )

    searches: Mapped[list["DiscoverySearch"]] = relationship(
        secondary=discovery_search_companies,
        back_populates="companies",
    )
    contacts: Mapped[list["CompanyContact"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )


class DiscoverySearch(Base):
    """Audit log of structured lead discovery searches."""

    __tablename__ = "discovery_searches"
    __table_args__ = (
        Index("ix_discovery_searches_created_at", "created_at"),
        Index("ix_discovery_searches_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    filters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )

    companies: Mapped[list[Company]] = relationship(
        secondary=discovery_search_companies,
        back_populates="searches",
    )


class CompanyContact(Base):
    """Decision-maker or relevant contact discovered for a Lead Discovery company."""

    __tablename__ = "company_contacts"
    __table_args__ = (
        Index("ix_company_contacts_company_id", "company_id"),
        Index("ix_company_contacts_is_selected", "is_selected"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    full_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    job_title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    department: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    seniority: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_selected: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )

    company: Mapped[Company] = relationship(back_populates="contacts")
    emails: Mapped[list["ContactEmail"]] = relationship(
        back_populates="contact",
        cascade="all, delete-orphan",
    )


class ContactEmail(Base):
    """Professional email address and Hunter verification/provenance metadata."""

    __tablename__ = "contact_emails"
    __table_args__ = (
        UniqueConstraint("email", name="uq_contact_emails_email"),
        Index("ix_contact_emails_contact_id", "contact_id"),
        Index("ix_contact_emails_verification_status", "verification_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company_contacts.id", ondelete="CASCADE"),
        nullable=False,
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    email_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unknown",
    )
    confidence: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    provenance: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    contact: Mapped[CompanyContact] = relationship(back_populates="emails")
