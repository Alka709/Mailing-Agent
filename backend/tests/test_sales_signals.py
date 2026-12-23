"""Unit and FastAPI integration tests for the Sales Signals module (mocked Crustdata responses)."""

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import create_app
from app.sales_signals import models as signal_models  # noqa: F401
from app.sales_signals.crustdata_client import CrustdataClient
from app.sales_signals.router import get_crustdata_client


def _recent_iso(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%d")


def test_sales_signals_staged_pipeline_scoring_caching_reveal_csv_and_403_handling() -> None:
    """Verify staged calls, all 7 signals, weak vs strong hiring, cache reuse, reveal confirmation, CSV, and 403s."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    recent_5 = _recent_iso(5)
    recent_10 = _recent_iso(10)
    recent_12 = _recent_iso(12)
    recent_18 = _recent_iso(18)

    endpoint_calls: list[str] = []
    reveal_calls: list[dict] = []
    simulate_plan_403 = {"enabled": False}

    def crustdata_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer test-crustdata-key"
        assert request.headers["x-api-version"] == "2025-11-01"

        path = request.url.path
        endpoint_calls.append(path)
        body = json.loads(request.content.decode("utf-8")) if request.content else {}

        if path == "/company/search/autocomplete":
            field = body["field"]
            if field == "basic_info.industries":
                return httpx.Response(
                    200,
                    headers={"X-Credits-Used": "0"},
                    json={
                        "suggestions": [
                            {"value": "Transportation, Logistics, Supply Chain and Storage"},
                            {"value": "Truck Transportation"},
                        ]
                    },
                )
            return httpx.Response(
                200,
                headers={"X-Credits-Used": "0"},
                json={"suggestions": [{"value": "Australia"}]},
            )

        if path == "/company/search":
            # Stage 1 cheap filter: assert exact Crustdata fields & headcount range mapping
            conds = body["filters"]["conditions"]
            assert any(c["field"] == "locations.country" and c["value"] == "Australia" for c in conds)
            assert any(
                c["field"] == "basic_info.employee_count_range" and set(c["value"]) == {"51-200", "201-500"}
                for c in conds
            )
            return httpx.Response(
                200,
                headers={"X-Credits-Used": "0.9"},
                json={
                    "companies": [
                        {
                            "crustdata_company_id": 1001,
                            "basic_info": {
                                "name": "Southern Cross Logistics Pty Ltd",
                                "primary_domain": "southerncrosslogistics.com.au",
                                "website": "https://www.southerncrosslogistics.com.au",
                                "employee_count_range": "51-200",
                            },
                            "locations": {"country": "Australia", "state": "Victoria", "city": "Melbourne"},
                            "taxonomy": {"professional_network_industry": "Transportation, Logistics, Supply Chain and Storage"},
                            "headcount": {"total": 140, "growth_percent": {"6m": 18.5}},
                            "hiring": {"openings_count": 6},
                            "funding": {"last_fundraise_date": recent_12, "last_round_type": "series_a"},
                        },
                        # Duplicate domain entry -> must be deduplicated cleanly
                        {
                            "crustdata_company_id": 1001,
                            "basic_info": {
                                "name": "Southern Cross Logistics Duplicate",
                                "primary_domain": "southerncrosslogistics.com.au",
                                "employee_count_range": "51-200",
                            },
                            "locations": {"country": "Australia"},
                            "headcount": {"total": 140},
                            "hiring": {"openings_count": 6},
                        },
                        # Company with only weak routine hiring (delivery driver) & zero dated triggers -> should NOT shortlist
                        {
                            "crustdata_company_id": 1002,
                            "basic_info": {
                                "name": "Outback Parcels",
                                "primary_domain": "outbackparcels.com.au",
                                "website": "https://outbackparcels.com.au",
                                "employee_count_range": "11-50",
                            },
                            "locations": {"country": "Australia", "city": "Adelaide"},
                            "taxonomy": {"professional_network_industry": "Retail"},
                            "headcount": {"total": 28, "growth_percent": {"6m": 0.0}},
                            "hiring": {"openings_count": 1},
                        },
                    ],
                    "next_cursor": None,
                    "total_count": 3,
                },
            )

        if path == "/company/enrich":
            requested_fields = body.get("fields") or []
            if simulate_plan_403["enabled"] and "social_posts" in requested_fields:
                return httpx.Response(
                    403,
                    headers={"X-Credits-Used": "0"},
                    json={
                        "error": {
                            "type": "permission_error",
                            "message": "Access denied to fields: social_posts, technographics.",
                            "metadata": [{"denied_fields": ["social_posts", "technographics"]}],
                        }
                    },
                )

            results = []
            for cid in body["crustdata_company_ids"]:
                if cid == 1001:
                    results.append(
                        {
                            "matched_on": "1001",
                            "match_type": "crustdata_company_id",
                            "matches": [
                                {
                                    "confidence_score": 1.0,
                                    "company_data": {
                                        "crustdata_company_id": 1001,
                                        "basic_info": {
                                            "name": "Southern Cross Logistics",
                                            "primary_domain": "southerncrosslogistics.com.au",
                                            "website": "https://southerncrosslogistics.com.au",
                                            "employee_count_range": "51-200",
                                        },
                                        "locations": {
                                            "country": "Australia",
                                            "state": "Victoria",
                                            "city": "Melbourne",
                                        },
                                        "taxonomy": {
                                            "professional_network_industry": "Transportation, Logistics, Supply Chain and Storage"
                                        },
                                        "metadata": {"growth_calculation_date": recent_5},
                                        "headcount": {
                                            "total": 140,
                                            "growth_percent": {"qoq": 7.5, "six_months": 18.5, "yoy": 26.0},
                                            "growth_absolute": {"six_months": 22},
                                        },
                                        "funding": {
                                            "milestones": [
                                                {
                                                    "date": recent_12,
                                                    "round_type": "series_a",
                                                    "amount_usd": 8500000,
                                                    "lead_investors": "Square Peg Capital",
                                                }
                                            ]
                                        },
                                        "news": [
                                            {
                                                "source": "google_news",
                                                "article_title": "Southern Cross Logistics opens new automated Melbourne warehouse hub",
                                                "article_publish_date": recent_10,
                                                "article_publisher_name": "Australian Financial Review",
                                                "article_url": "https://afr.com.example/scl-hub",
                                            }
                                        ],
                                        "technographics": {
                                            "top_technologies": ["NetSuite", "SAP", "Power BI", "AWS"],
                                            "updated_at": recent_10,
                                            "technologies": [
                                                {"name": "NetSuite", "sources": ["web signals"]},
                                                {"name": "SAP", "sources": ["job posting"]},
                                            ],
                                        },
                                        "people": {
                                            "cxos": [
                                                {
                                                    "crustdata_person_id": 5001,
                                                    "basic_profile": {"name": "Alex Turner", "current_title": "Chief Technology Officer"},
                                                    "social_handles": {
                                                        "professional_network_identifier": {
                                                            "profile_url": "https://www.linkedin.com/in/alexturner-scl"
                                                        }
                                                    },
                                                    "experience": {
                                                        "employment_details": {
                                                            "current": [
                                                                {
                                                                    "company_id": 1001,
                                                                    "title": "Chief Technology Officer",
                                                                    "start_date": recent_18,
                                                                }
                                                            ]
                                                        }
                                                    },
                                                }
                                            ]
                                        },
                                    },
                                }
                            ],
                        }
                    )
                else:
                    results.append(
                        {
                            "matched_on": str(cid),
                            "match_type": "crustdata_company_id",
                            "matches": [
                                {
                                    "confidence_score": 1.0,
                                    "company_data": {
                                        "crustdata_company_id": 1002,
                                        "basic_info": {
                                            "name": "Outback Parcels",
                                            "primary_domain": "outbackparcels.com.au",
                                            "website": "https://outbackparcels.com.au",
                                            "employee_count_range": "11-50",
                                        },
                                        "locations": {"country": "Australia", "city": "Adelaide"},
                                        "taxonomy": {"professional_network_industry": "Retail"},
                                        "headcount": {"total": 28},
                                        "hiring": {"recent_titles_csv": "Delivery Driver"},
                                    },
                                }
                            ],
                        }
                    )
            return httpx.Response(200, headers={"X-Credits-Used": "8.0"}, json=results)

        if path == "/job/search":
            return httpx.Response(
                200,
                headers={"X-Credits-Used": "0.09"},
                json={
                    "jobs": [
                        {
                            "job_details": {
                                "title": "NetSuite ERP & WMS Integration Engineer",
                                "url": "https://jobs.example/erp-1",
                            },
                            "company": {"basic_info": {"crustdata_company_id": 1001, "company_id": 1001}},
                            "metadata": {"date_added": recent_5},
                        },
                        {
                            "job_details": {
                                "title": "Heavy Vehicle Delivery Driver",
                                "url": "https://jobs.example/driver-2",
                            },
                            "company": {"basic_info": {"crustdata_company_id": 1002, "company_id": 1002}},
                            "metadata": {"date_added": recent_10},
                        },
                    ]
                },
            )

        if path == "/social_post/search":
            if simulate_plan_403["enabled"]:
                return httpx.Response(
                    403,
                    headers={"X-Credits-Used": "0"},
                    json={"error": {"type": "permission_error", "message": "Forbidden /social_post/search", "metadata": []}},
                )
            return httpx.Response(
                200,
                headers={"X-Credits-Used": "0.5"},
                json={
                    "posts": [
                        {
                            "share_url": "https://www.linkedin.com/posts/scl-wms-scaling",
                            "text": "Our WMS and ERP integration backlog is growing fast as our Melbourne hub scales.",
                            "date_posted": recent_5,
                            "actor": {
                                "crustdata_entity_id": 1001,
                                "name": "Southern Cross Logistics",
                            },
                        }
                    ]
                },
            )

        if path == "/person/search":
            return httpx.Response(
                200,
                headers={"X-Credits-Used": "0.13"},
                json={
                    "profiles": [
                        {
                            "crustdata_person_id": 5001,
                            "basic_profile": {"name": "Alex Turner", "current_title": "CTO"},
                            "social_handles": {
                                "professional_network_identifier": {
                                    "profile_url": "https://www.linkedin.com/in/alexturner-scl"
                                }
                            },
                            "experience": {
                                "employment_details": {
                                    "current": [
                                        {
                                            "company_id": 1001,
                                            "title": "Chief Technology Officer",
                                            "start_date": recent_18,
                                        }
                                    ]
                                }
                            },
                        }
                    ]
                },
            )

        if path == "/account/endpoints":
            return httpx.Response(
                200,
                headers={"X-Credits-Used": "0"},
                json={
                    "endpoints": [
                        {
                            "path": "/person/contact/enrich",
                            "status": "enabled",
                            "premium_fields": [{"field": "contact.business_emails", "credits": 1.0}],
                        }
                    ]
                },
            )

        if path == "/person/contact/enrich":
            reveal_calls.append(body)
            return httpx.Response(
                200,
                headers={"X-Credits-Used": "1.5"},
                json=[
                    {
                        "matched_on": "5001",
                        "match_type": "crustdata_person_id",
                        "matches": [
                            {
                                "confidence_score": 1.0,
                                "contact": {
                                    "business_emails": [
                                        {"email": "alex.turner@southerncrosslogistics.com.au", "status": "deliverable"}
                                    ]
                                },
                            }
                        ],
                    }
                ],
            )

        return httpx.Response(404, json={"error": {"type": "not_found", "message": "Unknown route", "metadata": []}})

    mock_http = httpx.Client(transport=httpx.MockTransport(crustdata_handler))

    def override_get_db():
        db: Session = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_crustdata_client] = lambda: CrustdataClient(
        api_key="test-crustdata-key",
        http_client=mock_http,
    )
    client = TestClient(app)

    # 1. Autocomplete endpoint works and caches repeat lookup
    ac_resp = client.post(
        "/api/sales-signals/autocomplete",
        json={"field": "basic_info.industries", "query": "logistics", "limit": 10},
    )
    assert ac_resp.status_code == 200
    assert "Transportation, Logistics, Supply Chain and Storage" in ac_resp.json()["suggestions"]

    # 2. Run search -> verifies NO automatic /person/contact/enrich calls
    search_payload = {
        "country": "Australia",
        "industries": ["Transportation, Logistics, Supply Chain and Storage"],
        "employee_count_ranges": ["51-200", "201-500"],
        "recency_days": 60,
        "limit": 10,
    }
    run_resp = client.post("/api/sales-signals/search", json=search_payload)
    assert run_resp.status_code == 200
    assert len(reveal_calls) == 0  # Contacts never auto-revealed!

    data = run_resp.json()
    search_id = data["search"]["id"]
    prospects = data["prospects"]
    assert len(prospects) == 2  # Duplicate 1001 merged cleanly

    top, weak = prospects[0], prospects[1]
    assert top["company_name"] == "Southern Cross Logistics"
    assert top["shortlisted"] is True
    assert top["total_score"] >= 70
    assert top["suggested_service_hypothesis"].startswith("Hypothesis:")
    assert set(top["signal_tags"]) == {
        "hiring",
        "funding",
        "news",
        "social_posts",
        "technology",
        "people",
        "headcount_growth",
    }
    # Every signal has explicit date & source (never invented)
    assert all(ev["date"] and ev["source"] for ev in top["signals"])
    # Shortlisted contact starts locked with NO email exposed
    assert len(top["contacts"]) == 1
    assert top["contacts"][0]["email_status"] == "locked"
    assert top["contacts"][0]["business_email"] is None

    # Weak routine driver hiring scores low, is NOT shortlisted, and fetches zero decision-makers
    assert weak["company_name"] == "Outback Parcels"
    assert weak["shortlisted"] is False
    assert weak["total_score"] < top["total_score"]
    assert weak["contacts"] == []
    assert weak["signal_statuses"]["funding"] == "no data"

    # 3. Repeat identical search uses cache -> 0 new Crustdata API calls & 0 credits!
    calls_before_retry = len(endpoint_calls)
    retry_resp = client.post("/api/sales-signals/search", json=search_payload)
    assert retry_resp.status_code == 200
    assert len(endpoint_calls) == calls_before_retry
    assert retry_resp.json()["search"]["credits_used"] == 0.0
    assert retry_resp.json()["search"]["cache_hits"] >= 1

    # 4. Contact reveal requires confirmation + shows quote before spending credits
    quote_resp = client.post(
        "/api/sales-signals/contacts/reveal-quote",
        json={"prospect_id": top["id"], "person_ids": [5001], "verified": True},
    )
    assert quote_resp.status_code == 200
    quote_data = quote_resp.json()
    assert quote_data["uncached_contacts"] == 1
    assert quote_data["estimated_credits"] == 1.5
    assert len(reveal_calls) == 0

    unconfirmed_resp = client.post(
        "/api/sales-signals/contacts/reveal",
        json={"prospect_id": top["id"], "person_ids": [5001], "verified": True, "confirm": False},
    )
    assert unconfirmed_resp.status_code == 400
    assert len(reveal_calls) == 0

    confirmed_resp = client.post(
        "/api/sales-signals/contacts/reveal",
        json={"prospect_id": top["id"], "person_ids": [5001], "verified": True, "confirm": True},
    )
    assert confirmed_resp.status_code == 200
    reveal_data = confirmed_resp.json()
    assert reveal_data["credits_used"] == 1.5
    assert reveal_data["prospect"]["contacts"][0]["business_email"] == "alex.turner@southerncrosslogistics.com.au"
    assert reveal_data["prospect"]["contacts"][0]["email_status"] == "revealed"
    assert len(reveal_calls) == 1

    # Re-revealing same contact reuses cache and costs 0 credits
    repeat_reveal = client.post(
        "/api/sales-signals/contacts/reveal",
        json={"prospect_id": top["id"], "person_ids": [5001], "verified": True, "confirm": True},
    )
    assert repeat_reveal.status_code == 200
    assert repeat_reveal.json()["credits_used"] == 0.0
    assert repeat_reveal.json()["cache_hits"] == 1
    assert len(reveal_calls) == 1

    # 5. CSV export includes headers, Hypothesis label, and revealed email
    csv_resp = client.get(f"/api/sales-signals/searches/{search_id}/export")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.reader(io.StringIO(csv_resp.text)))
    assert rows[0][0] == "Rank"
    assert rows[1][1] == "Southern Cross Logistics"
    assert "Hypothesis:" in rows[1][13]
    assert "alex.turner@southerncrosslogistics.com.au" in rows[1][20]

    # 6. Saved searches endpoints retrieve the run cleanly
    saved_list = client.get("/api/sales-signals/searches")
    assert saved_list.status_code == 200
    assert len(saved_list.json()) >= 2

    # 7. Plan 403 permission handling shows "not available on plan" instead of "no data"
    simulate_plan_403["enabled"] = True
    plan_resp = client.post(
        "/api/sales-signals/search",
        json={**search_payload, "force_refresh": True},
    )
    assert plan_resp.status_code == 200
    plan_data = plan_resp.json()
    top_403 = plan_data["prospects"][0]
    assert top_403["signal_statuses"]["social_posts"] == "not available on plan"
    assert top_403["signal_statuses"]["technology"] == "not available on plan"
    assert any("not available on your Crustdata plan" in n for n in plan_data["plan_notices"])


def test_sales_signals_missing_dates_show_no_data() -> None:
    """Verify undated signal records emit 'no data' and never invent dates or sources."""
    from app.sales_signals.scoring import extract_company_signals

    scored = extract_company_signals(
        company_id=999,
        enrich_record={
            "basic_info": {"name": "Undated Co", "primary_domain": "undated.example", "employee_count_range": "51-200"},
            "news": [{"article_title": "Undated Co launches regional hub"}],
            "hiring": {"recent_titles_csv": "SAP Consultant"},
        },
        search_record={},
        job_records=[],
        social_records=[],
        people_records=[],
        selected_signal_types=["hiring", "news", "funding"],
        recency_days=60,
        unavailable_signals=set(),
    )
    assert scored["latest_signal_date"] == "no data"
    news_ev = next(s for s in scored["signals"] if s["signal_type"] == "news")
    assert news_ev["date"] == "no data"
    assert news_ev["source"] == "no data"
    assert scored["signal_statuses"]["funding"] == "no data"
