"""Orchestration service for the Email Generation Agent."""

from sqlalchemy.orm import Session

from app.email_generation.context_loader import load_email_generation_context
from app.email_generation.llm_generator import EmailGenerationLLMClient
from app.email_generation.schemas import EmailGenerationRequest, EmailGenerationResponse, QualityCheckResult
from app.research import repository as research_repository


class ResearchReportNotFoundError(LookupError):
    """Raised when the requested CompanyResearch report does not exist."""


def generate_email_for_research(
    db: Session,
    request: EmailGenerationRequest,
    llm_client: EmailGenerationLLMClient,
) -> EmailGenerationResponse:
    """Retrieve stored research, combine local skill + product-marketing context, and generate email."""
    research = research_repository.get_report_detail(db, request.research_id)
    if research is None:
        raise ResearchReportNotFoundError("Research report not found for the selected company.")

    company_name = (
        research.company_name
        or (research.target.company_name if research.target else None)
        or (research.target.normalized_domain if research.target else None)
        or "Prospect Company"
    )

    # Guardrail against missing meaningful research content before spending an LLM call.
    research_fields = [
        research.company_overview,
        research.business_activities,
        research.products_services,
        research.industries_served,
        research.projects_and_developments,
        research.key_clients_partnerships,
        research.business_challenges,
    ]
    if not any(field and field.strip() for field in research_fields):
        return EmailGenerationResponse(
            skip=True,
            reason="Research report contains insufficient company details to form a grounded hook.",
            research_id=research.id,
            company_name=company_name,
            campaign_focus=request.campaign_focus,
            prospect_business_model=None,
            factual_trigger=None,
            inferred_problem=None,
            why_proof_applies=None,
            subject=None,
            email_body=None,
            personalization_hook=None,
            selected_service=None,
            proof_point=None,
            quality_check=QualityCheckResult(passed=True),
            references_used=[],
        )

    context = load_email_generation_context(research)
    return llm_client.generate(
        research=research,
        company_name=company_name,
        context=context,
        recipient_first_name=request.recipient_first_name,
        recipient_job_title=request.recipient_job_title,
        regeneration_note=request.regeneration_note,
        campaign_focus=request.campaign_focus,
    )
