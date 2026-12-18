"""Pydantic schemas for the Email Generation Agent API."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EmailGenerationRequest(BaseModel):
    """Request payload to generate a personalized cold email for a researched company."""

    research_id: UUID
    recipient_first_name: Optional[str] = Field(default=None, max_length=100)
    recipient_job_title: Optional[str] = Field(default=None, max_length=150)
    regeneration_note: Optional[str] = Field(default=None, max_length=300)
    campaign_focus: Optional[str] = Field(default=None, max_length=500)

    @field_validator("recipient_first_name", "recipient_job_title", "regeneration_note", "campaign_focus")
    @classmethod
    def strip_optional_fields(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class QualityCheckResult(BaseModel):
    """Validation summary run on the generated cold email."""

    passed: bool
    word_count: int = 0
    has_sender_details: bool = False
    has_unsubscribe_line: bool = False
    no_30min_call_offer: bool = True
    no_ai_tells: bool = True
    issues: list[str] = Field(default_factory=list)


class EmailGenerationResponse(BaseModel):
    """Structured cold email generation result returned to the frontend."""

    skip: bool
    reason: Optional[str] = None
    research_id: UUID
    company_name: str
    campaign_focus: Optional[str] = None
    prospect_business_model: Optional[str] = None
    factual_trigger: Optional[str] = None
    inferred_problem: Optional[str] = None
    why_proof_applies: Optional[str] = None
    subject: Optional[str] = None
    email_body: Optional[str] = None
    personalization_hook: Optional[str] = None
    selected_service: Optional[str] = None
    proof_point: Optional[str] = None
    quality_check: QualityCheckResult
    references_used: list[str] = Field(default_factory=list)


class EmailDraftCreateRequest(BaseModel):
    """Payload to save a generated or edited cold email draft to PostgreSQL."""

    research_id: UUID
    company_name: str = Field(..., min_length=1, max_length=255)
    recipient_first_name: Optional[str] = Field(default=None, max_length=100)
    recipient_job_title: Optional[str] = Field(default=None, max_length=150)
    campaign_focus: Optional[str] = Field(default=None, max_length=500)
    subject: str = Field(..., min_length=1, max_length=512)
    email_body: str = Field(..., min_length=1)
    personalization_hook: Optional[str] = None
    selected_service: Optional[str] = Field(default=None, max_length=512)
    proof_point: Optional[str] = None
    quality_check: Optional[QualityCheckResult] = None

    @field_validator("company_name", "subject", "email_body")
    @classmethod
    def ensure_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("recipient_first_name", "recipient_job_title", "campaign_focus")
    @classmethod
    def strip_optional_recipient(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class EmailDraftUpdateRequest(BaseModel):
    """Payload to update an existing saved email draft."""

    subject: str = Field(..., min_length=1, max_length=512)
    email_body: str = Field(..., min_length=1)
    recipient_first_name: Optional[str] = Field(default=None, max_length=100)
    recipient_job_title: Optional[str] = Field(default=None, max_length=150)

    @field_validator("subject", "email_body")
    @classmethod
    def ensure_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("recipient_first_name", "recipient_job_title")
    @classmethod
    def strip_optional_recipient(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class EmailDraftResponse(BaseModel):
    """Serialized saved email draft record."""

    id: UUID
    research_id: UUID
    company_name: str
    recipient_first_name: Optional[str] = None
    recipient_job_title: Optional[str] = None
    campaign_focus: Optional[str] = None
    subject: str
    email_body: str
    personalization_hook: Optional[str] = None
    selected_service: Optional[str] = None
    proof_point: Optional[str] = None
    quality_check: Optional[QualityCheckResult] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SequenceAnglePlanItem(BaseModel):
    """Planned angle for one step in a multi-step sequence."""

    step_number: int = Field(..., ge=1, le=5)
    email_type: str
    angle: str
    source_fact_or_capability: str


class SequenceEmailResponse(BaseModel):
    """Validated single step within a generated or persisted sequence."""

    id: Optional[UUID] = None
    step_number: int
    email_type: str
    subject: str
    email_body: str
    suggested_send_day_min: int
    suggested_send_day_max: int
    personalization_angle: Optional[str] = None
    selected_service: Optional[str] = None
    factual_trigger: Optional[str] = None
    proof_point: Optional[str] = None
    why_proof_applies: Optional[str] = None
    quality_issues: list[str] = Field(default_factory=list)
    quality_check: Optional[QualityCheckResult] = None
    draft_status: str = "draft"
    may_be_outdated: bool = False
    version: int = 1
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class SequenceGenerationRequest(BaseModel):
    """Request payload to generate a 3-5 email sequence for a researched company."""

    research_id: UUID
    recipient_first_name: Optional[str] = Field(default=None, max_length=100)
    recipient_job_title: Optional[str] = Field(default=None, max_length=150)
    campaign_focus: Optional[str] = Field(default=None, max_length=500)
    regeneration_note: Optional[str] = Field(default=None, max_length=300)

    @field_validator("recipient_first_name", "recipient_job_title", "campaign_focus", "regeneration_note")
    @classmethod
    def strip_optional_fields(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class EmailSequenceResponse(BaseModel):
    """Structured multi-step sequence result (or skip decision) returned to the frontend."""

    skip: bool
    reason: Optional[str] = None
    company_name: str
    sequence_id: Optional[UUID] = None
    research_id: UUID
    campaign_focus: Optional[str] = None
    status: Optional[str] = None
    prompt_version: Optional[str] = None
    angle_plan: list[SequenceAnglePlanItem] = Field(default_factory=list)
    emails: list[SequenceEmailResponse] = Field(default_factory=list)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class SequenceEmailUpdateRequest(BaseModel):
    """Payload to save edits to a single sequence email with optimistic concurrency."""

    subject: str = Field(..., min_length=1, max_length=512)
    email_body: str = Field(..., min_length=1)
    draft_status: Optional[str] = Field(default=None, max_length=32)
    version: int = Field(..., ge=1)

    @field_validator("subject", "email_body")
    @classmethod
    def ensure_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class SequenceEmailRegenerateRequest(BaseModel):
    """Payload to regenerate a single sequence email with optimistic concurrency."""

    version: int = Field(..., ge=1)
    regeneration_note: Optional[str] = Field(default=None, max_length=300)

    @field_validator("regeneration_note")
    @classmethod
    def strip_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None
