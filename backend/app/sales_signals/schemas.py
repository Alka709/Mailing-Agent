"""Pydantic schemas for the Sales Signals module."""

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

SIGNAL_TYPES: tuple[str, ...] = (
    "hiring",
    "funding",
    "news",
    "social_posts",
    "technology",
    "people",
    "headcount_growth",
)

ALL_HEADCOUNT_RANGES: tuple[str, ...] = (
    "myself only",
    "2-10",
    "11-50",
    "51-200",
    "201-500",
    "501-1000",
    "1001-5000",
    "5001-10000",
    "10001+",
)

DEFAULT_COMPANY_SIZE_RANGES: list[str] = ["51-200", "201-500"]


class AutocompleteRequest(BaseModel):
    """Query Crustdata's company autocomplete endpoint for geography or industry values."""

    field: Literal[
        "locations.country",
        "locations.state",
        "locations.city",
        "basic_info.industries",
    ]
    query: str = Field(default="", max_length=200)
    limit: int = Field(default=15, ge=1, le=100)


class AutocompleteResponse(BaseModel):
    """Normalized autocomplete suggestion strings."""

    field: str
    suggestions: list[str] = Field(default_factory=list)


class SalesSignalSearchRequest(BaseModel):
    """Structured filters for discovering and scoring B2B sales signals."""

    country: str = Field(..., min_length=1, max_length=120)
    state: Optional[str] = Field(default=None, max_length=120)
    city: Optional[str] = Field(default=None, max_length=120)
    industries: list[str] = Field(..., min_length=1)
    employee_count_ranges: list[str] = Field(default_factory=lambda: list(DEFAULT_COMPANY_SIZE_RANGES))
    signal_types: list[str] = Field(default_factory=lambda: list(SIGNAL_TYPES))
    recency_days: Literal[30, 60, 90] = 60
    limit: int = Field(default=10, ge=1, le=25)
    force_refresh: bool = False

    @field_validator("country")
    @classmethod
    def clean_country(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Country is required.")
        return cleaned

    @field_validator("state", "city")
    @classmethod
    def clean_optional_location(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("industries")
    @classmethod
    def clean_industries(cls, values: list[str]) -> list[str]:
        cleaned = [item.strip() for item in values if item and item.strip()]
        if not cleaned:
            raise ValueError("Select at least one industry.")
        return list(dict.fromkeys(cleaned))

    @field_validator("employee_count_ranges")
    @classmethod
    def validate_sizes(cls, values: list[str]) -> list[str]:
        if not values:
            return list(DEFAULT_COMPANY_SIZE_RANGES)
        valid = [val for val in values if val in ALL_HEADCOUNT_RANGES]
        if not valid:
            raise ValueError("Select at least one valid company size range.")
        return list(dict.fromkeys(valid))

    @field_validator("signal_types")
    @classmethod
    def validate_signal_types(cls, values: list[str]) -> list[str]:
        if not values:
            return list(SIGNAL_TYPES)
        valid = [val for val in values if val in SIGNAL_TYPES]
        if not valid:
            raise ValueError("Select at least one valid signal type.")
        return list(dict.fromkeys(valid))


class SignalEvidenceItem(BaseModel):
    """Single dated, sourced signal observation (never invents dates or sources)."""

    signal_type: str
    title: str
    summary: str
    date: str = "no data"
    source: str = "no data"
    source_url: Optional[str] = None
    strength: Literal["strong", "moderate", "weak", "unavailable"] = "moderate"
    within_recency: Optional[bool] = None
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class ScoreBreakdown(BaseModel):
    """Explainable 0-100 score components matching configurable weights."""

    jaarvis_fit: int = 0
    jaarvis_fit_max: int = 25
    signal_strength: int = 0
    signal_strength_max: int = 40
    freshness: int = 0
    freshness_max: int = 20
    independent_signals: int = 0
    independent_signals_max: int = 15
    reasons: list[str] = Field(default_factory=list)


class DecisionMakerContact(BaseModel):
    """Candidate decision-maker for a shortlisted company (emails require explicit confirmation)."""

    crustdata_person_id: Optional[int] = None
    name: str
    title: Optional[str] = None
    profile_url: Optional[str] = None
    start_date: str = "no data"
    email_status: Literal["locked", "revealed", "cached", "no data", "not available on plan"] = "locked"
    business_email: Optional[str] = None
    email_verification_status: Optional[str] = None
    cached: bool = False


class SalesSignalProspectResponse(BaseModel):
    """Ranked prospect returned to the Sales Signals UI."""

    id: UUID
    crustdata_company_id: Optional[int] = None
    company_name: str
    domain: Optional[str] = None
    website: Optional[str] = None
    country: Optional[str] = None
    state: Optional[str] = None
    city: Optional[str] = None
    industry: Optional[str] = None
    employee_count_range: Optional[str] = None
    employee_count: Optional[int] = None
    shortlisted: bool = False
    total_score: int
    score_breakdown: ScoreBreakdown
    why_now: str
    suggested_service_hypothesis: str
    latest_signal_date: str = "no data"
    signal_tags: list[str] = Field(default_factory=list)
    signal_statuses: dict[str, str] = Field(default_factory=dict)
    signals: list[SignalEvidenceItem] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    contacts: list[DecisionMakerContact] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class SavedSignalSearchSummary(BaseModel):
    """Saved Sales Signals search header."""

    id: UUID
    filters: dict[str, Any]
    result_count: int
    shortlist_count: int
    status: str
    credits_used: float = 0.0
    cache_hits: int = 0
    error_message: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SalesSignalSearchResponse(BaseModel):
    """Full Sales Signals run output with saved search summary and ranked prospects."""

    search: SavedSignalSearchSummary
    prospects: list[SalesSignalProspectResponse] = Field(default_factory=list)
    plan_notices: list[str] = Field(default_factory=list)


class ContactRevealQuoteRequest(BaseModel):
    """Preview credit cost before revealing business emails via Crustdata."""

    prospect_id: UUID
    person_ids: list[int] = Field(..., min_length=1)
    verified: bool = True

    @field_validator("person_ids")
    @classmethod
    def dedupe_person_ids(cls, values: list[int]) -> list[int]:
        cleaned = [int(v) for v in values if int(v) > 0]
        if not cleaned:
            raise ValueError("Provide at least one valid crustdata_person_id.")
        return list(dict.fromkeys(cleaned))


class ContactRevealQuoteResponse(BaseModel):
    """Exact credit breakdown shown to user for confirmation before calling /person/contact/enrich."""

    prospect_id: UUID
    company_name: str
    total_contacts: int
    cached_contacts: int
    uncached_contacts: int
    credits_per_uncached_contact: float
    estimated_credits: float
    verified: bool
    pricing_source: str


class ContactRevealRequest(ContactRevealQuoteRequest):
    """Confirmed contact email reveal request."""

    confirm: bool = False


class ContactRevealResponse(BaseModel):
    """Updated prospect contacts after confirmed email reveal (or cache reuse)."""

    prospect: SalesSignalProspectResponse
    credits_used: float = 0.0
    cache_hits: int = 0
    plan_status: Literal["ok", "not available on plan", "no data"] = "ok"
    message: Optional[str] = None
