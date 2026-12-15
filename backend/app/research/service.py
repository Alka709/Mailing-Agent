"""Research Agent orchestration service and isolated background job runner."""

from concurrent.futures import ThreadPoolExecutor
import logging
from typing import Callable, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings
from app.research import repository
from app.research.clients.firecrawl_client import FirecrawlClient, FirecrawlConfigurationError
from app.research.clients.llm_client import LLMConfigurationError, ResearchLLMClient
from app.research.clients.tavily_client import TavilyClient, TavilyConfigurationError
from app.research.models import CompanyResearch, ResearchJob
from app.research.schemas import (
    CompanyResearchDetailResponse,
    CompanyResearchSummaryResponse,
    ResearchJobResponse,
    ResearchSourceResponse,
)
from app.research.url_utils import deduplicate_target_urls

logger = logging.getLogger(__name__)


def validate_research_configuration(settings: Settings) -> None:
    """Ensure required external API credentials are present before queuing background jobs."""
    if not settings.firecrawl_api_key or not settings.firecrawl_api_key.strip():
        raise FirecrawlConfigurationError("FIRECRAWL_API_KEY environment variable is not set.")
    if not settings.tavily_api_key or not settings.tavily_api_key.strip():
        raise TavilyConfigurationError("TAVILY_API_KEY environment variable is not set.")

    provider = (settings.llm_provider or "openai").strip().lower()
    if provider == "gemini":
        if not settings.gemini_api_key or not settings.gemini_api_key.strip():
            raise LLMConfigurationError("GEMINI_API_KEY environment variable is not set for LLM_PROVIDER=gemini.")
    elif provider == "openai":
        if not settings.openai_api_key or not settings.openai_api_key.strip():
            raise LLMConfigurationError("OPENAI_API_KEY environment variable is not set for LLM_PROVIDER=openai.")
    else:
        raise LLMConfigurationError(
            f"Unsupported LLM_PROVIDER '{settings.llm_provider}'. Use 'openai' or 'gemini'."
        )


def build_clients_from_settings(
    settings: Settings,
) -> tuple[FirecrawlClient, TavilyClient, ResearchLLMClient]:
    """Instantiate Firecrawl, Tavily, and switchable LLM clients from runtime settings."""
    firecrawl = FirecrawlClient(
        api_key=settings.firecrawl_api_key or "",
        base_url=settings.firecrawl_base_url,
        page_limit=settings.firecrawl_page_limit,
        timeout_seconds=settings.research_timeout_seconds,
    )
    tavily = TavilyClient(
        api_key=settings.tavily_api_key or "",
        base_url=settings.tavily_base_url,
        timeout_seconds=settings.research_timeout_seconds,
    )
    llm = ResearchLLMClient(
        provider=settings.llm_provider,
        openai_api_key=settings.openai_api_key,
        openai_model=settings.openai_model,
        gemini_api_key=settings.gemini_api_key,
        gemini_model=settings.gemini_model,
        timeout_seconds=max(settings.research_timeout_seconds, 60.0),
    )
    return firecrawl, tavily, llm


def submit_research_batch(
    db: Session,
    raw_urls: list[str],
    *,
    resolve_dns: bool = True,
) -> tuple[list[ResearchJobResponse], list[str]]:
    """Validate, normalize, deduplicate URLs and persist Pending jobs."""
    unique_targets, duplicate_domains = deduplicate_target_urls(raw_urls, resolve_dns=resolve_dns)

    created_job_ids: list[UUID] = []
    for normalized in unique_targets:
        target = repository.get_or_create_target(
            db=db,
            website=normalized.website,
            normalized_domain=normalized.normalized_domain,
        )
        job = repository.create_pending_job(db=db, target=target)
        created_job_ids.append(job.id)

    db.commit()

    jobs = repository.list_jobs(db, job_ids=created_job_ids)
    jobs_by_id = {job.id: job for job in jobs}
    ordered_responses = [
        serialize_job(jobs_by_id[job_id])
        for job_id in created_job_ids
        if job_id in jobs_by_id
    ]
    return ordered_responses, duplicate_domains


