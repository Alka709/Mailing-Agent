"""Lead Discovery orchestration service."""

from sqlalchemy.orm import Session

from app.repositories import lead_repository
from app.schemas import (
    CompanyResponse,
    LeadDiscoveryRequest,
    LeadDiscoveryResponse,
    SearchSummaryResponse,
)
from app.services.apollo_client import ApolloClient
from app.services.data_processor import (
    enrich_companies,
    filter_and_process_organizations,
    should_exclude_educational,
)


def run_lead_discovery(
    db: Session,
    filters: LeadDiscoveryRequest,
    apollo_client: ApolloClient,
) -> LeadDiscoveryResponse:
    """Execute lead discovery: query Apollo, clean/deduplicate, persist to DB, return summary."""
    filters_payload = filters.model_dump()

    try:
        apollo_result = apollo_client.search_companies(filters)
    except Exception:
        lead_repository.save_failed_search(db, filters_payload=filters_payload, status="failed")
        raise

    raw_count = len(apollo_result.organizations)
    exclude_educational = should_exclude_educational(filters.industry)
    cleaned_companies, filtered_out_count = filter_and_process_organizations(
        apollo_result.organizations,
        exclude_educational=exclude_educational,
    )

    domains_to_enrich = [company.domain for company in cleaned_companies if company.domain]
    if domains_to_enrich:
        enriched_by_domain = apollo_client.enrich_organizations_by_domains(domains_to_enrich)
        cleaned_companies = enrich_companies(cleaned_companies, enriched_by_domain)

    status = "completed" if cleaned_companies else "empty"

    search_record, persisted_companies = lead_repository.save_discovery_run(
        db=db,
        filters_payload=filters_payload,
        cleaned_companies=cleaned_companies,
        status=status,
    )

    summary = SearchSummaryResponse(
        search_id=search_record.id,
        filters=search_record.filters,
        result_count=search_record.result_count,
        status=search_record.status,
        created_at=search_record.created_at,
        fetched_raw_count=raw_count,
        filtered_out_count=filtered_out_count,
        deduplicated_count=len(cleaned_companies),
        pages_fetched=apollo_result.pages_fetched,
    )

    return LeadDiscoveryResponse(
        search=summary,
        companies=[CompanyResponse.model_validate(company) for company in persisted_companies],
    )
