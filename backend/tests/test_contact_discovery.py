"""Offline unit and integration tests for Contact Discovery (Hunter.io v2)."""

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import create_app
from app.models import Company
from app.routers.discovery import get_hunter_client
from app.services.contact_processor import (
    build_candidate_from_hunter_entry,
    filter_and_prioritize_candidates,
    normalize_verification_status,
)
from app.services.hunter_client import HunterAPIError, HunterClient, HunterRateLimitError


def test_contact_relevance_filtering_and_verification_preservation() -> None:
    assert normalize_verification_status("valid") == "valid"
    assert normalize_verification_status("accept_all") == "accept_all"
    assert normalize_verification_status("unknown") == "unknown"
    assert normalize_verification_status(None) == "unknown"

    raw_entries = [
        {
            "value": "info@acme.io",
            "type": "generic",
            "confidence": 95,
            "verification": {"status": "valid"},
        },
        {
            "value": "intern@acme.io",
            "type": "personal",
            "first_name": "Sam",
            "last_name": "Intern",
            "position": "Summer Intern",
            "department": "marketing",
            "seniority": "junior",
            "confidence": 80,
            "verification": {"status": "valid"},
        },
        {
            "value": "jane.doe@acme.io",
            "type": "personal",
            "first_name": "Jane",
            "last_name": "Doe",
            "position": "Chief Executive Officer",
            "department": "executive",
            "seniority": "executive",
            "confidence": 97,
            "verification": {"status": "accept_all", "date": "2026-12-01"},
            "sources": [{"uri": "https://acme.io/about", "domain": "acme.io"}],
        },
        {
            "value": "ops@acme.io",
            "type": "personal",
            "first_name": "Alex",
            "last_name": "Rivera",
            "position": "Operations Manager",
            "department": "operations",
            "seniority": "senior",
            "confidence": 90,
            "verification": {"status": "valid"},
        },
        {
            "value": "bounced@acme.io",
            "type": "personal",
            "first_name": "Pat",
            "last_name": "Lee",
            "position": "Procurement Head",
            "department": "operations",
            "seniority": "senior",
            "confidence": 20,
            "verification": {"status": "invalid"},
        },
    ]

    candidates = [
        c for c in (build_candidate_from_hunter_entry(e) for e in raw_entries) if c is not None
    ]
    ranked = filter_and_prioritize_candidates(
        candidates,
        target_job_titles=[],
        departments=[],
        seniorities=[],
        max_contacts=5,
    )

    # Generic info@ and invalid bounced@ and junior intern are excluded
    assert [c.email for c in ranked] == ["jane.doe@acme.io", "ops@acme.io"]
    assert ranked[0].verification_status == "accept_all"
    assert ranked[1].verification_status == "valid"

    # Explicit target_job_titles filter narrows strictly
    targeted = filter_and_prioritize_candidates(
        candidates,
        target_job_titles=["Operations Manager"],
        departments=[],
        seniorities=[],
        max_contacts=5,
    )
    assert [c.email for c in targeted] == ["ops@acme.io"]

    # Alias expansion: "CEO" matches "Chief Executive Officer"
    ceo_targeted = filter_and_prioritize_candidates(
        candidates,
        target_job_titles=["CEO"],
        departments=[],
        seniorities=[],
        max_contacts=5,
    )
    assert [c.email for c in ceo_targeted] == ["jane.doe@acme.io"]


def test_hunter_client_handles_rate_limit_and_auth_error() -> None:
    def rate_limit_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "60"}, json={"error": "Too many requests"})

    with httpx.Client(transport=httpx.MockTransport(rate_limit_handler)) as http_client:
        client = HunterClient(api_key="h-key", max_rate_limit_retries=0, http_client=http_client)
        with pytest.raises(HunterRateLimitError):
            client.domain_search("acme.io")

    def auth_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"errors": [{"details": "Invalid API key"}]})

    with httpx.Client(transport=httpx.MockTransport(auth_handler)) as http_client:
        client = HunterClient(api_key="bad-key", http_client=http_client)
        with pytest.raises(HunterAPIError) as exc_info:
            client.domain_search("acme.io")
        assert exc_info.value.status_code == 401

    seen_limits: list[str] = []

    def plan_limit_handler(request: httpx.Request) -> httpx.Response:
        seen_limits.append(request.url.params.get("limit", ""))
        if int(request.url.params.get("limit", "0")) > 10:
            return httpx.Response(
                400,
                json={"errors": [{"details": "The search results are limited to 10 email addresses on your current plan."}]},
            )
        return httpx.Response(200, json={"data": {"domain": "acme.io", "emails": []}})

    with httpx.Client(transport=httpx.MockTransport(plan_limit_handler)) as http_client:
        client = HunterClient(api_key="free-key", http_client=http_client)
        data = client.domain_search("acme.io", limit=25)
        assert data["domain"] == "acme.io"
        assert seen_limits == ["25", "10"]


