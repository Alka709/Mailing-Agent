"""Contact Discovery orchestration service using Hunter.io v2."""

import logging
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import Company, CompanyContact
from app.repositories import contact_repository
from app.schemas import (
    CompanyContactResponse,
    CompanyContactsResultResponse,
    ContactDiscoveryRequest,
    ContactDiscoveryResponse,
    ContactEmailResponse,
)
from app.services.contact_processor import (
    ContactCandidate,
    apply_email_finder_result,
    apply_email_verifier_result,
    build_candidate_from_hunter_entry,
    filter_and_prioritize_candidates,
)
from app.services.hunter_client import (
    HunterAPIError,
    HunterClient,
    HunterRateLimitError,
)

logger = logging.getLogger(__name__)


def _serialize_contact(contact: CompanyContact) -> CompanyContactResponse:
    return CompanyContactResponse(
        id=contact.id,
        company_id=contact.company_id,
        full_name=contact.full_name,
        job_title=contact.job_title,
        department=contact.department,
        seniority=contact.seniority,
        is_selected=contact.is_selected,
        created_at=contact.created_at,
        emails=[ContactEmailResponse.model_validate(email) for email in contact.emails],
    )


def _build_candidates(
    raw_emails: list[dict],
    domain: str,
    hunter_client: HunterClient,
) -> list[ContactCandidate]:
    """Convert Hunter domain-search entries into candidates, using Email Finder when needed."""
    candidates: list[ContactCandidate] = []
    for entry in raw_emails:
        candidate = build_candidate_from_hunter_entry(entry)
        if candidate is None:
            continue

        if not candidate.email and (candidate.first_name and candidate.last_name or candidate.full_name):
            try:
                finder_data = hunter_client.email_finder(
                    domain,
                    first_name=candidate.first_name,
                    last_name=candidate.last_name,
                    full_name=candidate.full_name,
                )
                candidate = apply_email_finder_result(candidate, finder_data)
            except (HunterAPIError, HunterRateLimitError) as exc:
                logger.warning("Hunter email_finder failed for %s: %s", domain, exc)

        if candidate.email:
            candidates.append(candidate)
    return candidates


