"""Contact filtering, relevance prioritization, verification mapping, and deduplication."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Optional

_WHITESPACE_RE = re.compile(r"\s+")
_VALID_STATUS_MAP = {
    "valid": "valid",
    "accept_all": "accept_all",
    "unknown": "unknown",
    "invalid": "invalid",
    "webmail": "webmail",
    "disposable": "disposable",
}

DECISION_MAKER_KEYWORDS: tuple[str, ...] = (
    "ceo",
    "chief executive",
    "founder",
    "co-founder",
    "managing director",
    "president",
    "coo",
    "chief operating",
    "operations manager",
    "head of operations",
    "vp operations",
    "procurement",
    "purchasing",
    "supply chain",
    "business development",
    "head of growth",
    "vp sales",
    "sales director",
    "cto",
    "cfo",
    "chief",
    "director",
    "head of",
    "vice president",
    "vp",
    "manager",
)

DECISION_MAKER_DEPARTMENTS: set[str] = {
    "executive",
    "management",
    "operations",
    "sales",
    "business_development",
    "finance",
    "finance & accounting",
    "it",
}

TITLE_ALIAS_MAP: dict[str, tuple[str, ...]] = {
    "ceo": ("ceo", "chief executive officer", "chief executive", "managing director", "founder"),
    "cfo": ("cfo", "chief financial officer", "director of finance", "finance director", "vp finance"),
    "coo": ("coo", "chief operating officer", "head of operations", "vp operations", "operations director"),
    "cto": ("cto", "chief technology officer", "chief information officer", "cio", "vp engineering", "director of engineering"),
    "cio": ("cio", "chief information officer", "cto", "it director"),
    "operations manager": (
        "operations manager",
        "head of operations",
        "operations",
        "logistics manager",
        "supply chain",
        "shipping manager",
    ),
    "procurement head": (
        "procurement head",
        "head of procurement",
        "procurement",
        "purchasing",
        "supply chain",
    ),
    "procurement": ("procurement", "purchasing", "supply chain", "sourcing"),
    "business development": (
        "business development",
        "go-to-market",
        "growth",
        "partnerships",
        "commercial",
    ),
    "business development director": (
        "business development director",
        "head of business development",
        "director of business development",
        "head of go-to-market",
        "vp sales",
        "commercial director",
    ),
    "managing director": ("managing director", "general manager", "ceo", "chief executive officer"),
}

DEPARTMENT_ALIAS_MAP: dict[str, tuple[str, ...]] = {
    "executive": ("executive", "management", "chief", "ceo", "cfo", "coo", "cto"),
    "management": ("management", "executive", "general manager", "director", "head of"),
    "operations": ("operations", "management", "logistics", "supply chain", "shipping", "procurement"),
    "sales": ("sales", "business development", "go-to-market", "commercial", "growth"),
    "finance": ("finance", "finance & accounting", "accounting", "cfo"),
    "it": ("it", "engineering", "technology", "information"),
}

GENERIC_LOCAL_PARTS: set[str] = {
    "admin",
    "billing",
    "careers",
    "contact",
    "hello",
    "help",
    "hr",
    "info",
    "jobs",
    "mail",
    "marketing",
    "news",
    "noreply",
    "no-reply",
    "office",
    "press",
    "privacy",
    "sales",
    "security",
    "support",
    "team",
}

_VERIFICATION_RANK = {
    "valid": 3,
    "accept_all": 2,
    "unknown": 1,
    "webmail": 0,
}


@dataclass(slots=True)
class ContactCandidate:
    """Normalized candidate contact prior to persistence."""

    full_name: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    job_title: Optional[str]
    department: Optional[str]
    seniority: Optional[str]
    email: Optional[str]
    email_type: Optional[str]
    verification_status: str
    confidence: Optional[int]
    provenance: dict[str, Any] = field(default_factory=dict)
    last_verified_at: Optional[datetime] = None
    relevance_score: float = 0.0


def _clean_text(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    collapsed = _WHITESPACE_RE.sub(" ", value).strip()
    return collapsed or None


def normalize_email(value: Any) -> Optional[str]:
    """Normalize an email address to trimmed lowercase without inventing missing parts."""
    text = _clean_text(value)
    if not text or "@" not in text or " " in text:
        return None
    return text.lower()


def normalize_verification_status(raw_status: Any) -> str:
    """Preserve exact Hunter verification states; never upgrade accept_all or unknown to valid."""
    text = (_clean_text(raw_status) or "").lower()
    return _VALID_STATUS_MAP.get(text, "unknown")


def parse_verification_date(raw_date: Any) -> Optional[datetime]:
    """Parse Hunter ISO date/datetime strings into UTC-aware datetime when present."""
    text = _clean_text(raw_date)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def extract_sources_provenance(
    raw_sources: Any,
    *,
    method: str,
    verified_via_verifier: bool = False,
) -> dict[str, Any]:
    """Preserve Hunter source metadata cleanly without fabricating sources."""
    cleaned_sources: list[dict[str, Any]] = []
    seen_uris: set[str] = set()

    if isinstance(raw_sources, list):
        for src in raw_sources:
            if not isinstance(src, dict):
                continue
            uri = _clean_text(src.get("uri"))
            domain = _clean_text(src.get("domain"))
            extracted_on = _clean_text(src.get("extracted_on"))
            key = uri or domain or ""
            if not key or key in seen_uris:
                continue
            seen_uris.add(key)
            cleaned_sources.append(
                {
                    "uri": uri,
                    "domain": domain,
                    "extracted_on": extracted_on,
                }
            )
            if len(cleaned_sources) >= 5:
                break

    return {
        "method": method,
        "verified_via_verifier": verified_via_verifier,
        "sources": cleaned_sources,
    }


def build_candidate_from_hunter_entry(raw_entry: dict[str, Any]) -> Optional[ContactCandidate]:
    """Convert a Hunter domain-search email/person item into a ContactCandidate."""
    if not isinstance(raw_entry, dict):
        return None

    first_name = _clean_text(raw_entry.get("first_name"))
    last_name = _clean_text(raw_entry.get("last_name"))
    full_name = _clean_text(raw_entry.get("full_name"))
    if not full_name and (first_name or last_name):
        full_name = " ".join(part for part in (first_name, last_name) if part)

    job_title = _clean_text(raw_entry.get("position"))
    department = _clean_text(raw_entry.get("department"))
    seniority = _clean_text(raw_entry.get("seniority"))
    email = normalize_email(raw_entry.get("value") or raw_entry.get("email"))
    email_type = (_clean_text(raw_entry.get("type")) or "").lower() or None

    raw_confidence = raw_entry.get("confidence")
    confidence = int(raw_confidence) if isinstance(raw_confidence, (int, float)) else None

    verification = raw_entry.get("verification") or {}
    if not isinstance(verification, dict):
        verification = {}
    verification_status = normalize_verification_status(verification.get("status"))
    last_verified_at = parse_verification_date(verification.get("date"))

    if not email and not full_name:
        return None

    return ContactCandidate(
        full_name=full_name,
        first_name=first_name,
        last_name=last_name,
        job_title=job_title,
        department=department.lower() if department else None,
        seniority=seniority.lower() if seniority else None,
        email=email,
        email_type=email_type,
        verification_status=verification_status,
        confidence=confidence,
        provenance=extract_sources_provenance(raw_entry.get("sources"), method="domain-search"),
        last_verified_at=last_verified_at,
    )


def apply_email_finder_result(
    candidate: ContactCandidate,
    finder_data: Optional[dict[str, Any]],
) -> ContactCandidate:
    """Populate a candidate's email and verification metadata from Hunter Email Finder."""
    if not isinstance(finder_data, dict):
        return candidate

    found_email = normalize_email(finder_data.get("email"))
    if not found_email:
        return candidate

    candidate.email = found_email
    candidate.email_type = candidate.email_type or "personal"

    score = finder_data.get("score")
    if isinstance(score, (int, float)):
        candidate.confidence = int(score)

    verification = finder_data.get("verification") or {}
    if isinstance(verification, dict):
        candidate.verification_status = normalize_verification_status(verification.get("status"))
        candidate.last_verified_at = parse_verification_date(verification.get("date"))

    if not candidate.job_title:
        candidate.job_title = _clean_text(finder_data.get("position"))

    candidate.provenance = extract_sources_provenance(
        finder_data.get("sources"),
        method="email-finder",
    )
    return candidate


