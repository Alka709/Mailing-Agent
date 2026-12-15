"""Pydantic schemas for the Research Agent API."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ResearchSubmitRequest(BaseModel):
    """Batch website submission payload for independent company research."""

    websites: list[str] = Field(..., min_length=1, max_length=25)

    @field_validator("websites")
    @classmethod
    def ensure_non_empty_list(cls, values: list[str]) -> list[str]:
        """Trim entries and reject submissions containing only blank lines."""
        cleaned = [item.strip() for item in values if item and item.strip()]
        if not cleaned:
            raise ValueError("Provide at least one non-empty website URL.")
        return cleaned


class ResearchTargetResponse(BaseModel):
    """Serialized research_targets record."""

    id: UUID
    company_id: Optional[UUID] = None
    company_name: Optional[str] = None
    website: str
    normalized_domain: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ResearchJobResponse(BaseModel):
    """Status snapshot for a single company's research job."""

    id: UUID
    target_id: UUID
    status: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    created_at: datetime
    company_name: Optional[str] = None
    website: str
    normalized_domain: str
    company_id: Optional[UUID] = None
    research_id: Optional[UUID] = None


class ResearchBatchSubmitResponse(BaseModel):
    """Response returned immediately when research jobs are queued."""

    jobs: list[ResearchJobResponse]
    skipped_duplicates: list[str] = Field(default_factory=list)


class ResearchSourceResponse(BaseModel):
    """Supporting source citation persisted in research_sources."""

    id: UUID
    source_url: str
    source_title: Optional[str] = None
    source_type: str
    retrieved_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CompanyResearchSummaryResponse(BaseModel):
    """Compact research history item."""

    id: UUID
    target_id: UUID
    job_id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    company_name: Optional[str] = None
    website: str
    normalized_domain: str
    company_overview: Optional[str] = None
    research_date: datetime


class CompanyResearchDetailResponse(BaseModel):
    """Full structured company research report with supporting sources."""

    id: UUID
    target_id: UUID
    job_id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    company_name: Optional[str] = None
    website: str
    normalized_domain: str
    company_overview: Optional[str] = None
    business_activities: Optional[str] = None
    products_services: Optional[str] = None
    industries_served: Optional[str] = None
    geographic_markets: Optional[str] = None
    projects_and_developments: Optional[str] = None
    key_clients_partnerships: Optional[str] = None
    business_challenges: Optional[str] = None
    potential_opportunities: Optional[str] = None
    outreach_findings: Optional[str] = None
    research_date: datetime
    sources: list[ResearchSourceResponse] = Field(default_factory=list)
