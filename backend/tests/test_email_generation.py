"""Unit and integration tests for the Email Generation Agent."""

from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.email_generation import models as email_models  # noqa: F401
from app.email_generation.context_loader import load_email_generation_context
from app.email_generation.llm_generator import (
    EmailGenerationLLMClient,
    _LLMGenerationPayload,
    run_quality_check,
)
from app.email_generation.router import get_email_llm_client
from app.main import create_app
from app.research.models import CompanyResearch, ResearchTarget


def test_context_loader_reads_local_product_marketing_and_skill() -> None:
    sample_research = CompanyResearch(
        target_id=uuid4(),
        company_name="Acme Freight",
        industries_served="Logistics, supply chain, transportation",
        geographic_markets="Australia",
        business_activities="Last-mile delivery and fleet coordination.",
    )
    ctx = load_email_generation_context(sample_research)

    assert "Jaarvis Technologies" in ctx.product_marketing
    assert "Cold Email Writing" in ctx.skill_instructions
    assert "references/personalization.md" in ctx.selected_references
    assert "references/subject-lines.md" in ctx.selected_references
    assert "references/frameworks.md" in ctx.selected_references
    assert "references/benchmarks.md" in ctx.selected_references
    assert "ACCA" in ctx.selected_references["references/frameworks.md"]


def test_quality_check_catches_30min_offer_ai_tells_and_missing_unsubscribe() -> None:
    bad_payload = _LLMGenerationPayload(
        skip=False,
        subject="quick chat",
        email_body=(
            "I hope this email finds you well. Can we book a 30-minute call to leverage synergy?\n\n"
            "abc\nxyz"
        ),
    )
    qc = run_quality_check(bad_payload)
    assert qc.passed is False
    assert qc.no_30min_call_offer is False
    assert qc.no_ai_tells is False
    assert qc.has_sender_details is False
    assert qc.has_unsubscribe_line is False

    good_payload = _LLMGenerationPayload(
        skip=False,
        prospect_business_model="operator",
        factual_trigger="Expanding regional freight routes across Victoria.",
        inferred_problem="Coordinating driver schedules across regions often creates manual dispatch delays.",
        proof_point="Workforce management system for a last-mile delivery company.",
        why_proof_applies="Freight operator expanding delivery routes.",
        subject="fleet scheduling",
        email_body=(
            "Hi {{first_name}},\n\n"
            "Expanding regional freight routes across Victoria often creates manual dispatch delays "
            "when driver schedules live in disconnected tools.\n\n"
            "We recently built a workforce management system for a last-mile delivery company "
            "to cut manual scheduling delays. Worth a quick chat?\n\n"
            "abc\nxyz\nJaarvis Technologies, jaarvis.com.au\n"
            "Suite 1, Level 10, 10 Queens Road, Melbourne VIC 3004 | (03) 9582 4401\n"
            "If you'd rather not hear from me, reply 'unsubscribe' and I won't email again."
        ),
    )
    qc_good = run_quality_check(good_payload)
    assert qc_good.passed is True
    assert qc_good.has_sender_details is True
    assert qc_good.has_unsubscribe_line is True
    assert qc_good.no_30min_call_offer is True
    assert qc_good.no_ai_tells is True


