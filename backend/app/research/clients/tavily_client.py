"""Tavily API client for company-specific external web research."""

from dataclasses import dataclass
import time
from typing import Any, Optional

import httpx


class TavilyConfigurationError(RuntimeError):
    """Raised when TAVILY_API_KEY is missing."""


class TavilyAPIError(RuntimeError):
    """Raised when Tavily returns an error or network failure occurs."""


@dataclass(slots=True)
class TavilySearchItem:
    """Single credible external research result from Tavily."""

    url: str
    title: Optional[str]
    content: str
    score: float = 0.0


class TavilyClient:
    """HTTP client for POST https://api.tavily.com/search."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.tavily.com",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise TavilyConfigurationError("TAVILY_API_KEY environment variable is not set.")
        self._api_key = api_key.strip()
        self._endpoint = f"{base_url.rstrip('/')}/search"
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._external_client = http_client

    def _post_search(self, client: httpx.Client, payload: dict[str, Any]) -> dict[str, Any]:
        attempts = 0
        while True:
            try:
                response = client.post(
                    self._endpoint,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                    json=payload,
                )
            except httpx.TimeoutException as exc:
                if attempts < self._max_retries:
                    attempts += 1
                    time.sleep(1.5 * attempts)
                    continue
                raise TavilyAPIError("Tavily API request timed out.") from exc
            except httpx.RequestError as exc:
                raise TavilyAPIError(f"Network error contacting Tavily API: {exc}") from exc

            if response.status_code == 429 or response.status_code >= 500:
                if attempts < self._max_retries:
                    attempts += 1
                    time.sleep(2 ** attempts)
                    continue
                raise TavilyAPIError(f"Tavily API error (HTTP {response.status_code}).")

            if response.status_code in (401, 403):
                raise TavilyAPIError("Tavily authentication failed. Verify TAVILY_API_KEY.")

            if response.status_code >= 400:
                raise TavilyAPIError(f"Tavily API returned HTTP {response.status_code}: {response.text[:250]}")

            try:
                data = response.json()
            except ValueError as exc:
                raise TavilyAPIError("Tavily API returned invalid JSON.") from exc
            if not isinstance(data, dict):
                raise TavilyAPIError("Unexpected Tavily API response format.")
            return data

    def search_company(
        self,
        normalized_domain: str,
        company_name_hint: Optional[str] = None,
    ) -> list[TavilySearchItem]:
        """Run company-scoped external searches for news, projects, partnerships, and markets."""
        name_token = (company_name_hint or normalized_domain.split(".")[0]).strip()
        queries = [
            {
                "query": f'"{name_token}" {normalized_domain} news partnerships clients projects',
                "search_depth": "advanced",
                "max_results": 5,
                "include_answer": False,
            },
            {
                "query": f'"{name_token}" {normalized_domain} products services markets expansion',
                "search_depth": "basic",
                "max_results": 5,
                "include_answer": False,
            },
        ]

        def _run_with_client(client: httpx.Client) -> list[TavilySearchItem]:
            collected: list[TavilySearchItem] = []
            seen_urls: set[str] = set()

            for payload in queries:
                data = self._post_search(client, payload)
                results = data.get("results") or []
                if not isinstance(results, list):
                    continue
                for item in results:
                    if not isinstance(item, dict):
                        continue
                    url = str(item.get("url") or "").strip()
                    content = str(item.get("content") or "").strip()
                    if not url or not content or url in seen_urls:
                        continue
                    seen_urls.add(url)
                    title_raw = item.get("title")
                    score = float(item.get("score") or 0.0)
                    collected.append(
                        TavilySearchItem(
                            url=url[:1024],
                            title=str(title_raw).strip()[:512] if title_raw else None,
                            content=content[:2000],
                            score=score,
                        )
                    )

            collected.sort(key=lambda item: item.score, reverse=True)
            return collected[:8]

        if self._external_client is not None:
            return _run_with_client(self._external_client)

        with httpx.Client(timeout=self._timeout) as client:
            return _run_with_client(client)
