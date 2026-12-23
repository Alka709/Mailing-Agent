"""Orchestration service for Sales Signals discovery, staged enrichment, caching, contact reveal, and CSV export."""

import csv
from datetime import datetime, timedelta, timezone
import io
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.sales_signals import repository as signals_repository
from app.sales_signals.crustdata_client import (
    CrustdataAPIError,
    CrustdataClient,
    CrustdataPermissionError,
)
from app.sales_signals.schemas import (
    SIGNAL_TYPES,
    AutocompleteRequest,
    AutocompleteResponse,
    ContactRevealQuoteRequest,
    ContactRevealQuoteResponse,
    ContactRevealRequest,
    ContactRevealResponse,
    DecisionMakerContact,
    SalesSignalProspectResponse,
    SalesSignalSearchRequest,
    SalesSignalSearchResponse,
    SavedSignalSearchSummary,
)
from app.sales_signals.scoring import (
    deduplicate_stage1_companies,
    extract_company_signals,
    load_scoring_config,
    normalize_domain,
    score_stage1_candidate,
)

# Map Crustdata company/enrich field names to logical signal buckets for 403 messaging
_FIELD_TO_SIGNAL_MAP: dict[str, str] = {
    "hiring": "hiring",
    "funding": "funding",
    "news": "news",
    "social_posts": "social_posts",
    "technographics": "technology",
    "people": "people",
    "headcount": "headcount_growth",
}


class SalesSignalSearchNotFoundError(LookupError):
    """Raised when a saved SalesSignalSearch does not exist."""


class SalesSignalProspectNotFoundError(LookupError):
    """Raised when a SalesSignalProspect does not exist."""


class ContactRevealConfirmationError(ValueError):
    """Raised when attempting to reveal emails without explicit user confirmation."""


def _build_stage1_filters(request: SalesSignalSearchRequest) -> dict[str, Any]:
    conditions: list[dict[str, Any]] = [
        {"field": "basic_info.status", "type": "=", "value": "active"},
        {"field": "locations.country", "type": "=", "value": request.country},
    ]
    if request.state:
        conditions.append({"field": "locations.state", "type": "=", "value": request.state})
    if request.city:
        conditions.append({"field": "locations.city", "type": "=", "value": request.city})
    if len(request.industries) == 1:
        conditions.append(
            {"field": "basic_info.industries", "type": "=", "value": request.industries[0]}
        )
    else:
        conditions.append(
            {"field": "basic_info.industries", "type": "in", "value": request.industries}
        )
    if len(request.employee_count_ranges) == 1:
        conditions.append(
            {
                "field": "basic_info.employee_count_range",
                "type": "=",
                "value": request.employee_count_ranges[0],
            }
        )
    else:
        conditions.append(
            {
                "field": "basic_info.employee_count_range",
                "type": "in",
                "value": request.employee_count_ranges,
            }
        )
    return {"op": "and", "conditions": conditions}


def autocomplete_field(
    db: Session,
    request: AutocompleteRequest,
    client: CrustdataClient,
) -> AutocompleteResponse:
    """Fetch geography or industry suggestions via Crustdata autocomplete (cached in DB)."""
    cache_key = signals_repository.make_cache_key(
        "autocomplete",
        {"field": request.field, "query": request.query.strip().lower(), "limit": request.limit},
    )
    cached = signals_repository.get_cached_response(db, cache_key)
    if cached is not None and isinstance(cached.payload, list):
        return AutocompleteResponse(field=request.field, suggestions=cached.payload)

    res = client.autocomplete_company_field(
        field=request.field,
        query=request.query.strip(),
        limit=request.limit,
    )
    raw_suggestions = (res.data or {}).get("suggestions") or []
    values = [
        str(item["value"]).strip()
        for item in raw_suggestions
        if isinstance(item, dict) and item.get("value")
    ]
    deduped = list(dict.fromkeys(values))
    signals_repository.set_cached_response(
        db,
        cache_key=cache_key,
        endpoint="/company/search/autocomplete",
        payload=deduped,
        credits_used=res.credits_used,
    )
    return AutocompleteResponse(field=request.field, suggestions=deduped)


def _select_stage2_enrich_fields(signal_types: list[str]) -> list[str]:
    selected = set(signal_types)
    fields = ["basic_info", "locations", "taxonomy", "metadata", "people"]
    if "hiring" in selected:
        fields.append("hiring")
    if "funding" in selected:
        fields.append("funding")
    if "news" in selected:
        fields.append("news")
    if "technology" in selected:
        fields.append("technographics")
    if "social_posts" in selected:
        fields.append("social_posts")
    if "headcount_growth" in selected:
        fields.append("headcount")
    return fields


def _mark_denied_signals(denied_fields: list[str], unavailable_signals: set[str], plan_notices: set[str]) -> None:
    for field_name in denied_fields:
        base = field_name.split(".")[0].strip().lower()
        sig = _FIELD_TO_SIGNAL_MAP.get(base)
        if sig:
            unavailable_signals.add(sig)
            plan_notices.add(f"Signal '{sig}' ({field_name}) is not available on your Crustdata plan (403).")


