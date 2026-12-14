"""API integration tests using SQLite in-memory database and mocked Apollo transport."""

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import create_app
from app.routers.discovery import get_apollo_client
from app.services.apollo_client import ApolloClient


def _build_test_client(
    apollo_orgs: list[dict],
    enriched_orgs: list[dict] | None = None,
    enrich_status_code: int = 200,
) -> TestClient:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db: Session = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/organizations/bulk_enrich"):
            if enrich_status_code != 200:
                return httpx.Response(enrich_status_code, json={"error": "Not authorized"})
            return httpx.Response(200, json={"organizations": enriched_orgs or []})

        return httpx.Response(
            200,
            json={
                "organizations": apollo_orgs,
                "pagination": {"page": 1, "total_pages": 1, "total_entries": len(apollo_orgs)},
            },
        )

    mock_http_client = httpx.Client(transport=httpx.MockTransport(handler))

    def override_apollo_client() -> ApolloClient:
        return ApolloClient(api_key="mock-key", http_client=mock_http_client)

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_apollo_client] = override_apollo_client
    return TestClient(app)


def test_discovery_search_persists_and_deduplicates() -> None:
    client = _build_test_client(
        [
            {
                "id": "apollo-1",
                "name": "  Acme  Analytics ",
                "website_url": "https://www.acmeanalytics.com",
                "industry": "Software",
                "city": "San Francisco",
                "country": "United States",
                "estimated_num_employees": 75,
            },
            {
                "id": "apollo-2",
                "name": "Acme Analytics Duplicate Domain",
                "website_url": "http://acmeanalytics.com/home",
                "industry": "Software",
            },
        ]
    )

    response = client.post(
        "/api/discovery/search",
        json={
            "industry": "Software",
            "geography": "United States",
            "employee_min": 10,
            "employee_max": 200,
            "company_keywords": "analytics",
            "max_results": 5,
        },
    )
    assert response.status_code == 200
    body = response.json()

    assert body["search"]["status"] == "completed"
    assert body["search"]["fetched_raw_count"] == 2
    assert body["search"]["deduplicated_count"] == 1
    assert body["search"]["result_count"] == 1
    assert len(body["companies"]) == 1
    assert body["companies"][0]["company_name"] == "Acme Analytics"
    assert body["companies"][0]["domain"] == "acmeanalytics.com"

    companies_resp = client.get("/api/discovery/companies")
    assert companies_resp.status_code == 200
    assert len(companies_resp.json()) == 1

    searches_resp = client.get("/api/discovery/searches")
    assert searches_resp.status_code == 200
    assert len(searches_resp.json()) == 1


def test_discovery_search_validates_required_fields() -> None:
    client = _build_test_client([])
    response = client.post(
        "/api/discovery/search",
        json={"industry": "   ", "geography": "United States"},
    )
    assert response.status_code == 422

    bad_range = client.post(
        "/api/discovery/search",
        json={
            "industry": "Software",
            "geography": "United States",
            "employee_min": 500,
            "employee_max": 50,
        },
    )
    assert bad_range.status_code == 422


def test_discovery_search_hydrates_from_bulk_enrich_and_handles_403() -> None:
    search_payload = [
        {
            "id": "apollo-10",
            "name": "Hydrated Corp",
            "website_url": "https://hydrated.io",
            "primary_domain": "hydrated.io",
        }
    ]
    enriched_payload = [
        {
            "id": "apollo-10",
            "name": "Hydrated Corp",
            "primary_domain": "hydrated.io",
            "industry": "Information Technology",
            "city": "New York",
            "country": "United States",
            "estimated_num_employees": 85,
        }
    ]

    hydrated_client = _build_test_client(search_payload, enriched_orgs=enriched_payload)
    res = hydrated_client.post(
        "/api/discovery/search",
        json={"industry": "IT", "geography": "United States", "max_results": 5},
    )
    assert res.status_code == 200
    company = res.json()["companies"][0]
    assert company["industry"] == "Information Technology"
    assert company["city"] == "New York"
    assert company["country"] == "United States"
    assert company["employee_count"] == 85

    fallback_client = _build_test_client(search_payload, enrich_status_code=403)
    res_fallback = fallback_client.post(
        "/api/discovery/search",
        json={"industry": "IT", "geography": "United States", "max_results": 5},
    )
    assert res_fallback.status_code == 200
    fallback_company = res_fallback.json()["companies"][0]
    assert fallback_company["company_name"] == "Hydrated Corp"
    assert fallback_company["industry"] is None


def test_discovery_search_filters_stub_and_educational_records() -> None:
    client = _build_test_client(
        [
            {"id": "valid-1", "name": "Weekday AI", "primary_domain": "weekday.works", "sic_codes": ["7372"]},
            {"id": "stub-1", "name": "AI Evolution"},
            {"id": "edu-1", "name": "freeCodeCamp", "primary_domain": "freecodecamp.org", "sic_codes": ["8299"]},
        ]
    )
    res = client.post(
        "/api/discovery/search",
        json={"industry": "Computer Software", "geography": "United States", "max_results": 10},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["search"]["fetched_raw_count"] == 3
    assert body["search"]["filtered_out_count"] == 2
    assert body["search"]["result_count"] == 1
    assert [c["company_name"] for c in body["companies"]] == ["Weekday AI"]
