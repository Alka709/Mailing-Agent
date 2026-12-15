"""URL validation, SSRF protection, normalization, and domain deduplication."""

from dataclasses import dataclass
import ipaddress
import re
import socket
from urllib.parse import urlparse, urlunparse

_DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}$")
_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain"}
_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".arpa", ".lan", ".home")


class InvalidWebsiteURLError(ValueError):
    """Raised when a submitted website URL is invalid or targets an internal/unsafe host."""


@dataclass(frozen=True, slots=True)
class NormalizedTargetURL:
    """Validated, normalized website URL and its canonical bare domain."""

    website: str
    normalized_domain: str


def _is_unsafe_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if an IP address is private, loopback, link-local, reserved, or multicast."""
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def resolve_host_ips(hostname: str, port: int) -> list[str]:
    """Resolve hostname to IP addresses via system DNS."""
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos if info and info[4]]


def validate_and_normalize_url(raw_url: str, *, resolve_dns: bool = True) -> NormalizedTargetURL:
    """Validate an HTTP/HTTPS URL, block private/localhost targets, and normalize its domain."""
    if not raw_url or not isinstance(raw_url, str):
        raise InvalidWebsiteURLError("Website URL cannot be empty.")

    candidate = raw_url.strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        raise InvalidWebsiteURLError(f"Invalid website URL: '{raw_url}'.")

    parsed = urlparse(candidate)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise InvalidWebsiteURLError(
            f"URL '{raw_url}' must start with http:// or https://."
        )

    if parsed.username or parsed.password:
        raise InvalidWebsiteURLError(f"URL '{raw_url}' must not contain embedded credentials.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise InvalidWebsiteURLError(f"URL '{raw_url}' is missing a valid hostname.")

    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(_BLOCKED_SUFFIXES):
        raise InvalidWebsiteURLError(f"Internal or localhost hostnames are not permitted: '{hostname}'.")

    # Reject literal IP addresses if unsafe (and block raw IPs for company websites).
    try:
        ip_obj = ipaddress.ip_address(hostname)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if _is_unsafe_ip(ip_obj):
            raise InvalidWebsiteURLError(f"Private or loopback IP addresses are not permitted: '{hostname}'.")
        raise InvalidWebsiteURLError(f"Please provide a domain name rather than a raw IP address: '{hostname}'.")

    if not _DOMAIN_RE.match(hostname):
        raise InvalidWebsiteURLError(f"Invalid domain name in URL: '{hostname}'.")

    if resolve_dns:
        port = parsed.port or (443 if scheme == "https" else 80)
        try:
            resolved_ips = resolve_host_ips(hostname, port)
        except socket.gaierror as exc:
            raise InvalidWebsiteURLError(f"Could not resolve hostname '{hostname}'.") from exc

        for ip_str in resolved_ips:
            # Strip IPv6 zone index if present (e.g. fe80::1%lo0)
            clean_ip = ip_str.split("%", 1)[0]
            try:
                resolved_obj = ipaddress.ip_address(clean_ip)
            except ValueError:
                continue
            if _is_unsafe_ip(resolved_obj):
                raise InvalidWebsiteURLError(
                    f"Hostname '{hostname}' resolves to a private or internal network address."
                )

    normalized_domain = hostname[4:] if hostname.startswith("www.") else hostname

    netloc = hostname
    if parsed.port and not ((scheme == "http" and parsed.port == 80) or (scheme == "https" and parsed.port == 443)):
        netloc = f"{hostname}:{parsed.port}"

    clean_path = parsed.path.rstrip("/") or ""
    normalized_website = urlunparse((scheme, netloc, clean_path, "", "", ""))

    return NormalizedTargetURL(
        website=normalized_website,
        normalized_domain=normalized_domain,
    )


def deduplicate_target_urls(
    raw_urls: list[str],
    *,
    resolve_dns: bool = True,
) -> tuple[list[NormalizedTargetURL], list[str]]:
    """Validate URLs and deduplicate by normalized domain within a single submission.

    Returns (unique_targets, duplicate_domains).
    """
    unique_targets: list[NormalizedTargetURL] = []
    duplicate_domains: list[str] = []
    seen_domains: set[str] = set()

    for raw_url in raw_urls:
        normalized = validate_and_normalize_url(raw_url, resolve_dns=resolve_dns)
        if normalized.normalized_domain in seen_domains:
            if normalized.normalized_domain not in duplicate_domains:
                duplicate_domains.append(normalized.normalized_domain)
            continue
        seen_domains.add(normalized.normalized_domain)
        unique_targets.append(normalized)

    return unique_targets, duplicate_domains