def _discover_contacts_for_single_company(
    db: Session,
    company: Company,
    request: ContactDiscoveryRequest,
    hunter_client: HunterClient,
) -> CompanyContactsResultResponse:
    """Discover, filter, verify, and persist contacts for one company without affecting others."""
    if not company.domain:
        return CompanyContactsResultResponse(
            company_id=company.id,
            company_name=company.company_name,
            domain=None,
            status="failed",
            error_message="Company has no domain stored; cannot query Hunter.",
            contacts=[],
        )

    target_titles = request.parsed_job_titles()
    departments = request.parsed_departments()
    seniorities = request.parsed_seniorities()

    try:
        fetch_limit = 10 if request.max_contacts_per_company <= 5 else min(request.max_contacts_per_company * 2, 100)
        domain_data = hunter_client.domain_search(
            company.domain,
            limit=fetch_limit,
            departments=departments or None,
            seniorities=seniorities or None,
        )
        raw_emails = domain_data.get("emails") or []
        if not isinstance(raw_emails, list):
            raw_emails = []

        candidates = _build_candidates(raw_emails, company.domain, hunter_client)
        relevant_candidates = filter_and_prioritize_candidates(
            candidates,
            target_job_titles=target_titles,
            departments=departments,
            seniorities=seniorities,
            max_contacts=request.max_contacts_per_company,
        )

        # If Hunter's server-side department/seniority filter returned no usable matches,
        # retry unfiltered once so local alias-aware matching can evaluate the company's contacts.
        if not relevant_candidates and (departments or seniorities):
            domain_data = hunter_client.domain_search(company.domain, limit=fetch_limit)
            raw_emails = domain_data.get("emails") or []
            if isinstance(raw_emails, list) and raw_emails:
                candidates = _build_candidates(raw_emails, company.domain, hunter_client)
                relevant_candidates = filter_and_prioritize_candidates(
                    candidates,
                    target_job_titles=target_titles,
                    departments=departments,
                    seniorities=seniorities,
                    max_contacts=request.max_contacts_per_company,
                )

        # Verify contacts whose verification status is still unknown/missing, keeping only valid/accept_all/unknown.
        verified_candidates: list[ContactCandidate] = []
        for candidate in relevant_candidates:
            if candidate.email and candidate.verification_status == "unknown":
                try:
                    verifier_data = hunter_client.email_verifier(candidate.email)
                    candidate = apply_email_verifier_result(candidate, verifier_data)
                except (HunterAPIError, HunterRateLimitError) as exc:
                    logger.warning("Hunter email_verifier skipped for %s: %s", candidate.email, exc)

            if candidate.verification_status not in ("invalid", "disposable"):
                verified_candidates.append(candidate)

        if not verified_candidates:
            return CompanyContactsResultResponse(
                company_id=company.id,
                company_name=company.company_name,
                domain=company.domain,
                status="empty",
                error_message=None,
                contacts=[],
            )

        persisted = contact_repository.upsert_company_contacts(db, company, verified_candidates)
        return CompanyContactsResultResponse(
            company_id=company.id,
            company_name=company.company_name,
            domain=company.domain,
            status="completed",
            error_message=None,
            contacts=[_serialize_contact(c) for c in persisted],
        )
    except (HunterAPIError, HunterRateLimitError) as exc:
        db.rollback()
        return CompanyContactsResultResponse(
            company_id=company.id,
            company_name=company.company_name,
            domain=company.domain,
            status="failed",
            error_message=str(exc),
            contacts=[],
        )
    except Exception as exc:
        logger.exception("Unexpected contact discovery error for company %s", company.id)
        db.rollback()
        return CompanyContactsResultResponse(
            company_id=company.id,
            company_name=company.company_name,
            domain=company.domain,
            status="failed",
            error_message=str(exc) or "Unexpected contact discovery failure.",
            contacts=[],
        )


def run_contact_discovery(
    db: Session,
    request: ContactDiscoveryRequest,
    hunter_client: HunterClient,
) -> ContactDiscoveryResponse:
    """Process each selected company independently via Hunter.io and save results."""
    # Deduplicate requested company_ids while preserving submission order
    unique_ids: list[UUID] = []
    seen: set[UUID] = set()
    for cid in request.company_ids:
        if cid not in seen:
            seen.add(cid)
            unique_ids.append(cid)

    companies_by_id = contact_repository.get_companies_by_ids(db, unique_ids)

    results: list[CompanyContactsResultResponse] = []
    total_contacts = 0

    for company_id in unique_ids:
        company = companies_by_id.get(company_id)
        if company is None:
            results.append(
                CompanyContactsResultResponse(
                    company_id=company_id,
                    company_name="Unknown Company",
                    domain=None,
                    status="failed",
                    error_message="Selected company record was not found in database.",
                    contacts=[],
                )
            )
            continue

        company_result = _discover_contacts_for_single_company(
            db=db,
            company=company,
            request=request,
            hunter_client=hunter_client,
        )
        total_contacts += len(company_result.contacts)
        results.append(company_result)

    return ContactDiscoveryResponse(
        results=results,
        total_contacts_found=total_contacts,
    )


def get_grouped_company_contacts(
    db: Session,
    company_ids: Optional[list[UUID]] = None,
) -> list[CompanyContactsResultResponse]:
    """Fetch previously saved contacts grouped by company."""
    contacts = contact_repository.list_contacts_for_companies(db, company_ids=company_ids)
    grouped: dict[UUID, CompanyContactsResultResponse] = {}

    for contact in contacts:
        cid = contact.company_id
        if cid not in grouped:
            company = contact.company
            grouped[cid] = CompanyContactsResultResponse(
                company_id=cid,
                company_name=company.company_name if company else "Unknown Company",
                domain=company.domain if company else None,
                status="completed",
                error_message=None,
                contacts=[],
            )
        grouped[cid].contacts.append(_serialize_contact(contact))

    return list(grouped.values())