def test_email_generation_endpoints_generate_skip_and_404() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        t1 = ResearchTarget(
            company_name="Metro Freight",
            website="https://metrofreight.com.au",
            normalized_domain="metrofreight.com.au",
        )
        t2 = ResearchTarget(
            company_name="Empty Signals Co",
            website="https://emptysignals.example",
            normalized_domain="emptysignals.example",
        )
        db.add_all([t1, t2])
        db.flush()

        r1 = CompanyResearch(
            target_id=t1.id,
            company_name="Metro Freight",
            company_overview="Regional logistics and last-mile transport operator in Australia.",
            business_activities="Freight forwarding, last-mile fleet dispatch.",
            industries_served="Logistics, transport, supply chain",
            geographic_markets="Australia",
            projects_and_developments="Expanding Sydney to Melbourne delivery fleet.",
            business_challenges="Manual route planning and disconnected fleet tools.",
        )
        r2 = CompanyResearch(
            target_id=t2.id,
            company_name="Empty Signals Co",
        )
        db.add_all([r1, r2])
        db.commit()
        r1_id, r2_id = r1.id, r2.id

    def llm_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_text = body["contents"][0]["parts"][0]["text"]
        # Confirm research report and product-marketing context were dynamically injected
        assert "Metro Freight" in user_text
        assert "Expanding Sydney to Melbourne delivery fleet." in body["contents"][0]["parts"][0]["text"]

        payload = {
            "skip": False,
            "reason": None,
            "subject": "sydney melbourne dispatch",
            "email_body": (
                "Hi {{first_name}},\n\n"
                "Saw Metro Freight is expanding the Sydney to Melbourne delivery fleet. "
                "Scaling regional routes often creates manual scheduling gaps across dispatch tools.\n\n"
                "We built a workforce management system for a last-mile delivery company to keep "
                "dispatch and ERP systems aligned. Worth a quick chat?\n\n"
                "abc\nxyz\nJaarvis Technologies, jaarvis.com.au\n"
                "Suite 1, Level 10, 10 Queens Road, Melbourne VIC 3004 | (03) 9582 4401\n"
                "If you'd rather not hear from me, reply 'unsubscribe' and I won't email again."
            ),
            "personalization_hook": "Expanding Sydney to Melbourne delivery fleet.",
            "selected_service": "Logistics / transport / supply chain workforce scheduling & ERP integration",
            "proof_point": "Workforce management system for a last-mile delivery company.",
            "quality_issues": [],
        }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    mock_http = httpx.Client(transport=httpx.MockTransport(llm_handler))

    def override_get_db():
        db: Session = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_email_llm_client] = lambda: EmailGenerationLLMClient(
        provider="gemini",
        gemini_api_key="mock-gem-key",
        http_client=mock_http,
    )

    client = TestClient(app)

    # 1. Lists researched companies without needing contact details
    list_resp = client.get("/api/email-generation/companies")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 2

    # 2. Generates grounded email for Metro Freight without contact details
    gen_resp = client.post(
        "/api/email-generation/generate",
        json={"research_id": str(r1_id)},
    )
    assert gen_resp.status_code == 200
    data = gen_resp.json()
    assert data["skip"] is False
    assert data["company_name"] == "Metro Freight"
    assert data["subject"] == "sydney melbourne dispatch"
    assert "{{first_name}}" in data["email_body"]
    assert "Jaarvis Technologies" in data["email_body"]
    assert "unsubscribe" in data["email_body"].lower()
    assert data["quality_check"]["passed"] is True
    assert len(data["references_used"]) >= 4

    # 3. Skips company with empty research signals before calling LLM
    skip_resp = client.post(
        "/api/email-generation/generate",
        json={"research_id": str(r2_id)},
    )
    assert skip_resp.status_code == 200
    skip_data = skip_resp.json()
    assert skip_data["skip"] is True
    assert skip_data["subject"] is None
    assert skip_data["email_body"] is None
    assert skip_data["reason"]

    # 4. Returns 404 for unknown research_id
    missing_resp = client.post(
        "/api/email-generation/generate",
        json={"research_id": str(uuid4())},
    )
    assert missing_resp.status_code == 404


def test_openai_null_quality_issues_is_coerced_to_empty_list() -> None:
    research = CompanyResearch(
        id=uuid4(),
        target_id=uuid4(),
        company_name="Metro Freight",
        company_overview="Regional logistics and last-mile transport operator.",
    )
    ctx = load_email_generation_context(research)

    def openai_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.openai.com"
        payload = {
            "skip": False,
            "reason": None,
            "prospect_business_model": "operator",
            "selected_service": "Workforce scheduling and fleet integration",
            "factual_trigger": "Regional last-mile transport operations.",
            "inferred_problem": "Scaling routes often creates manual dispatch bottlenecks.",
            "proof_point": "Workforce management system for a last-mile delivery company.",
            "why_proof_applies": "Matches regional last-mile transport operator routes.",
            "subject": "fleet dispatch",
            "email_body": (
                "Hi {{first_name}},\n\n"
                "Scaling regional last-mile transport work across hubs often creates manual dispatch bottlenecks.\n\n"
                "We built a workforce management system for a last-mile delivery company. "
                "Worth a quick chat?\n\n"
                "abc\nxyz\nJaarvis Technologies, jaarvis.com.au\n"
                "Suite 1, Level 10, 10 Queens Road, Melbourne VIC 3004 | (03) 9582 4401\n"
                "If you'd rather not hear from me, reply 'unsubscribe' and I won't email again."
            ),
            "quality_issues": None,
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(payload)}}]},
        )

    with httpx.Client(transport=httpx.MockTransport(openai_handler)) as oa_http:
        oa_client = EmailGenerationLLMClient(
            provider="openai",
            openai_api_key="mock-oa-key",
            openai_model="gpt-4o",
            http_client=oa_http,
        )
        res = oa_client.generate(research=research, company_name="Metro Freight", context=ctx)

    assert res.skip is False
    assert res.subject == "fleet dispatch"
    assert res.quality_check.passed is True
    assert res.quality_check.issues == []


