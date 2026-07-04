#!/usr/bin/env python3
"""Build one draft-only marketing specialist artifact in the Operator Workbench.

The helper gives individual Hermes marketing specialists a deterministic local
artifact path. It writes one validated Markdown artifact for the selected
profile and refuses live publishing, scheduling, sending, exports, connector
auth, ad launches, budget changes, CRM activation, env/auth reads, and raw
customer data access.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_specialist_draft in tests
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_BRIEF_CHARS = 2600
MAX_SLUG_CHARS = 80
SPECIALIST_ARTIFACTS: dict[str, str] = {
    "marketing-strategy": "marketing-strategy",
    "audience-research": "audience-profile",
    "campaign-planner": "campaign-plan",
    "copywriter": "social-draft-pack",
    "social-distribution": "distribution-plan",
    "podcast-producer": "podcast-production-pack",
    "newsletter-editor": "newsletter-issue",
    "growth-analytics": "analytics-report",
    "customer-insights": "customer-insight-brief",
    "seo-content": "seo-content-brief",
    "ads-planner": "ads-campaign-plan",
    "email-lifecycle": "email-lifecycle-plan",
    "community-pr": "community-pr-plan",
    "revops-automation": "revops-workflow-draft",
}
LIVE_ACTION_RE = re.compile(
    r"\b(?:publish|post live|schedule|send|sende|versende|export|exportiere|authenticate|auth|"
    r"connect connector|launch|starte kampagne|budget|activate|aktiviere|crm update|"
    r"mailchimp send|buffer schedule|hubspot activate|google ads launch)\b",
    re.IGNORECASE,
)
CURRENT_TECH_HINT_RE = re.compile(
    r"\b(?:latest|current|aktuell|neueste|heute|today|vllm|ollama|llama\.cpp|mlx|"
    r"open webui|huggingface|rag|llm|local[- ]?ai|lokale ki)\b",
    re.IGNORECASE,
)
PROTECTED_VALUE_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    if not lowered:
        lowered = "marketing-specialist-draft"
    return lowered[:MAX_SLUG_CHARS].strip("-") or "marketing-specialist-draft"


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _safe_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def _safe_input_errors(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        if len(value) > MAX_BRIEF_CHARS:
            errors.append(f"{label} exceeds {MAX_BRIEF_CHARS} characters")
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINT_RE.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _source_urls(sources: list[str]) -> list[str]:
    urls: list[str] = []
    for source in sources:
        cleaned = source.strip()
        if cleaned.startswith(("http://", "https://")) and cleaned not in urls:
            urls.append(cleaned)
    return urls


def _frontmatter(artifact_type: str, *, date: str, sources: list[str], tags: list[str]) -> str:
    return "\n".join(
        [
            "---",
            f"type: {artifact_type}",
            f"date: {date}",
            f"sources: {_json_list(sources[:30])}",
            f"tags: {_json_list(tags[:16])}",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _path_for(workbench: Path, artifact_type: str, *, date: str, slug: str) -> Path:
    folder = str(validator.ARTIFACT_TYPES[artifact_type]["folder"])
    return workbench / folder / f"{date}-{slug}.md"


def _source_notes(sources: list[str]) -> str:
    if not sources:
        return "- No external source URL provided; treat technical/current claims as assumptions until verified."
    return "\n".join(f"- {source}" for source in sources)


def _section_text(section: str, *, profile: str, artifact_type: str, brief: str, sources: list[str]) -> str:
    source_notes = _source_notes(sources)
    generic = f"Draft-only `{profile}` artifact for: {brief}"
    values: dict[str, str] = {
        "Summary": generic,
        "Source Notes": source_notes,
        "Links / Sources": source_notes,
        "Evidence": source_notes,
        "Decisions": "- Keep this artifact draft-only.\n- Require human approval before any external action.\n- Validate claims against sources before reuse.",
        "Open Questions": "- Which claim needs stronger evidence?\n- Which audience or channel should be prioritized first?\n- What must stay out of public/customer-facing copy?",
        "Follow-ups": "- Run operator_workbench_validate.py --json.\n- Route approved insights into the next team-run or daily brief.\n- Human approval is required before any publish, schedule, send, export, auth, ads, CRM, or budget action.",
        "Approval Gates": "- Human approval required before publish, schedule, send, export, connector auth, ad launch, budget change, CRM activation, or customer communication.",
        "Risk Notes": "- Draft only; no external mutation.\n- Remove customer identifiers.\n- Verify current technical claims before publishing.",
        "Compliance / Risk Notes": "- Draft only; no publish/schedule/send/export/auth.\n- Remove customer identifiers and unverified claims.",
    }
    by_artifact: dict[str, dict[str, str]] = {
        "marketing-strategy": {
            "Positioning": f"- Position `{brief}` as a practical operator offer with proof, boundaries, and source discipline.",
            "Audience": "- Owner-led SMBs, IT leads, and operators who need useful AI implementation instead of hype.",
            "Offers": "- Architecture review.\n- Implementation sprint.\n- Ongoing local-AI/content/support knowledge loop.",
            "Channels": "- LinkedIn for authority.\n- Shorts for sharp hooks.\n- Podcast for depth.\n- Newsletter for synthesis.",
            "Content Pillars": "- Local AI without hype.\n- RAG and evaluation.\n- Implementation lessons.\n- Customer-safe automation.\n- Operator OS build-in-public.",
            "Risks": "- Source-free technical claims.\n- Overpromising automation.\n- Publishing customer details.",
        },
        "audience-profile": {
            "Segment": "- Technical SMB operators and decision makers considering local AI, RAG, or marketing/support automation.",
            "Jobs To Be Done": "- Understand what changed.\n- Decide what to implement.\n- Avoid data, quality, and maintenance mistakes.",
            "Pain Points": "- Too many tools.\n- No time to compare.\n- Repeated customer questions.\n- Fear of leaking data.",
            "Objections": "- Is this mature enough?\n- What does it cost?\n- How do we maintain it?\n- How do we evaluate quality?",
            "Buying Triggers": "- Support backlog.\n- Knowledge search pain.\n- Compliance pressure.\n- Competitor AI moves.",
            "Language Patterns": "- `I need this to work locally.`\n- `What is the simplest safe setup?`\n- `Can we prove the answer source?`",
        },
        "campaign-plan": {
            "Goal": "- Produce one coherent draft campaign that a solo operator can approve, revise, or reject.",
            "Offer": "- Soft CTA for a local-AI/RAG/operator-workflow architecture review.",
            "Audience": "- SMB operators and technical decision makers with practical AI pressure.",
            "Key Message": f"`{brief}` becomes credible only with sources, tradeoffs, and approval gates.",
            "Channel Plan": "- LinkedIn authority post.\n- Shorts hook.\n- Podcast segment.\n- Newsletter synthesis.\n- Support/FAQ reuse.",
            "Asset List": "- 3 social drafts.\n- 3 short hooks.\n- 1 podcast outline.\n- 1 newsletter skeleton.\n- 1 CTA block.",
            "Draft Tasks": "- Strategy validates angle.\n- Audience validates pain.\n- Copywriter drafts.\n- Distribution adapts.\n- Analytics measures read-only.",
            "Measurement": "- Replies, saves, profile clicks, booked calls, repeated questions.",
        },
        "social-draft-pack": {
            "LinkedIn Drafts": f"- Draft 1: `{brief}` is useful only if it survives sources, tradeoffs, and evaluation.\n- Draft 2: The tool is not the strategy; the proof loop is.\n- Draft 3: A solo operator needs a repeatable system, not another content panic.",
            "Instagram Drafts": "- Carousel: 5 operator decisions.\n- Reel: one mistake and one fix.\n- Story poll: ask the audience which topic to compare next.",
            "TikTok / Shorts Concepts": "- Hook: Stop choosing tools before choosing the workflow.\n- Hook: Your AI content needs a source trail.\n- Hook: One repeated customer question can become three safe drafts.",
            "Hooks": "- The boring proof loop beats the loud tool demo.\n- If it cannot cite a source, it is not ready.\n- Draft-only first, approval second, publish last.",
            "CTA Options": "- Ask for the checklist.\n- Reply with your bottleneck.\n- Book a small architecture review.",
        },
        "podcast-production-pack": {
            "Episode Angle": f"`{brief}` as a practical solo-operator decision, not a trend recap.",
            "Talking Points": "- What changed.\n- Why it matters.\n- What can go wrong.\n- How to test it.\n- What to do next.",
            "Segment Plan": "- Hook.\n- Source-backed signal.\n- Tradeoff.\n- Operator lesson.\n- CTA.",
            "Clip Ideas": "- 20s misconception.\n- 30s checklist.\n- 45s story from implementation.",
            "Show Notes": source_notes,
            "Social Cutdowns": "- LinkedIn teaser.\n- Shorts hook.\n- Newsletter recap block.",
        },
        "newsletter-issue": {
            "Subject Lines": f"- What `{brief}` means for a solo operator\n- Source-backed AI beats tool panic\n- The proof loop before the post",
            "Opening": f"This draft turns `{brief}` into a source-backed operator note.",
            "Main Story": "- Explain the signal.\n- Separate facts from interpretation.\n- Name the tradeoff.\n- Offer one safe next step.",
            "CTA": "- Reply with one repeated AI/RAG/support/content question.",
            "Reuse Ideas": "- LinkedIn post.\n- Podcast segment.\n- Support FAQ.\n- Short-video hook.",
        },
        "analytics-report": {
            "Inputs": "- Draft artifacts.\n- Source notes.\n- Manual or read-only platform observations.\n- Redacted inbound questions.",
            "Channel Performance": "- LinkedIn replies/saves.\n- Shorts retention/comments.\n- Podcast/newsletter replies.",
            "Content Performance": "- Compare tool posts, problem posts, and checklist posts.",
            "Audience Signals": "- Repeated implementation, cost, data, and quality questions.",
            "Hypotheses": "- Practical proof-loop posts generate better replies than generic AI news.",
            "Next Experiments": "- Test one problem hook against one checklist hook.\n- Test soft CTA against direct architecture-review CTA.",
        },
        "distribution-plan": {
            "Channels": "- LinkedIn.\n- Instagram.\n- TikTok/Shorts.\n- Podcast.\n- Newsletter.",
            "Adaptation Rules": "- LinkedIn gets tradeoffs.\n- Shorts get one lesson.\n- Podcast gets story.\n- Newsletter gets sources.",
            "Cadence": "- One main post, two short hooks, one audio segment, one recap draft.",
            "Draft Queue": "- Problem framing.\n- Tool tradeoff.\n- Implementation checklist.\n- Objection answer.",
            "Measurement": "- Read-only until approved: replies, saves, clicks, qualified questions.",
        },
        "customer-insight-brief": {
            "Signal": f"Repeated question or market signal: {brief}",
            "Customer Context": "- Redacted and generalized; no raw customer data stored.",
            "Repeated Questions": "- What is the practical next step?\n- What is safe to automate?\n- What needs human approval?",
            "Product / Offer Implications": "- Potential consulting offer, support FAQ, or content pillar.",
            "Content Opportunities": "- LinkedIn objection post.\n- Newsletter answer.\n- Podcast segment.\n- Support draft.",
            "Support Follow-ups": "- Create a customer-safe support draft before replying to any real customer.",
        },
        "seo-content-brief": {
            "Search Intent": "- Practical research and implementation guidance.",
            "Primary Keyword": _slugify(brief).replace("-", " "),
            "Related Queries": "- local AI consulting\n- RAG implementation\n- Ollama vs vLLM\n- local LLM workflow\n- AI knowledge base",
            "SERP Notes": source_notes,
            "Outline": "- Problem.\n- What changed.\n- Architecture choices.\n- Evaluation checklist.\n- Common mistakes.\n- CTA.",
            "Internal Links": "- Workbench KB.\n- Local-AI research brief.\n- Campaign sprint pack.",
        },
        "ads-campaign-plan": {
            "Objective": "- Draft-only demand test; no launch or budget mutation.",
            "Audience": "- SMB operators and technical buyers with local-AI/RAG pain.",
            "Offer": "- Architecture review or implementation sprint.",
            "Channel": "- Search/social ad concept only.",
            "Ad Groups": "- Local AI consulting.\n- RAG implementation.\n- AI knowledge base.",
            "Copy Variants": "- Practical local AI without cloud lock-in.\n- Make RAG useful before scaling it.\n- Turn repeated support questions into safe AI workflows.",
            "Landing Page Notes": "- Lead with problem, proof, process, and approval boundaries.",
            "Budget Assumptions": "- No budget set. Human approval required before spend.",
        },
        "email-lifecycle-plan": {
            "Segment": "- Leads interested in local AI, RAG, support automation, or operator systems.",
            "Trigger": "- Manual opt-in or approved lead source only.",
            "Sequence": "- Welcome.\n- Problem framing.\n- Proof/checklist.\n- Soft consultation CTA.",
            "Subject Lines": "- Your local-AI proof loop\n- Before you automate support\n- A safer RAG checklist",
            "Body Drafts": f"- Email 1: summarize `{brief}` and invite one reply.\n- Email 2: share checklist.\n- Email 3: offer review.",
            "Deliverability Notes": "- No send/export.\n- Respect consent.\n- Validate SPF/DKIM/DMARC separately.",
            "Consent / Compliance Notes": "- Human approval and lawful consent required before any live send.",
        },
        "community-pr-plan": {
            "Narrative": f"`{brief}` framed as a practical operator lesson, not hype.",
            "Channels / Communities": "- LinkedIn comments.\n- Relevant founder/AI communities.\n- Podcast clips.\n- Partner conversations.",
            "Stakeholders": "- Operator.\n- Customers.\n- Technical peers.\n- Community moderators.",
            "Talking Points": "- Source-backed claim.\n- Practical tradeoff.\n- Safe next step.\n- No customer data.",
            "Replies / Comment Drafts": "- Helpful short answer.\n- Ask one clarifying question.\n- Offer checklist, not hard sell.",
        },
        "revops-workflow-draft": {
            "Source System": "- Draft-only; no CRM connector authenticated.",
            "Trigger": "- Manual approval or approved inbound signal.",
            "Data Fields": "- Topic.\n- Source URL.\n- Lead question.\n- Consent status.\n- Next action.",
            "Workflow Draft": "- Capture signal.\n- Create workbench artifact.\n- Draft response/content.\n- Human review.\n- Approved follow-up.",
            "Failure Modes": "- Missing consent.\n- Duplicate contact.\n- Bad source.\n- Unapproved automation.\n- Secret/customer data leakage.",
        },
    }
    return by_artifact.get(artifact_type, {}).get(section) or values.get(section) or generic


def _markdown(*, profile: str, artifact_type: str, brief: str, sources: list[str], tags: list[str], date: str) -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body = "\n\n".join(
        f"## {section}\n\n{_section_text(section, profile=profile, artifact_type=artifact_type, brief=brief, sources=sources)}"
        for section in sections
    )
    title = profile.replace("-", " ").title()
    return (
        _frontmatter(artifact_type, date=date, sources=sources, tags=tags)
        + f"# {title} Draft - {brief[:90]}\n\n"
        + body
        + "\n"
    )


def build_marketing_specialist_draft(
    *,
    workbench: Path,
    profile: str,
    brief: str,
    source: list[str] | None = None,
    tag: list[str] | None = None,
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_profile = _slugify(profile)
    clean_brief = _safe_text(brief)
    clean_sources = [_safe_text(item) for item in source or [] if item.strip()]
    clean_tags = [_safe_text(item) for item in tag or [] if item.strip()]
    errors: list[str] = []
    artifact_type = SPECIALIST_ARTIFACTS.get(clean_profile, "")
    if not artifact_type:
        errors.append(f"profile must be one of: {', '.join(sorted(SPECIALIST_ARTIFACTS))}")
    if not clean_brief:
        errors.append("brief is required")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    if LIVE_ACTION_RE.search(clean_brief):
        errors.append("marketing specialist helper refuses live publish/send/export/auth/launch/activate instructions")
    url_sources = _source_urls(clean_sources)
    if CURRENT_TECH_HINT_RE.search(clean_brief) and not url_sources:
        errors.append("current or technical marketing specialist drafts require at least one URL source")
    errors.extend(
        _safe_input_errors(
            [
                ("profile", clean_profile),
                ("brief", clean_brief),
                ("slug", slug),
                *[(f"source[{index}]", item) for index, item in enumerate(clean_sources)],
                *[(f"tag[{index}]", item) for index, item in enumerate(clean_tags)],
            ]
        )
    )
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
        return _revise_payload(workbench=workbench, errors=errors, validation=validation, artifact_type=artifact_type)
    if errors:
        return _revise_payload(workbench=workbench, errors=errors, validation=validation, artifact_type=artifact_type)

    artifact_slug = _slugify(slug or f"{clean_profile}-{clean_brief}")
    path = _path_for(workbench, artifact_type, date=date, slug=artifact_slug)
    rel = path.relative_to(workbench).as_posix()
    if path.exists() and not overwrite:
        return _revise_payload(
            workbench=workbench,
            errors=[f"artifact already exists: {rel}"],
            validation=validation,
            artifact_type=artifact_type,
            external_source_count=len(url_sources),
        )

    tags = ["marketing-specialist", clean_profile, artifact_type]
    for tag_value in clean_tags:
        slug_tag = _slugify(tag_value)
        if slug_tag and slug_tag not in tags:
            tags.append(slug_tag)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        _markdown(
            profile=clean_profile,
            artifact_type=artifact_type,
            brief=clean_brief,
            sources=url_sources,
            tags=tags,
            date=date,
        ),
        encoding="utf-8",
    )
    artifact_errors = validator.validate_markdown_file(path, workbench, template=False)
    report = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    if report.get("status") != "PASS":
        artifact_errors.append("workbench validation failed after marketing specialist draft")
    status = "PASS" if not artifact_errors else "REVISE"
    artifact = {"type": artifact_type, "relative_path": rel, "path": str(path)}
    return {
        "status": status,
        "workbench": str(workbench),
        "profile": clean_profile,
        "date": date,
        "artifact": artifact,
        "artifacts": [artifact],
        "errors": artifact_errors,
        "source_count": len(url_sources),
        "external_source_count": len(url_sources),
        "validator": report,
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }


def _revise_payload(
    *,
    workbench: Path,
    errors: list[str],
    validation: dict[str, Any],
    artifact_type: str = "",
    external_source_count: int = 0,
) -> dict[str, Any]:
    return {
        "status": "REVISE",
        "workbench": str(workbench),
        "artifact_type": artifact_type,
        "errors": errors,
        "artifact": {},
        "artifacts": [],
        "source_count": external_source_count,
        "external_source_count": external_source_count,
        "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "live_publish_attempted": False,
        "live_send_attempted": False,
        "customer_data_exported": False,
        "connector_authenticated": False,
        "ad_budget_changed": False,
        "crm_workflow_activated": False,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--profile", required=True, choices=sorted(SPECIALIST_ARTIFACTS))
    parser.add_argument("--brief", required=True)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_marketing_specialist_draft(
        workbench=Path(args.workbench),
        profile=str(args.profile),
        brief=str(args.brief),
        source=list(args.source or []),
        tag=list(args.tag or []),
        date=str(args.date),
        slug=str(args.slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        artifact = payload.get("artifact") or {}
        if artifact:
            print(artifact.get("relative_path", ""))
        for error in payload.get("errors", []):
            print(f"error: {error}", file=sys.stderr)
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
