"""Apollo.io Organization Search API client."""

from dataclasses import dataclass
import logging
import time
from typing import Any, Optional

import httpx

from app.schemas import LeadDiscoveryRequest
from app.services.data_processor import normalize_domain

logger = logging.getLogger(__name__)

MAX_APOLLO_PER_PAGE = 100
MAX_APOLLO_ENRICH_BATCH_SIZE = 10

# Canonical Apollo organization_industries values (exact lowercase strings)
APOLLO_INDUSTRY_TAXONOMY: set[str] = {
    "accounting",
    "advertising services",
    "automotive",
    "banking",
    "biotechnology",
    "computer & network security",
    "computer software",
    "construction",
    "consumer electronics",
    "e-learning",
    "education management",
    "financial services",
    "food & beverages",
    "government administration",
    "health, wellness & fitness",
    "higher education",
    "hospital & health care",
    "hospitality",
    "human resources",
    "information technology & services",
    "insurance",
    "internet",
    "legal services",
    "logistics & supply chain",
    "management consulting",
    "marketing & advertising",
    "mechanical or industrial engineering",
    "media production",
    "medical devices",
    "pharmaceuticals",
    "real estate",
    "renewables & environment",
    "retail",
    "staffing & recruiting",
    "telecommunications",
    "transportation/trucking/railroad",
}

# Maps common user-entered industry shorthands -> (organization_industries, extra_keyword_tags)
APOLLO_INDUSTRY_ALIASES: dict[str, tuple[list[str], list[str]]] = {
    "software": (["computer software"], []),
    "saas": (["computer software"], ["saas"]),
    "b2b saas": (["computer software"], ["saas", "b2b"]),
    "ai": (["computer software"], ["artificial intelligence"]),
    "artificial intelligence": (["computer software"], ["artificial intelligence"]),
    "it": (["information technology & services"], []),
    "information technology": (["information technology & services"], []),
    "information technology and services": (["information technology & services"], []),
    "fintech": (["financial services", "computer software"], ["fintech"]),
    "finance": (["financial services"], []),
    "healthcare": (["hospital & health care"], []),
    "health care": (["hospital & health care"], []),
    "healthtech": (["hospital & health care", "computer software"], ["healthtech"]),
    "ecommerce": (["internet", "retail"], ["ecommerce"]),
    "e-commerce": (["internet", "retail"], ["ecommerce"]),
    "cybersecurity": (["computer & network security"], []),
    "cyber security": (["computer & network security"], []),
    "marketing": (["marketing & advertising"], []),
    "consulting": (["management consulting"], []),
    "hr": (["human resources"], []),
    "recruiting": (["staffing & recruiting"], []),
    "edtech": (["e-learning"], ["edtech"]),
    "education": (["education management", "e-learning"], []),
    "logistics": (["logistics & supply chain"], []),
    "telecom": (["telecommunications"], []),
}


def resolve_industry_filters(industries: list[str]) -> tuple[list[str], list[str]]:
    """Resolve user industry terms into Apollo organization_industries and fallback keywords."""
    resolved_industries: list[str] = []
    fallback_keywords: list[str] = []

    def _append_unique(target: list[str], items: list[str]) -> None:
        for item in items:
            if item not in target:
                target.append(item)

    for raw_term in industries:
        lowered = raw_term.strip().lower()
        if not lowered:
            continue
        if lowered in APOLLO_INDUSTRY_ALIASES:
            mapped_industries, extra_tags = APOLLO_INDUSTRY_ALIASES[lowered]
            _append_unique(resolved_industries, mapped_industries)
            _append_unique(fallback_keywords, extra_tags)
        elif lowered in APOLLO_INDUSTRY_TAXONOMY:
            _append_unique(resolved_industries, [lowered])
        else:
            # Unmapped custom industry terms stay in keyword tags so search does not return 0.
            _append_unique(fallback_keywords, [raw_term.strip()])

    return resolved_industries, fallback_keywords


class ApolloConfigurationError(RuntimeError):
    """Raised when Apollo API credentials are missing or invalidly configured."""


