"""Persistence operations for saved Email Generation drafts."""

from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.email_generation.models import EmailDraft, utcnow
from app.email_generation.schemas import EmailDraftCreateRequest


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