def run_sales_signal_search(
    db: Session,
    request: SalesSignalSearchRequest,
    client: CrustdataClient,
) -> SalesSignalSearchResponse:
    """Execute staged Crustdata discovery -> enrichment -> scoring pipeline with DB caching."""
    config = load_scoring_config()
    credits_used = 0.0
    cache_hits = 0
    unavailable_signals: set[str] = set()
    plan_notices: set[str] = set()

    filters_dict = request.model_dump()
    pool_limit = min(max(request.limit * 2, 15), 50)
    stage1_filters = _build_stage1_filters(request)
    stage1_fields = [
        "crustdata_company_id",
        "basic_info",
        "locations",
        "taxonomy",
        "headcount",
        "hiring",
        "funding",
    ]

    # --- STAGE 1: Cheap Discovery via POST /company/search ---
    stage1_cache_key = signals_repository.make_cache_key(
        "stage1_company_search",
        {"filters": stage1_filters, "pool_limit": pool_limit},
    )
    cached_stage1 = None if request.force_refresh else signals_repository.get_cached_response(db, stage1_cache_key)

    stage1_companies: list[dict[str, Any]]
    if cached_stage1 is not None and isinstance(cached_stage1.payload, dict):
        stage1_companies = cached_stage1.payload.get("companies") or []
        for sig in cached_stage1.payload.get("unavailable_signals") or []:
            unavailable_signals.add(sig)
        cache_hits += 1
    else:
        current_fields = list(stage1_fields)
        stage1_result = None
        for _attempt in range(2):
            try:
                stage1_result = client.search_companies(
                    filters=stage1_filters,
                    fields=current_fields,
                    limit=pool_limit,
                    sorts=[{"field": "headcount.total", "order": "desc"}],
                )
                credits_used += stage1_result.credits_used
                break
            except CrustdataPermissionError as exc:
                credits_used += 0.0
                if exc.denied_fields:
                    _mark_denied_signals(exc.denied_fields, unavailable_signals, plan_notices)
                    denied_roots = {f.split(".")[0] for f in exc.denied_fields}
                    next_fields = [f for f in current_fields if f.split(".")[0] not in denied_roots]
                    if len(next_fields) < len(current_fields):
                        current_fields = next_fields
                        continue
                # Even company search endpoint blocked
                raise CrustdataAPIError(
                    "Company Search is not available on your Crustdata plan (403).",
                    status_code=403,
                    error_type="permission_error",
                ) from exc

        stage1_companies = ((stage1_result.data if stage1_result else {}) or {}).get("companies") or []
        signals_repository.set_cached_response(
            db,
            cache_key=stage1_cache_key,
            endpoint="/company/search",
            payload={
                "companies": stage1_companies,
                "unavailable_signals": sorted(unavailable_signals),
            },
            credits_used=stage1_result.credits_used if stage1_result else 0.0,
        )

    deduped_stage1 = deduplicate_stage1_companies(stage1_companies)
    if not deduped_stage1:
        saved_empty = signals_repository.save_signal_search(
            db,
            filters=filters_dict,
            status="completed",
            credits_used=credits_used,
            cache_hits=cache_hits,
            prospects_data=[],
        )
        return _serialize_search_response(saved_empty, sorted(plan_notices))

    preferred_sizes = config.get("jaarvis_fit", {}).get("preferred_size_ranges", [])
    ranked_stage1 = sorted(
        deduped_stage1,
        key=lambda item: score_stage1_candidate(item, preferred_sizes),
        reverse=True,
    )[: request.limit]

    stage1_by_id: dict[int, dict[str, Any]] = {}
    candidate_ids: list[int] = []
    for item in ranked_stage1:
        cid = item.get("crustdata_company_id")
        if cid is not None:
            cid_int = int(cid)
            stage1_by_id[cid_int] = item
            candidate_ids.append(cid_int)

    # --- STAGE 2A: Paid /company/enrich ONLY for top N candidates (per-company cached) ---
    requested_enrich_fields = _select_stage2_enrich_fields(request.signal_types)
    enrich_by_id: dict[int, dict[str, Any]] = {}
    uncached_enrich_ids: list[int] = []

    for cid in candidate_ids:
        ekey = signals_repository.make_cache_key(
            "company_enrich",
            {"cid": cid, "fields": sorted(requested_enrich_fields)},
        )
        c_entry = None if request.force_refresh else signals_repository.get_cached_response(db, ekey)
        if c_entry is not None and isinstance(c_entry.payload, dict):
            enrich_by_id[cid] = c_entry.payload.get("company_data") or {}
            for sig in c_entry.payload.get("unavailable_signals") or []:
                unavailable_signals.add(sig)
                plan_notices.add(f"Signal '{sig}' is not available on your Crustdata plan (403).")
            cache_hits += 1
        else:
            uncached_enrich_ids.append(cid)

    if uncached_enrich_ids:
        active_enrich_fields = list(requested_enrich_fields)
        enrich_unavail: set[str] = set()
        enrich_res = None
        for _attempt in range(3):
            if not active_enrich_fields:
                break
            try:
                enrich_res = client.enrich_companies_by_ids(
                    crustdata_company_ids=uncached_enrich_ids,
                    fields=active_enrich_fields,
                )
                credits_used += enrich_res.credits_used
                break
            except CrustdataPermissionError as exc:
                if exc.denied_fields:
                    _mark_denied_signals(exc.denied_fields, enrich_unavail, plan_notices)
                    unavailable_signals.update(enrich_unavail)
                    denied_roots = {f.split(".")[0] for f in exc.denied_fields}
                    next_fields = [f for f in active_enrich_fields if f.split(".")[0] not in denied_roots]
                    if len(next_fields) < len(active_enrich_fields):
                        active_enrich_fields = next_fields
                        continue
                # Entire /company/enrich denied -> mark enrich-only signals unavailable on plan
                for sig in ("funding", "news", "technology", "headcount_growth", "people", "social_posts"):
                    if sig in request.signal_types:
                        enrich_unavail.add(sig)
                        unavailable_signals.add(sig)
                plan_notices.add("Company Enrich is not available on your Crustdata plan (403).")
                break

        raw_enrich_list = (enrich_res.data if enrich_res else []) or []
        per_company_credits = (
            (enrich_res.credits_used / len(uncached_enrich_ids))
            if enrich_res and uncached_enrich_ids
            else 0.0
        )
        matched_map: dict[int, dict[str, Any]] = {}
        if isinstance(raw_enrich_list, list):
            for entry in raw_enrich_list:
                if not isinstance(entry, dict):
                    continue
                try:
                    matched_cid = int(entry.get("matched_on"))
                except (TypeError, ValueError):
                    continue
                matches = entry.get("matches") or []
                company_data = (matches[0].get("company_data") if matches else {}) or {}
                matched_map[matched_cid] = company_data

        for cid in uncached_enrich_ids:
            company_data = matched_map.get(cid, {})
            enrich_by_id[cid] = company_data
            ekey = signals_repository.make_cache_key(
                "company_enrich",
                {"cid": cid, "fields": sorted(requested_enrich_fields)},
            )
            signals_repository.set_cached_response(
                db,
                cache_key=ekey,
                endpoint="/company/enrich",
                payload={
                    "company_data": company_data,
                    "unavailable_signals": sorted(enrich_unavail),
                },
                credits_used=per_company_credits,
            )

    cutoff_str = (datetime.now(timezone.utc) - timedelta(days=request.recency_days)).strftime("%Y-%m-%d")
    selected_set = set(request.signal_types)

    # --- STAGE 2B: Hiring (/job/search) per company cache + batched query ---
    jobs_by_id: dict[int, list[dict[str, Any]]] = {cid: [] for cid in candidate_ids}
    if "hiring" in selected_set and candidate_ids:
        uncached_job_ids: list[int] = []
        for cid in candidate_ids:
            jkey = signals_repository.make_cache_key(
                "job_search",
                {"cid": cid, "recency_days": request.recency_days},
            )
            j_cached = None if request.force_refresh else signals_repository.get_cached_response(db, jkey)
            if j_cached is not None and isinstance(j_cached.payload, dict):
                jobs_by_id[cid] = j_cached.payload.get("jobs") or []
                if j_cached.payload.get("plan_denied"):
                    unavailable_signals.add("hiring")
                    plan_notices.add("Job Search (/job/search) is not available on your Crustdata plan (403).")
                cache_hits += 1
            else:
                uncached_job_ids.append(cid)

        if uncached_job_ids:
            job_denied = False
            try:
                job_res = client.search_jobs(
                    filters={
                        "op": "and",
                        "conditions": [
                            {"field": "company.basic_info.company_id", "type": "in", "value": uncached_job_ids},
                            {"field": "metadata.date_added", "type": "=>", "value": cutoff_str},
                        ],
                    },
                    fields=[
                        "job_details.title",
                        "job_details.url",
                        "job_details.category",
                        "company.basic_info.company_id",
                        "company.basic_info.crustdata_company_id",
                        "metadata.date_added",
                        "location.country",
                    ],
                    sorts=[{"field": "metadata.date_added", "order": "desc"}],
                    limit=min(len(uncached_job_ids) * 10, 100),
                )
                credits_used += job_res.credits_used
                all_jobs = (job_res.data or {}).get("jobs") or []
                for job in all_jobs:
                    comp_basic = (job.get("company") or {}).get("basic_info") or {}
                    job_cid = comp_basic.get("crustdata_company_id") or comp_basic.get("company_id")
                    if job_cid is not None and int(job_cid) in jobs_by_id:
                        jobs_by_id[int(job_cid)].append(job)
                per_co_job_credits = job_res.credits_used / len(uncached_job_ids)
            except CrustdataPermissionError:
                job_denied = True
                per_co_job_credits = 0.0
                unavailable_signals.add("hiring")
                plan_notices.add("Job Search (/job/search) is not available on your Crustdata plan (403).")
            except CrustdataAPIError as exc:
                per_co_job_credits = 0.0
                plan_notices.add(f"Job Search notice: {exc}")

            for cid in uncached_job_ids:
                jkey = signals_repository.make_cache_key(
                    "job_search",
                    {"cid": cid, "recency_days": request.recency_days},
                )
                signals_repository.set_cached_response(
                    db,
                    cache_key=jkey,
                    endpoint="/job/search",
                    payload={"jobs": jobs_by_id[cid], "plan_denied": job_denied},
                    credits_used=per_co_job_credits,
                )

    # --- STAGE 2C: Social Posts (/social_post/search) per company cache + batched query ---
    social_by_id: dict[int, list[dict[str, Any]]] = {cid: [] for cid in candidate_ids}
    if "social_posts" in selected_set and candidate_ids:
        uncached_social_ids: list[int] = []
        for cid in candidate_ids:
            skey = signals_repository.make_cache_key(
                "social_search",
                {"cid": cid, "recency_days": request.recency_days},
            )
            s_cached = None if request.force_refresh else signals_repository.get_cached_response(db, skey)
            if s_cached is not None and isinstance(s_cached.payload, dict):
                social_by_id[cid] = s_cached.payload.get("posts") or []
                if s_cached.payload.get("plan_denied"):
                    unavailable_signals.add("social_posts")
                    plan_notices.add("Social Post Search (/social_post/search) is not available on your Crustdata plan (403).")
                cache_hits += 1
            else:
                uncached_social_ids.append(cid)

        if uncached_social_ids:
            social_denied = False
            try:
                social_res = client.search_social_posts(
                    filters={
                        "op": "and",
                        "conditions": [
                            {"field": "actor.crustdata_entity_id", "type": "in", "value": uncached_social_ids},
                            {"field": "date_posted", "type": "=>", "value": cutoff_str},
                        ],
                    },
                    fields=[
                        "share_url",
                        "text",
                        "date_posted",
                        "post_type",
                        "actor.crustdata_entity_id",
                        "actor.name",
                        "actor.title",
                        "actor.company_name",
                        "engagement.total_reactions",
                    ],
                    sorts=[{"field": "date_posted", "order": "desc"}],
                    limit=min(len(uncached_social_ids) * 3, 25),
                )
                credits_used += social_res.credits_used
                posts = (social_res.data or {}).get("posts") or []
                for post in posts:
                    actor = post.get("actor") or {}
                    ent_id = actor.get("crustdata_entity_id")
                    if ent_id is not None and int(ent_id) in social_by_id:
                        social_by_id[int(ent_id)].append(post)
                per_co_social_credits = social_res.credits_used / len(uncached_social_ids)
            except CrustdataPermissionError:
                social_denied = True
                per_co_social_credits = 0.0
                unavailable_signals.add("social_posts")
                plan_notices.add("Social Post Search (/social_post/search) is not available on your Crustdata plan (403).")
            except CrustdataAPIError as exc:
                per_co_social_credits = 0.0
                plan_notices.add(f"Social Post Search notice: {exc}")

            for cid in uncached_social_ids:
                skey = signals_repository.make_cache_key(
                    "social_search",
                    {"cid": cid, "recency_days": request.recency_days},
                )
                signals_repository.set_cached_response(
                    db,
                    cache_key=skey,
                    endpoint="/social_post/search",
                    payload={"posts": social_by_id[cid], "plan_denied": social_denied},
                    credits_used=per_co_social_credits,
                )

    # --- STAGE 2D: People leadership signals (/person/search, NO contact fields -> no contact enrich fee) ---
    people_by_id: dict[int, list[dict[str, Any]]] = {cid: [] for cid in candidate_ids}
    if "people" in selected_set and candidate_ids:
        uncached_people_ids: list[int] = []
        for cid in candidate_ids:
            pkey = signals_repository.make_cache_key(
                "person_leadership",
                {"cid": cid, "recency_days": request.recency_days},
            )
            p_cached = None if request.force_refresh else signals_repository.get_cached_response(db, pkey)
            if p_cached is not None and isinstance(p_cached.payload, dict):
                people_by_id[cid] = p_cached.payload.get("profiles") or []
                if p_cached.payload.get("plan_denied"):
                    unavailable_signals.add("people")
                    plan_notices.add("Person Search (/person/search) is not available on your Crustdata plan (403).")
                cache_hits += 1
            else:
                uncached_people_ids.append(cid)

        if uncached_people_ids:
            people_denied = False
            try:
                p_res = client.search_people(
                    filters={
                        "op": "and",
                        "conditions": [
                            {
                                "field": "experience.employment_details.current.company_id",
                                "type": "in",
                                "value": uncached_people_ids,
                            },
                            {
                                "field": "experience.employment_details.current.start_date",
                                "type": "=>",
                                "value": cutoff_str,
                            },
                        ],
                    },
                    fields=["crustdata_person_id", "basic_profile", "experience", "social_handles"],
                    sorts=[{"field": "experience.employment_details.start_date", "order": "desc"}],
                    limit=min(len(uncached_people_ids) * 4, 25),
                )
                credits_used += p_res.credits_used
                profiles = (p_res.data or {}).get("profiles") or []
                for prof in profiles:
                    curr = ((prof.get("experience") or {}).get("employment_details") or {}).get("current") or []
                    matched_cids: set[int] = set()
                    for role in curr:
                        rcid = role.get("company_id")
                        if rcid is not None and int(rcid) in people_by_id:
                            matched_cids.add(int(rcid))
                    for mcid in matched_cids:
                        people_by_id[mcid].append(prof)
                per_co_people_credits = p_res.credits_used / len(uncached_people_ids)
            except CrustdataPermissionError:
                people_denied = True
                per_co_people_credits = 0.0
                unavailable_signals.add("people")
                plan_notices.add("Person Search (/person/search) is not available on your Crustdata plan (403).")
            except CrustdataAPIError as exc:
                per_co_people_credits = 0.0
                plan_notices.add(f"Person Search notice: {exc}")

            for cid in uncached_people_ids:
                pkey = signals_repository.make_cache_key(
                    "person_leadership",
                    {"cid": cid, "recency_days": request.recency_days},
                )
                signals_repository.set_cached_response(
                    db,
                    cache_key=pkey,
                    endpoint="/person/search",
                    payload={"profiles": people_by_id[cid], "plan_denied": people_denied},
                    credits_used=per_co_people_credits,
                )

    # --- STAGE 3: Score, Shortlist, and Hydrate Cached Contact Status (WITHOUT auto-revealing) ---
    scored_prospects: list[dict[str, Any]] = []
    for item in ranked_stage1:
        cid = item.get("crustdata_company_id")
        cid_int = int(cid) if cid is not None else None
        scored = extract_company_signals(
            company_id=cid_int,
            enrich_record=enrich_by_id.get(cid_int, {}) if cid_int is not None else {},
            search_record=item,
            job_records=jobs_by_id.get(cid_int, []) if cid_int is not None else [],
            social_records=social_by_id.get(cid_int, []) if cid_int is not None else [],
            people_records=people_by_id.get(cid_int, []) if cid_int is not None else [],
            selected_signal_types=request.signal_types,
            recency_days=request.recency_days,
            unavailable_signals=unavailable_signals,
            config=config,
        )
        scored_prospects.append(scored)

    # Sort descending by score and cap shortlist
    scored_prospects.sort(key=lambda row: row["total_score"], reverse=True)
    max_shortlist = int(config.get("shortlist", {}).get("max_companies", 5))
    shortlisted_ids: list[int] = []
    shortlist_assigned = 0
    for row in scored_prospects:
        if row["shortlisted"] and shortlist_assigned < max_shortlist:
            shortlist_assigned += 1
            if row.get("crustdata_company_id") is not None:
                shortlisted_ids.append(int(row["crustdata_company_id"]))
        else:
            row["shortlisted"] = False
            row["contacts"] = []  # Decision-makers only for shortlisted companies

    # If a shortlisted company still has no candidate decision-makers (e.g., enrich.people empty), fetch candidates ONLY for shortlisted IDs (NO email reveal)
    shortlisted_needing_dm = [
        row for row in scored_prospects if row["shortlisted"] and not row["contacts"] and row.get("crustdata_company_id")
    ]
    if shortlisted_needing_dm:
        dm_cids = [int(row["crustdata_company_id"]) for row in shortlisted_needing_dm]
        dm_by_id: dict[int, list[dict[str, Any]]] = {cid: [] for cid in dm_cids}
        uncached_dm_cids: list[int] = []
        for cid in dm_cids:
            dm_key = signals_repository.make_cache_key("shortlist_dm_candidates", {"cid": cid})
            dm_cached = None if request.force_refresh else signals_repository.get_cached_response(db, dm_key)
            if dm_cached is not None and isinstance(dm_cached.payload, dict):
                dm_by_id[cid] = dm_cached.payload.get("profiles") or []
                cache_hits += 1
            else:
                uncached_dm_cids.append(cid)

        if uncached_dm_cids:
            try:
                dm_res = client.search_people(
                    filters={
                        "op": "and",
                        "conditions": [
                            {
                                "field": "experience.employment_details.current.company_id",
                                "type": "in",
                                "value": uncached_dm_cids,
                            },
                            {
                                "op": "or",
                                "conditions": [
                                    {"field": "experience.employment_details.current.title", "type": "(.)", "value": kw}
                                    for kw in ("Chief", "CIO", "CTO", "COO", "Head of IT", "Head of Operations", "IT Director", "CEO")
                                ],
                            },
                        ],
                    },
                    fields=["crustdata_person_id", "basic_profile", "experience", "social_handles"],
                    sorts=[{"field": "professional_network.connections", "order": "desc"}],
                    limit=min(len(uncached_dm_cids) * 4, 25),
                )
                credits_used += dm_res.credits_used
                for prof in (dm_res.data or {}).get("profiles") or []:
                    curr = ((prof.get("experience") or {}).get("employment_details") or {}).get("current") or []
                    for role in curr:
                        rcid = role.get("company_id")
                        if rcid is not None and int(rcid) in dm_by_id:
                            dm_by_id[int(rcid)].append(prof)
                            break
                per_dm_credits = dm_res.credits_used / len(uncached_dm_cids)
            except CrustdataPermissionError:
                per_dm_credits = 0.0
                plan_notices.add("Person Search (/person/search) for shortlist contacts is not available on your Crustdata plan (403).")
            except CrustdataAPIError:
                per_dm_credits = 0.0

            for cid in uncached_dm_cids:
                dm_key = signals_repository.make_cache_key("shortlist_dm_candidates", {"cid": cid})
                signals_repository.set_cached_response(
                    db,
                    cache_key=dm_key,
                    endpoint="/person/search",
                    payload={"profiles": dm_by_id[cid]},
                    credits_used=per_dm_credits,
                )

        for row in shortlisted_needing_dm:
            cid = int(row["crustdata_company_id"])
            extra_profiles = dm_by_id.get(cid, [])
            if extra_profiles:
                re_scored = extract_company_signals(
                    company_id=cid,
                    enrich_record=enrich_by_id.get(cid, {}),
                    search_record=stage1_by_id.get(cid, {}),
                    job_records=[],
                    social_records=[],
                    people_records=extra_profiles,
                    selected_signal_types=[],
                    recency_days=request.recency_days,
                    unavailable_signals=set(),
                    config=config,
                )
                row["contacts"] = re_scored["contacts"]

    # Attach already-cached contact email reveals for shortlisted decision-makers (0 extra credits!)
    for row in scored_prospects:
        if not row["shortlisted"]:
            continue
        hydrated_contacts: list[dict[str, Any]] = []
        for contact in row.get("contacts") or []:
            pid = contact.get("crustdata_person_id")
            if pid is not None:
                c_key = _contact_cache_key(int(pid), verified=True)
                cached_contact = signals_repository.get_cached_response(db, c_key)
                if cached_contact is None:
                    cached_contact = signals_repository.get_cached_response(
                        db, _contact_cache_key(int(pid), verified=False)
                    )
                if cached_contact is not None and isinstance(cached_contact.payload, dict):
                    hydrated = dict(contact)
                    hydrated["business_email"] = cached_contact.payload.get("business_email")
                    hydrated["email_verification_status"] = cached_contact.payload.get("email_verification_status")
                    hydrated["email_status"] = (
                        "cached"
                        if hydrated["business_email"]
                        else cached_contact.payload.get("email_status", "no data")
                    )
                    hydrated["cached"] = True
                    hydrated_contacts.append(hydrated)
                    cache_hits += 1
                    continue
            hydrated_contacts.append(contact)
        row["contacts"] = hydrated_contacts

    saved = signals_repository.save_signal_search(
        db,
        filters=filters_dict,
        status="completed",
        credits_used=credits_used,
        cache_hits=cache_hits,
        prospects_data=scored_prospects,
    )
    return _serialize_search_response(saved, sorted(plan_notices))


