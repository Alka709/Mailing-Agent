"""Persistence operations for discovered companies and search history."""

from typing import Any, Optional

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Company, DiscoverySearch
from app.services.data_processor import CleanedCompany


def _find_existing_company(db: Session, record: CleanedCompany) -> Optional[Company]:
    """Find an existing company matching Apollo ID or normalized domain."""
    conditions = [Company.apollo_id == record.apollo_id]
    if record.domain:
        conditions.append(Company.domain == record.domain)

    stmt = select(Company).where(or_(*conditions))
    matches = list(db.scalars(stmt).all())
    if not matches:
        return None

    # Prefer exact Apollo ID match if multiple records exist across ID/domain.
    for match in matches:
        if match.apollo_id == record.apollo_id:
            return match
    return matches[0]


def _update_company_fields(
    db: Session,
    existing: Company,
    record: CleanedCompany,
) -> None:
    """Update missing or refreshed company attributes without violating domain uniqueness."""
    existing.company_name = record.company_name
    if record.website is not None:
        existing.website = record.website
    if record.industry is not None:
        existing.industry = record.industry
    if record.city is not None:
        existing.city = record.city
    if record.country is not None:
        existing.country = record.country
    if record.employee_count is not None:
        existing.employee_count = record.employee_count

    if record.domain is not None and record.domain != existing.domain:
        domain_owner = db.scalar(
            select(Company).where(
                Company.domain == record.domain,
                Company.id != existing.id,
            )
        )
        if domain_owner is None:
            existing.domain = record.domain


def save_discovery_run(
    db: Session,
    filters_payload: dict[str, Any],
    cleaned_companies: list[CleanedCompany],
    status: str,
) -> tuple[DiscoverySearch, list[Company]]:
    """Persist a discovery_searches record and upsert deduplicated companies."""
    search = DiscoverySearch(
        filters=filters_payload,
        result_count=len(cleaned_companies),
        status=status,
    )
    db.add(search)

    persisted_companies: list[Company] = []
    seen_company_ids = set()

    for record in cleaned_companies:
        existing = _find_existing_company(db, record)
        if existing is not None:
            _update_company_fields(db, existing, record)
            company = existing
        else:
            company = Company(
                apollo_id=record.apollo_id,
                company_name=record.company_name,
                website=record.website,
                domain=record.domain,
                industry=record.industry,
                city=record.city,
                country=record.country,
                employee_count=record.employee_count,
            )
            db.add(company)
            db.flush()

        if company.id not in seen_company_ids:
            seen_company_ids.add(company.id)
            search.companies.append(company)
            persisted_companies.append(company)

    # Keep result_count consistent with deduplicated linked records.
    search.result_count = len(persisted_companies)

    db.commit()
    db.refresh(search)
    for company in persisted_companies:
        db.refresh(company)

    return search, persisted_companies


def save_failed_search(
    db: Session,
    filters_payload: dict[str, Any],
    status: str = "failed",
) -> DiscoverySearch:
    """Record a failed discovery attempt in discovery_searches."""
    search = DiscoverySearch(
        filters=filters_payload,
        result_count=0,
        status=status,
    )
    db.add(search)
    db.commit()
    db.refresh(search)
    return search


def list_companies(db: Session, limit: int = 100, offset: int = 0) -> list[Company]:
    """Return recently discovered companies ordered newest first."""
    stmt = (
        select(Company)
        .order_by(Company.discovered_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(stmt).all())


def list_searches(db: Session, limit: int = 20) -> list[DiscoverySearch]:
    """Return recent discovery searches ordered newest first."""
    stmt = (
        select(DiscoverySearch)
        .order_by(DiscoverySearch.created_at.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())
