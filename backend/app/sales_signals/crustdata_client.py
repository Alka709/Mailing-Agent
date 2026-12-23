"""HTTP client for Crustdata APIs (v2025-11-01) with safe error, rate-limit, and plan-permission handling."""

from dataclasses import dataclass
import logging
import re
import time
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

_DENIED_FIELDS_MSG_RE = re.compile(r"Access denied to fields:\s*([^\n.]+)", re.IGNORECASE)


class CrustdataConfigurationError(RuntimeError):
    """Raised when CRUSTDATA_API_KEY is missing or invalidly configured."""


class CrustdataAPIError(RuntimeError):
    """Raised when a Crustdata endpoint returns an unrecoverable error."""

    def __init__(self, message: str, *, status_code: Optional[int] = None, error_type: Optional[str] = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_type = error_type


class CrustdataPermissionError(CrustdataAPIError):
    """Raised on HTTP 403 when an endpoint or requested field group is not available on the plan."""

    def __init__(
        self,
        message: str,
        *,
        denied_fields: Optional[list[str]] = None,
        endpoint: Optional[str] = None,
    ) -> None:
        super().__init__(message, status_code=403, error_type="permission_error")
        self.denied_fields = denied_fields or []
        self.endpoint = endpoint


@dataclass
class CrustdataCallResult:
    """Envelope holding parsed JSON payload and credits reported by X-Credits-Used."""

    data: Any
    credits_used: float = 0.0
    status_code: int = 200


class CrustdataClient:
    """Wrapper around Crustdata REST APIs (2025-11-01) supporting httpx MockTransport injection."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.crustdata.com",
        api_version: str = "2025-11-01",
        timeout_seconds: float = 45.0,
        max_retries: int = 2,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise CrustdataConfigurationError("CRUSTDATA_API_KEY is not configured.")
        self._api_key = cleaned_key
        self._base_url = base_url.rstrip("/")
        self._api_version = api_version.strip() or "2025-11-01"
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._external_client = http_client

    def _headers(self) -> dict[str, str]:
        return {
            "authorization": f"Bearer {self._api_key}",
            "x-api-version": self._api_version,
            "content-type": "application/json",
            "accept": "application/json",
        }

    @staticmethod
    def _parse_credits_header(response: httpx.Response) -> float:
        raw = response.headers.get("X-Credits-Used") or response.headers.get("x-credits-used")
        if not raw:
            return 0.0
        try:
            return float(raw)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _extract_error_detail(response: httpx.Response) -> tuple[Optional[str], str, list[str]]:
        try:
            payload = response.json()
        except ValueError:
            return None, response.text.strip() or f"HTTP {response.status_code}", []

        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            err = payload["error"]
            err_type = err.get("type")
            msg = str(err.get("message") or f"HTTP {response.status_code}")
            denied_fields: list[str] = []
            for entry in err.get("metadata") or []:
                if isinstance(entry, dict) and isinstance(entry.get("denied_fields"), list):
                    denied_fields.extend(str(f).strip() for f in entry["denied_fields"] if f)
            if not denied_fields:
                match = _DENIED_FIELDS_MSG_RE.search(msg)
                if match:
                    denied_fields.extend(
                        item.strip() for item in match.group(1).split(",") if item.strip()
                    )
            return err_type, msg, list(dict.fromkeys(denied_fields))

        if isinstance(payload, dict) and payload.get("message"):
            return None, str(payload["message"]), []

        return None, f"HTTP {response.status_code}", []

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, Any]] = None,
    ) -> CrustdataCallResult:
        url = f"{self._base_url}{path}"

        def _do(client: httpx.Client) -> CrustdataCallResult:
            last_error: Optional[Exception] = None
            for attempt in range(self._max_retries + 1):
                try:
                    response = client.request(
                        method,
                        url,
                        headers=self._headers(),
                        json=json_body,
                        params=params,
                    )
                except httpx.TimeoutException as exc:
                    last_error = exc
                    if attempt < self._max_retries:
                        time.sleep(min(2.0 * (attempt + 1), 4.0))
                        continue
                    raise CrustdataAPIError(f"Crustdata request timed out for {path}.") from exc
                except httpx.RequestError as exc:
                    last_error = exc
                    if attempt < self._max_retries:
                        time.sleep(min(1.5 * (attempt + 1), 3.0))
                        continue
                    raise CrustdataAPIError(f"Crustdata network error on {path}: {exc}") from exc

                credits_used = self._parse_credits_header(response)
                if response.status_code == 200:
                    try:
                        return CrustdataCallResult(
                            data=response.json(),
                            credits_used=credits_used,
                            status_code=response.status_code,
                        )
                    except ValueError as exc:
                        raise CrustdataAPIError(f"Crustdata returned invalid JSON on {path}.") from exc

                if response.status_code in (429, 500, 502, 503, 504) and attempt < self._max_retries:
                    retry_after = response.headers.get("Retry-After")
                    delay = 1.5 * (attempt + 1)
                    if retry_after:
                        try:
                            delay = min(float(retry_after), 5.0)
                        except ValueError:
                            pass
                    time.sleep(delay)
                    continue

                err_type, msg, denied_fields = self._extract_error_detail(response)
                # Strip any accidental secret echoes just in case
                safe_msg = msg.replace(self._api_key, "[REDACTED]")
                logger.warning("Crustdata %s failed (%s): %s", path, response.status_code, safe_msg)

                if response.status_code == 403 or err_type == "permission_error":
                    raise CrustdataPermissionError(
                        safe_msg,
                        denied_fields=denied_fields,
                        endpoint=path,
                    )
                if response.status_code == 401:
                    raise CrustdataAPIError(
                        "Crustdata authentication failed (401). Check CRUSTDATA_API_KEY in backend/.env.",
                        status_code=401,
                        error_type="unauthorized",
                    )
                if response.status_code == 402:
                    raise CrustdataAPIError(
                        "Crustdata credit balance is insufficient (402). Please check your Crustdata credits.",
                        status_code=402,
                        error_type="insufficient_credits",
                    )
                if response.status_code == 404:
                    raise CrustdataAPIError(safe_msg, status_code=404, error_type=err_type or "not_found")
                raise CrustdataAPIError(
                    f"Crustdata {path} error ({response.status_code}): {safe_msg}",
                    status_code=response.status_code,
                    error_type=err_type,
                )

            raise CrustdataAPIError(f"Crustdata request failed after retries: {last_error}")

        if self._external_client is not None:
            return _do(self._external_client)
        with httpx.Client(timeout=self._timeout) as client:
            return _do(client)

    def autocomplete_company_field(
        self,
        *,
        field: str,
        query: str,
        limit: int = 15,
    ) -> CrustdataCallResult:
        """Call POST /company/search/autocomplete (free endpoint)."""
        return self._request(
            "POST",
            "/company/search/autocomplete",
            json_body={"field": field, "query": query, "limit": limit},
        )

    def search_companies(
        self,
        *,
        filters: dict[str, Any],
        fields: list[str],
        limit: int = 20,
        sorts: Optional[list[dict[str, str]]] = None,
        cursor: Optional[str] = None,
    ) -> CrustdataCallResult:
        """Call POST /company/search for Stage 1 cheap filtering."""
        body: dict[str, Any] = {
            "filters": filters,
            "fields": fields,
            "limit": max(1, min(limit, 100)),
        }
        if sorts:
            body["sorts"] = sorts
        if cursor:
            body["cursor"] = cursor
        return self._request("POST", "/company/search", json_body=body)

    def enrich_companies_by_ids(
        self,
        *,
        crustdata_company_ids: list[int],
        fields: list[str],
    ) -> CrustdataCallResult:
        """Call POST /company/enrich with crustdata_company_ids and explicit field groups."""
        return self._request(
            "POST",
            "/company/enrich",
            json_body={
                "crustdata_company_ids": crustdata_company_ids,
                "fields": fields,
            },
        )

    def search_jobs(
        self,
        *,
        filters: dict[str, Any],
        fields: list[str],
        limit: int = 100,
        sorts: Optional[list[dict[str, str]]] = None,
    ) -> CrustdataCallResult:
        """Call POST /job/search for dated hiring postings."""
        body: dict[str, Any] = {
            "filters": filters,
            "fields": fields,
            "limit": max(1, min(limit, 100)),
        }
        if sorts:
            body["sorts"] = sorts
        return self._request("POST", "/job/search", json_body=body)

    def search_social_posts(
        self,
        *,
        filters: dict[str, Any],
        fields: list[str],
        limit: int = 25,
        sorts: Optional[list[dict[str, str]]] = None,
    ) -> CrustdataCallResult:
        """Call POST /social_post/search for company/leader posts."""
        body: dict[str, Any] = {
            "filters": filters,
            "fields": fields,
            "limit": max(1, min(limit, 100)),
        }
        if sorts:
            body["sorts"] = sorts
        return self._request("POST", "/social_post/search", json_body=body)

    def search_people(
        self,
        *,
        filters: dict[str, Any],
        fields: list[str],
        limit: int = 25,
        sorts: Optional[list[dict[str, str]]] = None,
    ) -> CrustdataCallResult:
        """Call POST /person/search for leadership changes or decision-maker discovery (no contact tier)."""
        body: dict[str, Any] = {
            "filters": filters,
            "fields": fields,
            "limit": max(1, min(limit, 100)),
        }
        if sorts:
            body["sorts"] = sorts
        return self._request("POST", "/person/search", json_body=body)

    def get_endpoint_permissions(self, path: Optional[str] = None) -> CrustdataCallResult:
        """Call GET /account/endpoints (free endpoint) to inspect live plan prices & permissions."""
        params = {"path": path} if path else None
        return self._request("GET", "/account/endpoints", params=params)

    def enrich_person_contacts(
        self,
        *,
        crustdata_person_ids: list[int],
        verified: bool = True,
    ) -> CrustdataCallResult:
        """Call POST /person/contact/enrich ONLY after explicit user confirmation."""
        return self._request(
            "POST",
            "/person/contact/enrich",
            json_body={
                "crustdata_person_ids": crustdata_person_ids[:25],
                "fields": ["contact.business_emails"],
                "verified": verified,
            },
        )
