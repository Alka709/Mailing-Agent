"""FastAPI endpoints for the Email Generation Agent."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.email_generation import repository as draft_repository
from app.email_generation.context_loader import EmailContextMissingError
from app.email_generation.llm_generator import EmailGenerationLLMClient
from app.email_generation.schemas import (
    EmailDraftCreateRequest,
    EmailDraftResponse,
    EmailDraftUpdateRequest,
    EmailGenerationRequest,
    EmailGenerationResponse,
)
from app.email_generation.service import ResearchReportNotFoundError, generate_email_for_research
from app.research import repository as research_repository
from app.research import service as research_service
from app.research.clients.llm_client import LLMAPIError, LLMConfigurationError
from app.research.schemas import CompanyResearchSummaryResponse

router = APIRouter(prefix="/api/email-generation", tags=["Email Generation"])


def get_email_llm_client(
    settings: Settings = Depends(get_settings),
) -> EmailGenerationLLMClient:
    """Dependency constructing the switchable LLM client from backend env settings."""
    try:
        return EmailGenerationLLMClient(
            provider=settings.llm_provider,
            openai_api_key=settings.openai_api_key,
            openai_model=settings.openai_model,
            gemini_api_key=settings.gemini_api_key,
            gemini_model=settings.gemini_model,
            timeout_seconds=max(settings.research_timeout_seconds, 60.0),
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/companies", response_model=list[CompanyResearchSummaryResponse])
def list_researched_companies_for_email(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[CompanyResearchSummaryResponse]:
    """Return only the latest completed report per unique domain for Email Generation."""
    reports = research_repository.list_reports(
        db=db,
        limit=limit,
        latest_per_domain=True,
    )
    return [research_service.serialize_report_summary(report) for report in reports]


@router.post("/generate", response_model=EmailGenerationResponse)
def generate_cold_email(
    payload: EmailGenerationRequest,
    db: Session = Depends(get_db),
    llm_client: EmailGenerationLLMClient = Depends(get_email_llm_client),
) -> EmailGenerationResponse:
    """Generate a personalized B2B cold email for a researched company."""
    try:
        return generate_email_for_research(db=db, request=payload, llm_client=llm_client)
    except ResearchReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except EmailContextMissingError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except LLMAPIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/drafts", response_model=list[EmailDraftResponse])
def list_email_drafts(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[EmailDraftResponse]:
    """List saved cold email drafts ordered newest first."""
    drafts = draft_repository.list_drafts(db=db, limit=limit)
    return [EmailDraftResponse.model_validate(draft) for draft in drafts]


@router.post(
    "/drafts",
    response_model=EmailDraftResponse,
    status_code=status.HTTP_201_CREATED,
)
def save_email_draft(
    payload: EmailDraftCreateRequest,
    db: Session = Depends(get_db),
) -> EmailDraftResponse:
    """Save a generated or edited email draft to PostgreSQL."""
    research = research_repository.get_report_detail(db, payload.research_id)
    if research is None:
        raise HTTPException(status_code=404, detail="Research report not found for draft.")
    draft = draft_repository.create_draft(db=db, payload=payload)
    return EmailDraftResponse.model_validate(draft)


@router.patch("/drafts/{draft_id}", response_model=EmailDraftResponse)
def update_email_draft(
    draft_id: UUID,
    payload: EmailDraftUpdateRequest,
    db: Session = Depends(get_db),
) -> EmailDraftResponse:
    """Update an existing saved email draft."""
    updated = draft_repository.update_draft(
        db=db,
        draft_id=draft_id,
        subject=payload.subject,
        email_body=payload.email_body,
        recipient_first_name=payload.recipient_first_name,
        recipient_job_title=payload.recipient_job_title,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Saved draft not found.")
    return EmailDraftResponse.model_validate(updated)


@router.delete("/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_email_draft(
    draft_id: UUID,
    db: Session = Depends(get_db),
) -> Response:
    """Delete a saved email draft."""
    deleted = draft_repository.delete_draft(db=db, draft_id=draft_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Saved draft not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
