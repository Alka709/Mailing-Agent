"""Pydantic request and response schemas for the Lead Discovery API."""

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _split_csv(value: Optional[str]) -> list[str]:
    """Split a comma-separated string into trimmed non-empty tokens."""
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


class LeadDiscoveryRequest(BaseModel):
    """Structured filter payload for discovering companies via Apollo."""

    industry: str = Field(..., min_length=1, max_length=255, description="Target industry (required)")
    geography: str = Field(..., min_length=1, max_length=255, description="Target geography/location (required)")
    employee_min: Optional[int] = Field(default=None, ge=1, le=1_000_000, description="Minimum employee count")
    employee_max: Optional[int] = Field(default=None, ge=1, le=1_000_000, description="Maximum employee count")
    company_keywords: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Optional comma-separated company keywords",
    )
    max_results: int = Field(
        default=25,
        ge=1,
        le=500,
        description="Maximum number of companies to retrieve",
    )

    @field_validator("industry", "geography")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        """Ensure required text fields are non-blank after stripping."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("company_keywords")
    @classmethod
    def strip_optional_keywords(cls, value: Optional[str]) -> Optional[str]:
        """Normalize optional keywords string."""
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def validate_employee_range(self) -> "LeadDiscoveryRequest":
        """Ensure employee_min does not exceed employee_max when both are supplied."""
        if self.employee_min is not None and self.employee_max is not None:
            if self.employee_min > self.employee_max:
                raise ValueError("employee_min cannot be greater than employee_max.")
        return self

    def parsed_industries(self) -> list[str]:
        """Return non-empty industry terms."""
        return _split_csv(self.industry)

    def parsed_locations(self) -> list[str]:
        """Return non-empty location terms."""
        return _split_csv(self.geography)

    def parsed_keywords(self) -> list[str]:
        """Return non-empty company keyword terms."""
        return _split_csv(self.company_keywords)

    def employee_range_param(self) -> Optional[str]:
        """Format employee bounds as Apollo's 'min,max' string."""
        if self.employee_min is None and self.employee_max is None:
            return None
        low = self.employee_min if self.employee_min is not None else 1
        high = self.employee_max if self.employee_max is not None else 1_000_000
        return f"{low},{high}"


class CompanyResponse(BaseModel):
    """Serialized company record returned by the API."""

    id: UUID
    apollo_id: str
    company_name: str
    website: Optional[str] = None
    domain: Optional[str] = None
    industry: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    employee_count: Optional[int] = None
    lead_score: Optional[float] = None
    discovered_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SearchSummaryResponse(BaseModel):
    """Summary metadata for an executed lead discovery search."""

    search_id: UUID
    filters: dict[str, Any]
    result_count: int
    status: str
    created_at: datetime
    fetched_raw_count: int
    filtered_out_count: int = 0
    deduplicated_count: int
    pages_fetched: int


class LeadDiscoveryResponse(BaseModel):
    """Combined response containing search summary and discovered companies."""

    search: SearchSummaryResponse
    companies: list[CompanyResponse]


class DiscoverySearchHistoryItem(BaseModel):
    """Historical discovery search record."""

    id: UUID
    filters: dict[str, Any]
    result_count: int
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
