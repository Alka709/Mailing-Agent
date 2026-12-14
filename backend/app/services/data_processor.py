"""Data extraction, normalization, and deduplication for Apollo organizations."""

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlparse

_WHITESPACE_RE = re.compile(r"\s+")
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9.-]+\.[a-z]{2,}$")


@dataclass(slots=True)
class CleanedCompany:
    """Normalized company record ready for persistence."""

    apollo_id: str
    company_name: str
    website: Optional[str]
    domain: Optional[str]
    industry: Optional[str]
    city: Optional[str]
    country: Optional[str]
    employee_count: Optional[int]


def normalize_text(value: Optional[str]) -> Optional[str]:
    """Collapse internal whitespace and normalize unicode without altering case."""
    if not value or not isinstance(value, str):
        return None
    normalized = unicodedata.normalize("NFKC", value)
    collapsed = _WHITESPACE_RE.sub(" ", normalized).strip()
    return collapsed or None


def normalize_company_name(name: Optional[str]) -> Optional[str]:
    """Normalize a company name by trimming and collapsing repeated whitespace."""
    return normalize_text(name)


def normalize_domain(raw_value: Optional[str]) -> Optional[str]:
    """Extract and normalize a bare lowercase domain without scheme, www, port, or path."""
    text = normalize_text(raw_value)
    if not text:
        return None

    candidate = text.lower()
    if "://" not in candidate:
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    host = (parsed.hostname or "").strip().rstrip(".")
    if host.startswith("www."):
        host = host[4:]

    if not host or not _DOMAIN_LABEL_RE.match(host):
        return None
    return host


def normalize_website(raw_website: Optional[str]) -> Optional[str]:
    """Normalize an explicit website URL without inventing one if missing."""
    text = normalize_text(raw_website)
    if not text:
        return None

    candidate = text if "://" in text else f"https://{text}"
    parsed = urlparse(candidate)
    if not parsed.hostname:
        return None
    return candidate


def parse_employee_count(raw_value: Any) -> Optional[int]:
    """Safely parse employee count as a non-negative integer."""
    if raw_value is None or isinstance(raw_value, bool):
        return None
    try:
        count = int(raw_value)
    except (TypeError, ValueError):
        return None
    return count if count >= 0 else None


def extract_company_record(raw_org: dict[str, Any]) -> Optional[CleanedCompany]:
    """Map a raw Apollo organization payload into a CleanedCompany without inventing fields."""
    if not isinstance(raw_org, dict):
        return None

    apollo_id = normalize_text(str(raw_org.get("id") or ""))
    company_name = normalize_company_name(raw_org.get("name"))
    if not apollo_id or not company_name:
        return None

    website = normalize_website(raw_org.get("website_url"))
    domain = (
        normalize_domain(raw_org.get("primary_domain"))
        or normalize_domain(raw_org.get("domain"))
        or normalize_domain(website)
    )

    industry = normalize_text(raw_org.get("industry"))
    city = normalize_text(raw_org.get("city") or raw_org.get("organization_city"))
    country = normalize_text(raw_org.get("country") or raw_org.get("organization_country"))
    employee_count = parse_employee_count(raw_org.get("estimated_num_employees"))

    return CleanedCompany(
        apollo_id=apollo_id,
        company_name=company_name,
        website=website,
        domain=domain,
        industry=industry,
        city=city,
        country=country,
        employee_count=employee_count,
    )


def deduplicate_companies(companies: list[CleanedCompany]) -> list[CleanedCompany]:
    """Remove duplicate companies by Apollo ID and normalized domain, preserving order."""
    seen_apollo_ids: set[str] = set()
    seen_domains: set[str] = set()
    unique: list[CleanedCompany] = []

    for company in companies:
        if company.apollo_id in seen_apollo_ids:
            continue
        if company.domain and company.domain in seen_domains:
            continue

        seen_apollo_ids.add(company.apollo_id)
        if company.domain:
            seen_domains.add(company.domain)
        unique.append(company)

    return unique


def process_apollo_organizations(raw_organizations: list[dict[str, Any]]) -> list[CleanedCompany]:
    """Extract, normalize, and deduplicate raw Apollo organization records."""
    cleaned: list[CleanedCompany] = []
    for raw_org in raw_organizations:
        record = extract_company_record(raw_org)
        if record is not None:
            cleaned.append(record)
    return deduplicate_companies(cleaned)


def enrich_companies(
    companies: list[CleanedCompany],
    enriched_by_domain: dict[str, dict[str, Any]],
) -> list[CleanedCompany]:
    """Populate missing firmographic fields on CleanedCompany records from enriched payloads."""
    if not enriched_by_domain:
        return companies

    for company in companies:
        if not company.domain:
            continue
        raw_enriched = enriched_by_domain.get(company.domain)
        if not raw_enriched:
            continue
        enriched_record = extract_company_record(raw_enriched)
        if enriched_record is None:
            continue

        company.website = company.website or enriched_record.website
        company.industry = company.industry or enriched_record.industry
        company.city = company.city or enriched_record.city
        company.country = company.country or enriched_record.country
        if company.employee_count is None:
            company.employee_count = enriched_record.employee_count

    return companies
