"""Apollo.io Organization Search API client."""

from dataclasses import dataclass
import time
from typing import Any, Optional

import httpx

from app.schemas import LeadDiscoveryRequest

MAX_APOLLO_PER_PAGE = 100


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

    # Combine industry and optional company keywords into Apollo keyword tags,
    # and also pass lowercase industry strings if provided.
    keyword_tags: list[str] = []
    for term in filters.parsed_industries() + filters.parsed_keywords():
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
        self._endpoint = f"{base_url.rstrip('/')}/mixed_companies/search"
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

    def _post_page(
        self,
        client: httpx.Client,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute a single Apollo search page request with rate-limit retry handling."""
        attempts = 0
        while True:
            try:
                response = client.post(
                    self._endpoint,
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
                raise ApolloAPIError(
                    "Apollo API authentication or plan authorization failed. Verify APOLLO_API_KEY.",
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

                data = self._post_page(client, payload)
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