def test_email_drafts_crud_endpoints() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        target = ResearchTarget(
            company_name="Acme Freight",
            website="https://acmefreight.com",
            normalized_domain="acmefreight.com",
        )
        db.add(target)
        db.flush()
        research = CompanyResearch(
            target_id=target.id,
            company_name="Acme Freight",
            company_overview="Regional freight operator.",
        )
        db.add(research)
        db.commit()
        research_id = research.id

    def override_get_db():
        db: Session = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    # Initially empty
    assert client.get("/api/email-generation/drafts").json() == []

    # Save draft
    create_resp = client.post(
        "/api/email-generation/drafts",
        json={
            "research_id": str(research_id),
            "company_name": "Acme Freight",
            "recipient_first_name": "Alex",
            "recipient_job_title": "Operations Manager",
            "subject": "fleet routing",
            "email_body": "Hi Alex,\n\nQuick note on regional routing.\n\nWorth a quick chat?",
            "personalization_hook": "Regional freight routes.",
            "selected_service": "Route optimization",
            "proof_point": None,
            "quality_check": {
                "passed": True,
                "word_count": 12,
                "has_sender_details": True,
                "has_unsubscribe_line": True,
                "no_30min_call_offer": True,
                "no_ai_tells": True,
                "issues": [],
            },
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    draft_id = created["id"]
    assert created["subject"] == "fleet routing"

    # List drafts
    list_resp = client.get("/api/email-generation/drafts")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    # Update draft
    patch_resp = client.patch(
        f"/api/email-generation/drafts/{draft_id}",
        json={
            "subject": "updated routing",
            "email_body": "Hi Alex,\n\nUpdated draft body.\n\nWorth a quick chat?",
            "recipient_first_name": "Alex",
            "recipient_job_title": "VP Operations",
        },
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["subject"] == "updated routing"
    assert patch_resp.json()["recipient_job_title"] == "VP Operations"

    # Delete draft
    del_resp = client.delete(f"/api/email-generation/drafts/{draft_id}")
    assert del_resp.status_code == 204
    assert client.get("/api/email-generation/drafts").json() == []

    # Missing draft returns 404
    assert client.delete(f"/api/email-generation/drafts/{draft_id}").status_code == 404


def test_quality_check_word_count_subject_and_auto_rewrite() -> None:
    research = CompanyResearch(
        id=uuid4(),
        target_id=uuid4(),
        company_name="TMS Logistics",
        company_overview="Freight operator that built Cubiic logistics software.",
        industries_served="Logistics, supply chain",
        geographic_markets="Australia",
    )
    ctx = load_email_generation_context(research)

    # Verify body mentioning Jaarvis Technologies does not truncate word_count,
    # and bad subject/AI tells trigger a single targeted rewrite.
    bad_first = {
        "skip": False,
        "reason": None,
        "selected_service": "Logistics integration",
        "personalization_hook": "Built Cubiic logistics software.",
        "proof_point": None,
        "subject": "streamlining logistics with AI",
        "email_body": (
            "Hi {{first_name}},\n\n"
            "I noticed TMS Logistics is leveraging software like Cubiic. "
            "At Jaarvis Technologies, we specialize in AI that integrates seamlessly.\n\n"
            "Worth a quick chat?\n\n"
            "abc\nxyz\nJaarvis Technologies, jaarvis.com.au\n"
            "Suite 1, Level 10, 10 Queens Road, Melbourne VIC 3004 | (03) 9582 4401\n"
            "If you'd rather not hear from me, reply 'unsubscribe' and I won't email again."
        ),
        "quality_issues": [],
    }
    bad_qc = run_quality_check(_LLMGenerationPayload.model_validate(bad_first))
    assert bad_qc.passed is False
    assert bad_qc.word_count > 15
    assert bad_qc.no_ai_tells is False

    clean_rewrite = {
        "skip": False,
        "reason": None,
        "selected_service": "Logistics integration and system support",
        "personalization_hook": "Developed proprietary Cubiic logistics software.",
        "proof_point": "Workforce management system for a last-mile delivery company.",
        "subject": "cubiic dispatch integrations",
        "email_body": (
            "Hi {{first_name}},\n\n"
            "Running proprietary dispatch software like Cubiic usually brings endless ERP and warehouse "
            "integration requests as client volumes grow. We built a workforce management system for a "
            "last-mile delivery company and support existing logistics stacks.\n\n"
            "Worth a quick chat?\n\n"
            "abc\nxyz\nJaarvis Technologies, jaarvis.com.au\n"
            "Suite 1, Level 10, 10 Queens Road, Melbourne VIC 3004 | (03) 9582 4401\n"
            "If you'd rather not hear from me, reply 'unsubscribe' and I won't email again."
        ),
        "quality_issues": [],
    }

    calls = 0

    def rewrite_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        payload = bad_first if calls == 1 else clean_rewrite
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(payload)}}]},
        )

    with httpx.Client(transport=httpx.MockTransport(rewrite_handler)) as oa_http:
        oa_client = EmailGenerationLLMClient(
            provider="openai",
            openai_api_key="mock-oa-key",
            openai_model="gpt-4o",
            http_client=oa_http,
        )
        res = oa_client.generate(research=research, company_name="TMS Logistics", context=ctx)

    assert calls == 2
    assert res.subject == "cubiic dispatch integrations"
    assert res.quality_check.passed is True
    assert res.quality_check.word_count > 25


