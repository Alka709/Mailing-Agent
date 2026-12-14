"""Unit tests for Apollo company extraction, normalization, and deduplication."""

from app.services.data_processor import (
    deduplicate_companies,
    enrich_companies,
    extract_company_record,
    filter_and_process_organizations,
    normalize_company_name,
    normalize_domain,
    process_apollo_organizations,
    should_exclude_educational,
)


def test_normalize_company_name() -> None:
    assert normalize_company_name("  Acme   Corp \t Inc. ") == "Acme Corp Inc."
    assert normalize_company_name("   ") is None
    assert normalize_company_name(None) is None


def test_normalize_domain() -> None:
    assert normalize_domain("https://www.Example.com/about?ref=1") == "example.com"
    assert normalize_domain("HTTP://WWW.ACME.IO:8080/path") == "acme.io"
    assert normalize_domain("sub.domain.co.uk.") == "sub.domain.co.uk"
    assert normalize_domain("not a domain") is None
    assert normalize_domain(None) is None


def test_extract_company_record_preserves_missing_fields_as_none() -> None:
    record = extract_company_record(
        {
            "id": "apollo-123",
            "name": "  Nova   Labs ",
            "website_url": "https://www.novalabs.ai",
            "industry": "Software",
            "city": "Austin",
            "country": "United States",
            "estimated_num_employees": 42,
        }
    )
    assert record is not None
    assert record.apollo_id == "apollo-123"
    assert record.company_name == "Nova Labs"
    assert record.website == "https://www.novalabs.ai"
    assert record.domain == "novalabs.ai"
    assert record.industry == "Software"
    assert record.city == "Austin"
    assert record.country == "United States"
    assert record.employee_count == 42

    minimal = extract_company_record({"id": "apollo-999", "name": "Quiet Co"})
    assert minimal is not None
    assert minimal.website is None
    assert minimal.domain is None
    assert minimal.city is None
    assert minimal.employee_count is None


def test_deduplicate_companies_by_apollo_id_and_domain() -> None:
    raw = [
        {
            "id": "org-1",
            "name": "Alpha Inc",
            "website_url": "https://www.alpha.io",
        },
        {
            "id": "org-1",
            "name": "Alpha Inc Duplicate ID",
            "website_url": "https://alpha.io",
        },
        {
            "id": "org-2",
            "name": "Alpha Subsidiary",
            "website_url": "http://alpha.io/careers",
        },
        {
            "id": "org-3",
            "name": "Beta LLC",
        },
        {
            "id": "org-4",
            "name": "Gamma LLC",
        },
    ]

    cleaned = process_apollo_organizations(raw)
    assert [c.apollo_id for c in cleaned] == ["org-1", "org-3", "org-4"]
    assert len(deduplicate_companies(cleaned)) == 3


def test_enrich_companies_hydrates_missing_firmographics() -> None:
    cleaned = process_apollo_organizations(
        [
            {"id": "org-1", "name": "Alpha Inc", "primary_domain": "alpha.io"},
            {"id": "org-2", "name": "Beta LLC"},
        ]
    )
    enriched = enrich_companies(
        cleaned,
        {
            "alpha.io": {
                "id": "org-1",
                "name": "Alpha Inc",
                "primary_domain": "alpha.io",
                "website_url": "https://alpha.io",
                "industry": "Computer Software",
                "city": "Austin",
                "country": "United States",
                "estimated_num_employees": 120,
            }
        },
    )

    assert enriched[0].industry == "Computer Software"
    assert enriched[0].city == "Austin"
    assert enriched[0].country == "United States"
    assert enriched[0].employee_count == 120
    assert enriched[0].website == "https://alpha.io"
    assert enriched[1].industry is None
    assert enriched[1].employee_count is None


def test_filter_and_process_organizations_drops_invalid_leads() -> None:
    raw = [
        {"id": "valid-1", "name": "CloudEagle", "primary_domain": "cloudeagle.ai", "sic_codes": ["7372"]},
        {"id": "stub-no-domain", "name": "AI Evolution"},
        {"id": "social-1", "name": "Social Wrapper", "website_url": "https://www.linkedin.com/company/x"},
        {"id": "edu-1", "name": "freeCodeCamp", "primary_domain": "freecodecamp.org", "sic_codes": ["8299"]},
        {"id": "edu-2", "name": "State Univ", "primary_domain": "state.edu"},
    ]

    cleaned, filtered_out = filter_and_process_organizations(raw, exclude_educational=True)
    assert [c.apollo_id for c in cleaned] == ["valid-1"]
    assert filtered_out == 4

    assert should_exclude_educational("Computer Software") is True
    assert should_exclude_educational("E-Learning") is False
    cleaned_edu, filtered_edu = filter_and_process_organizations(raw, exclude_educational=False)
    assert [c.apollo_id for c in cleaned_edu] == ["valid-1", "edu-1", "edu-2"]
    assert filtered_edu == 2
