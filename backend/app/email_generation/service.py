"""Orchestration service for the Email Generation Agent."""

from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.email_generation import repository as email_repository
from app.email_generation.context_loader import load_email_generation_context
from app.email_generation.llm_generator import EmailGenerationLLMClient
from app.email_generation.models import EmailSequence, SequenceEmail
from app.email_generation.schemas import (
    EmailGenerationRequest,
    EmailGenerationResponse,
    EmailSequenceResponse,
    QualityCheckResult,
    SequenceAnglePlanItem,
    SequenceEmailRegenerateRequest,
    SequenceEmailResponse,
    SequenceGenerationRequest,
)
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


def serialize_sequence_email(item: SequenceEmail) -> SequenceEmailResponse:
    """Convert ORM SequenceEmail to API response schema."""
    qc = QualityCheckResult.model_validate(item.quality_check) if item.quality_check else None
    return SequenceEmailResponse(
        id=item.id,
        step_number=item.step_number,
        email_type=item.email_type,
        subject=item.subject,
        email_body=item.body,
        suggested_send_day_min=item.send_day_min,
        suggested_send_day_max=item.send_day_max,
        personalization_angle=item.personalization_angle,
        selected_service=item.selected_service,
        factual_trigger=item.factual_trigger,
        proof_point=item.proof_point,
        why_proof_applies=item.why_proof_applies,
        quality_issues=list(qc.issues) if qc else [],
        quality_check=qc,
        draft_status=item.draft_status,
        may_be_outdated=item.may_be_outdated,
        version=item.version,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def serialize_sequence(sequence: EmailSequence) -> EmailSequenceResponse:
    """Convert ORM EmailSequence and ordered steps to API response schema."""
    plan_items = [
        SequenceAnglePlanItem.model_validate(entry)
        for entry in (sequence.angle_plan or [])
    ]
    ordered_emails = sorted(sequence.emails, key=lambda row: row.step_number)
    return EmailSequenceResponse(
        skip=False,
        reason=None,
        company_name=sequence.company_name,
        sequence_id=sequence.id,
        research_id=sequence.research_id,
        campaign_focus=sequence.campaign_focus,
        status=sequence.status,
        prompt_version=sequence.prompt_version,
        angle_plan=plan_items,
        emails=[serialize_sequence_email(item) for item in ordered_emails],
        created_at=sequence.created_at,
        updated_at=sequence.updated_at,
    )


def generate_sequence_for_research(
    db: Session,
    request: SequenceGenerationRequest,
    llm_client: EmailGenerationLLMClient,
) -> EmailSequenceResponse:
    """Generate a 3-5 step sequence and persist in one transaction, archiving prior matching focus only on success."""
    research = research_repository.get_report_detail(db, request.research_id)
    if research is None:
        raise ResearchReportNotFoundError("Research report not found for the selected company.")

    company_name = (
        research.company_name
        or (research.target.company_name if research.target else None)
        or (research.target.normalized_domain if research.target else None)
        or "Prospect Company"
    )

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
        return EmailSequenceResponse(
            skip=True,
            reason="Research report contains insufficient company details to form a grounded hook.",
            company_name=company_name,
            sequence_id=None,
            research_id=research.id,
            campaign_focus=request.campaign_focus,
            status=None,
            prompt_version=None,
            angle_plan=[],
            emails=[],
        )

    context = load_email_generation_context(research)
    generated = llm_client.generate_sequence(
        research=research,
        company_name=company_name,
        context=context,
        recipient_first_name=request.recipient_first_name,
        recipient_job_title=request.recipient_job_title,
        regeneration_note=request.regeneration_note,
        campaign_focus=request.campaign_focus,
    )

    if generated.skip:
        return generated

    # Persist sequence + emails atomically and archive previous matching-focus sequence only after save succeeds
    saved = email_repository.create_sequence_and_archive_previous(
        db=db,
        research_id=research.id,
        company_name=company_name,
        campaign_focus=generated.campaign_focus,
        prompt_version=generated.prompt_version or "seq-v1",
        angle_plan=[item.model_dump() for item in generated.angle_plan],
        emails_data=[email.model_dump() for email in generated.emails],
    )
    return serialize_sequence(saved)


def regenerate_single_sequence_email(
    db: Session,
    *,
    sequence_id: UUID,
    email_id: UUID,
    request: SequenceEmailRegenerateRequest,
    llm_client: EmailGenerationLLMClient,
) -> EmailSequenceResponse:
    """Regenerate one step using the full sequence's current edited text and optimistic version locking."""
    sequence = email_repository.get_sequence(db, sequence_id)
    if sequence is None:
        raise email_repository.SequenceEmailNotFoundError("Email sequence not found.")

    target = next((item for item in sequence.emails if item.id == email_id), None)
    if target is None:
        raise email_repository.SequenceEmailNotFoundError("Sequence email not found.")

    if target.version != request.version:
        raise email_repository.StaleSequenceEmailError(
            f"Stale draft version (expected {target.version}, got {request.version}). Refresh before regenerating."
        )

    research = research_repository.get_report_detail(db, sequence.research_id)
    if research is None:
        raise ResearchReportNotFoundError("Research report not found for this sequence.")

    context = load_email_generation_context(research)
    full_steps = [
        {
            "id": item.id,
            "step_number": item.step_number,
            "email_type": item.email_type,
            "send_day_min": item.send_day_min,
            "send_day_max": item.send_day_max,
            "subject": item.subject,
            "body": item.body,
            "personalization_angle": item.personalization_angle,
            "selected_service": item.selected_service,
            "factual_trigger": item.factual_trigger,
            "proof_point": item.proof_point,
            "why_proof_applies": item.why_proof_applies,
            "version": item.version,
        }
        for item in sorted(sequence.emails, key=lambda row: row.step_number)
    ]
    target_step = next(item for item in full_steps if item["id"] == email_id)

    regenerated_step = llm_client.regenerate_sequence_email(
        research=research,
        company_name=sequence.company_name,
        context=context,
        campaign_focus=sequence.campaign_focus,
        target_step=target_step,
        full_sequence_steps=full_steps,
        regeneration_note=request.regeneration_note,
    )

    updated_sequence = email_repository.apply_regenerated_sequence_email(
        db=db,
        sequence_id=sequence_id,
        email_id=email_id,
        expected_version=request.version,
        new_email_data=regenerated_step.model_dump(),
    )
    return serialize_sequence(updated_sequence)