def test_concise_prompt_stripped_filler_and_restructured_schema() -> None:
    from app.email_generation.llm_generator import (
        GEMINI_EMAIL_SCHEMA,
        build_email_generation_system_prompt,
        build_email_generation_user_prompt,
    )

    tms_like = CompanyResearch(
        id=uuid4(),
        target_id=uuid4(),
        company_name="TMS Logistics",
        company_overview="3PL operator with proprietary Cubiic software.",
        industries_served="Logistics, supply chain",
        geographic_markets="Australia",
        projects_and_developments="Built Cubiic logistics software.",
        business_challenges="No specific business challenges were detailed in the retrieved sources.",
        potential_opportunities="Expansion of eCommerce fulfillment services and leveraging software.",
        outreach_findings="Emphasizes customer service and tailored solutions.",
    )
    ctx = load_email_generation_context(tms_like)
    assert 1500 <= len(ctx.operational_spec) <= 3072
    assert "Logistics software owners & transport R&D" in ctx.product_marketing
    assert "SaaS & AI product builders" in ctx.product_marketing

    sys_prompt = build_email_generation_system_prompt(ctx)
    assert len(sys_prompt) < 15000
    assert "Four Levels of Personalization" not in sys_prompt
    assert "Few-Shot Examples" in sys_prompt

    usr_prompt = build_email_generation_user_prompt(tms_like, "TMS Logistics", None, None, None)
    assert "Potential Opportunities:" not in usr_prompt
    assert "Outreach Findings:" not in usr_prompt
    assert "Business Challenges:" not in usr_prompt

    concrete_research = CompanyResearch(
        id=uuid4(),
        target_id=uuid4(),
        company_name="Linear",
        company_overview="Cloud product development platform.",
        business_challenges="Maintaining CI throughput under autonomous coding agents.",
        potential_opportunities="Enterprise SOC 2 expansion.",
        outreach_findings="Target VPs of Engineering.",
    )
    usr_concrete = build_email_generation_user_prompt(concrete_research, "Linear", None, None, None)
    assert "Business Challenges: Maintaining CI throughput" in usr_concrete
    assert "Potential Opportunities:" not in usr_concrete
    assert "Outreach Findings:" not in usr_concrete

    required_order = GEMINI_EMAIL_SCHEMA["required"]
    assert required_order.index("prospect_business_model") < required_order.index("subject")
    assert required_order.index("factual_trigger") < required_order.index("subject")
    assert required_order.index("inferred_problem") < required_order.index("subject")
    assert required_order.index("why_proof_applies") < required_order.index("subject")