def _contact_cache_key(person_id: int, *, verified: bool) -> str:
    return signals_repository.make_cache_key(
        "person_contact_enrich",
        {"person_id": int(person_id), "verified": bool(verified)},
    )


def _resolve_contact_reveal_rate(
    db: Session,
    client: Optional[CrustdataClient],
    *,
    verified: bool,
) -> tuple[float, str]:
    """Read live per-contact rate from GET /account/endpoints (cached) or documented fallback."""
    cfg = load_scoring_config().get("contact_reveal_pricing", {})
    default_base = float(cfg.get("business_email_credits", 1.0))
    default_verified = float(cfg.get("verified_addon_credits", 0.5))
    fallback_rate = default_base + (default_verified if verified else 0.0)

    if client is None:
        return fallback_rate, "crustdata_documented_list_price"

    cache_key = "account_endpoint_pricing:/person/contact/enrich"
    cached = signals_repository.get_cached_response(db, cache_key)
    endpoint_info: Optional[dict[str, Any]] = None
    if cached is not None and isinstance(cached.payload, dict):
        endpoint_info = cached.payload
    else:
        try:
            res = client.get_endpoint_permissions(path="/person/contact/enrich")
            endpoints = (res.data or {}).get("endpoints") or []
            if endpoints and isinstance(endpoints[0], dict):
                endpoint_info = endpoints[0]
                signals_repository.set_cached_response(
                    db,
                    cache_key=cache_key,
                    endpoint="/account/endpoints",
                    payload=endpoint_info,
                    credits_used=0.0,
                )
        except CrustdataAPIError:
            endpoint_info = None

    if endpoint_info:
        if endpoint_info.get("status") == "disabled":
            return 0.0, "plan_disabled"
        for pf in endpoint_info.get("premium_fields") or []:
            if pf.get("field") == "contact.business_emails" and isinstance(pf.get("credits"), (int, float)):
                base_email = float(pf["credits"])
                return base_email + (default_verified if verified else 0.0), "crustdata_account_pricing"

    return fallback_rate, "crustdata_documented_list_price"


