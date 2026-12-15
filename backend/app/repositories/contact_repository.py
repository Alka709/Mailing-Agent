"""Persistence operations for discovered company contacts and emails."""

from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Company, CompanyContact, ContactEmail
from app.services.contact_processor import ContactCandidate


def get_companies_by_ids(db: Session, company_ids: list[UUID]) -> dict[UUID, Company]:
    """Fetch selected companies keyed by ID."""
    if not company_ids:
        return {}
    stmt = select(Company).where(Company.id.in_(company_ids))
    rows = db.scalars(stmt).all()
    return {row.id: row for row in rows}


def _find_existing_contact_by_identity(
    db: Session,
    company_id: UUID,
    candidate: ContactCandidate,
) -> Optional[CompanyContact]:
    if not candidate.full_name:
        return None
    stmt = select(CompanyContact).where(
        CompanyContact.company_id == company_id,
        func.lower(CompanyContact.full_name) == candidate.full_name.lower(),
    )
    if candidate.job_title:
        stmt = stmt.where(func.lower(CompanyContact.job_title) == candidate.job_title.lower())
    return db.scalar(stmt)


def upsert_company_contacts(
    db: Session,
    company: Company,
    candidates: list[ContactCandidate],
) -> list[CompanyContact]:
    """Persist deduplicated company_contacts and contact_emails for a company."""
    persisted_contacts: list[CompanyContact] = []
    seen_contact_ids: set[UUID] = set()

    for candidate in candidates:
        if not candidate.email:
            continue

        existing_email = db.scalar(
            select(ContactEmail)
            .options(joinedload(ContactEmail.contact))
            .where(ContactEmail.email == candidate.email)
        )

        if existing_email is not None:
            contact = existing_email.contact
            if candidate.full_name and not contact.full_name:
                contact.full_name = candidate.full_name
            if candidate.job_title and not contact.job_title:
                contact.job_title = candidate.job_title
            if candidate.department and not contact.department:
                contact.department = candidate.department
            if candidate.seniority and not contact.seniority:
                contact.seniority = candidate.seniority

            if candidate.email_type:
                existing_email.email_type = candidate.email_type
            existing_email.verification_status = candidate.verification_status
            if candidate.confidence is not None:
                existing_email.confidence = candidate.confidence
            if candidate.provenance:
                existing_email.provenance = candidate.provenance
            if candidate.last_verified_at is not None:
                existing_email.last_verified_at = candidate.last_verified_at
        else:
            contact = _find_existing_contact_by_identity(db, company.id, candidate)
            if contact is None:
                contact = CompanyContact(
                    company_id=company.id,
                    full_name=candidate.full_name,
                    job_title=candidate.job_title,
                    department=candidate.department,
                    seniority=candidate.seniority,
                )
                db.add(contact)
                db.flush()

            email_row = ContactEmail(
                contact_id=contact.id,
                email=candidate.email,
                email_type=candidate.email_type,
                verification_status=candidate.verification_status,
                confidence=candidate.confidence,
                provenance=candidate.provenance,
                last_verified_at=candidate.last_verified_at,
            )
            db.add(email_row)

        if contact.id not in seen_contact_ids:
            seen_contact_ids.add(contact.id)
            persisted_contacts.append(contact)

    db.commit()

    if not persisted_contacts:
        return []

    refreshed = list(
        db.scalars(
            select(CompanyContact)
            .options(joinedload(CompanyContact.emails))
            .where(CompanyContact.id.in_([c.id for c in persisted_contacts]))
        )
        .unique()
        .all()
    )
    by_id = {row.id: row for row in refreshed}
    return [by_id[c.id] for c in persisted_contacts if c.id in by_id]


def list_contacts_for_companies(
    db: Session,
    company_ids: Optional[list[UUID]] = None,
    limit: int = 200,
) -> list[CompanyContact]:
    """List persisted company contacts with their emails and parent company."""
    stmt = (
        select(CompanyContact)
        .options(
            joinedload(CompanyContact.emails),
            joinedload(CompanyContact.company),
        )
        .order_by(CompanyContact.created_at.desc())
    )
    if company_ids:
        stmt = stmt.where(CompanyContact.company_id.in_(company_ids))
    else:
        stmt = stmt.limit(limit)

    return list(db.scalars(stmt).unique().all())


def update_contact_selection(
    db: Session,
    contact_id: UUID,
    is_selected: bool,
) -> Optional[CompanyContact]:
    """Toggle selection state for Email Personalization on a persisted contact."""
    contact = db.scalar(
        select(CompanyContact)
        .options(joinedload(CompanyContact.emails))
        .where(CompanyContact.id == contact_id)
    )
    if contact is None:
        return None
    contact.is_selected = is_selected
    db.commit()
    db.refresh(contact)
    return contact
