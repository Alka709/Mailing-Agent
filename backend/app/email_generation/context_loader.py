"""Local loader for Jaarvis product-marketing context and selectively retrieved cold-email skill."""

from dataclasses import dataclass
from pathlib import Path

from app.research.models import CompanyResearch

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
EMAIL_PERSONALIZATION_DIR = BACKEND_DIR / "agents" / "email_personalization"
COLD_EMAIL_SKILL_DIR = EMAIL_PERSONALIZATION_DIR / "skills" / "cold-email"
REFERENCES_DIR = COLD_EMAIL_SKILL_DIR / "references"


class EmailContextMissingError(RuntimeError):
    """Raised when required local product-marketing or skill files cannot be found."""


@dataclass(slots=True)
class LoadedEmailSkillContext:
    """Self-contained product marketing context and cold-email skill instructions."""

    product_marketing: str
    skill_instructions: str
    selected_references: dict[str, str]
    operational_spec: str = ""


def _resolve_product_marketing_path() -> Path:
    """Locate product-marketing.md without duplicating or modifying source files."""
    candidates = [
        EMAIL_PERSONALIZATION_DIR / "product-marketing.md",
        COLD_EMAIL_SKILL_DIR / "product-marketing.md",
    ]
    for path in candidates:
        if path.is_file():
            return path
    raise EmailContextMissingError(
        "Could not locate product-marketing.md in backend/agents/email_personalization/."
    )


def _read_required_markdown(path: Path, label: str) -> str:
    if not path.is_file():
        raise EmailContextMissingError(f"Required {label} file is missing: {path}")
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        raise EmailContextMissingError(f"Required {label} file is empty: {path}")
    return content


def _extract_sections(markdown_text: str, wanted_prefixes: tuple[str, ...]) -> str:
    """Extract only markdown H2 sections matching wanted_prefixes, preserving exact wording."""
    sections = markdown_text.split("\n## ")
    picked: list[str] = []
    for raw_sec in sections[1:]:
        heading = f"## {raw_sec.splitlines()[0].strip()}"
        if any(heading.startswith(prefix) for prefix in wanted_prefixes):
            picked.append(f"## {raw_sec.strip()}")
    return "\n\n".join(picked) if picked else markdown_text


def _extract_core_skill_instructions(skill_text: str) -> str:
    """Keep only drafting-relevant sections from SKILL.md so core rules stay salient."""
    wanted = (
        "## Jarvis Input Contract",
        "## Writing Principles",
        "## Voice & Tone",
        "## Structure & Frameworks",
        "## Subject Lines",
        "## Segment & Multi-Contact Discipline",
        "## Quality Check",
        "## What to Avoid",
    )
    extracted = _extract_sections(skill_text, wanted)
    return f"# Cold Email Writing\n\n{extracted}" if not extracted.startswith("# ") else extracted


def _extract_relevant_personalization(personalization_text: str) -> str:
    """Extract levels, openers, anti-patterns, and AI grounding rules."""
    return _extract_sections(
        personalization_text,
        (
            "## Four Levels of Personalization",
            "## Observation-Based Openers",
            "## What Feels Fake",
            "## The \"So What?\" Test",
            "## Personalizing With AI",
        ),
    )


def _extract_relevant_frameworks(frameworks_text: str, research: CompanyResearch) -> str:
    """Select up to 3 copywriting frameworks best matched to the prospect profile."""
    combined = " ".join(
        filter(
            None,
            [
                research.industries_served,
                research.business_activities,
                research.projects_and_developments,
                research.business_challenges,
            ],
        )
    ).lower()

    selected_headings: list[str] = ["## PAS — Problem, Agitate, Solution"]
    if any(k in combined for k in ("software", "saas", "engineering", "it", "finance", "logistics", "transport")):
        selected_headings.append("## ACCA — Awareness, Comprehension, Conviction, Action")
    if any(k in combined for k in ("launch", "expansion", "new", "announced", "partnership", "project")):
        selected_headings.append("## PPP — Praise, Picture, Push")
    if len(selected_headings) < 3 and any(k in combined for k in ("manual", "legacy", "spreadsheet", "transformation")):
        selected_headings.append("## BAB — Before, After, Bridge")
    if len(selected_headings) < 3:
        selected_headings.append("## QVC — Question, Value, CTA")

    sections = frameworks_text.split("\n## ")
    preamble = sections[0].strip()
    picked = [preamble]
    for raw_sec in sections[1:]:
        heading_line = f"## {raw_sec.splitlines()[0].strip()}"
        if any(heading_line.startswith(target) for target in selected_headings[:3]):
            picked.append(f"## {raw_sec.strip()}")

    return "\n\n".join(picked)


def _extract_relevant_benchmarks(benchmarks_text: str, research: CompanyResearch) -> str:
    """Extract brevity rules, top mistakes, and matching cultural calibration if applicable."""
    base = _extract_sections(
        benchmarks_text,
        (
            "## Performance Levers",
            "## Top 15 Writing Mistakes",
            "## Cultural Calibration",
        ),
    )
    markets = (research.geographic_markets or "").strip()
    if markets:
        return f"{base}\n\nProspect Geographic Markets (calibrate tone accordingly): {markets}"
    return base


def _extract_relevant_outbound_play(plays_text: str, research: CompanyResearch) -> str:
    """Select the single outbound play most relevant to cold prospect outreach."""
    combined = " ".join(
        filter(None, [research.business_activities, research.products_services, research.outreach_findings])
    ).lower()
    if any(k in combined for k in ("website", "pricing", "ecommerce", "e-commerce", "agency")):
        return _extract_sections(plays_text, ("## 1. Value-First Teardown", "## 3. Problem-Led Cold Outbound"))
    return _extract_sections(plays_text, ("## 3. Problem-Led Cold Outbound",))