def quote_contact_reveal(
    db: Session,
    request: ContactRevealQuoteRequest,
    client: Optional[CrustdataClient] = None,
) -> ContactRevealQuoteResponse:
    """Compute credit cost for revealing business emails BEFORE executing any paid API call."""
    prospect = signals_repository.get_prospect(db, request.prospect_id)
    if prospect is None:
        raise SalesSignalProspectNotFoundError("Sales signal prospect not found.")

    cached_count = 0
    uncached_count = 0
    for pid in request.person_ids:
        entry = signals_repository.get_cached_response(db, _contact_cache_key(pid, verified=request.verified))
        if entry is None and not request.verified:
            entry = signals_repository.get_cached_response(db, _contact_cache_key(pid, verified=True))
        if entry is not None:
            cached_count += 1
        else:
            uncached_count += 1

    per_contact_rate, pricing_source = _resolve_contact_reveal_rate(
        db, client, verified=request.verified
    )
    estimated = round(uncached_count * per_contact_rate, 2)
    return ContactRevealQuoteResponse(
        prospect_id=prospect.id,
        company_name=prospect.company_name,
        total_contacts=len(request.person_ids),
        cached_contacts=cached_count,
        uncached_contacts=uncached_count,
        credits_per_uncached_contact=per_contact_rate,
        estimated_credits=estimated,
        verified=request.verified,
        pricing_source=pricing_source,
    )