def apply_email_verifier_result(
    candidate: ContactCandidate,
    verifier_data: Optional[dict[str, Any]],
) -> ContactCandidate:
    """Update a candidate's verification status from Hunter Email Verifier."""
    if not isinstance(verifier_data, dict):
        return candidate

    status = normalize_verification_status(verifier_data.get("status"))
    candidate.verification_status = status
    score = verifier_data.get("score")
    if isinstance(score, (int, float)):
        candidate.confidence = int(score)
    candidate.last_verified_at = datetime.now(timezone.utc)
    candidate.provenance = {
        **candidate.provenance,
        "verified_via_verifier": True,
    }
    return candidate


def _is_generic_non_person(candidate: ContactCandidate) -> bool:
    if candidate.email_type == "generic" and not candidate.full_name:
        return True
    if candidate.email and not candidate.full_name and not candidate.job_title:
        local_part = candidate.email.split("@", 1)[0]
        if local_part in GENERIC_LOCAL_PARTS:
            return True
    return False


def _matches_any_token(
    value: Optional[str],
    targets: list[str],
    alias_map: Optional[dict[str, tuple[str, ...]]] = None,
) -> bool:
    if not targets:
        return True
    if not value:
        return False
    lowered = value.lower()
    for token in targets:
        key = token.strip().lower()
        if not key:
            continue
        expanded = alias_map.get(key, (key,)) if alias_map else (key,)
        if any(alias in lowered for alias in expanded):
            return True
    return False


