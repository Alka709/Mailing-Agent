"""FastAPI endpoints for the Research Agent module."""

from typing import Callable, Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db, get_session_factory
from app.research import repository, service
from app.research.clients.firecrawl_client import FirecrawlConfigurationError
from app.research.clients.llm_client import LLMConfigurationError
from app.research.clients.tavily_client import TavilyConfigurationError
from app.research.schemas import (
    CompanyResearchDetailResponse,
    CompanyResearchSummaryResponse,
    ResearchBatchSubmitResponse,
    ResearchJobResponse,
    ResearchSubmitRequest,
)
from app.research.url_utils import InvalidWebsiteURLError

router = APIRouter(prefix="/api/research", tags=["Research Agent"])


def get_background_launcher() -> Callable[[list[UUID], Callable[[], Session], Settings], None]:
    """Dependency returning the background batch runner (overridable in tests)."""
    return service.run_research_batch_in_background


@router.post(
    "/jobs",
    response_model=ResearchBatchSubmitResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_research_jobs(
    payload: ResearchSubmitRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    launcher: Callable[[list[UUID], Callable[[], Session], Settings], None] = Depends(
        get_background_launcher
    ),
) -> ResearchBatchSubmitResponse:
    """Validate website URLs, create independent Pending jobs, and launch background research."""
    try:
        service.validate_research_configuration(settings)
    except (FirecrawlConfigurationError, TavilyConfigurationError, LLMConfigurationError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    try:
        jobs, skipped_duplicates = service.submit_research_batch(
            db=db,
            raw_urls=payload.websites,
            resolve_dns=True,
        )
    except InvalidWebsiteURLError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    job_ids = [job.id for job in jobs]
    background_tasks.add_task(launcher, job_ids, get_session_factory(), settings)

    return ResearchBatchSubmitResponse(
        jobs=jobs,
        skipped_duplicates=skipped_duplicates,
    )


@router.get("/jobs", response_model=list[ResearchJobResponse])
def get_research_jobs(
    ids: Optional[list[UUID]] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ResearchJobResponse]:
    """Retrieve research job statuses, optionally filtered by job IDs."""
    jobs = repository.list_jobs(db=db, job_ids=ids, limit=limit)
    return [service.serialize_job(job) for job in jobs]


@router.get("/jobs/{job_id}", response_model=ResearchJobResponse)
def get_research_job(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> ResearchJobResponse:
    """Retrieve a single research job status."""
    job = repository.get_job(db=db, job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Research job not found.")
    return service.serialize_job(job)


@router.get("/reports", response_model=list[CompanyResearchSummaryResponse])
def get_research_reports(
    limit: int = Query(default=50, ge=1, le=200),
    latest_per_domain: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[CompanyResearchSummaryResponse]:
    """Retrieve research history reports, optionally deduplicated to latest per domain."""
    reports = repository.list_reports(
        db=db,
        limit=limit,
        latest_per_domain=latest_per_domain,
    )
    return [service.serialize_report_summary(report) for report in reports]


@router.get("/reports/{research_id}", response_model=CompanyResearchDetailResponse)
def get_research_report_detail(
    research_id: UUID,
    db: Session = Depends(get_db),
) -> CompanyResearchDetailResponse:
    """Retrieve a full structured research report and supporting sources."""
    report = repository.get_report_detail(db=db, research_id=research_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Research report not found.")
    return service.serialize_report_detail(report)