class ApolloRateLimitError(RuntimeError):
    """Raised when Apollo rate limits requests after retries."""

    def __init__(self, message: str, retry_after: Optional[int] = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ApolloAPIError(RuntimeError):
    """Raised when Apollo returns an error response or network failure occurs."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(slots=True)
class ApolloSearchResult:
    """Raw organizations and pagination metadata returned from Apollo."""

    organizations: list[dict[str, Any]]
    pages_fetched: int
    total_entries: Optional[int] = None


def build_apollo_search_payload(
    filters: LeadDiscoveryRequest,
    page: int,
    per_page: int,
) -> dict[str, Any]:
    """Map structured LeadDiscoveryRequest filters to Apollo mixed_companies/search parameters."""
    bounded_per_page = max(1, min(per_page, MAX_APOLLO_PER_PAGE))

    payload: dict[str, Any] = {
        "page": page,
        "per_page": bounded_per_page,
        "organization_locations": filters.parsed_locations(),
    }

    organization_industries, industry_keywords = resolve_industry_filters(filters.parsed_industries())
    if organization_industries:
        payload["organization_industries"] = organization_industries

    keyword_tags: list[str] = []
    for term in industry_keywords + filters.parsed_keywords():
        if term not in keyword_tags:
            keyword_tags.append(term)
    if keyword_tags:
        payload["q_organization_keyword_tags"] = keyword_tags

    employee_range = filters.employee_range_param()
    if employee_range:
        payload["organization_num_employees_ranges"] = [employee_range]

    return payload


class ApolloClient:
    """HTTP client for Apollo's POST /api/v1/mixed_companies/search endpoint."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.apollo.io/api/v1",
        timeout_seconds: float = 30.0,
        max_rate_limit_retries: int = 2,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ApolloConfigurationError("APOLLO_API_KEY environment variable is not set.")
        self._api_key = api_key.strip()
        base = base_url.rstrip("/")
        self._endpoint = f"{base}/mixed_companies/search"
        self._bulk_enrich_endpoint = f"{base}/organizations/bulk_enrich"
        self._timeout = timeout_seconds
        self._max_rate_limit_retries = max_rate_limit_retries
        self._external_client = http_client

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        }

    def _post_json(
        self,
        client: httpx.Client,
        endpoint: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute a POST JSON request to Apollo with rate-limit retry and error handling."""
        attempts = 0
        while True:
            try:
                response = client.post(
                    endpoint,
                    headers=self._headers(),
                    json=payload,
                )
            except httpx.TimeoutException as exc:
                raise ApolloAPIError("Apollo API request timed out.", status_code=504) from exc
            except httpx.RequestError as exc:
                raise ApolloAPIError(f"Network error contacting Apollo API: {exc}", status_code=502) from exc

            if response.status_code == 429:
                retry_after_raw = response.headers.get("Retry-After")
                retry_after = int(retry_after_raw) if retry_after_raw and retry_after_raw.isdigit() else None
                if attempts < self._max_rate_limit_retries and (retry_after is None or retry_after <= 5):
                    wait_seconds = retry_after if retry_after is not None else (2 ** attempts)
                    attempts += 1
                    time.sleep(wait_seconds)
                    continue
                raise ApolloRateLimitError(
                    "Apollo API rate limit exceeded. Please retry shortly.",
                    retry_after=retry_after,
                )

            if response.status_code in (401, 403):
                detail = self._extract_error_detail(response)
                raise ApolloAPIError(
                    f"Apollo API authentication or plan authorization failed: {detail}",
                    status_code=response.status_code,
                )

            if response.status_code >= 400:
                detail = self._extract_error_detail(response)
                raise ApolloAPIError(
                    f"Apollo API returned HTTP {response.status_code}: {detail}",
                    status_code=response.status_code,
                )

            try:
                data = response.json()
            except ValueError as exc:
                raise ApolloAPIError("Apollo API returned invalid JSON.", status_code=502) from exc

            if not isinstance(data, dict):
                raise ApolloAPIError("Unexpected Apollo API response format.", status_code=502)
            return data

    @staticmethod
    def _extract_error_detail(response: httpx.Response) -> str:
        """Safely extract non-sensitive error message from Apollo HTTP error responses."""
        try:
            body = response.json()
            if isinstance(body, dict):
                message = body.get("error") or body.get("message") or body.get("detail")
                if message:
                    return str(message)
        except ValueError:
            pass
        text = response.text.strip()
        return text[:300] if text else "Unknown error"

    def search_companies(self, filters: LeadDiscoveryRequest) -> ApolloSearchResult:
        """Fetch up to filters.max_results companies across paginated Apollo responses."""
        max_results = filters.max_results
        collected: list[dict[str, Any]] = []
        pages_fetched = 0
        total_entries: Optional[int] = None
        page = 1

        def _run_with_client(client: httpx.Client) -> ApolloSearchResult:
            nonlocal pages_fetched, total_entries, page
            while len(collected) < max_results:
                remaining = max_results - len(collected)
                per_page = min(MAX_APOLLO_PER_PAGE, remaining)
                payload = build_apollo_search_payload(filters, page=page, per_page=per_page)

                data = self._post_json(client, self._endpoint, payload)
                pages_fetched += 1

                orgs = data.get("organizations")
                if not isinstance(orgs, list) or not orgs:
                    break

                collected.extend(orgs[:remaining])

                pagination = data.get("pagination") or {}
                if isinstance(pagination, dict):
                    raw_total_entries = pagination.get("total_entries")
                    if isinstance(raw_total_entries, int):
                        total_entries = raw_total_entries
                    total_pages = pagination.get("total_pages")
                    if isinstance(total_pages, int) and page >= total_pages:
                        break

                if len(orgs) < per_page:
                    break
                page += 1

            return ApolloSearchResult(
                organizations=collected[:max_results],
                pages_fetched=pages_fetched,
                total_entries=total_entries,
            )

        if self._external_client is not None:
            return _run_with_client(self._external_client)

        with httpx.Client(timeout=self._timeout) as client:
            return _run_with_client(client)

    def enrich_organizations_by_domains(self, domains: list[str]) -> dict[str, dict[str, Any]]:
        """Hydrate missing firmographics via Apollo bulk_enrich in batches of 10 domains.

        If the configured API key lacks access to organizations/bulk_enrich (e.g. HTTP 403)
        or enrichment encounters a transient limit, logs a warning and returns collected
        enrichments so discovery search continues uninterrupted.
        """
        unique_domains: list[str] = []
        seen: set[str] = set()
        for raw_domain in domains:
            normalized = normalize_domain(raw_domain)
            if normalized and normalized not in seen:
                seen.add(normalized)
                unique_domains.append(normalized)

        if not unique_domains:
            return {}

        enriched_by_domain: dict[str, dict[str, Any]] = {}

        def _run_with_client(client: httpx.Client) -> dict[str, dict[str, Any]]:
            for idx in range(0, len(unique_domains), MAX_APOLLO_ENRICH_BATCH_SIZE):
                batch = unique_domains[idx : idx + MAX_APOLLO_ENRICH_BATCH_SIZE]
                try:
                    data = self._post_json(
                        client,
                        self._bulk_enrich_endpoint,
                        {"domains": batch},
                    )
                except (ApolloAPIError, ApolloRateLimitError) as exc:
                    logger.warning("Apollo bulk_enrich skipped: %s", exc)
                    break

                orgs = data.get("organizations")
                if not isinstance(orgs, list):
                    continue

                for org in orgs:
                    if not isinstance(org, dict):
                        continue
                    domain_key = (
                        normalize_domain(org.get("primary_domain"))
                        or normalize_domain(org.get("domain"))
                        or normalize_domain(org.get("website_url"))
                    )
                    if domain_key and domain_key not in enriched_by_domain:
                        enriched_by_domain[domain_key] = org

            return enriched_by_domain

        if self._external_client is not None:
            return _run_with_client(self._external_client)

        with httpx.Client(timeout=self._timeout) as client:
            return _run_with_client(client)
