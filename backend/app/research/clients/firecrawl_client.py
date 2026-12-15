"""Firecrawl API client for crawling and scraping company websites."""

from dataclasses import dataclass
import re
import time
from typing import Any, Optional

import httpx

DEFAULT_EXCLUDE_PATHS = [
    "/blog/.*",
    "/news/archive/.*",
    "/tag/.*",
    "/tags/.*",
    "/category/.*",
    "/author/.*",
    "/privacy.*",
    "/terms.*",
    "/cookie.*",
    "/legal.*",
    "/login.*",
    "/signin.*",
    "/signup.*",
    "/wp-content/.*",
    "/wp-json/.*",
    "/careers/apply.*",
]

MAX_PAGE_CHARS = 4500
MAX_TOTAL_CHARS = 24000
_TITLE_SEPARATOR_RE = re.compile(r"\s*[|\-–—:]\s*")


class FirecrawlConfigurationError(RuntimeError):
    """Raised when FIRECRAWL_API_KEY is missing."""


class FirecrawlAPIError(RuntimeError):
    """Raised when Firecrawl fails or times out."""


@dataclass(slots=True)
class CrawledPage:
    """Cleaned Markdown page extracted from Firecrawl."""

    url: str
    title: Optional[str]
    markdown: str


@dataclass(slots=True)
class FirecrawlResult:
    """Aggregated website extraction output from Firecrawl."""

    pages: list[CrawledPage]
    company_name_hint: Optional[str]


def _extract_company_name_hint(pages_raw: list[dict[str, Any]]) -> Optional[str]:
    """Derive a clean company name candidate from crawled homepage/page metadata."""
    for item in pages_raw:
        if not isinstance(item, dict):
            continue
        metadata = item.get("metadata") or {}
        if not isinstance(metadata, dict):
            continue
        site_name = metadata.get("ogSiteName") or metadata.get("og:site_name")
        if isinstance(site_name, str) and site_name.strip():
            return site_name.strip()[:255]

        title = metadata.get("title") or metadata.get("ogTitle")
        if isinstance(title, str) and title.strip():
            # Take the shortest meaningful segment (e.g. "Home - Stripe" or "Stripe | Financial...")
            parts = [part.strip() for part in _TITLE_SEPARATOR_RE.split(title.strip()) if part.strip()]
            for part in parts:
                if part.lower() not in ("home", "welcome", "homepage", "official site"):
                    return part[:255]
    return None


