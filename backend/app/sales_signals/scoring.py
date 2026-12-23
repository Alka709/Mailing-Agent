"""Signal normalization, deduplication, and 0-100 scoring engine for Sales Signals."""

from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any, Optional
from urllib.parse import urlparse

from app.sales_signals.schemas import (
    SIGNAL_TYPES,
    DecisionMakerContact,
    ScoreBreakdown,
    SignalEvidenceItem,
)

CONFIG_PATH = Path(__file__).resolve().parent / "scoring_config.json"


@lru_cache(maxsize=1)
def load_scoring_config() -> dict[str, Any]:
    """Load scoring weights, keyword rules, and shortlist thresholds from JSON config."""
    with CONFIG_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def normalize_domain(raw_url_or_domain: Optional[str]) -> Optional[str]:
    """Extract clean lowercase root domain without scheme or www."""
    if not raw_url_or_domain:
        return None
    text = raw_url_or_domain.strip().lower()
    if not text:
        return None
    if "://" not in text:
        text = f"https://{text}"
    parsed = urlparse(text)
    host = (parsed.netloc or parsed.path).split("/")[0].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host or None


def normalize_date_str(raw_value: Any) -> str:
    """Parse ISO/date string to YYYY-MM-DD, returning 'no data' if absent or invalid."""
    if raw_value is None:
        return "no data"
    text = str(raw_value).strip()
    if not text:
        return "no data"
    # Unix timestamp support
    if text.isdigit() and len(text) in (10, 13):
        try:
            ts = int(text)
            if len(text) == 13:
                ts = ts // 1000
            return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        except (OSError, ValueError):
            return "no data"
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if match:
        return match.group(1)
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return "no data"


