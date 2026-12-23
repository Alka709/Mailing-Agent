"""FastAPI endpoints for the Sales Signals module."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.sales_signals import service as signals_service
from app.sales_signals.crustdata_client import (
    CrustdataAPIError,
    CrustdataClient,
    CrustdataConfigurationError,
)
from app.sales_signals.schemas import (
    AutocompleteRequest,
    AutocompleteResponse,
    ContactRevealQuoteRequest,
    ContactRevealQuoteResponse,
    ContactRevealRequest,
    ContactRevealResponse,
    SalesSignalSearchRequest,
    SalesSignalSearchResponse,
    SavedSignalSearchSummary,
)

router = APIRouter(prefix="/api/sales-signals", tags=["Sales Signals"])


def get_crustdata_client(
    settings: Settings = Depends(get_settings),
) -> CrustdataClient:
    """Construct Crustdata API client using CRUSTDATA_API_KEY from backend settings."""
    try:
        return CrustdataClient(
            api_key=settings.crustdata_api_key or "",
            base_url=settings.crustdata_base_url,
            api_version=settings.crustdata_api_version,
            timeout_seconds=settings.crustdata_timeout_seconds,
        )
    except CrustdataConfigurationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/autocomplete", response_model=AutocompleteResponse)
def autocomplete_signal_filters(
    payload: AutocompleteRequest,
    db: Session = Depends(get_db),
    client: CrustdataClient = Depends(get_crustdata_client),
) -> AutocompleteResponse:
    """Lookup geography or industry autocomplete values from Crustdata (cached)."""
    try:
        return signals_service.autocomplete_field(db=db, request=payload, client=client)
    except CrustdataAPIError as exc:
        status_code = exc.status_code if exc.status_code in (400, 401, 402, 403, 404, 429) else 502
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc


@router.post("/search", response_model=SalesSignalSearchResponse)
def run_sales_signals(
    payload: SalesSignalSearchRequest,
    db: Session = Depends(get_db),
    client: CrustdataClient = Depends(get_crustdata_client),
) -> SalesSignalSearchResponse:
    """Filter companies cheaply, enrich top candidates in stages, score, and save search."""
    try:
        return signals_service.run_sales_signal_search(db=db, request=payload, client=client)
    except CrustdataAPIError as exc:
        status_code = exc.status_code if exc.status_code in (400, 401, 402, 403, 404, 429) else 502
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc


@router.get("/searches", response_model=list[SavedSignalSearchSummary])
def list_sales_signal_searches(
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[SavedSignalSearchSummary]:
    """List previously saved Sales Signals searches."""
    return signals_service.list_saved_searches(db=db, limit=limit)


@router.get("/searches/{search_id}", response_model=SalesSignalSearchResponse)
def get_sales_signal_search(
    search_id: UUID,
    db: Session = Depends(get_db),
) -> SalesSignalSearchResponse:
    """Retrieve a saved Sales Signals search and all ranked prospects."""
    try:
        return signals_service.get_saved_search_detail(db=db, search_id=search_id)
    except signals_service.SalesSignalSearchNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/searches/{search_id}/export")
def export_sales_signal_search_csv(
    search_id: UUID,
    db: Session = Depends(get_db),
) -> Response:
    """Download a saved Sales Signals run as a CSV file."""
    try:
        csv_content, filename = signals_service.build_search_csv(db=db, search_id=search_id)
    except signals_service.SalesSignalSearchNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/contacts/reveal-quote", response_model=ContactRevealQuoteResponse)
def quote_contact_email_reveal(
    payload: ContactRevealQuoteRequest,
    db: Session = Depends(get_db),
    client: CrustdataClient = Depends(get_crustdata_client),
) -> ContactRevealQuoteResponse:
    """Return exact cached vs uncached credit estimate before revealing emails."""
    try:
        return signals_service.quote_contact_reveal(db=db, request=payload, client=client)
    except signals_service.SalesSignalProspectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CrustdataAPIError as exc:
        status_code = exc.status_code if exc.status_code in (400, 401, 402, 403, 429) else 502
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc


@router.post("/contacts/reveal", response_model=ContactRevealResponse)
def confirm_contact_email_reveal(
    payload: ContactRevealRequest,
    db: Session = Depends(get_db),
    client: CrustdataClient = Depends(get_crustdata_client),
) -> ContactRevealResponse:
    """Reveal business emails only when confirm=true, reusing cached lookups at 0 credit cost."""
    try:
        return signals_service.confirm_contact_reveal(db=db, request=payload, client=client)
    except signals_service.ContactRevealConfirmationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except signals_service.SalesSignalProspectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CrustdataAPIError as exc:
        status_code = exc.status_code if exc.status_code in (400, 401, 402, 403, 429) else 502
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