def _build_operational_spec(research: CompanyResearch) -> str:
    """Build a concise 2-3KB operational cold-email spec for the LLM system prompt."""
    markets = (research.geographic_markets or "").strip() or "Not specified"
    return (
        "## Cold-Email Operational Spec (Distilled Skill Rules)\n"
        "### 1. Pre-Writing Reasoning Sequence (Before Writing Subject or Body)\n"
        "1. Classify `prospect_business_model`: `operator` (runs operations using third-party/manual tools), "
        "`software_builder` (builds/sells software, proprietary platforms like TMS/WMS, or SaaS/AI tools), or "
        "`research_org` (non-profit, R&D, testing, or standards institute).\n"
        "2. Pick ONE verified `factual_trigger` from `<PROSPECT_RESEARCH>` (projects, products, geographic expansion, "
        "or concrete challenges). Never turn a fact into flattery ('highlights your commitment', 'impressive', 'making strides').\n"
        "3. Derive `inferred_problem`: conditional operational, integration, or engineering friction for the prospect itself "
        "(never customer-side pain) implied by a verified `factual_trigger`. Do NOT copy generic sales prose or invent unverified news.\n"
        "4. Select ONE `selected_service` matching `product-marketing.md` segment rules:\n"
        "   - Logistics `software_builder` or `research_org`: ERP/CRM/WMS integration, API connectivity, data/AI pipelines, "
        "or extra engineering capacity (NEVER competing fleet, dispatch, or route-optimisation features).\n"
        "   - SaaS/AI `software_builder`: IT staff augmentation (developers, AI engineers, ERP/cloud specialists) "
        "to expand delivery velocity without permanent hiring.\n"
        "   - `operator` with manual/disconnected workflows: matching logistics ops or General SME automation.\n"
        "5. Proof discipline: include at most ONE proof point from `product-marketing.md` ONLY when it fits BOTH "
        "`prospect_business_model` and `inferred_problem`. Fill `why_proof_applies`, or set BOTH `proof_point` and "
        "`why_proof_applies` to `null` and omit proof completely from the email.\n\n"
        "### 2. Copy, Subject & Anti-Tell Rules\n"
        "- **Length & Voice:** Core pitch (before signature) strictly 80-110 words, 3rd-5th grade plain English, "
        "peer-to-peer with contractions, more 'you/your' than 'I/we'. Regional calibration for "
        f"{markets} (AU/NZ/UK: understated & practical; US: direct; DACH: precise).\n"
        "- **Connected Structure:** Factual Observation -> Specific Implied Problem -> [Optional Grounded Proof or 1-line Value] -> "
        "ONE soft reply CTA (e.g. 'Worth a quick chat?' or 'Open to a short call?').\n"
        "- **So-What Check:** If deleting the opening line leaves the rest unchanged, rewrite so the trigger drives the problem.\n"
        "- **Subject:** 2-4 words, ALL LOWERCASE, internal colleague note (never use 'efficiency', 'streamlining', "
        "'solutions', 'insights', 'boost', 'ROI', emojis, numbers, or ALL-CAPS acronyms).\n"
        "- **Hard Bans:** NEVER use 'I noticed', 'Noticed', 'I came across', 'I hope this email finds you well', "
        "'streamline/streamlining', 'leverage', 'seamless', 'synergy', 'unlock', 'boost', 'companies like yours', "
        "'specialize in', 'At Jaarvis Technologies', em dashes ('—'), or 30-minute call asks.\n"
        "- **Greeting & Signature:** Use `{{first_name}}` ONLY in the greeting if first name is missing; never skip due to "
        "missing contact details. Always finish with the exact 5-line Jaarvis sender block + exact unsubscribe line."
    )


def load_email_generation_context(research: CompanyResearch) -> LoadedEmailSkillContext:
    """Load product-marketing.md, verify local skill files, and prepare concise operational spec."""
    pm_path = _resolve_product_marketing_path()
    product_marketing = _read_required_markdown(pm_path, "product-marketing.md")
    raw_skill = _read_required_markdown(
        COLD_EMAIL_SKILL_DIR / "SKILL.md",
        "cold-email SKILL.md",
    )
    skill_instructions = _extract_core_skill_instructions(raw_skill)

    personalization_md = _read_required_markdown(
        REFERENCES_DIR / "personalization.md",
        "references/personalization.md",
    )
    subject_lines_md = _read_required_markdown(
        REFERENCES_DIR / "subject-lines.md",
        "references/subject-lines.md",
    )
    frameworks_md = _read_required_markdown(
        REFERENCES_DIR / "frameworks.md",
        "references/frameworks.md",
    )
    benchmarks_md = _read_required_markdown(
        REFERENCES_DIR / "benchmarks.md",
        "references/benchmarks.md",
    )
    plays_md = _read_required_markdown(
        REFERENCES_DIR / "outbound-plays.md",
        "references/outbound-plays.md",
    )

    selected_references: dict[str, str] = {
        "references/personalization.md": _extract_relevant_personalization(personalization_md),
        "references/subject-lines.md": subject_lines_md,
        "references/frameworks.md": _extract_relevant_frameworks(frameworks_md, research),
        "references/benchmarks.md": _extract_relevant_benchmarks(benchmarks_md, research),
        "references/outbound-plays.md": _extract_relevant_outbound_play(plays_md, research),
    }

    return LoadedEmailSkillContext(
        product_marketing=product_marketing,
        skill_instructions=skill_instructions,
        selected_references=selected_references,
        operational_spec=_build_operational_spec(research),
    )