def execute_single_research_job(
    job_id: UUID,
    session_factory: Callable[[], Session],
    settings: Settings,
    firecrawl_client: Optional[FirecrawlClient] = None,
    tavily_client: Optional[TavilyClient] = None,
    llm_client: Optional[ResearchLLMClient] = None,
) -> None:
    """Execute Firecrawl -> Tavily -> LLM -> DB persistence for one job in complete isolation."""
    db = session_factory()
    try:
        job = repository.mark_job_running(db, job_id)
        if job is None or job.target is None:
            return

        target = job.target
        if firecrawl_client is None or tavily_client is None or llm_client is None:
            fc, tv, llm = build_clients_from_settings(settings)
            firecrawl_client = firecrawl_client or fc
            tavily_client = tavily_client or tv
            llm_client = llm_client or llm

        # Step 1: Website extraction via Firecrawl
        firecrawl_result = firecrawl_client.crawl_website(target.website)

        # Step 2: External company-scoped research via Tavily
        tavily_results = tavily_client.search_company(
            normalized_domain=target.normalized_domain,
            company_name_hint=firecrawl_result.company_name_hint or target.company_name,
        )

        # Step 3: Structured synthesis using configured LLM provider
        analysis = llm_client.analyze_company(
            website=target.website,
            normalized_domain=target.normalized_domain,
            company_name_hint=firecrawl_result.company_name_hint or target.company_name,
            crawled_pages=firecrawl_result.pages,
            tavily_results=tavily_results,
        )

        sources: list[tuple[str, Optional[str], str]] = [
            (page.url, page.title, "Firecrawl") for page in firecrawl_result.pages
        ] + [
            (item.url, item.title, "Tavily") for item in tavily_results
        ]

        repository.save_completed_research(
            db=db,
            job_id=job.id,
            target_id=target.id,
            analysis=analysis,
            sources=sources,
        )
    except Exception as exc:
        logger.exception("Research job %s failed", job_id)
        db.rollback()
        try:
            repository.mark_job_failed(db, job_id, str(exc) or "Research job failed.")
        except Exception:
            logger.exception("Failed to record failure state for job %s", job_id)
    finally:
        db.close()


def run_research_batch_in_background(
    job_ids: list[UUID],
    session_factory: Callable[[], Session],
    settings: Settings,
) -> None:
    """Run all submitted research jobs concurrently in isolated worker threads."""
    if not job_ids:
        return

    worker_count = min(3, len(job_ids))
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        futures = [
            executor.submit(
                execute_single_research_job,
                job_id,
                session_factory,
                settings,
            )
            for job_id in job_ids
        ]
        for future in futures:
            try:
                future.result()
            except Exception:
                logger.exception("Unhandled error in background research worker")


def serialize_job(job: ResearchJob) -> ResearchJobResponse:
    """Convert ORM ResearchJob into API response schema."""
    return ResearchJobResponse(
        id=job.id,
        target_id=job.target_id,
        status=job.status,
        started_at=job.started_at,
        completed_at=job.completed_at,
        error_message=job.error_message,
        created_at=job.created_at,
        company_name=job.target.company_name if job.target else None,
        website=job.target.website if job.target else "",
        normalized_domain=job.target.normalized_domain if job.target else "",
        company_id=job.target.company_id if job.target else None,
        research_id=job.research_report.id if job.research_report else None,
    )


def serialize_report_summary(report: CompanyResearch) -> CompanyResearchSummaryResponse:
    """Convert ORM CompanyResearch into compact history item."""
    return CompanyResearchSummaryResponse(
        id=report.id,
        target_id=report.target_id,
        job_id=report.job_id,
        company_id=report.target.company_id if report.target else None,
        company_name=report.company_name or (report.target.company_name if report.target else None),
        website=report.target.website if report.target else "",
        normalized_domain=report.target.normalized_domain if report.target else "",
        company_overview=report.company_overview,
        research_date=report.research_date,
    )


def serialize_report_detail(report: CompanyResearch) -> CompanyResearchDetailResponse:
    """Convert ORM CompanyResearch and sources into full detail response."""
    return CompanyResearchDetailResponse(
        id=report.id,
        target_id=report.target_id,
        job_id=report.job_id,
        company_id=report.target.company_id if report.target else None,
        company_name=report.company_name or (report.target.company_name if report.target else None),
        website=report.target.website if report.target else "",
        normalized_domain=report.target.normalized_domain if report.target else "",
        company_overview=report.company_overview,
        business_activities=report.business_activities,
        products_services=report.products_services,
        industries_served=report.industries_served,
        geographic_markets=report.geographic_markets,
        projects_and_developments=report.projects_and_developments,
        key_clients_partnerships=report.key_clients_partnerships,
        business_challenges=report.business_challenges,
        potential_opportunities=report.potential_opportunities,
        outreach_findings=report.outreach_findings,
        research_date=report.research_date,
        sources=[ResearchSourceResponse.model_validate(src) for src in report.sources],
    )