def confirm_contact_reveal(
    db: Session,
    request: ContactRevealRequest,
    client: CrustdataClient,
) -> ContactRevealResponse:
    """Reveal business emails ONLY after explicit confirmation, using cache to prevent double charges."""
    if not request.confirm:
        raise ContactRevealConfirmationError(
            "Explicit user confirmation (confirm=true) is required before revealing contact emails."
        )

    prospect = signals_repository.get_prospect(db, request.prospect_id)
    if prospect is None:
        raise SalesSignalProspectNotFoundError("Sales signal prospect not found.")

    credits_used = 0.0
    cache_hits = 0
    resolved_by_pid: dict[int, dict[str, Any]] = {}
    uncached_pids: list[int] = []

    for pid in request.person_ids:
        entry = signals_repository.get_cached_response(db, _contact_cache_key(pid, verified=request.verified))
        if entry is None and not request.verified:
            entry = signals_repository.get_cached_response(db, _contact_cache_key(pid, verified=True))
        if entry is not None and isinstance(entry.payload, dict):
            resolved_by_pid[pid] = dict(entry.payload)
            cache_hits += 1
        else:
            uncached_pids.append(pid)

    plan_status: str = "ok"
    message: Optional[str] = None

    if uncached_pids:
        try:
            res = client.enrich_person_contacts(
                crustdata_person_ids=uncached_pids,
                verified=request.verified,
            )
            credits_used += res.credits_used
            per_pid_credit = res.credits_used / len(uncached_pids)

            raw_results = res.data if isinstance(res.data, list) else []
            matched_by_pid: dict[int, dict[str, Any]] = {}
            for item in raw_results:
                if not isinstance(item, dict):
                    continue
                try:
                    matched_pid = int(item.get("matched_on"))
                except (TypeError, ValueError):
                    continue
                matches = item.get("matches") or []
                email_val: Optional[str] = None
                ver_status: Optional[str] = None
                if matches and isinstance(matches[0], dict):
                    contact_obj = matches[0].get("contact") or {}
                    emails = contact_obj.get("business_emails") or []
                    if emails and isinstance(emails[0], dict):
                        email_val = emails[0].get("email")
                        ver_status = emails[0].get("status")
                matched_by_pid[matched_pid] = {
                    "business_email": email_val,
                    "email_verification_status": ver_status,
                    "email_status": "revealed" if email_val else "no data",
                }

            for pid in uncached_pids:
                payload = matched_by_pid.get(
                    pid,
                    {
                        "business_email": None,
                        "email_verification_status": None,
                        "email_status": "no data",
                    },
                )
                resolved_by_pid[pid] = payload
                signals_repository.set_cached_response(
                    db,
                    cache_key=_contact_cache_key(pid, verified=request.verified),
                    endpoint="/person/contact/enrich",
                    payload=payload,
                    credits_used=per_pid_credit,
                )
        except CrustdataPermissionError:
            plan_status = "not available on plan"
            message = "Contact email enrichment (/person/contact/enrich) is not available on your Crustdata plan (403)."
            for pid in uncached_pids:
                resolved_by_pid[pid] = {
                    "business_email": None,
                    "email_verification_status": None,
                    "email_status": "not available on plan",
                }

    updated_contacts: list[dict[str, Any]] = []
    for raw_c in prospect.contacts or []:
        updated = dict(raw_c)
        pid = updated.get("crustdata_person_id")
        if pid is not None and int(pid) in resolved_by_pid:
            info = resolved_by_pid[int(pid)]
            updated["business_email"] = info.get("business_email")
            updated["email_verification_status"] = info.get("email_verification_status")
            updated["email_status"] = info.get("email_status", "no data")
            if info.get("email_status") == "revealed" and int(pid) not in uncached_pids:
                updated["email_status"] = "cached"
                updated["cached"] = True
            else:
                updated["cached"] = int(pid) not in uncached_pids
        updated_contacts.append(updated)

    saved_prospect = signals_repository.update_prospect_contacts(db, prospect, updated_contacts)
    return ContactRevealResponse(
        prospect=_serialize_prospect(saved_prospect),
        credits_used=round(credits_used, 4),
        cache_hits=cache_hits,
        plan_status=plan_status,  # type: ignore[arg-type]
        message=message,
    )