def test_contact_discovery_selected_companies_finder_verifier_and_isolation() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        c1 = Company(
            apollo_id="ap-1",
            company_name="Acme Robotics",
            website="https://acmerobotics.io",
            domain="acmerobotics.io",
        )
        c2 = Company(
            apollo_id="ap-2",
            company_name="NoDomain Corp",
            website=None,
            domain=None,
        )
        c3 = Company(
            apollo_id="ap-3",
            company_name="Unselected Co",
            website="https://unselected.io",
            domain="unselected.io",
        )
        db.add_all([c1, c2, c3])
        db.commit()
        c1_id, c2_id, c3_id = c1.id, c2.id, c3.id

    seen_domains: list[str] = []

    def hunter_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-API-KEY") == "mock-hunter-key"
        if request.url.path.endswith("/domain-search"):
            domain = request.url.params.get("domain", "")
            seen_domains.append(domain)
            return httpx.Response(
                200,
                json={
                    "data": {
                        "domain": domain,
                        "emails": [
                            {
                                "value": None,
                                "first_name": "Elena",
                                "last_name": "Vance",
                                "position": "Managing Director",
                                "department": "executive",
                                "seniority": "executive",
                                "sources": [{"uri": "https://acmerobotics.io/team", "domain": domain}],
                            },
                            {
                                "value": "marcus@acmerobotics.io",
                                "type": "personal",
                                "first_name": "Marcus",
                                "last_name": "Cole",
                                "position": "Procurement Head",
                                "department": "operations",
                                "seniority": "senior",
                                "confidence": 88,
                                "verification": {"status": "accept_all"},
                                "sources": [{"uri": "https://acmerobotics.io/contact", "domain": domain}],
                            },
                        ],
                    }
                },
            )
        if request.url.path.endswith("/email-finder"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "email": "elena.vance@acmerobotics.io",
                        "score": 92,
                        "verification": {"status": "unknown"},
                        "sources": [{"uri": "https://acmerobotics.io/leadership", "domain": "acmerobotics.io"}],
                    }
                },
            )
        if request.url.path.endswith("/email-verifier"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "email": "elena.vance@acmerobotics.io",
                        "status": "valid",
                        "score": 96,
                    }
                },
            )
        return httpx.Response(404)

    mock_http = httpx.Client(transport=httpx.MockTransport(hunter_handler))

    def override_get_db():
        db: Session = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_hunter_client] = lambda: HunterClient(
        api_key="mock-hunter-key",
        http_client=mock_http,
    )

    client = TestClient(app)

    # Select c1 (valid domain) and c2 (missing domain); leave c3 unselected
    resp = client.post(
        "/api/discovery/contacts/search",
        json={
            "company_ids": [str(c1_id), str(c2_id)],
            "max_contacts_per_company": 5,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert seen_domains == ["acmerobotics.io"]
    assert body["total_contacts_found"] == 2

    by_id = {item["company_id"]: item for item in body["results"]}
    assert by_id[str(c2_id)]["status"] == "failed"
    assert "no domain" in by_id[str(c2_id)]["error_message"].lower()

    c1_result = by_id[str(c1_id)]
    assert c1_result["status"] == "completed"
    assert len(c1_result["contacts"]) == 2
    emails_map = {c["emails"][0]["email"]: c for c in c1_result["contacts"]}
    assert emails_map["elena.vance@acmerobotics.io"]["emails"][0]["verification_status"] == "valid"
    assert emails_map["marcus@acmerobotics.io"]["emails"][0]["verification_status"] == "accept_all"

    # Re-running the same search must deduplicate rather than creating duplicate contact/email rows
    resp_repeat = client.post(
        "/api/discovery/contacts/search",
        json={"company_ids": [str(c1_id)], "max_contacts_per_company": 5},
    )
    assert resp_repeat.status_code == 200
    assert len(resp_repeat.json()["results"][0]["contacts"]) == 2

    # Select a contact for Email Personalization
    elena_id = emails_map["elena.vance@acmerobotics.io"]["id"]
    sel_resp = client.patch(
        f"/api/discovery/contacts/{elena_id}/selection",
        json={"is_selected": True},
    )
    assert sel_resp.status_code == 200
    assert sel_resp.json()["is_selected"] is True

    # GET /api/discovery/contacts does not include unselected company c3
    list_resp = client.get("/api/discovery/contacts", params=[("company_ids", str(c1_id)), ("company_ids", str(c3_id))])
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1
    assert len(list_resp.json()[0]["contacts"]) == 2


def test_contact_discovery_retries_unfiltered_when_hunter_dept_filter_returns_empty() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        comp = Company(
            apollo_id="ap-shippit",
            company_name="Shippit",
            website="https://shippit.com",
            domain="shippit.com",
        )
        db.add(comp)
        db.commit()
        comp_id = comp.id

    seen_dept_params: list[str | None] = []

    def hunter_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/domain-search"):
            dept = request.url.params.get("department")
            seen_dept_params.append(dept)
            if dept:
                return httpx.Response(200, json={"data": {"domain": "shippit.com", "emails": []}})
            return httpx.Response(
                200,
                json={
                    "data": {
                        "domain": "shippit.com",
                        "emails": [
                            {
                                "value": "jessie@shippit.com",
                                "type": "personal",
                                "first_name": "Jessie",
                                "last_name": "Ellison",
                                "position": "Shipping Manager",
                                "department": "management",
                                "seniority": "senior",
                                "confidence": 90,
                                "verification": {"status": "valid"},
                            }
                        ],
                    }
                },
            )
        return httpx.Response(404)

    mock_http = httpx.Client(transport=httpx.MockTransport(hunter_handler))

    def override_get_db():
        db: Session = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_hunter_client] = lambda: HunterClient(
        api_key="mock-hunter-key",
        http_client=mock_http,
    )

    client = TestClient(app)
    resp = client.post(
        "/api/discovery/contacts/search",
        json={
            "company_ids": [str(comp_id)],
            "departments": ["operations"],
            "max_contacts_per_company": 5,
        },
    )
    assert resp.status_code == 200
    assert seen_dept_params == ["operations", None]
    contacts = resp.json()["results"][0]["contacts"]
    assert len(contacts) == 1
    assert contacts[0]["job_title"] == "Shipping Manager"