def test_deterministic_bans_reject_noticed_efficiency_and_software_builder_mismatch() -> None:
    noticed_payload = _LLMGenerationPayload(
        skip=False,
        prospect_business_model="software_builder",
        factual_trigger="Built proprietary Cubiic software.",
        inferred_problem="Custom ERP integration backlog.",
        proof_point="Workforce management system for a last-mile delivery company.",
        why_proof_applies=None,
        subject="logistics efficiency",
        email_body=(
            "Hi {{first_name}},\n\n"
            "Noticed your work on Cubiic. We specialize in fleet management and route optimisation "
            "to streamline dispatch for companies like yours.\n\n"
            "Worth a quick chat?\n\n"
            "abc\nxyz\nJaarvis Technologies, jaarvis.com.au\n"
            "Suite 1, Level 10, 10 Queens Road, Melbourne VIC 3004\n"
            "(03) 9582 4401\n"
            "If you'd rather not hear from me, reply 'unsubscribe' and I won't email again."
        ),
    )
    qc = run_quality_check(noticed_payload)
    assert qc.passed is False
    joined_issues = " ".join(qc.issues).lower()
    assert "noticed" in joined_issues
    assert "streamline" in joined_issues
    assert "salesy/pitch" in joined_issues
    assert "competing fleet management" in joined_issues
    assert "last-mile delivery proof point" in joined_issues


def test_email_generation_company_selector_deduplicates_by_latest_domain_and_keeps_history() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(days=1)
    t2 = t0 + timedelta(days=2)

    with TestingSessionLocal() as db:
        target_tms = ResearchTarget(
            company_name="TMS Logistics",
            website="https://tmslogistics.com.au",
            normalized_domain="tmslogistics.com.au",
        )
        target_linear = ResearchTarget(
            company_name="Linear",
            website="https://linear.app",
            normalized_domain="linear.app",
        )
        db.add_all([target_tms, target_linear])
        db.flush()

        older_tms = CompanyResearch(
            target_id=target_tms.id,
            company_name="TMS Logistics",
            company_overview="Older TMS report",
            research_date=t0,
        )
        latest_tms = CompanyResearch(
            target_id=target_tms.id,
            company_name="TMS Logistics",
            company_overview="Latest TMS report",
            research_date=t2,
        )
        linear_report = CompanyResearch(
            target_id=target_linear.id,
            company_name="Linear",
            company_overview="Linear report",
            research_date=t1,
        )
        db.add_all([older_tms, latest_tms, linear_report])
        db.commit()
        older_id, latest_id, linear_id = older_tms.id, latest_tms.id, linear_report.id

    def override_get_db():
        db: Session = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    # Full research history preserves both historical reports for tmslogistics.com.au
    history_resp = client.get("/api/research/reports")
    assert history_resp.status_code == 200
    assert len(history_resp.json()) == 3

    # Both historical and latest reports remain viewable individually
    assert client.get(f"/api/research/reports/{older_id}").status_code == 200
    assert client.get(f"/api/research/reports/{latest_id}").status_code == 200

    # Email Generation company selector returns only 1 entry per domain (the latest report)
    email_companies_resp = client.get("/api/email-generation/companies")
    assert email_companies_resp.status_code == 200
    companies = email_companies_resp.json()
    assert len(companies) == 2
    by_domain = {item["normalized_domain"]: item for item in companies}
    assert by_domain["tmslogistics.com.au"]["id"] == str(latest_id)
    assert by_domain["tmslogistics.com.au"]["company_overview"] == "Latest TMS report"
    assert by_domain["linear.app"]["id"] == str(linear_id)
