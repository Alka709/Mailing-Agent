"""SQLAlchemy ORM models for Sales Signals, saved searches, and response caching."""

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class CrustdataCacheEntry(Base):
    """Persistent cache of Crustdata API responses so retries/repeat lookups never pay twice."""

    __tablename__ = "crustdata_cache"
    __table_args__ = (
        Index("ix_crustdata_cache_endpoint_created", "endpoint", "created_at"),
    )

    cache_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[Any] = mapped_column(JSON, nullable=False)
    credits_used: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )


class SalesSignalSearch(Base):
    """Saved Sales Signals search configuration, execution summary, and cost tracking."""

    __tablename__ = "sales_signal_searches"
    __table_args__ = (
        Index("ix_sales_signal_searches_created_at", "created_at"),
        Index("ix_sales_signal_searches_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    filters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shortlist_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="completed")
    credits_used: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cache_hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )

    prospects: Mapped[list["SalesSignalProspect"]] = relationship(
        back_populates="search",
        cascade="all, delete-orphan",
        order_by="SalesSignalProspect.total_score.desc()",
    )


class SalesSignalProspect(Base):
    """Scored prospect discovered and enriched during a Sales Signals search."""

    __tablename__ = "sales_signal_prospects"
    __table_args__ = (
        Index("ix_sales_signal_prospects_search_score", "search_id", "total_score"),
        Index("ix_sales_signal_prospects_crustdata_id", "crustdata_company_id"),
        Index("ix_sales_signal_prospects_domain", "domain"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    search_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sales_signal_searches.id", ondelete="CASCADE"),
        nullable=False,
    )
    crustdata_company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    website: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    industry: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    employee_count_range: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    employee_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    shortlisted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    total_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    why_now: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_service_hypothesis: Mapped[str] = mapped_column(Text, nullable=False)
    latest_signal_date: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    signal_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    signal_statuses: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    signals: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    technologies: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    contacts: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )

    search: Mapped[SalesSignalSearch] = relationship(back_populates="prospects")