def score_candidate_relevance(
    candidate: ContactCandidate,
    *,
    target_job_titles: list[str],
    departments: list[str],
    seniorities: list[str],
) -> Optional[float]:
    """Return relevance score if candidate is relevant, or None if it should be excluded."""
    if candidate.verification_status in ("invalid", "disposable"):
        return None
    if _is_generic_non_person(candidate):
        return None

    # Enforce explicit user filter constraints when supplied.
    if departments:
        dept_match = _matches_any_token(
            candidate.department, departments, DEPARTMENT_ALIAS_MAP
        ) or _matches_any_token(candidate.job_title, departments, DEPARTMENT_ALIAS_MAP)
        if not dept_match:
            return None

    if seniorities:
        if not candidate.seniority or candidate.seniority not in {s.lower() for s in seniorities}:
            return None

    if target_job_titles:
        if not _matches_any_token(candidate.job_title, target_job_titles, TITLE_ALIAS_MAP):
            return None

    score = 0.0
    title_lower = (candidate.job_title or "").lower()

    if target_job_titles and _matches_any_token(candidate.job_title, target_job_titles, TITLE_ALIAS_MAP):
        score += 100.0

    matched_decision_maker_title = False
    # Prioritize decision-makers
    for idx, keyword in enumerate(DECISION_MAKER_KEYWORDS):
        if keyword in title_lower:
            score += max(20.0, 60.0 - idx)
            matched_decision_maker_title = True
            break

    if candidate.seniority == "executive":
        score += 45.0
    elif candidate.seniority == "senior":
        score += 25.0
    elif candidate.seniority == "junior":
        score += 5.0

    if candidate.department in DECISION_MAKER_DEPARTMENTS:
        score += 15.0

    if candidate.full_name:
        score += 10.0

    # When no user filters are provided, exclude non-decision-maker / junior-only entries
    # and require either a decision-maker title, senior/executive seniority, or decision-maker department.
    if not (target_job_titles or departments or seniorities):
        if not candidate.full_name and not candidate.job_title:
            return None
        if any(word in title_lower for word in ("intern", "trainee", "apprentice", "student")):
            return None
        if candidate.seniority == "junior" and not matched_decision_maker_title:
            return None

    score += _VERIFICATION_RANK.get(candidate.verification_status, 0) * 5.0
    if candidate.confidence is not None:
        score += candidate.confidence * 0.1

    return score


def filter_and_prioritize_candidates(
    candidates: list[ContactCandidate],
    *,
    target_job_titles: list[str],
    departments: list[str],
    seniorities: list[str],
    max_contacts: int,
) -> list[ContactCandidate]:
    """Filter irrelevant/invalid entries, deduplicate by email/name, and rank top contacts."""
    scored: list[ContactCandidate] = []
    seen_emails: set[str] = set()
    seen_names: set[tuple[str, str]] = set()

    for candidate in candidates:
        if candidate.email:
            if candidate.email in seen_emails:
                continue
        elif candidate.full_name:
            name_key = (candidate.full_name.lower(), (candidate.job_title or "").lower())
            if name_key in seen_names:
                continue

        relevance = score_candidate_relevance(
            candidate,
            target_job_titles=target_job_titles,
            departments=departments,
            seniorities=seniorities,
        )
        if relevance is None:
            continue

        candidate.relevance_score = relevance
        if candidate.email:
            seen_emails.add(candidate.email)
        elif candidate.full_name:
            seen_names.add((candidate.full_name.lower(), (candidate.job_title or "").lower()))
        scored.append(candidate)

    scored.sort(
        key=lambda item: (
            item.relevance_score,
            _VERIFICATION_RANK.get(item.verification_status, 0),
            item.confidence or 0,
        ),
        reverse=True,
    )
    return scored[:max_contacts]