def _serialize_prospect(row: Any) -> SalesSignalProspectResponse:
    return SalesSignalProspectResponse(
        id=row.id,
        crustdata_company_id=row.crustdata_company_id,
        company_name=row.company_name,
        domain=row.domain,
        website=row.website,
        country=row.country,
        state=row.state,
        city=row.city,
        industry=row.industry,
        employee_count_range=row.employee_count_range,
        employee_count=row.employee_count,
        shortlisted=bool(row.shortlisted),
        total_score=row.total_score,
        score_breakdown=row.score_breakdown,
        why_now=row.why_now,
        suggested_service_hypothesis=row.suggested_service_hypothesis,
        latest_signal_date=row.latest_signal_date or "no data",
        signal_tags=row.signal_tags or [],
        signal_statuses=row.signal_statuses or {},
        signals=row.signals or [],
        technologies=row.technologies or [],
        contacts=[DecisionMakerContact.model_validate(c) for c in (row.contacts or [])],
    )


def _serialize_search_response(search: Any, plan_notices: Optional[list[str]] = None) -> SalesSignalSearchResponse:
    ordered_prospects = sorted(
        search.prospects or [],
        key=lambda row: row.total_score,
        reverse=True,
    )
    return SalesSignalSearchResponse(
        search=SavedSignalSearchSummary.model_validate(search),
        prospects=[_serialize_prospect(item) for item in ordered_prospects],
        plan_notices=plan_notices or [],
    )


