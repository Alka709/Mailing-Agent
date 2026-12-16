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
    """Self-contained product marketing context and selectively loaded skill instructions."""

    product_marketing: str
    skill_instructions: str
    selected_references: dict[str, str]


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


def load_email_generation_context(research: CompanyResearch) -> LoadedEmailSkillContext:
    """Load product-marketing.md, core SKILL.md rules, and selectively retrieved local references."""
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
    )
