"""Hunter.io API v2 client for Domain Search, Email Finder, and Email Verifier."""

import time
from typing import Any, Optional

import httpx


class HunterConfigurationError(RuntimeError):
    """Raised when HUNTER_API_KEY is missing."""


class HunterRateLimitError(RuntimeError):
    """Raised when Hunter.io rate limits requests after retries."""

    def __init__(self, message: str, retry_after: Optional[int] = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class HunterAPIError(RuntimeError):
    """Raised when Hunter.io returns an HTTP error or network failure occurs."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class HunterClient:
    """HTTP client for Hunter.io v2 Domain Search, Email Finder, and Email Verifier."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.hunter.io/v2",
        timeout_seconds: float = 30.0,
        max_rate_limit_retries: int = 2,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise HunterConfigurationError("HUNTER_API_KEY environment variable is not set.")
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_rate_limit_retries = max_rate_limit_retries
        self._external_client = http_client

    def _headers(self) -> dict[str, str]:
        return {
            "X-API-KEY": self._api_key,
            "Accept": "application/json",
        }

    @staticmethod
    def _extract_error_detail(response: httpx.Response) -> str:
        """Safely extract non-sensitive error details from Hunter error payloads."""
        try:
            body = response.json()
            if isinstance(body, dict):
                errors = body.get("errors")
                if isinstance(errors, list) and errors:
                    first = errors[0]
                    if isinstance(first, dict) and first.get("details"):
                        return str(first["details"])
                if body.get("error"):
                    return str(body["error"])
        except ValueError:
            pass
        text = response.text.strip()
        return text[:250] if text else "Unknown Hunter API error"

    def _get_json(
        self,
        client: httpx.Client,
        path: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute a GET request against Hunter v2 with rate-limit retry handling."""
        endpoint = f"{self._base_url}/{path.lstrip('/')}"
        attempts = 0
        while True:
            try:
                response = client.get(endpoint, headers=self._headers(), params=params)
            except httpx.TimeoutException as exc:
                raise HunterAPIError("Hunter API request timed out.", status_code=504) from exc
            except httpx.RequestError as exc:
                raise HunterAPIError(f"Network error contacting Hunter API: {exc}", status_code=502) from exc

            if response.status_code == 429:
                retry_after_raw = response.headers.get("Retry-After")
                retry_after = int(retry_after_raw) if retry_after_raw and retry_after_raw.isdigit() else None
                if attempts < self._max_rate_limit_retries and (retry_after is None or retry_after <= 5):
                    wait_seconds = retry_after if retry_after is not None else (2 ** attempts)
                    attempts += 1
                    time.sleep(wait_seconds)
                    continue
                raise HunterRateLimitError(
                    "Hunter API rate limit exceeded. Please retry shortly.",
                    retry_after=retry_after,
                )

            if response.status_code in (401, 403):
                raise HunterAPIError(
                    "Hunter API authentication failed. Verify HUNTER_API_KEY.",
                    status_code=response.status_code,
                )

            if response.status_code >= 400:
                detail = self._extract_error_detail(response)
                raise HunterAPIError(
                    f"Hunter API returned HTTP {response.status_code}: {detail}",
                    status_code=response.status_code,
                )

            try:
                payload = response.json()
            except ValueError as exc:
                raise HunterAPIError("Hunter API returned invalid JSON.", status_code=502) from exc

            if not isinstance(payload, dict):
                raise HunterAPIError("Unexpected Hunter API response format.", status_code=502)
            return payload

    def _execute(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        if self._external_client is not None:
            return self._get_json(self._external_client, path, params)
        with httpx.Client(timeout=self._timeout) as client:
            return self._get_json(client, path, params)

    def domain_search(
        self,
        domain: str,
        *,
        limit: int = 20,
        departments: Optional[list[str]] = None,
        seniorities: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Call GET /v2/domain-search for a company's domain."""
        params: dict[str, Any] = {
            "domain": domain,
            "limit": max(1, min(limit, 100)),
        }
        if departments:
            params["department"] = ",".join(d.strip().lower() for d in departments if d.strip())
        if seniorities:
            params["seniority"] = ",".join(s.strip().lower() for s in seniorities if s.strip())

        try:
            payload = self._execute("domain-search", params)
        except HunterAPIError as exc:
            if (
                exc.status_code == 400
                and params["limit"] > 10
                and "limited to 10" in str(exc).lower()
            ):
                params["limit"] = 10
                payload = self._execute("domain-search", params)
            else:
                raise
        data = payload.get("data")
        return data if isinstance(data, dict) else {}

    def email_finder(
        self,
        domain: str,
        *,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        full_name: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Call GET /v2/email-finder when a relevant contact's name is known without an email."""
        params: dict[str, Any] = {"domain": domain}
        if first_name and last_name:
            params["first_name"] = first_name.strip()
            params["last_name"] = last_name.strip()
        elif full_name and full_name.strip():
            params["full_name"] = full_name.strip()
        else:
            return None

        try:
            payload = self._execute("email-finder", params)
        except HunterAPIError as exc:
            if exc.status_code == 404:
                return None
            raise

        data = payload.get("data")
        return data if isinstance(data, dict) else None

    def email_verifier(self, email: str) -> Optional[dict[str, Any]]:
        """Call GET /v2/email-verifier for an email needing verification."""
        cleaned = (email or "").strip().lower()
        if not cleaned:
            return None

        try:
            payload = self._execute("email-verifier", {"email": cleaned})
        except HunterAPIError as exc:
            if exc.status_code == 404:
                return None
            raise

        data = payload.get("data")
        return data if isinstance(data, dict) else None
