"""Database repository for the Research Agent module."""

from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Company
from app.research.clients.llm_client import ResearchAnalysisOutput
from app.research.models import (
    CompanyResearch,
    ResearchJob,
    ResearchSource,
    ResearchTarget,
    utcnow,
)


def _find_matching_lead_company(db: Session, normalized_domain: str) -> Optional[Company]:
    """Find an existing Lead Discovery company record sharing the normalized domain."""
    return db.scalar(select(Company).where(Company.domain == normalized_domain))


def get_or_create_target(
    db: Session,
    website: str,
    normalized_domain: str,
) -> ResearchTarget:
    """Create or reuse a research_targets row, linking to companies if present."""
    matched_company = _find_matching_lead_company(db, normalized_domain)
    existing = db.scalar(
        select(ResearchTarget).where(ResearchTarget.normalized_domain == normalized_domain)
    )

    if existing is not None:
        existing.website = website
        if existing.company_id is None and matched_company is not None:
            existing.company_id = matched_company.id
        if not existing.company_name and matched_company is not None:
            existing.company_name = matched_company.company_name
        db.flush()
        return existing

    target = ResearchTarget(
        company_id=matched_company.id if matched_company is not None else None,
        company_name=matched_company.company_name if matched_company is not None else None,
        website=website,
        normalized_domain=normalized_domain,
    )
    db.add(target)
    db.flush()
    return target


def create_pending_job(db: Session, target: ResearchTarget) -> ResearchJob:
    """Create a new Pending research_jobs record for a target."""
    job = ResearchJob(
        target_id=target.id,
        status="Pending",
    )
    db.add(job)
    db.flush()
    return job


def mark_job_running(db: Session, job_id: UUID) -> Optional[ResearchJob]:
    """Transition a job to Running and set started_at."""
    job = db.scalar(
        select(ResearchJob)
        .options(joinedload(ResearchJob.target))
        .where(ResearchJob.id == job_id)
    )
    if job is None:
        return None
    job.status = "Running"
    job.started_at = utcnow()
    job.error_message = None
    db.commit()
    db.refresh(job)
    return job


def mark_job_failed(db: Session, job_id: UUID, error_message: str) -> None:
    """Transition a job to Failed with a truncated error message."""
    job = db.get(ResearchJob, job_id)
    if job is None:
        return
    job.status = "Failed"
    job.completed_at = utcnow()
    job.error_message = error_message.strip()[:2000]
    db.commit()


def save_completed_research(
    db: Session,
    job_id: UUID,
    target_id: UUID,
    analysis: ResearchAnalysisOutput,
    sources: list[tuple[str, Optional[str], str]],
) -> CompanyResearch:
    """Persist structured research report, supporting sources, and mark job Completed."""
    target = db.get(ResearchTarget, target_id)
    if target is not None and analysis.company_name.strip():
        target.company_name = analysis.company_name.strip()[:255]

    research = CompanyResearch(
        target_id=target_id,
        job_id=job_id,
        company_name=analysis.company_name.strip()[:255],
        company_overview=analysis.company_overview,
        business_activities=analysis.business_activities,
        products_services=analysis.products_services,
        industries_served=analysis.industries_served,
        geographic_markets=analysis.geographic_markets,
        projects_and_developments=analysis.projects_and_developments,
        key_clients_partnerships=analysis.key_clients_partnerships,
        business_challenges=analysis.business_challenges,
        potential_opportunities=analysis.potential_opportunities,
        outreach_findings=analysis.outreach_findings,
    )
    db.add(research)
    db.flush()

    seen_urls: set[tuple[str, str]] = set()
    for source_url, source_title, source_type in sources:
        clean_url = source_url.strip()[:1024]
        dedup_key = (clean_url, source_type)
        if not clean_url or dedup_key in seen_urls:
            continue
        seen_urls.add(dedup_key)
        db.add(
            ResearchSource(
                research_id=research.id,
                source_url=clean_url,
                source_title=source_title.strip()[:512] if source_title else None,
                source_type=source_type,
            )
        )

    job = db.get(ResearchJob, job_id)
    if job is not None:
        job.status = "Completed"
        job.completed_at = utcnow()
        job.error_message = None

    db.commit()
    db.refresh(research)
    return research


def list_jobs(
    db: Session,
    job_ids: Optional[list[UUID]] = None,
    limit: int = 50,
) -> list[ResearchJob]:
    """List research jobs ordered newest first, optionally filtered by job IDs."""
    stmt = (
        select(ResearchJob)
        .options(
            joinedload(ResearchJob.target),
            joinedload(ResearchJob.research_report),
        )
        .order_by(ResearchJob.created_at.desc())
    )
    if job_ids:
        stmt = stmt.where(ResearchJob.id.in_(job_ids))
    else:
        stmt = stmt.limit(limit)
    return list(db.scalars(stmt).unique().all())


def get_job(db: Session, job_id: UUID) -> Optional[ResearchJob]:
    """Fetch a single research job with target and linked report."""
    stmt = (
        select(ResearchJob)
        .options(
            joinedload(ResearchJob.target),
            joinedload(ResearchJob.research_report),
        )
        .where(ResearchJob.id == job_id)
    )
    return db.scalar(stmt)


def list_reports(
    db: Session,
    limit: int = 50,
    *,
    latest_per_domain: bool = False,
) -> list[CompanyResearch]:
    """List completed company research reports, optionally keeping only the latest per domain."""
    if not latest_per_domain:
        stmt = (
            select(CompanyResearch)
            .options(joinedload(CompanyResearch.target))
            .order_by(CompanyResearch.research_date.desc(), CompanyResearch.id.desc())
            .limit(limit)
        )
        return list(db.scalars(stmt).unique().all())

    ranked_subq = (
        select(
            CompanyResearch.id.label("research_id"),
            func.row_number()
            .over(
                partition_by=ResearchTarget.normalized_domain,
                order_by=(CompanyResearch.research_date.desc(), CompanyResearch.id.desc()),
            )
            .label("rn"),
        )
        .join(ResearchTarget, CompanyResearch.target_id == ResearchTarget.id)
        .subquery()
    )
    stmt = (
        select(CompanyResearch)
        .join(ranked_subq, CompanyResearch.id == ranked_subq.c.research_id)
        .options(joinedload(CompanyResearch.target))
        .where(ranked_subq.c.rn == 1)
        .order_by(CompanyResearch.research_date.desc(), CompanyResearch.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).unique().all())


def get_report_detail(db: Session, research_id: UUID) -> Optional[CompanyResearch]:
    """Fetch a full company research report including target and source citations."""
    stmt = (
        select(CompanyResearch)
        .options(
            joinedload(CompanyResearch.target),
            joinedload(CompanyResearch.sources),
        )
        .where(CompanyResearch.id == research_id)
    )
    return db.scalar(stmt)
