"""Persistence operations for saved Email Generation drafts."""

from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.email_generation.models import EmailDraft, EmailSequence, SequenceEmail, utcnow
from app.email_generation.schemas import EmailDraftCreateRequest, QualityCheckResult


def create_draft(db: Session, payload: EmailDraftCreateRequest) -> EmailDraft:
    """Persist a new cold email draft linked to an existing CompanyResearch record."""
    draft = EmailDraft(
        research_id=payload.research_id,
        company_name=payload.company_name.strip()[:255],
        recipient_first_name=payload.recipient_first_name,
        recipient_job_title=payload.recipient_job_title,
        campaign_focus=payload.campaign_focus,
        subject=payload.subject.strip()[:512],
        email_body=payload.email_body.strip(),
        personalization_hook=payload.personalization_hook,
        selected_service=payload.selected_service,
        proof_point=payload.proof_point,
        quality_check=payload.quality_check.model_dump() if payload.quality_check else None,
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return draft


def list_drafts(db: Session, limit: int = 100) -> list[EmailDraft]:
    """List saved email drafts ordered most recently updated first."""
    stmt = select(EmailDraft).order_by(EmailDraft.updated_at.desc()).limit(limit)
    return list(db.scalars(stmt).all())


def get_draft(db: Session, draft_id: UUID) -> Optional[EmailDraft]:
    """Retrieve a single saved email draft by ID."""
    return db.get(EmailDraft, draft_id)


def update_draft(
    db: Session,
    draft_id: UUID,
    *,
    subject: str,
    email_body: str,
    recipient_first_name: Optional[str] = None,
    recipient_job_title: Optional[str] = None,
) -> Optional[EmailDraft]:
    """Update an existing email draft's editable fields."""
    draft = db.get(EmailDraft, draft_id)
    if draft is None:
        return None
    draft.subject = subject.strip()[:512]
    draft.email_body = email_body.strip()
    draft.recipient_first_name = recipient_first_name
    draft.recipient_job_title = recipient_job_title
    draft.updated_at = utcnow()
    db.commit()
    db.refresh(draft)
    return draft


def delete_draft(db: Session, draft_id: UUID) -> bool:
    """Delete a saved email draft by ID."""
    draft = db.get(EmailDraft, draft_id)
    if draft is None:
        return False
    db.delete(draft)
    db.commit()
    return True


class StaleSequenceEmailError(RuntimeError):
    """Raised when optimistic version check fails on a sequence email save or regenerate."""


class SequenceEmailNotFoundError(LookupError):
    """Raised when the requested sequence or sequence email does not exist."""


def _focus_matches(existing_focus: Optional[str], target_focus: Optional[str]) -> bool:
    norm_existing = (existing_focus or "").strip() or None
    norm_target = (target_focus or "").strip() or None
    return norm_existing == norm_target


def create_sequence_and_archive_previous(
    db: Session,
    *,
    research_id: UUID,
    company_name: str,
    campaign_focus: Optional[str],
    prompt_version: str,
    angle_plan: list[dict],
    emails_data: list[dict],
) -> EmailSequence:
    """Create a sequence and all step rows in one transaction, archiving prior matching focus sequences."""
    prior_active = list(
        db.scalars(
            select(EmailSequence).where(
                EmailSequence.research_id == research_id,
                EmailSequence.status != "archived",
            )
        ).all()
    )

    sequence = EmailSequence(
        research_id=research_id,
        company_name=company_name.strip()[:255],
        campaign_focus=campaign_focus,
        status="draft",
        email_count=len(emails_data),
        angle_plan=angle_plan,
        prompt_version=prompt_version,
    )
    db.add(sequence)
    db.flush()

    for item in emails_data:
        subject = item["subject"].strip()[:512]
        body = item["email_body"].strip()
        qc_dump = item["quality_check"]
        if isinstance(qc_dump, QualityCheckResult):
            qc_dump = qc_dump.model_dump()
        db.add(
            SequenceEmail(
                sequence_id=sequence.id,
                step_number=item["step_number"],
                email_type=item["email_type"],
                subject=subject,
                body=body,
                original_subject=subject,
                original_body=body,
                send_day_min=item["suggested_send_day_min"],
                send_day_max=item["suggested_send_day_max"],
                personalization_angle=item.get("personalization_angle"),
                selected_service=item.get("selected_service"),
                factual_trigger=item.get("factual_trigger"),
                proof_point=item.get("proof_point"),
                why_proof_applies=item.get("why_proof_applies"),
                quality_check=qc_dump,
                may_be_outdated=False,
                draft_status="draft",
                version=1,
            )
        )
    db.flush()

    # Archive previous active sequences with same research_id and same campaign_focus only after flush succeeds
    for prev in prior_active:
        if _focus_matches(prev.campaign_focus, campaign_focus):
            prev.status = "archived"
            prev.updated_at = utcnow()

    db.commit()
    return get_sequence(db, sequence.id)  # type: ignore[return-value]


def get_sequence(db: Session, sequence_id: UUID) -> Optional[EmailSequence]:
    """Fetch a single sequence with all ordered SequenceEmail rows."""
    stmt = (
        select(EmailSequence)
        .options(joinedload(EmailSequence.emails))
        .where(EmailSequence.id == sequence_id)
    )
    return db.scalar(stmt)


def list_sequences(
    db: Session,
    *,
    research_id: Optional[UUID] = None,
    include_archived: bool = False,
    limit: int = 50,
) -> list[EmailSequence]:
    """List persisted sequences newest first."""
    stmt = (
        select(EmailSequence)
        .options(joinedload(EmailSequence.emails))
        .order_by(EmailSequence.updated_at.desc())
    )
    if research_id is not None:
        stmt = stmt.where(EmailSequence.research_id == research_id)
    if not include_archived:
        stmt = stmt.where(EmailSequence.status != "archived")
    stmt = stmt.limit(limit)
    return list(db.scalars(stmt).unique().all())


def update_sequence_email(
    db: Session,
    *,
    sequence_id: UUID,
    email_id: UUID,
    subject: str,
    body: str,
    expected_version: int,
    draft_status: Optional[str] = None,
) -> SequenceEmail:
    """Save edits to one SequenceEmail using optimistic version locking, leaving originals untouched."""
    sequence = get_sequence(db, sequence_id)
    if sequence is None:
        raise SequenceEmailNotFoundError("Email sequence not found.")

    target = next((item for item in sequence.emails if item.id == email_id), None)
    if target is None:
        raise SequenceEmailNotFoundError("Sequence email not found.")

    if target.version != expected_version:
        raise StaleSequenceEmailError(
            f"Stale draft version (expected {target.version}, got {expected_version}). Refresh before saving."
        )

    target.subject = subject.strip()[:512]
    target.body = body.strip()
    target.may_be_outdated = False
    target.draft_status = (draft_status or "edited").strip()[:32]
    target.version += 1
    target.updated_at = utcnow()
    sequence.updated_at = utcnow()

    db.commit()
    db.refresh(target)
    return target


def apply_regenerated_sequence_email(
    db: Session,
    *,
    sequence_id: UUID,
    email_id: UUID,
    expected_version: int,
    new_email_data: dict,
) -> EmailSequence:
    """Persist regenerated subject/body/originals for one step and flag later steps if step 1 changed."""
    sequence = get_sequence(db, sequence_id)
    if sequence is None:
        raise SequenceEmailNotFoundError("Email sequence not found.")

    target = next((item for item in sequence.emails if item.id == email_id), None)
    if target is None:
        raise SequenceEmailNotFoundError("Sequence email not found.")

    if target.version != expected_version:
        raise StaleSequenceEmailError(
            f"Stale draft version (expected {target.version}, got {expected_version}). Refresh before regenerating."
        )

    new_subject = new_email_data["subject"].strip()[:512]
    new_body = new_email_data["email_body"].strip()
    qc_dump = new_email_data["quality_check"]
    if isinstance(qc_dump, QualityCheckResult):
        qc_dump = qc_dump.model_dump()

    target.subject = new_subject
    target.body = new_body
    # Tweaks #3 & #4: single-email regenerate sets original_* to the newly generated text and clears may_be_outdated
    target.original_subject = new_subject
    target.original_body = new_body
    target.personalization_angle = new_email_data.get("personalization_angle")
    target.selected_service = new_email_data.get("selected_service")
    target.factual_trigger = new_email_data.get("factual_trigger")
    target.proof_point = new_email_data.get("proof_point")
    target.why_proof_applies = new_email_data.get("why_proof_applies")
    target.quality_check = qc_dump
    target.may_be_outdated = False
    target.draft_status = "draft"
    target.version += 1
    target.updated_at = utcnow()

    if target.step_number == 1:
        for sibling in sequence.emails:
            if sibling.step_number > 1:
                sibling.may_be_outdated = True

    sequence.updated_at = utcnow()
    db.commit()
    return get_sequence(db, sequence_id)  # type: ignore[return-value]
