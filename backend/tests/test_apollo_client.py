"""Unit tests for the ApolloClient pagination and error handling."""

import httpx
import pytest

from app.schemas import LeadDiscoveryRequest
from app.services.apollo_client import (
    ApolloAPIError,
    ApolloClient,
    ApolloRateLimitError,
    build_apollo_search_payload,
    resolve_industry_filters,
)


def test_build_apollo_search_payload() -> None:
    filters = LeadDiscoveryRequest(
        industry="Computer Software",
        geography="United States, Canada",
        employee_min=11,
        employee_max=200,
        company_keywords="saas, analytics",
        max_results=50,
    )
    payload = build_apollo_search_payload(filters, page=1, per_page=150)

    assert payload["per_page"] == 100
    assert payload["page"] == 1
    assert payload["organization_locations"] == ["United States", "Canada"]
    assert payload["organization_num_employees_ranges"] == ["11,200"]
    assert payload["organization_industries"] == ["computer software"]
    assert payload["q_organization_keyword_tags"] == ["saas", "analytics"]


def test_resolve_industry_filters_aliases_and_fallback() -> None:
    industries, keywords = resolve_industry_filters(["FinTech", "Custom Niche"])
    assert industries == ["financial services", "computer software"]
    assert keywords == ["fintech", "Custom Niche"]


def test_apollo_client_pagination_respects_max_results() -> None:
    seen_requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.headers.get("x-api-key"), request.url.path))
        page_idx = len(seen_requests)
        if page_idx == 1:
            orgs = [{"id": f"id-{i}", "name": f"Co {i}"} for i in range(100)]
            return httpx.Response(
                200,
                json={"organizations": orgs, "pagination": {"page": 1, "total_pages": 5}},
            )
        orgs = [{"id": f"id-2-{i}", "name": f"Co 2-{i}"} for i in range(25)]
        return httpx.Response(
            200,
            json={"organizations": orgs, "pagination": {"page": 2, "total_pages": 5}},
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        client = ApolloClient(api_key="test-key", http_client=http_client)
        result = client.search_companies(
            LeadDiscoveryRequest(industry="Software", geography="United States", max_results=120)
        )

    assert len(result.organizations) == 120
    assert result.pages_fetched == 2
    assert seen_requests[0][0] == "test-key"
    assert seen_requests[0][1].endswith("/mixed_companies/search")


def test_apollo_client_handles_empty_and_error_responses() -> None:
    def empty_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"organizations": [], "pagination": {"page": 1, "total_pages": 0}})

    with httpx.Client(transport=httpx.MockTransport(empty_handler)) as http_client:
        client = ApolloClient(api_key="test-key", http_client=http_client)
        result = client.search_companies(
            LeadDiscoveryRequest(industry="Software", geography="Mars", max_results=10)
        )
    assert result.organizations == []
    assert result.pages_fetched == 1

    def rate_limit_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "60"}, json={"error": "Rate limit"})

    with httpx.Client(transport=httpx.MockTransport(rate_limit_handler)) as http_client:
        client = ApolloClient(api_key="test-key", max_rate_limit_retries=0, http_client=http_client)
        with pytest.raises(ApolloRateLimitError):
            client.search_companies(
                LeadDiscoveryRequest(industry="Software", geography="US", max_results=5)
            )

    def auth_error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "Invalid API key"})

    with httpx.Client(transport=httpx.MockTransport(auth_error_handler)) as http_client:
        client = ApolloClient(api_key="bad-key", http_client=http_client)
        with pytest.raises(ApolloAPIError) as exc_info:
            client.search_companies(
                LeadDiscoveryRequest(industry="Software", geography="US", max_results=5)
            )
        assert exc_info.value.status_code == 401


def test_apollo_client_bulk_enrich_batches_and_falls_back_on_403() -> None:
    batch_sizes: list[int] = []

    def enrich_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/organizations/bulk_enrich")
        import json

        body = json.loads(request.content.decode("utf-8"))
        domains = body["domains"]
        batch_sizes.append(len(domains))
        return httpx.Response(
            200,
            json={
                "organizations": [
                    {
                        "id": f"id-{d}",
                        "name": d,
                        "primary_domain": d,
                        "industry": "Software",
                        "city": "San Francisco",
                        "country": "United States",
                        "estimated_num_employees": 50,
                    }
                    for d in domains
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(enrich_handler)) as http_client:
        client = ApolloClient(api_key="test-key", http_client=http_client)
        domains = [f"company{i}.com" for i in range(12)] + ["company0.com"]
        enriched = client.enrich_organizations_by_domains(domains)

    assert batch_sizes == [10, 2]
    assert len(enriched) == 12
    assert enriched["company0.com"]["industry"] == "Software"

    def forbidden_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "API_INACCESSIBLE"})

    with httpx.Client(transport=httpx.MockTransport(forbidden_handler)) as http_client:
        client = ApolloClient(api_key="restricted-key", http_client=http_client)
        enriched_restricted = client.enrich_organizations_by_domains(["example.com"])

    assert enriched_restricted == {}