class FirecrawlClient:
    """HTTP client for Firecrawl crawl + scrape fallback."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.firecrawl.dev/v2",
        page_limit: int = 8,
        timeout_seconds: float = 45.0,
        poll_interval_seconds: float = 2.0,
        max_poll_attempts: int = 25,
        max_retries: int = 2,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise FirecrawlConfigurationError("FIRECRAWL_API_KEY environment variable is not set.")
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._page_limit = max(1, min(page_limit, 25))
        self._timeout = timeout_seconds
        self._poll_interval = poll_interval_seconds
        self._max_poll_attempts = max_poll_attempts
        self._max_retries = max_retries
        self._external_client = http_client

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _request_with_retry(
        self,
        client: httpx.Client,
        method: str,
        url: str,
        json_body: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Execute Firecrawl HTTP request with rate-limit and transient error retries."""
        attempts = 0
        while True:
            try:
                response = client.request(method, url, headers=self._headers(), json=json_body)
            except httpx.TimeoutException as exc:
                if attempts < self._max_retries:
                    attempts += 1
                    time.sleep(1.5 * attempts)
                    continue
                raise FirecrawlAPIError("Firecrawl API request timed out.") from exc
            except httpx.RequestError as exc:
                raise FirecrawlAPIError(f"Network error contacting Firecrawl API: {exc}") from exc

            if response.status_code == 429 or response.status_code >= 500:
                if attempts < self._max_retries:
                    attempts += 1
                    retry_after = response.headers.get("Retry-After")
                    wait = int(retry_after) if retry_after and retry_after.isdigit() else (2 ** attempts)
                    time.sleep(min(wait, 6))
                    continue
                raise FirecrawlAPIError(f"Firecrawl API error (HTTP {response.status_code}).")

            if response.status_code in (401, 403):
                raise FirecrawlAPIError("Firecrawl authentication failed. Verify FIRECRAWL_API_KEY.")

            if response.status_code >= 400:
                raise FirecrawlAPIError(f"Firecrawl API returned HTTP {response.status_code}: {response.text[:250]}")

            try:
                data = response.json()
            except ValueError as exc:
                raise FirecrawlAPIError("Firecrawl API returned invalid JSON.") from exc
            if not isinstance(data, dict):
                raise FirecrawlAPIError("Unexpected Firecrawl API response format.")
            return data

    def _scrape_single_page(self, client: httpx.Client, website_url: str) -> list[dict[str, Any]]:
        """Fallback to single-page scrape if async crawl yields no pages."""
        data = self._request_with_retry(
            client,
            "POST",
            f"{self._base_url}/scrape",
            json_body={
                "url": website_url,
                "formats": ["markdown"],
                "onlyMainContent": True,
            },
        )
        scraped = data.get("data")
        if isinstance(scraped, dict):
            return [scraped]
        return []

    def _crawl_website_with_client(self, client: httpx.Client, website_url: str) -> FirecrawlResult:
        raw_items: list[dict[str, Any]] = []
        crawl_error: Optional[Exception] = None

        try:
            start_data = self._request_with_retry(
                client,
                "POST",
                f"{self._base_url}/crawl",
                json_body={
                    "url": website_url,
                    "limit": self._page_limit,
                    "excludePaths": DEFAULT_EXCLUDE_PATHS,
                    "scrapeOptions": {
                        "formats": ["markdown"],
                        "onlyMainContent": True,
                    },
                },
            )
            crawl_id = start_data.get("id")
            if isinstance(start_data.get("data"), list):
                raw_items = start_data["data"]
            elif crawl_id:
                status_url = f"{self._base_url}/crawl/{crawl_id}"
                for _ in range(self._max_poll_attempts):
                    poll_data = self._request_with_retry(client, "GET", status_url)
                    status = str(poll_data.get("status") or "").lower()
                    if status == "completed":
                        raw_items = poll_data.get("data") or []
                        break
                    if status in ("failed", "cancelled", "error"):
                        raise FirecrawlAPIError(f"Firecrawl crawl job ended with status '{status}'.")
                    time.sleep(self._poll_interval)
                else:
                    raise FirecrawlAPIError("Firecrawl crawl polling timed out before completion.")
        except FirecrawlAPIError as exc:
            crawl_error = exc

        if not raw_items:
            try:
                raw_items = self._scrape_single_page(client, website_url)
            except FirecrawlAPIError:
                if crawl_error is not None:
                    raise crawl_error
                raise

        if not raw_items and crawl_error is not None:
            raise crawl_error

        pages: list[CrawledPage] = []
        total_chars = 0
        seen_urls: set[str] = set()

        for item in raw_items:
            if not isinstance(item, dict):
                continue
            markdown = str(item.get("markdown") or "").strip()
            if not markdown:
                continue
            metadata = item.get("metadata") or {}
            if not isinstance(metadata, dict):
                metadata = {}
            page_url = str(metadata.get("sourceURL") or metadata.get("url") or website_url).strip()
            if page_url in seen_urls:
                continue
            seen_urls.add(page_url)

            title_raw = metadata.get("title") or metadata.get("ogTitle")
            title = str(title_raw).strip()[:512] if title_raw else None

            snippet = markdown[:MAX_PAGE_CHARS]
            if total_chars + len(snippet) > MAX_TOTAL_CHARS:
                remaining = MAX_TOTAL_CHARS - total_chars
                if remaining <= 200:
                    break
                snippet = snippet[:remaining]

            pages.append(CrawledPage(url=page_url, title=title, markdown=snippet))
            total_chars += len(snippet)

        if not pages:
            raise FirecrawlAPIError(f"Firecrawl could not extract readable content from {website_url}.")

        return FirecrawlResult(
            pages=pages,
            company_name_hint=_extract_company_name_hint(raw_items),
        )

    def crawl_website(self, website_url: str) -> FirecrawlResult:
        """Crawl a company website and return clean Markdown pages and name hint."""
        if self._external_client is not None:
            return self._crawl_website_with_client(self._external_client, website_url)

        with httpx.Client(timeout=self._timeout) as client:
            return self._crawl_website_with_client(client, website_url)