def list_saved_searches(db: Session, limit: int = 25) -> list[SavedSignalSearchSummary]:
    """List saved Sales Signals searches newest first."""
    return [
        SavedSignalSearchSummary.model_validate(row)
        for row in signals_repository.list_signal_searches(db, limit=limit)
    ]


def get_saved_search_detail(db: Session, search_id: UUID) -> SalesSignalSearchResponse:
    """Return a single saved Sales Signals search with its ranked prospects."""
    search = signals_repository.get_signal_search(db, search_id)
    if search is None:
        raise SalesSignalSearchNotFoundError("Saved sales signal search not found.")
    notices = _derive_notices_from_prospects(search.prospects or [])
    return _serialize_search_response(search, notices)


def _derive_notices_from_prospects(prospects: list[Any]) -> list[str]:
    unavail: set[str] = set()
    for p in prospects:
        for sig, status in (p.signal_statuses or {}).items():
            if status == "not available on plan":
                unavail.add(sig)
    return [
        f"Signal '{sig}' is not available on your Crustdata plan (403)."
        for sig in sorted(unavail)
    ]


def build_search_csv(db: Session, search_id: UUID) -> tuple[str, str]:
    """Build RFC 4180 CSV export string and suggested filename for a saved Sales Signals search."""
    search = signals_repository.get_signal_search(db, search_id)
    if search is None:
        raise SalesSignalSearchNotFoundError("Saved sales signal search not found.")

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Rank",
            "Company Name",
            "Total Score",
            "Shortlisted",
            "Country",
            "State",
            "City",
            "Industry",
            "Employee Size",
            "Latest Signal Date",
            "Signal Tags",
            "Signal Statuses",
            "Why Now",
            "Suggested Jaarvis Service (Hypothesis)",
            "Jaarvis Fit Score",
            "Signal Strength Score",
            "Freshness Score",
            "Independent Signals Score",
            "Technologies",
            "Signals Evidence",
            "Decision Makers",
            "Domain",
            "Website",
        ]
    )

    ordered = sorted(search.prospects or [], key=lambda r: r.total_score, reverse=True)
    for idx, row in enumerate(ordered, start=1):
        bd = row.score_breakdown or {}
        statuses_str = "; ".join(
            f"{k}: {v}" for k, v in (row.signal_statuses or {}).items()
        ) or "no data"
        evidence_str = " | ".join(
            f"[{s.get('signal_type')}] {s.get('title')} ({s.get('date', 'no data')}, {s.get('source', 'no data')})"
            for s in (row.signals or [])
        ) or "no data"
        contacts_str = " | ".join(
            f"{c.get('name')} ({c.get('title') or 'Unknown title'}) - "
            f"{c.get('business_email') or c.get('email_status', 'locked')}"
            for c in (row.contacts or [])
        ) or ("none found" if row.shortlisted else "not shortlisted")

        writer.writerow(
            [
                idx,
                row.company_name,
                row.total_score,
                "Yes" if row.shortlisted else "No",
                row.country or "no data",
                row.state or "no data",
                row.city or "no data",
                row.industry or "no data",
                row.employee_count_range or row.employee_count or "no data",
                row.latest_signal_date or "no data",
                ", ".join(row.signal_tags or []) or "none",
                statuses_str,
                row.why_now,
                row.suggested_service_hypothesis,
                bd.get("jaarvis_fit", 0),
                bd.get("signal_strength", 0),
                bd.get("freshness", 0),
                bd.get("independent_signals", 0),
                ", ".join(row.technologies or []) or "no data",
                evidence_str,
                contacts_str,
                row.domain or "no data",
                row.website or "no data",
            ]
        )

    filename = f"sales-signals-{search.id}.csv"
    return output.getvalue(), filename
