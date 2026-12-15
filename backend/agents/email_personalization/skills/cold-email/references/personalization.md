# Personalization at Scale

> Adapted from [coreyhaines31/marketingskills — `references/personalization.md`](https://github.com/coreyhaines31/marketingskills/blob/bc99c4cff8f97bb0b37d7a6b9b1c1366eaf439c8/skills/cold-email/references/personalization.md) (commit `bc99c4cff8f97bb0b37d7a6b9b1c1366eaf439c8`).

Personalization drives **50–250% more replies** (Lavender). The key insight: **if your personalization has nothing to do with the problem you solve, it's just an attention hack** (Clay).

## Four Levels of Personalization

### Level 1 — Basic (merge tags)

First name, company name, job title. Table stakes, no longer differentiating (~5% lift).

### Level 2 — Industry/segment

Industry-specific pain points, trends, regulatory challenges. Scalable via micro-segmentation.

At this level the segment is the personalization, so the whole email is written for it: the problem it opens on, the proof it uses, and the ask. Changing only the industry name in a shared body is Level 1 with a longer merge tag.

> Most {{industry}} teams struggle with {{specific problem}}, which often leads to wasted effort.

### Level 3 — Role-level

Challenges specific to their role and seniority.

> As Head of Sales, keeping pipeline steady is probably your biggest headache. Your RevOps team is small, so you're likely wearing multiple hats during scaling.

### Level 4 — Individual / Company-Specific (gold standard)

Specific, timely observations about that company or person connected directly to the problem you solve.

> Noticed you're hiring 3 SDRs. Sounds like you're scaling outbound fast. Most teams hit follow-up fatigue during onboarding.

## Research Signal Stack

In Jarvis, extract these signals strictly from the **Research Agent report** (`projects_and_developments`, `outreach_findings`, `business_activities`, `products_services`, and `research_sources`) and **Contact Discovery**:

| Signal            | Where it appears in Jarvis                | How to use it                                                                |
| ----------------- | ----------------------------------------- | ---------------------------------------------------------------------------- |
| Recent funding / expansion | Research Agent (`projects_and_developments`) | "Saw the recent expansion into [market]. Scaling operations there usually creates [challenge]" |
| Job postings / hiring | Research Agent (`outreach_findings` / site crawl) | "Noticed you're hiring [role]. Sounds like you're scaling [function]" |
| Tech stack / tools | Research Agent (`products_services` / `business_activities`) | "Saw your platform integrates with [tool]. Teams at that stage often hit [specific bottleneck]" |
| Company news / launches | Research Agent (`projects_and_developments` / Tavily) | "Saw the launch of [project/initiative]. Integrating workflows around it usually creates [challenge]" |
| Role & department | Contact Discovery (`job_title`, `department`, `seniority`) | Tailor the problem framing and ask friction to their exact remit |
| Website offerings | Research Agent (`business_activities` / Firecrawl) | Reference a concrete operational workflow visible on their own site |

## The 3-Minute Personalization System

From "30 Minutes to President's Club":

**Step 1:** Build a research stack of top buying signals — company triggers and person/role triggers. Stack-rank by relevance to our Product Marketing Context.

**Step 2:** Structure a 3-part email: (1) personalization attached to a problem, (2) problem you solve, (3) one-sentence solution + low-friction CTA.

**Step 3:** Keep trigger angles logically connected to the problem. Across segments, both the opening problem and proof change to fit that segment.

## The Four -Graphic Principles (Becc Holland)

- **Demographic** — Role, profession, career background
- **Technographic** — Tech stack, tools used
- **Firmographic** — Company size, funding, industry, growth stage, geography
- **Psychographic** — Values, passions, priorities (highest-impact dimension when verified)

## Observation-Based Openers (highest performing)

**Trigger-event:** "Congrats on the recent [verified milestone]. Scaling from here is exciting, and I imagine [challenge] is top of mind."

**Observation:** "Saw your update on [specific project/initiative from research]. Got me thinking about how that affects [specific operational challenge]."

**Industry/role insight:** "Most [role titles] I talk to in [industry] run into [specific friction] when [context]. Curious if that matches what you're seeing at [Company]."

## What Feels Fake (avoid)

- AI-generated openers with generic phrasing ("I hope this email finds you well")
- Generic attention hacks disconnected from the problem ("Cool that you're based in Sydney!" → unrelated pitch)
- Over-personalizing to creepiness
- "I saw your LinkedIn profile and wanted to reach out" — signals mass automation
- Congratulating a company on outdated news or reciting their "About Us" mission back to them

## The "So What?" Test

After writing any opening line, read from the prospect's perspective: **"So what? Why would I care?"** If the answer is nothing, rewrite or pick a stronger observation.

## Personalizing With AI (Jarvis Grounding Rules)

Agents make Level 4 research affordable at scale, and they make invented personalization just as cheap. Buyers spot it fast: praise for the company mission, stale news, or vague statements like "I noticed you're in SaaS."

- **Relevance beats personalization.** A specific trigger, the pain it implies, and a concrete offer outperform a clever personal line attached to a generic pitch.
- **Facts first, then the angle,** using only verified facts and source URLs from the Research Agent report.
- **Allow "no hook found."** When the Research Agent turns up nothing specific or relevant, use a sharp Level 2 (segment) or Level 3 (role-level) message instead of manufacturing a hook.
- **Explain the reasoning separately:** Record the exact source observation, inferred pain, and offering match in the Personalization Reasoning block — never inside the email body.
