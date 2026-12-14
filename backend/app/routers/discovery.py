"""FastAPI endpoints for Lead Discovery."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.repositories import lead_repository
from app.schemas import (
    CompanyResponse,
    DiscoverySearchHistoryItem,
    LeadDiscoveryRequest,
    LeadDiscoveryResponse,
)
from app.services.apollo_client import (
    ApolloAPIError,
    ApolloClient,
    ApolloConfigurationError,
    ApolloRateLimitError,
)
from app.services.discovery_service import run_lead_discovery

router = APIRouter(prefix="/api/discovery", tags=["Lead Discovery"])


def get_apollo_client(settings: Settings = Depends(get_settings)) -> ApolloClient:
    """Dependency constructing an ApolloClient from environment settings."""
    try:
        return ApolloClient(
            api_key=settings.apollo_api_key,
            base_url=settings.apollo_base_url,
            timeout_seconds=settings.apollo_timeout_seconds,
        )
    except ApolloConfigurationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/search", response_model=LeadDiscoveryResponse)
def discover_leads(
    payload: LeadDiscoveryRequest,
    db: Session = Depends(get_db),
    apollo_client: ApolloClient = Depends(get_apollo_client),
) -> LeadDiscoveryResponse:
    """Run a structured company search via Apollo, deduplicate, and save to PostgreSQL."""
    try:
        return run_lead_discovery(db=db, filters=payload, apollo_client=apollo_client)
    except ApolloRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ApolloAPIError as exc:
        status_code = exc.status_code if exc.status_code in (400, 401, 403, 422, 502, 504) else 502
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc


@router.get("/companies", response_model=list[CompanyResponse])
def get_discovered_companies(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[CompanyResponse]:
    """List persisted companies ordered by most recently discovered."""
    companies = lead_repository.list_companies(db=db, limit=limit, offset=offset)
    return [CompanyResponse.model_validate(company) for company in companies]


@router.get("/searches", response_model=list[DiscoverySearchHistoryItem])
def get_discovery_searches(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[DiscoverySearchHistoryItem]:
    """List recent discovery search runs."""
    searches = lead_repository.list_searches(db=db, limit=limit)
    return [DiscoverySearchHistoryItem.model_validate(item) for item in searches]