def days_since_date(date_str: str, *, reference_now: Optional[datetime] = None) -> Optional[int]:
    """Return age in whole days for a YYYY-MM-DD string, or None when 'no data'."""
    if not date_str or date_str == "no data":
        return None
    try:
        dt = datetime.strptime(date_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    now = reference_now or datetime.now(timezone.utc)
    delta = (now.date() - dt.date()).days
    return max(delta, 0)


def deduplicate_stage1_companies(raw_companies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicates by crustdata_company_id and normalized domain while preserving order."""
    seen_ids: set[int] = set()
    seen_domains: set[str] = set()
    deduped: list[dict[str, Any]] = []

    for item in raw_companies:
        cid = item.get("crustdata_company_id")
        basic = item.get("basic_info") or {}
        raw_domain = basic.get("primary_domain") or basic.get("website")
        domain = normalize_domain(raw_domain)

        if cid is not None and int(cid) in seen_ids:
            continue
        if domain and domain in seen_domains:
            continue

        if cid is not None:
            seen_ids.add(int(cid))
        if domain:
            seen_domains.add(domain)
        deduped.append(item)
    return deduped


def score_stage1_candidate(company: dict[str, Any], preferred_sizes: list[str]) -> float:
    """Cheap heuristic to order Stage 1 /company/search results before paid Stage 2 enrichment."""
    basic = company.get("basic_info") or {}
    hiring = company.get("hiring") or {}
    headcount = company.get("headcount") or {}
    funding = company.get("funding") or {}

    score = 0.0
    if basic.get("primary_domain") or basic.get("website"):
        score += 10.0
    if basic.get("employee_count_range") in preferred_sizes:
        score += 15.0

    openings = hiring.get("openings_count") or 0
    if isinstance(openings, (int, float)) and openings > 0:
        score += min(float(openings) * 1.5, 25.0)

    growth_pct = headcount.get("growth_percent") or {}
    g6 = growth_pct.get("6m") or growth_pct.get("six_months") or 0.0
    if isinstance(g6, (int, float)) and g6 > 0:
        score += min(float(g6), 25.0)

    if funding.get("last_fundraise_date") or funding.get("total_investment_usd"):
        score += 12.0
    return score


def _matches_any_keyword(text: str, keywords: list[str]) -> list[str]:
    lowered = f" {text.lower()} "
    hits: list[str] = []
    for kw in keywords:
        cleaned = kw.lower()
        if cleaned.strip() and cleaned in lowered:
            hits.append(kw.strip())
    return hits


def _classify_job_strength(title: str, config: dict[str, Any]) -> tuple[str, list[str]]:
    relevant = _matches_any_keyword(title, config.get("relevant_hiring_keywords", []))
    if relevant:
        return "strong", relevant
    weak = _matches_any_keyword(title, config.get("weak_hiring_keywords", []))
    if weak:
        return "weak", weak
    return "moderate", []


def extract_company_signals(
    *,
    company_id: Optional[int],
    enrich_record: dict[str, Any],
    search_record: dict[str, Any],
    job_records: list[dict[str, Any]],
    social_records: list[dict[str, Any]],
    people_records: list[dict[str, Any]],
    selected_signal_types: list[str],
    recency_days: int,
    unavailable_signals: set[str],
    config: Optional[dict[str, Any]] = None,
    reference_now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Normalize all 7 signals, compute score breakdown, hypothesis, and decision-maker candidates."""
    cfg = config or load_scoring_config()
    now = reference_now or datetime.now(timezone.utc)
    selected_set = set(selected_signal_types or SIGNAL_TYPES)

    basic = enrich_record.get("basic_info") or search_record.get("basic_info") or {}
    locations = enrich_record.get("locations") or search_record.get("locations") or {}
    taxonomy = enrich_record.get("taxonomy") or search_record.get("taxonomy") or {}
    headcount = enrich_record.get("headcount") or search_record.get("headcount") or {}
    funding = enrich_record.get("funding") or search_record.get("funding") or {}
    hiring = enrich_record.get("hiring") or search_record.get("hiring") or {}
    technographics = enrich_record.get("technographics") or {}
    news_items = enrich_record.get("news") or []
    enrich_social_posts = enrich_record.get("social_posts") or []
    people_group = enrich_record.get("people") or {}

    company_name = (
        basic.get("name")
        or basic.get("profile_name")
        or (f"Company #{company_id}" if company_id else "Unknown Company")
    )
    domain = normalize_domain(basic.get("primary_domain") or basic.get("website"))
    website = basic.get("website") or (f"https://{domain}" if domain else None)
    industry = taxonomy.get("professional_network_industry") or (
        (taxonomy.get("professional_network_industries") or [None])[0]
    )
    emp_range = basic.get("employee_count_range")
    emp_count = headcount.get("total")

    signals: list[SignalEvidenceItem] = []
    signal_statuses: dict[str, str] = {}

    def _within_window(date_str: str) -> Optional[bool]:
        age = days_since_date(date_str, reference_now=now)
        if age is None:
            return None
        return age <= recency_days

    # 1. HIRING
    if "hiring" in selected_set:
        if "hiring" in unavailable_signals:
            signal_statuses["hiring"] = "not available on plan"
        else:
            seen_jobs: set[tuple[str, str]] = set()
            hiring_items: list[SignalEvidenceItem] = []

            for job in job_records:
                details = job.get("job_details") or {}
                meta = job.get("metadata") or {}
                title = (details.get("title") or "").strip()
                if not title:
                    continue
                date_str = normalize_date_str(meta.get("date_added") or meta.get("date_updated"))
                url = details.get("url")
                key = (title.lower(), date_str)
                if key in seen_jobs:
                    continue
                seen_jobs.add(key)
                strength, matched = _classify_job_strength(title, cfg)
                within = _within_window(date_str)
                if within is False:
                    continue
                note = (
                    f"Relevant tech/systems hiring ({', '.join(matched[:3])})"
                    if strength == "strong"
                    else ("Routine/driver role (low signal weight)" if strength == "weak" else "General role opening")
                )
                hiring_items.append(
                    SignalEvidenceItem(
                        signal_type="hiring",
                        title=title,
                        summary=f"Hiring '{title}' — {note}.",
                        date=date_str,
                        source="Crustdata Job Search",
                        source_url=url,
                        strength=strength,  # type: ignore[arg-type]
                        within_recency=within,
                    )
                )

            for opening in hiring.get("recent_openings") or []:
                title = (opening.get("title") or "").strip()
                if not title:
                    continue
                date_str = normalize_date_str(opening.get("date_added") or opening.get("date_updated"))
                key = (title.lower(), date_str)
                if key in seen_jobs:
                    continue
                seen_jobs.add(key)
                within = _within_window(date_str)
                if within is False:
                    continue
                strength, matched = _classify_job_strength(title, cfg)
                note = (
                    f"Relevant tech/systems hiring ({', '.join(matched[:3])})"
                    if strength == "strong"
                    else ("Routine/driver role (low signal weight)" if strength == "weak" else "General role opening")
                )
                hiring_items.append(
                    SignalEvidenceItem(
                        signal_type="hiring",
                        title=title,
                        summary=f"Hiring '{title}' — {note}.",
                        date=date_str,
                        source="Crustdata Company Enrich (hiring)",
                        source_url=opening.get("url"),
                        strength=strength,  # type: ignore[arg-type]
                        within_recency=within,
                    )
                )

            if not hiring_items and hiring.get("recent_titles_csv"):
                for raw_title in str(hiring["recent_titles_csv"]).split(",")[:6]:
                    title = raw_title.strip()
                    if not title:
                        continue
                    strength, _ = _classify_job_strength(title, cfg)
                    hiring_items.append(
                        SignalEvidenceItem(
                            signal_type="hiring",
                            title=title,
                            summary=f"Recent hiring title '{title}' (no posting date provided).",
                            date="no data",
                            source="Crustdata Company Enrich (hiring)",
                            strength=strength,  # type: ignore[arg-type]
                            within_recency=None,
                        )
                    )

            # Prioritize strong tech/systems roles ahead of weak driver roles
            strength_rank = {"strong": 0, "moderate": 1, "weak": 2}
            hiring_items.sort(key=lambda item: (strength_rank.get(item.strength, 2), item.date == "no data"))
            signals.extend(hiring_items[:8])
            signal_statuses["hiring"] = "found" if hiring_items else "no data"

    # 2. FUNDING & ACQUISITIONS
    if "funding" in selected_set:
        if "funding" in unavailable_signals:
            signal_statuses["funding"] = "not available on plan"
        else:
            funding_items: list[SignalEvidenceItem] = []
            for m in funding.get("milestones") or []:
                date_str = normalize_date_str(m.get("date") or m.get("funding_date"))
                within = _within_window(date_str)
                if within is False:
                    continue
                round_type = m.get("round_type") or "Funding round"
                amt = m.get("amount_usd")
                amt_text = f" (${amt:,.0f} USD)" if isinstance(amt, (int, float)) and amt > 0 else ""
                investors = m.get("lead_investors") or m.get("investors") or ""
                inv_text = f" Investors: {investors}." if investors else ""
                funding_items.append(
                    SignalEvidenceItem(
                        signal_type="funding",
                        title=f"{round_type}{amt_text}",
                        summary=f"Funding milestone: {round_type}{amt_text}.{inv_text}",
                        date=date_str,
                        source="Crustdata Funding Milestones",
                        strength="strong" if within else "moderate",
                        within_recency=within,
                    )
                )

            for acq in funding.get("acquisitions") or []:
                date_str = normalize_date_str(acq.get("announced_on_date"))
                within = _within_window(date_str)
                if within is False:
                    continue
                acquiree = acq.get("acquiree_company_name") or "target company"
                funding_items.append(
                    SignalEvidenceItem(
                        signal_type="funding",
                        title=f"Acquired {acquiree}",
                        summary=acq.get("transaction_text") or f"Acquisition announced involving {acquiree}.",
                        date=date_str,
                        source="Crustdata Acquisitions",
                        source_url=acq.get("acquiree_crunchbase_url"),
                        strength="strong",
                        within_recency=within,
                    )
                )

            for acq_by in funding.get("acquired_by") or []:
                date_str = normalize_date_str(acq_by.get("date"))
                within = _within_window(date_str)
                if within is False:
                    continue
                acquirer = acq_by.get("name") or "acquiring company"
                funding_items.append(
                    SignalEvidenceItem(
                        signal_type="funding",
                        title=f"Acquired by {acquirer}",
                        summary=f"Acquired by {acquirer}.",
                        date=date_str,
                        source="Crustdata Acquisitions",
                        strength="strong",
                        within_recency=within,
                    )
                )

            if not funding_items and (funding.get("last_fundraise_date") or funding.get("last_round_type")):
                date_str = normalize_date_str(funding.get("last_fundraise_date"))
                within = _within_window(date_str)
                if within is not False:
                    round_label = funding.get("last_round_type") or "Funding event"
                    amt = funding.get("last_round_amount_usd")
                    amt_text = f" (${amt:,.0f} USD)" if isinstance(amt, (int, float)) and amt > 0 else ""
                    funding_items.append(
                        SignalEvidenceItem(
                            signal_type="funding",
                            title=f"{round_label}{amt_text}",
                            summary=f"Latest disclosed round: {round_label}{amt_text}.",
                            date=date_str,
                            source="Crustdata Company Enrich (funding)",
                            strength="strong" if within else "moderate",
                            within_recency=within,
                        )
                    )

            signals.extend(funding_items[:5])
            signal_statuses["funding"] = "found" if funding_items else "no data"

    # 3. NEWS
    if "news" in selected_set:
        if "news" in unavailable_signals:
            signal_statuses["news"] = "not available on plan"
        else:
            news_signals: list[SignalEvidenceItem] = []
            for art in news_items:
                title = (art.get("article_title") or "").strip()
                if not title:
                    continue
                date_str = normalize_date_str(art.get("article_publish_date"))
                within = _within_window(date_str)
                if within is False:
                    continue
                publisher = art.get("article_publisher_name") or art.get("source") or "no data"
                trig_hits = _matches_any_keyword(title, cfg.get("news_trigger_keywords", []))
                strength = "strong" if trig_hits else "moderate"
                news_signals.append(
                    SignalEvidenceItem(
                        signal_type="news",
                        title=title,
                        summary=title + (f" (Matched trigger: {', '.join(trig_hits[:2])})" if trig_hits else ""),
                        date=date_str,
                        source=publisher if publisher != "no data" else "no data",
                        source_url=art.get("article_url"),
                        strength=strength,  # type: ignore[arg-type]
                        within_recency=within,
                    )
                )
            signals.extend(news_signals[:5])
            signal_statuses["news"] = "found" if news_signals else "no data"

    # 4. SOCIAL POSTS
    if "social_posts" in selected_set:
        if "social_posts" in unavailable_signals:
            signal_statuses["social_posts"] = "not available on plan"
        else:
            seen_posts: set[str] = set()
            social_signals: list[SignalEvidenceItem] = []
            combined_posts = list(social_records) + list(enrich_social_posts)
            for post in combined_posts:
                text = (post.get("text") or "").strip()
                if not text:
                    continue
                share_url = post.get("share_url")
                dedupe_key = share_url or text[:100].lower()
                if dedupe_key in seen_posts:
                    continue
                seen_posts.add(dedupe_key)
                date_str = normalize_date_str(post.get("date_posted"))
                within = _within_window(date_str)
                if within is False:
                    continue
                actor = post.get("actor") or {}
                actor_name = actor.get("name") or company_name
                actor_title = actor.get("title")
                source_label = (
                    f"{actor_name} ({actor_title}) · LinkedIn/Crustdata"
                    if actor_title
                    else f"{actor_name} · LinkedIn/Crustdata"
                )
                kw_hits = _matches_any_keyword(text, cfg.get("social_pain_keywords", []))
                strength = "strong" if kw_hits else "moderate"
                snippet = re.sub(r"\s+", " ", text)[:220]
                if len(text) > 220:
                    snippet += "..."
                social_signals.append(
                    SignalEvidenceItem(
                        signal_type="social_posts",
                        title="Social post" + (f" ({', '.join(kw_hits[:2])})" if kw_hits else ""),
                        summary=snippet,
                        date=date_str,
                        source=source_label,
                        source_url=share_url,
                        strength=strength,  # type: ignore[arg-type]
                        within_recency=within,
                    )
                )
            social_signals.sort(key=lambda s: (0 if s.strength == "strong" else 1, s.date == "no data"))
            signals.extend(social_signals[:5])
            signal_statuses["social_posts"] = "found" if social_signals else "no data"

    # 5. TECHNOLOGY (used to judge fit)
    tech_names: list[str] = []
    for raw_t in technographics.get("top_technologies") or []:
        if raw_t and str(raw_t).strip():
            tech_names.append(str(raw_t).strip())
    for tech_obj in technographics.get("technologies") or []:
        name = (tech_obj.get("name") or "").strip()
        if name and name not in tech_names:
            tech_names.append(name)

    if "technology" in selected_set:
        if "technographics" in unavailable_signals or "technology" in unavailable_signals:
            signal_statuses["technology"] = "not available on plan"
        elif tech_names:
            tech_updated = normalize_date_str(technographics.get("updated_at"))
            tech_evidence_items: list[SignalEvidenceItem] = []
            # Surface up to 2 technologies with job evidence dates if present, plus stack summary
            for tech_obj in (technographics.get("technologies") or [])[:15]:
                t_name = (tech_obj.get("name") or "").strip()
                if not t_name:
                    continue
                for ev in tech_obj.get("evidence") or []:
                    ev_date = normalize_date_str(ev.get("posted_at"))
                    if ev_date != "no data":
                        tech_evidence_items.append(
                            SignalEvidenceItem(
                                signal_type="technology",
                                title=f"Tool detected: {t_name}",
                                summary=f"{t_name} detected via {ev.get('source') or 'job posting'}: {ev.get('title') or ''}".strip(),
                                date=ev_date,
                                source=f"Crustdata Technographics ({ev.get('source') or 'evidence'})",
                                source_url=ev.get("url"),
                                strength="moderate",
                                within_recency=_within_window(ev_date),
                            )
                        )
                        break
                if len(tech_evidence_items) >= 2:
                    break

            signals.append(
                SignalEvidenceItem(
                    signal_type="technology",
                    title=f"Tech stack ({len(tech_names)} tools)",
                    summary=f"Detected tools: {', '.join(tech_names[:10])}.",
                    date=tech_updated,
                    source="Crustdata Technographics",
                    strength="moderate",
                    within_recency=_within_window(tech_updated),
                )
            )
            signals.extend(tech_evidence_items[:2])
            signal_statuses["technology"] = "found"
        else:
            signal_statuses["technology"] = "no data"

    # 6. PEOPLE (leadership changes) & Candidate Decision-Makers
    leadership_kws = [kw.lower() for kw in cfg.get("leadership_titles", [])]
    decision_makers: list[DecisionMakerContact] = []
    seen_person_ids: set[int] = set()
    seen_names: set[str] = set()
    people_signals: list[SignalEvidenceItem] = []

    def _collect_person_profile(person: dict[str, Any], source_label: str) -> None:
        pid = person.get("crustdata_person_id")
        basic_p = person.get("basic_profile") or {}
        pn_p = person.get("professional_network") or {}
        handles = person.get("social_handles") or {}
        pn_id = handles.get("professional_network_identifier") or {}
        name = (basic_p.get("name") or pn_p.get("name") or "").strip()
        if not name:
            return

        current_roles = ((person.get("experience") or {}).get("employment_details") or {}).get("current") or []
        role_title = basic_p.get("current_title") or pn_p.get("current_title")
        start_date = "no data"
        for role in current_roles:
            emp_cid = role.get("company_id") or role.get("employer_company_id")
            matches_company = (
                company_id is not None
                and (
                    emp_cid == company_id
                    or (isinstance(emp_cid, list) and str(company_id) in [str(x) for x in emp_cid])
                )
            )
            if matches_company or not role_title:
                role_title = role.get("title") or role.get("employee_title") or role_title
                start_date = normalize_date_str(role.get("start_date") or role.get("employee_start_date"))
                if matches_company:
                    break
        if start_date == "no data" and current_roles:
            start_date = normalize_date_str(
                current_roles[0].get("start_date") or current_roles[0].get("employee_start_date")
            )

        profile_url = pn_id.get("profile_url")
        dedupe_pid = int(pid) if pid is not None else None
        if dedupe_pid is not None and dedupe_pid in seen_person_ids:
            return
        if dedupe_pid is None and name.lower() in seen_names:
            return

        if dedupe_pid is not None:
            seen_person_ids.add(dedupe_pid)
        seen_names.add(name.lower())

        decision_makers.append(
            DecisionMakerContact(
                crustdata_person_id=dedupe_pid,
                name=name,
                title=role_title,
                profile_url=profile_url,
                start_date=start_date,
                email_status="locked" if dedupe_pid is not None else "no data",
            )
        )

        title_lower = (role_title or "").lower()
        is_leadership = any(kw in title_lower for kw in leadership_kws)
        within = _within_window(start_date)
        if "people" in selected_set and is_leadership and within is True:
            people_signals.append(
                SignalEvidenceItem(
                    signal_type="people",
                    title=f"New {role_title}: {name}",
                    summary=f"{name} joined/started as {role_title} ({start_date}).",
                    date=start_date,
                    source=source_label,
                    source_url=profile_url,
                    strength="strong",
                    within_recency=True,
                )
            )

    for person in people_records:
        _collect_person_profile(person, "Crustdata Person Search")
    for bucket_name in ("cxos", "decision_makers", "founders"):
        for person in people_group.get(bucket_name) or []:
            _collect_person_profile(person, f"Crustdata Company Enrich ({bucket_name})")

    if "people" in selected_set:
        if "people" in unavailable_signals and not people_signals:
            signal_statuses["people"] = "not available on plan"
        else:
            signals.extend(people_signals[:5])
            signal_statuses["people"] = "found" if people_signals else "no data"

    # 7. HEADCOUNT GROWTH
    if "headcount_growth" in selected_set:
        if "headcount" in unavailable_signals or "headcount_growth" in unavailable_signals:
            signal_statuses["headcount_growth"] = "not available on plan"
        else:
            growth_pct = headcount.get("growth_percent") or {}
            growth_abs = headcount.get("growth_absolute") or {}
            meta_date = normalize_date_str(
                (enrich_record.get("metadata") or search_record.get("metadata") or {}).get("growth_calculation_date")
            )
            if meta_date == "no data" and headcount.get("timeseries"):
                ts_dates = [normalize_date_str(pt.get("date")) for pt in headcount["timeseries"] if pt.get("date")]
                valid_ts = [d for d in ts_dates if d != "no data"]
                if valid_ts:
                    meta_date = max(valid_ts)

            pct_3m = growth_pct.get("qoq") if growth_pct.get("qoq") is not None else growth_pct.get("3m")
            pct_6m = growth_pct.get("six_months") if growth_pct.get("six_months") is not None else growth_pct.get("6m")
            pct_12m = growth_pct.get("yoy") if growth_pct.get("yoy") is not None else growth_pct.get("12m")
            abs_6m = growth_abs.get("six_months") if growth_abs.get("six_months") is not None else growth_abs.get("6m")

            parts: list[str] = []
            if isinstance(pct_3m, (int, float)):
                parts.append(f"3m: {pct_3m:+.1f}%")
            if isinstance(pct_6m, (int, float)):
                parts.append(f"6m: {pct_6m:+.1f}%")
            if isinstance(pct_12m, (int, float)):
                parts.append(f"12m: {pct_12m:+.1f}%")
            if isinstance(abs_6m, (int, float)):
                parts.append(f"6m delta: {int(abs_6m):+d}")

            if parts:
                best_growth = max(
                    [v for v in (pct_3m, pct_6m, pct_12m) if isinstance(v, (int, float))],
                    default=0.0,
                )
                if best_growth >= 10:
                    hc_strength = "strong"
                elif best_growth >= 3:
                    hc_strength = "moderate"
                else:
                    hc_strength = "weak"
                signals.append(
                    SignalEvidenceItem(
                        signal_type="headcount_growth",
                        title=f"Headcount change ({parts[0]})",
                        summary=f"Headcount metrics: {', '.join(parts)}" + (f" (total: {emp_count})" if emp_count else "") + ".",
                        date=meta_date,
                        source="Crustdata Headcount Metrics",
                        strength=hc_strength,  # type: ignore[arg-type]
                        within_recency=_within_window(meta_date) if meta_date != "no data" else True,
                    )
                )
                signal_statuses["headcount_growth"] = "found"
            else:
                signal_statuses["headcount_growth"] = "no data"

    # Compute 0-100 Score Breakdown using scoring_config.json weights
    weights = cfg["weights"]
    max_fit = int(weights["jaarvis_fit"])
    max_strength = int(weights["signal_strength"])
    max_freshness = int(weights["freshness"])
    max_indep = int(weights["independent_signals"])

    # A) Jaarvis Fit
    fit_cfg = cfg["jaarvis_fit"]
    fit_score = 0.0
    fit_reasons: list[str] = []
    if emp_range in fit_cfg.get("preferred_size_ranges", []):
        fit_score += max_fit * 0.36
        fit_reasons.append(f"Target size ({emp_range})")
    elif emp_count and 51 <= int(emp_count) <= 500:
        fit_score += max_fit * 0.36
        fit_reasons.append(f"Target size ({emp_count} employees)")

    ind_text = f"{industry or ''} {' '.join(taxonomy.get('professional_network_industries') or [])}".lower()
    if any(t in ind_text for t in fit_cfg.get("target_industries", [])):
        fit_score += max_fit * 0.36
        fit_reasons.append(f"Strong Jaarvis industry fit ({industry or 'target sector'})")

    tech_blob = " ".join(tech_names).lower()
    matched_tools = [kw for kw in fit_cfg.get("target_tech_keywords", []) if kw in tech_blob]
    if matched_tools:
        fit_score += max_fit * 0.28
        fit_reasons.append(f"Relevant enterprise/cloud stack ({', '.join(matched_tools[:3])})")

    jaarvis_fit_int = min(round(fit_score), max_fit)

    # B) Signal Strength & Freshness
    decay_buckets = cfg.get("recency_decay", [])
    type_weights = cfg.get("signal_type_weights", {})
    strength_mult = {"strong": 1.0, "moderate": 0.6, "weak": 0.2, "unavailable": 0.0}

    def _recency_multiplier(date_str: str) -> float:
        age = days_since_date(date_str, reference_now=now)
        if age is None:
            return 0.45
        for bucket in decay_buckets:
            if age <= int(bucket["max_days"]):
                return float(bucket["multiplier"])
        return 0.15

    best_by_type: dict[str, float] = {}
    for sig in signals:
        base_w = float(type_weights.get(sig.signal_type, 15))
        s_mult = strength_mult.get(sig.strength, 0.5)
        r_mult = _recency_multiplier(sig.date)
        pts = base_w * s_mult * r_mult
        if pts > best_by_type.get(sig.signal_type, 0.0):
            best_by_type[sig.signal_type] = pts

    # Top weighted sum normalized smoothly into max_strength
    sorted_type_pts = sorted(best_by_type.values(), reverse=True)
    raw_strength_sum = sum(sorted_type_pts[:4])
    signal_strength_int = min(round((raw_strength_sum / 65.0) * max_strength), max_strength)

    # Freshness from newest dated signal
    dated_signals = [sig.date for sig in signals if sig.date != "no data"]
    latest_signal_date = max(dated_signals) if dated_signals else "no data"
    if latest_signal_date != "no data":
        fresh_mult = _recency_multiplier(latest_signal_date)
        freshness_int = min(round(fresh_mult * max_freshness), max_freshness)
    else:
        freshness_int = 0

    # C) Independent actionable signals
    actionable_types = {
        sig.signal_type for sig in signals if sig.strength in ("strong", "moderate")
    }
    count_indep = len(actionable_types)
    if count_indep == 0:
        indep_int = 0
    elif count_indep == 1:
        indep_int = round(max_indep * 0.3)
    elif count_indep == 2:
        indep_int = round(max_indep * 0.6)
    elif count_indep == 3:
        indep_int = round(max_indep * 0.85)
    else:
        indep_int = max_indep

    total_score = min(jaarvis_fit_int + signal_strength_int + freshness_int + indep_int, 100)

    # Shortlist threshold
    shortlist_cfg = cfg["shortlist"]
    shortlisted = total_score >= int(shortlist_cfg.get("min_score", 35))

    signal_tags = [st for st in SIGNAL_TYPES if signal_statuses.get(st) == "found"]
    reasons = list(fit_reasons)
    for sig_type in signal_tags[:4]:
        top_sig = next((s for s in signals if s.signal_type == sig_type), None)
        if top_sig:
            reasons.append(f"{sig_type}: {top_sig.title} ({top_sig.date})")

    why_now = _build_why_now(signals, signal_statuses)
    service_hypothesis = _build_service_hypothesis(signals, tech_names, industry)

    return {
        "crustdata_company_id": company_id,
        "company_name": company_name,
        "domain": domain,
        "website": website,
        "country": locations.get("country"),
        "state": locations.get("state"),
        "city": locations.get("city"),
        "industry": industry,
        "employee_count_range": emp_range,
        "employee_count": emp_count,
        "shortlisted": shortlisted,
        "total_score": total_score,
        "score_breakdown": ScoreBreakdown(
            jaarvis_fit=jaarvis_fit_int,
            jaarvis_fit_max=max_fit,
            signal_strength=signal_strength_int,
            signal_strength_max=max_strength,
            freshness=freshness_int,
            freshness_max=max_freshness,
            independent_signals=indep_int,
            independent_signals_max=max_indep,
            reasons=reasons,
        ).model_dump(),
        "why_now": why_now,
        "suggested_service_hypothesis": service_hypothesis,
        "latest_signal_date": latest_signal_date,
        "signal_tags": signal_tags,
        "signal_statuses": signal_statuses,
        "signals": [item.model_dump() for item in signals],
        "technologies": tech_names[:25],
        "contacts": [item.model_dump() for item in decision_makers[:6]],
    }


def _build_why_now(signals: list[SignalEvidenceItem], signal_statuses: dict[str, str]) -> str:
    """Summarize verified active signals with exact dates (never inventing data)."""
    strong_or_mod = [s for s in signals if s.strength in ("strong", "moderate")]
    if not strong_or_mod:
        weak_only = [s for s in signals if s.strength == "weak"]
        if weak_only:
            first = weak_only[0]
            return f"Only weak routine signals found ({first.title}, {first.date}); no strong tech/growth trigger detected."
        if all(v == "not available on plan" for v in signal_statuses.values() if v):
            return "All requested signal sources are not available on the current Crustdata plan."
        return "No dated sales triggers found in the selected recency window."

    highlights = [f"{s.title} ({s.date}, {s.source})" for s in strong_or_mod[:2]]
    return "Active triggers: " + "; ".join(highlights) + "."


def _build_service_hypothesis(
    signals: list[SignalEvidenceItem],
    tech_names: list[str],
    industry: Optional[str],
) -> str:
    """Suggest a Jaarvis offering explicitly labelled as a hypothesis."""
    combined = " ".join([s.title + " " + s.summary for s in signals] + tech_names + [industry or ""]).lower()
    if any(k in combined for k in ("erp", "netsuite", "sap", "dynamics", "odoo", "wms", "tms", "edi")):
        return "Hypothesis: ERP / WMS / TMS Systems Integration & Custom Workflow Automation"
    if any(k in combined for k in ("ai", "automation", "rpa", "llm", "manual", "spreadsheet", "data")):
        return "Hypothesis: AI Agents & Operational Workflow Automation"
    if any(k in combined for k in ("crm", "salesforce", "hubspot")):
        return "Hypothesis: CRM Integration & Custom Customer Portal Engineering"
    if any(s.signal_type == "hiring" and s.strength == "strong" for s in signals) or any(
        s.signal_type == "people" for s in signals
    ):
        return "Hypothesis: IT Staff Augmentation & Dedicated Engineering Capacity"
    return "Hypothesis: Custom Software & IT Systems Consulting"
