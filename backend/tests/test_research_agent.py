"""Unit and integration tests for the Research Agent module."""

import json
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.database import Base, get_db
from app.main import create_app
from app.models import Company
from app.research import models as research_models  # noqa: F401
from app.research.clients.firecrawl_client import FirecrawlAPIError, FirecrawlClient
from app.research.clients.llm_client import LLMConfigurationError, ResearchLLMClient
from app.research.clients.tavily_client import TavilyClient
from app.research.router import get_background_launcher
from app.research.service import execute_single_research_job, submit_research_batch
from app.research.url_utils import (
    InvalidWebsiteURLError,
    deduplicate_target_urls,
    validate_and_normalize_url,
)


def test_url_validation_ssrf_and_deduplication(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.research.url_utils.resolve_host_ips",
        lambda host, port: ["93.184.216.34"],
    )

    unique, duplicates = deduplicate_target_urls(
        [
            "https://www.Stripe.com/",
            "https://stripe.com/about",
            "http://vercel.com/pricing",
        ]
    )
    assert [t.normalized_domain for t in unique] == ["stripe.com", "vercel.com"]
    assert unique[0].website == "https://www.stripe.com"
    assert duplicates == ["stripe.com"]

    for unsafe in [
        "ftp://stripe.com",
        "http://localhost:8000",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data",
        "https://service.internal",
        "not-a-url",
    ]:
        with pytest.raises(InvalidWebsiteURLError):
            validate_and_normalize_url(unsafe, resolve_dns=False)

    monkeypatch.setattr(
        "app.research.url_utils.resolve_host_ips",
        lambda host, port: ["10.0.0.5"],
    )
    with pytest.raises(InvalidWebsiteURLError):
        validate_and_normalize_url("https://rebind.example.com", resolve_dns=True)


def test_firecrawl_and_tavily_clients() -> None:
    poll_count = 0

    def fc_handler(request: httpx.Request) -> httpx.Response:
        nonlocal poll_count
        if request.url.path.endswith("/crawl"):
            return httpx.Response(200, json={"success": True, "id": "fc-job-1"})
        if request.url.path.endswith("/crawl/fc-job-1"):
            poll_count += 1
            if poll_count == 1:
                return httpx.Response(200, json={"status": "scraping"})
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "data": [
                        {
                            "markdown": "# Acme Cloud\nEnterprise cloud automation.",
                            "metadata": {
                                "sourceURL": "https://acme.io",
                                "ogSiteName": "Acme Cloud",
                                "title": "Acme Cloud | Home",
                            },
                        }
                    ],
                },
            )
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(fc_handler)) as fc_http:
        fc = FirecrawlClient(api_key="fc-key", poll_interval_seconds=0.0, http_client=fc_http)
        fc_res = fc.crawl_website("https://acme.io")

    assert fc_res.company_name_hint == "Acme Cloud"
    assert len(fc_res.pages) == 1
    assert fc_res.pages[0].url == "https://acme.io"

    def tv_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://news.example.com/acme-series-b",
                        "title": "Acme Cloud raises Series B",
                        "content": "Acme Cloud expanded into Europe.",
                        "score": 0.92,
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(tv_handler)) as tv_http:
        tv = TavilyClient(api_key="tv-key", http_client=tv_http)
        tv_res = tv.search_company("acme.io", "Acme Cloud")

    assert len(tv_res) == 1
    assert tv_res[0].title == "Acme Cloud raises Series B"


def test_switchable_llm_client_openai_and_gemini() -> None:
    sample_json = {
        "company_name": "Acme Cloud",
        "company_overview": "[Verified] Cloud automation vendor [Source: https://acme.io].",
        "business_activities": "[Verified] Builds cloud workflow tools.",
        "products_services": "[Verified] Workflow engine.",
        "industries_served": "[Verified] SaaS, FinTech.",
        "geographic_markets": "[Verified] United States.",
        "projects_and_developments": "[Verified] Launched v2 platform.",
        "key_clients_partnerships": "No verified clients or partnerships found in the retrieved sources.",
        "business_challenges": "[Inference] Scaling enterprise onboarding.",
        "potential_opportunities": "[Inference] Outbound automation partnership.",
        "outreach_findings": "[Verified] Recent European expansion [Source: https://news.example.com/acme].",
    }

    def openai_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.openai.com"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(sample_json)}}]},
        )

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers.get("x-goog-api-key") == "gem-key"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(sample_json)}]}}
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(openai_handler)) as oa_http:
        oa_client = ResearchLLMClient(
            provider="openai",
            openai_api_key="oa-key",
            http_client=oa_http,
        )
        oa_out = oa_client.analyze_company("https://acme.io", "acme.io", "Acme", [], [])
        assert oa_out.company_name == "Acme Cloud"

    with httpx.Client(transport=httpx.MockTransport(gemini_handler)) as gm_http:
        gm_client = ResearchLLMClient(
            provider="gemini",
            gemini_api_key="gem-key",
            http_client=gm_http,
        )
        gm_out = gm_client.analyze_company("https://acme.io", "acme.io", "Acme", [], [])
        assert gm_out.company_name == "Acme Cloud"

    with pytest.raises(LLMConfigurationError):
        ResearchLLMClient(provider="gemini", gemini_api_key="")


