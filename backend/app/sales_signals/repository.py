"""Database persistence and response cache for Sales Signals."""

import hashlib
import json
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.sales_signals.models import (
    CrustdataCacheEntry,
    SalesSignalProspect,
    SalesSignalSearch,
)


def make_cache_key(prefix: str, params: dict[str, Any]) -> str:
    """Create a deterministic hashed cache key from normalized lookup parameters."""
    canonical = json.dumps(params, sort_keys=True, default=str)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:48]
    return f"{prefix}:{digest}"


def get_cached_response(db: Session, cache_key: str) -> Optional[CrustdataCacheEntry]:
    """Retrieve a cached Crustdata response entry if present."""
    return db.get(CrustdataCacheEntry, cache_key)


def set_cached_response(
    db: Session,
    *,
    cache_key: str,
    endpoint: str,
    payload: Any,
    credits_used: float,
) -> CrustdataCacheEntry:
    """Store or update a cached Crustdata response entry."""
    existing = db.get(CrustdataCacheEntry, cache_key)
    if existing is not None:
        existing.payload = payload
        existing.credits_used = credits_used
        db.commit()
        db.refresh(existing)
        return existing

    entry = CrustdataCacheEntry(
        cache_key=cache_key,
        endpoint=endpoint,
        payload=payload,
        credits_used=credits_used,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def save_signal_search(
    db: Session,
    *,
    filters: dict[str, Any],
    status: str,
    credits_used: float,
    cache_hits: int,
    prospects_data: list[dict[str, Any]],
    error_message: Optional[str] = None,
) -> SalesSignalSearch:
    """Persist a completed or failed Sales Signals run and its ranked prospects in one transaction."""
    shortlist_count = sum(1 for item in prospects_data if item.get("shortlisted"))
    search = SalesSignalSearch(
        filters=filters,
        result_count=len(prospects_data),
        shortlist_count=shortlist_count,
        status=status,
        credits_used=round(float(credits_used), 4),
        cache_hits=cache_hits,
        error_message=error_message,
    )
    db.add(search)
    db.flush()

    for row in prospects_data:
        db.add(
            SalesSignalProspect(
                search_id=search.id,
                crustdata_company_id=row.get("crustdata_company_id"),
                company_name=row["company_name"][:255],
                domain=(row.get("domain") or None),
                website=(row.get("website") or None),
                country=row.get("country"),
                state=row.get("state"),
                city=row.get("city"),
                industry=row.get("industry"),
                employee_count_range=row.get("employee_count_range"),
                employee_count=row.get("employee_count"),
                shortlisted=bool(row.get("shortlisted", False)),
                total_score=int(row.get("total_score", 0)),
                score_breakdown=row.get("score_breakdown") or {},
                why_now=row.get("why_now") or "No recent trigger signals detected.",
                suggested_service_hypothesis=row.get("suggested_service_hypothesis")
                or "Hypothesis: IT & Custom Software Consulting.",
                latest_signal_date=row.get("latest_signal_date") or "no data",
                signal_tags=row.get("signal_tags") or [],
                signal_statuses=row.get("signal_statuses") or {},
                signals=row.get("signals") or [],
                technologies=row.get("technologies") or [],
                contacts=row.get("contacts") or [],
            )
        )

    db.commit()
    return get_signal_search(db, search.id)  # type: ignore[return-value]


def list_signal_searches(db: Session, limit: int = 25) -> list[SalesSignalSearch]:
    """List saved Sales Signals searches newest first."""
    stmt = (
        select(SalesSignalSearch)
        .order_by(SalesSignalSearch.created_at.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())


def get_signal_search(db: Session, search_id: UUID) -> Optional[SalesSignalSearch]:
    """Fetch a saved search with all ranked prospects."""
    stmt = (
        select(SalesSignalSearch)
        .options(joinedload(SalesSignalSearch.prospects))
        .where(SalesSignalSearch.id == search_id)
    )
    return db.scalar(stmt)


def get_prospect(db: Session, prospect_id: UUID) -> Optional[SalesSignalProspect]:
    """Fetch a single SalesSignalProspect by UUID."""
    return db.get(SalesSignalProspect, prospect_id)


def update_prospect_contacts(
    db: Session,
    prospect: SalesSignalProspect,
    contacts: list[dict[str, Any]],
) -> SalesSignalProspect:
    """Persist revealed/cached email updates onto the SalesSignalProspect row."""
    prospect.contacts = list(contacts)
    db.commit()
    db.refresh(prospect)
    return prospect