def test_isolated_multi_company_jobs_and_lead_company_link(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.research.url_utils.resolve_host_ips",
        lambda host, port: ["93.184.216.34"],
    )

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    # Seed an existing Lead Discovery company for stripe.com
    with TestingSessionLocal() as db:
        lead = Company(
            apollo_id="apollo-stripe-1",
            company_name="Stripe",
            website="https://stripe.com",
            domain="stripe.com",
        )
        db.add(lead)
        db.commit()
        lead_id = lead.id

        jobs, skipped = submit_research_batch(
            db,
            ["https://stripe.com", "https://www.stripe.com/docs", "https://broken.example.com"],
        )

    assert len(jobs) == 2
    assert skipped == ["stripe.com"]
    assert jobs[0].company_id == lead_id
    assert jobs[1].company_id is None

    def fc_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/crawl"):
            body = json.loads(request.content.decode("utf-8"))
            if "broken.example.com" in body["url"]:
                return httpx.Response(500, text="Crawl failed")
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "markdown": "# Stripe\nPayments infrastructure for the internet.",
                            "metadata": {"sourceURL": "https://stripe.com", "ogSiteName": "Stripe"},
                        }
                    ]
                },
            )
        return httpx.Response(404)

    def tv_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://stripe.com/newsroom",
                        "title": "Stripe Newsroom",
                        "content": "Stripe processes global payments.",
                        "score": 0.95,
                    }
                ]
            },
        )

    def llm_handler(request: httpx.Request) -> httpx.Response:
        report = {
            "company_name": "Stripe",
            "company_overview": "[Verified] Payments infrastructure [Source: https://stripe.com].",
            "business_activities": "[Verified] Payment processing.",
            "products_services": "[Verified] Payments API.",
            "industries_served": "[Verified] Internet businesses.",
            "geographic_markets": "[Verified] Global.",
            "projects_and_developments": "[Verified] Expanding enterprise billing.",
            "key_clients_partnerships": "No verified clients or partnerships found in the retrieved sources.",
            "business_challenges": "[Inference] Enterprise payment compliance complexity.",
            "potential_opportunities": "[Inference] Partner workflow integration.",
            "outreach_findings": "[Verified] Active enterprise product expansion [Source: https://stripe.com/newsroom].",
        }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(report)}]}}]},
        )

    settings = Settings(
        llm_provider="gemini",
        gemini_api_key="gem-key",
        firecrawl_api_key="fc-key",
        tavily_api_key="tv-key",
    )

    with (
        httpx.Client(transport=httpx.MockTransport(fc_handler)) as fc_http,
        httpx.Client(transport=httpx.MockTransport(tv_handler)) as tv_http,
        httpx.Client(transport=httpx.MockTransport(llm_handler)) as llm_http,
    ):
        fc = FirecrawlClient(api_key="fc-key", max_retries=0, http_client=fc_http)
        tv = TavilyClient(api_key="tv-key", max_retries=0, http_client=tv_http)
        llm = ResearchLLMClient(provider="gemini", gemini_api_key="gem-key", http_client=llm_http)

        # Execute both jobs independently: second job fails without stopping the first!
        execute_single_research_job(jobs[0].id, TestingSessionLocal, settings, fc, tv, llm)
        execute_single_research_job(jobs[1].id, TestingSessionLocal, settings, fc, tv, llm)

    def override_get_db():
        db: Session = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_background_launcher] = lambda: (lambda ids, sf, st: None)

    client = TestClient(app)
    jobs_resp = client.get("/api/research/jobs")
    assert jobs_resp.status_code == 200
    fetched_jobs = {j["normalized_domain"]: j for j in jobs_resp.json()}

    assert fetched_jobs["stripe.com"]["status"] == "Completed"
    assert fetched_jobs["stripe.com"]["research_id"] is not None
    assert fetched_jobs["broken.example.com"]["status"] == "Failed"
    assert fetched_jobs["broken.example.com"]["error_message"]

    reports_resp = client.get("/api/research/reports")
    assert reports_resp.status_code == 200
    assert len(reports_resp.json()) == 1
    report_id = reports_resp.json()[0]["id"]

    detail_resp = client.get(f"/api/research/reports/{report_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["company_name"] == "Stripe"
    assert detail["company_id"] == str(lead_id)
    assert len(detail["sources"]) == 2
    assert {s["source_type"] for s in detail["sources"]} == {"Firecrawl", "Tavily"}
