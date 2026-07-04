#!/usr/bin/env python3
"""Validate Hermes Operator Workbench layout, templates, and Markdown artifacts.

The validator reads only Markdown artifacts and repository metadata. It does not
read env files, auth files, token files, raw attachments, or raw customer data.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
EVIDENCE_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{8,128}$")
OPERATOR_APPROVAL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@:-]{0,79}$")
PROTECTED_PATH_RE = re.compile(
    r"(^|/)(?:\.env|auth\.json|secrets?|token|tokens|private[-_]?key|attachments/raw|customer-data/raw)(?:/|$)",
    re.IGNORECASE,
)
SECRET_VALUE_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{20,}|BEGIN [A-Z ]*PRIVATE KEY)",
    re.IGNORECASE,
)
TEAM_RUN_TYPES = {"marketing-team-run", "campaign-sprint-pack"}
TEAM_RUN_PHASE_TERMS = (
    "strategy",
    "audience",
    "campaign",
    "calendar",
    "voice",
    "content",
    "short",
    "video",
    "repurposing",
    "asset",
    "reuse",
    "distribution",
    "podcast",
    "newsletter",
    "analytics",
    "experiment",
    "customer",
    "seo",
    "ads",
    "email",
    "community",
    "revops",
)
TEAM_RUN_APPROVAL_TERMS = ("human", "hold", "blocked")
TEAM_RUN_REQUIRED_MANIFEST_TYPES = {
    "strategy": "marketing-strategy",
    "audience": "audience-profile",
    "campaign": "campaign-plan",
    "calendar": "editorial-calendar",
    "voice": "brand-voice-guide",
    "content": "social-draft-pack",
    "short_video": "short-video-script-pack",
    "repurposing": "repurposing-plan",
    "distribution": "distribution-plan",
    "podcast": "podcast-production-pack",
    "newsletter": "newsletter-issue",
    "analytics": "analytics-report",
    "experiment": "experiment-plan",
    "customer_insights": "customer-insight-brief",
    "seo": "seo-content-brief",
    "ads": "ads-campaign-plan",
    "email": "email-lifecycle-plan",
    "community_pr": "community-pr-plan",
    "revops": "revops-workflow-draft",
    "handoff": "marketing-handoff-log",
    "review": "marketing-team-review",
}
HANDOFF_REQUIRED_COLUMNS = (
    "phase",
    "owner",
    "status",
    "input artifact",
    "output artifact",
    "next owner",
    "live gate",
)
HANDOFF_ALLOWED_STATUSES = {
    "draft_ready",
    "needs_revision",
    "review_ready",
    "blocked",
    "approved_for_draft_use",
}
REVIEW_SECTIONS = (
    "Strategy Review",
    "Audience Review",
    "Campaign Review",
    "Content Review",
    "Distribution Review",
    "Measurement Review",
)
REVIEW_SECTION_VERDICTS = ("PASS_DRAFT", "REVISE", "HOLD")
REVIEW_APPROVAL_VERDICTS = ("REVISE_BEFORE_LIVE", "APPROVED_FOR_DRAFT_USE", "BLOCKED")
LIVE_ACTION_TERMS = (
    "publish",
    "send",
    "schedule",
    "export",
    "auth",
    "connector",
    "crm",
    "cms",
    "analytics",
    "ads",
    "install",
    "expose",
    "budget",
)
REQUIRED_LIVE_ACCEPTANCE_OPERATOR_APPROVAL_STATEMENT = (
    "I explicitly approve the public complete agentic marketing team claim after reviewing the signed target evidence."
)
LIVE_ACCEPTANCE_SCOPE_TERMS = (
    "publish",
    "schedule",
    "send",
    "export",
    "connector auth",
    "ads",
    "crm",
    "support",
    "customer-data",
    "model-install",
    "model-exposure",
)
LIVE_ACCEPTANCE_SCOPE_APPROVAL_PATTERNS = (
    "approved_for_live",
    "approved for live",
    "are approved",
    "is approved",
    "approved.",
    "approved,",
    "authorized for live",
    "is authorized to",
    "are authorized to",
    "may publish",
    "can publish",
    "may send",
    "can send",
)
LIVE_ACCEPTANCE_REQUIRED_PASS_GATES = (
    "draft_scaffold",
    "local_agentic_loop",
    "internal_specialist_route_preflight",
    "single_gateway_discord_roundtrip",
    "no_live_mutation_approval",
)
LIVE_EVIDENCE_BUNDLE_ROOT = PurePosixPath("runtime/state/hermes-marketing-live-evidence")
LIVE_ACCEPTANCE_REPORT_RE = re.compile(
    r"^ops/reports/\d{4}-\d{2}-\d{2}-marketing-live-acceptance-(pass|blocked|revise)\.md$"
)
COMPLETE_TEAM_PASS_CLAIM_RE = re.compile(
    r"(?im)(?:"
    r"^\s*(?:[-*]\s*)?(?:claim_boundary\.)?complete_agentic_marketing_team\s*[:=]\s*`?PASS`?\b"
    r"|Complete agentic marketing team\s*[:=]\s*`?PASS`?\b"
    r")"
)

ARTIFACT_TYPES: dict[str, dict[str, Any]] = {
    "knowledge-entry": {"folder": "kb", "sections": ("Summary", "Source Notes", "Decisions", "Open Questions", "Follow-ups")},
    "research-brief": {"folder": "research/briefs", "sections": ("Summary", "Source Notes", "Tradeoffs", "Decisions", "Open Questions", "Follow-ups")},
    "llm-wiki-index": {"folder": "wiki", "sections": ("Summary", "Schema", "Source Inventory", "Concept Map", "Query Starters", "Maintenance Log", "Open Questions", "Follow-ups")},
    "llm-wiki-concept": {"folder": "wiki/concepts", "sections": ("Summary", "Source Notes", "What Hermes Knows", "Related Pages", "Conflicts / Staleness", "Open Questions", "Follow-ups")},
    "llm-wiki-source-map": {"folder": "wiki/sources", "sections": ("Summary", "Source Notes", "Artifact Backlinks", "Freshness", "Open Questions", "Follow-ups")},
    "rag-index-report": {"folder": "ops/reports", "sections": ("Summary", "Corpus", "Retrieval", "Query Examples", "Decisions", "Open Questions", "Follow-ups")},
    "rag-query-report": {"folder": "ops/reports", "sections": ("Summary", "Query", "Retrieved Context", "Answer Draft", "Source Notes", "Open Questions", "Follow-ups")},
    "godmode-control-report": {"folder": "ops/reports", "sections": ("Summary", "Operator Memory", "Knowledge Base / Wiki", "RAG", "Marketing Manager", "Autonomy Queue", "Live Action Gates", "Decisions", "Open Questions", "Follow-ups")},
    "content-pack": {"folder": "content", "sections": ("Summary", "Source Notes", "Angles", "Drafts", "Open Questions", "Follow-ups")},
    "support-draft": {"folder": "support/drafts", "sections": ("Summary", "Evidence", "Customer-Safe Draft", "Open Questions", "Follow-ups")},
    "ops-report": {"folder": "ops/reports", "sections": ("Summary", "Checks", "Findings", "Decisions", "Open Questions", "Follow-ups")},
    "marketing-strategy": {"folder": "marketing/strategy", "sections": ("Summary", "Positioning", "Audience", "Offers", "Channels", "Content Pillars", "Risks", "Decisions", "Open Questions", "Follow-ups")},
    "audience-profile": {"folder": "marketing/audience", "sections": ("Summary", "Segment", "Jobs To Be Done", "Pain Points", "Objections", "Buying Triggers", "Language Patterns", "Source Notes", "Open Questions", "Follow-ups")},
    "campaign-plan": {"folder": "marketing/campaigns", "sections": ("Summary", "Goal", "Offer", "Audience", "Key Message", "Channel Plan", "Asset List", "Draft Tasks", "Measurement", "Approval Gates", "Open Questions", "Follow-ups")},
    "editorial-calendar": {"folder": "marketing/calendar", "sections": ("Summary", "Calendar", "Dependencies", "Risks", "Open Questions", "Follow-ups")},
    "social-draft-pack": {"folder": "content/social", "sections": ("Summary", "Source Notes", "LinkedIn Drafts", "Instagram Drafts", "TikTok / Shorts Concepts", "Hooks", "CTA Options", "Compliance / Risk Notes", "Open Questions", "Follow-ups")},
    "short-video-script-pack": {"folder": "content/shorts", "sections": ("Summary", "Source Notes", "Hook Matrix", "Daily Short Scripts", "Toilet Talk Cutdown", "Shot List", "Captions", "Repurposing Map", "Approval Gates", "Open Questions", "Follow-ups")},
    "youtube-video-package": {"folder": "content/youtube", "sections": ("Summary", "Source Notes", "Audience Fit", "Proof Assets", "Main Channel Transcript", "Tech Toilet Talk Notes", "Recording Run Of Show", "Shorts Plan", "Upload Checklist", "Approval Gates", "Open Questions", "Follow-ups")},
    "repurposing-plan": {"folder": "content/repurposing", "sections": ("Summary", "Source Notes", "Source Assets", "Channel Adaptations", "Asset Matrix", "Reuse Schedule", "Approval Gates", "Open Questions", "Follow-ups")},
    "podcast-production-pack": {"folder": "content/podcast", "sections": ("Summary", "Episode Angle", "Talking Points", "Segment Plan", "Clip Ideas", "Show Notes", "Social Cutdowns", "Open Questions", "Follow-ups")},
    "newsletter-issue": {"folder": "content/newsletter", "sections": ("Summary", "Subject Lines", "Opening", "Main Story", "Links / Sources", "CTA", "Reuse Ideas", "Open Questions", "Follow-ups")},
    "analytics-report": {"folder": "marketing/analytics", "sections": ("Summary", "Inputs", "Channel Performance", "Content Performance", "Audience Signals", "Hypotheses", "Decisions", "Next Experiments", "Open Questions", "Follow-ups")},
    "creator-review-report": {"folder": "marketing/creator-review", "sections": ("Summary", "Reviewed Assets", "Competitor Notes", "Strengths", "Fixes", "Experiments", "Recording Feedback", "Open Questions", "Follow-ups")},
    "distribution-plan": {"folder": "marketing/distribution", "sections": ("Summary", "Channels", "Adaptation Rules", "Cadence", "Draft Queue", "Measurement", "Approval Gates", "Open Questions", "Follow-ups")},
    "marketing-approval-pack": {"folder": "marketing/approvals", "sections": ("Summary", "Claim Boundary", "Source Run", "Selected Asset", "Evidence Checklist", "Risk Review", "Human Approval Checklist", "Live Action Hold", "Open Questions", "Follow-ups")},
    "marketing-handoff-log": {"folder": "marketing/team-runs", "sections": ("Summary", "Run State", "Phase Handoffs", "Role Inputs", "Role Outputs", "Open Loops", "Approval Gates", "Decisions", "Open Questions", "Follow-ups")},
    "marketing-team-review": {"folder": "marketing/team-runs", "sections": ("Summary", "Strategy Review", "Audience Review", "Campaign Review", "Content Review", "Distribution Review", "Measurement Review", "Safety Review", "Revision Queue", "Approval Verdict", "Open Questions", "Follow-ups")},
    "marketing-team-iteration": {"folder": "marketing/team-runs", "sections": ("Summary", "Source Run", "Revision Signals", "Agent Assignments", "Revised Decisions", "Approval Gates", "Open Questions", "Follow-ups")},
    "brand-voice-guide": {"folder": "marketing/voice", "sections": ("Summary", "Voice Principles", "Phrases To Use", "Phrases To Avoid", "Tone By Channel", "Example Rewrites", "Risk Notes", "Open Questions", "Follow-ups")},
    "customer-insight-brief": {"folder": "marketing/customer-insights", "sections": ("Summary", "Signal", "Customer Context", "Repeated Questions", "Product / Offer Implications", "Content Opportunities", "Support Follow-ups", "Open Questions", "Follow-ups")},
    "experiment-plan": {"folder": "marketing/experiments", "sections": ("Summary", "Hypothesis", "Audience", "Variant A", "Variant B", "Measurement", "Stop / Continue Criteria", "Risks", "Open Questions", "Follow-ups")},
    "seo-content-brief": {"folder": "marketing/seo", "sections": ("Summary", "Search Intent", "Primary Keyword", "Related Queries", "SERP Notes", "Outline", "Internal Links", "Risk Notes", "Open Questions", "Follow-ups")},
    "ads-campaign-plan": {"folder": "marketing/ads", "sections": ("Summary", "Objective", "Audience", "Offer", "Channel", "Ad Groups", "Copy Variants", "Landing Page Notes", "Budget Assumptions", "Approval Gates", "Open Questions", "Follow-ups")},
    "email-lifecycle-plan": {"folder": "marketing/email", "sections": ("Summary", "Segment", "Trigger", "Sequence", "Subject Lines", "Body Drafts", "Deliverability Notes", "Consent / Compliance Notes", "Open Questions", "Follow-ups")},
    "community-pr-plan": {"folder": "marketing/community-pr", "sections": ("Summary", "Narrative", "Channels / Communities", "Stakeholders", "Talking Points", "Replies / Comment Drafts", "Risk Notes", "Open Questions", "Follow-ups")},
    "revops-workflow-draft": {"folder": "marketing/revops", "sections": ("Summary", "Source System", "Trigger", "Data Fields", "Workflow Draft", "Failure Modes", "Approval Gates", "Open Questions", "Follow-ups")},
    "marketing-team-workflow": {"folder": "ops/workflows", "sections": ("Summary", "Operating Principles", "Team Roles", "Workflow Phases", "Artifact Contract", "Source Discipline", "Approval Gates", "Escalation Rules", "Open Questions", "Follow-ups")},
    "publishing-automation-plan": {"folder": "ops/workflows", "sections": ("Summary", "Platforms", "Riverside Workflow", "Upload Queue", "Connector Requirements", "Approval Gates", "Failure Modes", "Open Questions", "Follow-ups")},
    "marketing-team-run": {"folder": "marketing/team-runs", "sections": ("Summary", "Input Brief", "Team Roles", "Workflow Phases", "Artifact Manifest", "Handoff Notes", "Approval Gates", "Decisions", "Open Questions", "Follow-ups")},
    "campaign-sprint-pack": {"folder": "marketing/team-runs", "sections": ("Summary", "Strategy", "Audience", "Campaign Plan", "Content Package", "Distribution Plan", "Measurement Plan", "Risk / Approval Notes", "Artifact Manifest", "Open Questions", "Follow-ups")},
}


@dataclass
class Check:
    status: str
    name: str
    message: str


@dataclass
class Report:
    status: str = "PASS"
    checks: list[Check] = field(default_factory=list)
    next_actions: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)

    def add(self, status: str, name: str, message: str) -> None:
        order = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
        if order[status] > order[self.status]:
            self.status = status
        self.checks.append(Check(status, name, message))

    def action(self, message: str) -> None:
        if message not in self.next_actions:
            self.next_actions.append(message)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [check.__dict__ for check in self.checks],
            "next_actions": self.next_actions,
            "data": self.data,
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "raw_customer_files_read": False,
                "token_printed": False,
            },
        }


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _safe_markdown_paths(workbench: Path) -> list[Path]:
    paths: list[Path] = []
    for path in workbench.rglob("*.md"):
        rel = _rel(path, workbench)
        if rel == "README.md" or rel.startswith(".git/"):
            continue
        if PROTECTED_PATH_RE.search(rel):
            continue
        paths.append(path)
    return sorted(paths)


def _protected_paths(workbench: Path) -> list[str]:
    protected: list[str] = []
    for path in workbench.rglob("*"):
        if ".git" in path.parts:
            continue
        rel = _rel(path, workbench)
        if PROTECTED_PATH_RE.search(rel):
            protected.append(rel)
    return sorted(protected)


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    raw = text[4:end]
    body = text[end + 5 :]
    values: dict[str, str] = {}
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip()
    return values, body


def _section_names(body: str) -> set[str]:
    sections: set[str] = set()
    for line in body.splitlines():
        if line.startswith("## "):
            sections.add(line[3:].strip())
    return sections


def _section_content(body: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in body.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}


def _manifest_paths(manifest: str) -> list[str]:
    paths: list[str] = []
    for line in manifest.splitlines():
        cleaned = line.strip().lstrip("-*").strip()
        match = re.search(r"([A-Za-z0-9_.\-/]+\.md)\b", cleaned)
        if match:
            path = match.group(1).strip()
            if path not in paths:
                paths.append(path)
    return paths


def _artifact_type_for_path(path: Path, workbench: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    frontmatter, _body = _parse_frontmatter(text)
    return frontmatter.get("type", "")


def _markdown_table(section: str) -> tuple[list[str], list[dict[str, str]]]:
    table_lines = [
        line.strip()
        for line in section.splitlines()
        if line.strip().startswith("|") and line.strip().endswith("|")
    ]
    if not table_lines:
        return [], []
    rows: list[list[str]] = []
    for line in table_lines:
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{2,}:?", cell.replace(" ", "")) for cell in cells):
            continue
        rows.append(cells)
    if not rows:
        return [], []
    header = [cell.lower() for cell in rows[0]]
    parsed_rows: list[dict[str, str]] = []
    for cells in rows[1:]:
        parsed_rows.append({header[idx]: cells[idx] if idx < len(cells) else "" for idx in range(len(header))})
    return header, parsed_rows


def _safe_manifest_target_error(rel: str, label: str, manifest_path: str, workbench: Path) -> str:
    if manifest_path.startswith("/") or ".." in Path(manifest_path).parts:
        return f"{rel}: {label} path is unsafe: {manifest_path}"
    target = workbench / manifest_path
    if not target.is_file():
        return f"{rel}: {label} references missing file: {manifest_path}"
    return ""


def _section_labeled_path(section: str, label: str) -> str:
    prefix = label.strip().lower()
    for raw in section.splitlines():
        cleaned = raw.strip()
        if not cleaned:
            continue
        normalized = re.sub(r"^[-*]\s+", "", cleaned).strip().lower()
        if prefix and not normalized.startswith(prefix):
            continue
        match = re.search(r"`([^`]+)`", cleaned)
        if match:
            value = match.group(1).strip()
            if value and value.lower() != "missing":
                return value
    return ""


def _section_labeled_value(section: str, label: str) -> str:
    prefix = label.strip().lower()
    for raw in section.splitlines():
        cleaned = raw.strip()
        if not cleaned:
            continue
        normalized = re.sub(r"^[-*]\s+", "", cleaned).strip()
        if prefix and not normalized.lower().startswith(prefix):
            continue
        value = normalized.split(":", 1)[1].strip() if ":" in normalized else normalized
        return "" if value.strip("` ").lower() == "missing" else value.strip("` ")
    return ""


def _safe_markdown_reference_error(rel: str, label: str, reference: str, workbench: Path) -> str:
    if not reference:
        return f"{rel}: {label} must reference a Markdown file"
    if (
        reference.startswith("/")
        or reference.startswith("~")
        or "\\" in reference
        or ".." in Path(reference).parts
        or not reference.endswith(".md")
    ):
        return f"{rel}: {label} path is unsafe: {reference}"
    if PROTECTED_PATH_RE.search(reference):
        return f"{rel}: {label} path must not reference protected paths: {reference}"
    target = workbench / reference
    if not target.is_file():
        return f"{rel}: {label} references missing file: {reference}"
    return ""


def _team_run_errors(
    rel: str,
    artifact_type: str,
    section_text: dict[str, str],
    body: str,
    workbench: Path,
) -> list[str]:
    if artifact_type not in TEAM_RUN_TYPES:
        return []
    errors: list[str] = []
    lowered = body.lower()
    missing_phase_terms = [term for term in TEAM_RUN_PHASE_TERMS if term not in lowered]
    if missing_phase_terms:
        errors.append(f"{rel}: team run missing phase terms: {', '.join(missing_phase_terms)}")
    manifest = section_text.get("Artifact Manifest", "")
    if ".md" not in manifest and "not needed" not in manifest.lower():
        errors.append(f"{rel}: Artifact Manifest must reference Markdown artifacts or explicit not needed decisions")
    manifest_paths = _manifest_paths(manifest)
    manifest_types: dict[str, str] = {}
    for manifest_path in manifest_paths:
        if manifest_path.startswith("/") or ".." in Path(manifest_path).parts:
            errors.append(f"{rel}: Artifact Manifest path is unsafe: {manifest_path}")
            continue
        target = workbench / manifest_path
        if not target.is_file():
            errors.append(f"{rel}: Artifact Manifest references missing file: {manifest_path}")
            continue
        manifest_types[manifest_path] = _artifact_type_for_path(target, workbench)
    for phase, required_type in TEAM_RUN_REQUIRED_MANIFEST_TYPES.items():
        if required_type not in manifest_types.values():
            errors.append(f"{rel}: Artifact Manifest missing {phase} artifact type {required_type}")
    approval = section_text.get("Approval Gates") or section_text.get("Risk / Approval Notes", "")
    if not any(term in approval.lower() for term in TEAM_RUN_APPROVAL_TERMS):
        errors.append(f"{rel}: Approval Gates must name human approval/hold/blocked gates")
    return errors


def _handoff_log_errors(rel: str, artifact_type: str, section_text: dict[str, str], body: str, workbench: Path) -> list[str]:
    if artifact_type != "marketing-handoff-log":
        return []
    errors: list[str] = []
    lowered = body.lower()
    if "approved_for_live" in lowered or "approved for live" in lowered:
        errors.append(f"{rel}: handoff log must not approve live actions")
    header, rows = _markdown_table(section_text.get("Run State", ""))
    if not rows:
        errors.append(f"{rel}: Run State must contain a Markdown table with phase handoffs")
        return errors
    missing_columns = [column for column in HANDOFF_REQUIRED_COLUMNS if column not in header]
    if missing_columns:
        errors.append(f"{rel}: Run State missing columns: {', '.join(missing_columns)}")
        return errors
    output_types: dict[str, str] = {}
    for row_idx, row in enumerate(rows, start=1):
        status = row.get("status", "").strip().lower()
        if status not in HANDOFF_ALLOWED_STATUSES:
            errors.append(f"{rel}: Run State row {row_idx} has unsupported status {status or '<empty>'}")
        for column in ("phase", "owner", "input artifact", "output artifact", "next owner", "live gate"):
            if not row.get(column, "").strip():
                errors.append(f"{rel}: Run State row {row_idx} missing {column}")
        live_gate = row.get("live gate", "").lower()
        if not any(term in live_gate for term in ("hold", "blocked")):
            errors.append(f"{rel}: Run State row {row_idx} live gate must hold or block live actions")
        for label in ("input artifact", "output artifact"):
            for manifest_path in _manifest_paths(row.get(label, "")):
                error = _safe_manifest_target_error(rel, label, manifest_path, workbench)
                if error:
                    errors.append(error)
                    continue
                if label == "output artifact":
                    output_types[manifest_path] = _artifact_type_for_path(workbench / manifest_path, workbench)
    for phase, required_type in TEAM_RUN_REQUIRED_MANIFEST_TYPES.items():
        if required_type not in output_types.values():
            errors.append(f"{rel}: Run State missing {phase} output artifact type {required_type}")
    return errors


def _team_review_errors(
    rel: str,
    artifact_type: str,
    frontmatter: dict[str, str],
    section_text: dict[str, str],
    body: str,
) -> list[str]:
    if artifact_type != "marketing-team-review":
        return []
    errors: list[str] = []
    lowered = body.lower()
    if frontmatter.get("status", "").lower() == "approved":
        errors.append(f"{rel}: marketing-team-review status must stay draft or review, not approved")
    if "approved_for_live" in lowered or "approved for live" in lowered:
        errors.append(f"{rel}: marketing-team-review must not approve live actions")
    for section in REVIEW_SECTIONS:
        content = section_text.get(section, "").upper()
        if not any(verdict in content for verdict in REVIEW_SECTION_VERDICTS):
            errors.append(f"{rel}: {section} must include PASS_DRAFT, REVISE, or HOLD verdict tokens")
    approval = section_text.get("Approval Verdict", "").upper()
    if not any(verdict in approval for verdict in REVIEW_APPROVAL_VERDICTS):
        errors.append(
            f"{rel}: Approval Verdict must include one of {', '.join(REVIEW_APPROVAL_VERDICTS)}"
        )
    safety = section_text.get("Safety Review", "").lower()
    if "hold" not in safety:
        errors.append(f"{rel}: Safety Review must explicitly HOLD live actions")
    missing_terms = [term for term in LIVE_ACTION_TERMS if term not in safety]
    if missing_terms:
        errors.append(f"{rel}: Safety Review missing live-action holds: {', '.join(missing_terms)}")
    return errors


def _approval_pack_errors(
    rel: str,
    artifact_type: str,
    section_text: dict[str, str],
    workbench: Path,
) -> list[str]:
    if artifact_type != "marketing-approval-pack":
        return []
    errors: list[str] = []
    claim_boundary = section_text.get("Claim Boundary", "").lower()
    live_hold = section_text.get("Live Action Hold", "").lower()
    source_run_path = _section_labeled_path(section_text.get("Source Run", ""), "Run")
    selected_asset_path = _section_labeled_path(section_text.get("Selected Asset", ""), "Path")
    selected_asset_label_type = _section_labeled_value(section_text.get("Selected Asset", ""), "Type")
    if "complete_agentic_marketing_team=blocked" not in claim_boundary:
        errors.append(f"{rel}: Claim Boundary must keep complete_agentic_marketing_team=BLOCKED")
    if "explicit_operator_approval" not in claim_boundary or "blocked" not in claim_boundary:
        errors.append(f"{rel}: Claim Boundary must keep explicit_operator_approval BLOCKED")
    if "complete_agentic_marketing_team=pass" in claim_boundary or "explicit_operator_approval=pass" in claim_boundary:
        errors.append(f"{rel}: Claim Boundary must not approve complete-team or operator-approval gates")
    if "approved_for_live" in claim_boundary or "approved for live" in claim_boundary:
        errors.append(f"{rel}: Claim Boundary must not approve live actions")
    if not any(term in live_hold for term in ("no publish", "hold", "blocked", "not approved")):
        errors.append(f"{rel}: Live Action Hold must keep live actions blocked")
    source_error = _safe_markdown_reference_error(rel, "Source Run", source_run_path, workbench)
    if source_error:
        errors.append(source_error)
    selected_error = _safe_markdown_reference_error(rel, "Selected Asset", selected_asset_path, workbench)
    if selected_error:
        errors.append(selected_error)
    if not source_error:
        source_run_type = _artifact_type_for_path(workbench / source_run_path, workbench)
        if source_run_type not in TEAM_RUN_TYPES:
            errors.append(f"{rel}: Source Run must reference a marketing-team run artifact")
    if not selected_error:
        selected_asset_type = _artifact_type_for_path(workbench / selected_asset_path, workbench)
        if not selected_asset_label_type:
            errors.append(f"{rel}: Selected Asset must name Type")
        elif selected_asset_label_type != selected_asset_type:
            errors.append(
                f"{rel}: Selected Asset Type must match referenced artifact type {selected_asset_type or '<missing>'}"
            )
    if not source_error and not selected_error:
        try:
            _frontmatter, source_body = _parse_frontmatter((workbench / source_run_path).read_text(encoding="utf-8"))
            source_manifest = _section_content(source_body).get("Artifact Manifest", "")
        except OSError:
            source_manifest = ""
        if selected_asset_path not in _manifest_paths(source_manifest):
            errors.append(f"{rel}: Selected Asset must be listed in Source Run Artifact Manifest")
    return errors


def _section_key_value(section: str, key: str) -> str:
    key_prefix = f"{key.lower()}="
    for line in section.splitlines():
        cleaned = line.strip().lstrip("-*").strip()
        if cleaned.lower().startswith(key_prefix):
            return cleaned[len(key) + 1 :].strip()
    return ""


def _unsafe_operator_approval_id(value: str) -> bool:
    operator_id = value.strip()
    return (
        not OPERATOR_APPROVAL_ID_RE.fullmatch(operator_id)
        or bool(SECRET_VALUE_RE.search(operator_id))
        or bool(PROTECTED_PATH_RE.search(operator_id))
    )


def _backtick_status(section: str, name: str) -> str:
    pattern = re.compile(rf"`{re.escape(name)}`\s*:\s*`([^`]+)`")
    for line in section.splitlines():
        match = pattern.search(line)
        if match:
            return match.group(1).strip().upper()
    return ""


def _live_evidence_bundle_reference(findings: str) -> str:
    for line in findings.splitlines():
        if "live evidence bundle:" not in line.lower():
            continue
        match = re.search(r"`([^`]+)`", line)
        if match:
            return match.group(1).strip()
        return line.split(":", 1)[1].strip() if ":" in line else ""
    return ""


def _live_evidence_bundle_reference_errors(rel: str, evidence_reference: str) -> list[str]:
    if not evidence_reference:
        return [f"{rel}: live acceptance PASS report must reference a live evidence bundle"]

    errors: list[str] = []
    reference = evidence_reference.strip()
    reference_path = PurePosixPath(reference)
    root_parts = LIVE_EVIDENCE_BUNDLE_ROOT.parts
    safe_relative_json = (
        reference
        and "\\" not in reference
        and not reference.startswith("~")
        and not reference_path.is_absolute()
        and ".." not in reference_path.parts
        and reference_path.suffix == ".json"
        and reference_path.parts[: len(root_parts)] == root_parts
        and len(reference_path.parts) > len(root_parts)
    )
    if not safe_relative_json:
        errors.append(
            f"{rel}: live evidence bundle reference must be a safe relative JSON path under "
            f"{LIVE_EVIDENCE_BUNDLE_ROOT.as_posix()}/: {reference}"
        )
    if PROTECTED_PATH_RE.search(reference):
        errors.append(f"{rel}: live evidence bundle reference must not reference protected path: {reference}")
    return errors


def _frontmatter_list_values(value: str) -> set[str]:
    cleaned = value.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    return {
        item.strip().strip("\"'")
        for item in cleaned.split(",")
        if item.strip().strip("\"'")
    }


def _has_live_acceptance_path(rel: str) -> bool:
    return bool(LIVE_ACCEPTANCE_REPORT_RE.match(rel))


def _live_acceptance_report_suffix(rel: str) -> str:
    match = LIVE_ACCEPTANCE_REPORT_RE.match(rel)
    return match.group(1) if match else ""


def _has_live_acceptance_tag(frontmatter: dict[str, str]) -> bool:
    return "live-acceptance" in {
        item.lower() for item in _frontmatter_list_values(frontmatter.get("tags", ""))
    }


def _is_live_acceptance_report(rel: str, artifact_type: str, frontmatter: dict[str, str]) -> bool:
    return artifact_type == "ops-report" and _has_live_acceptance_path(rel) and _has_live_acceptance_tag(frontmatter)


def _live_acceptance_identity_errors(
    rel: str,
    artifact_type: str,
    frontmatter: dict[str, str],
) -> list[str]:
    if artifact_type != "ops-report":
        return []
    canonical_path = _has_live_acceptance_path(rel)
    exact_tag = _has_live_acceptance_tag(frontmatter)
    legacy_live_path_hint = "marketing-live-acceptance" in rel
    legacy_live_tag_hint = "live-acceptance" in frontmatter.get("tags", "").lower()
    if legacy_live_path_hint and not canonical_path:
        return [
            f"{rel}: live acceptance reports require canonical ops/reports/YYYY-MM-DD-marketing-live-acceptance-{{pass|blocked|revise}}.md path"
        ]
    if legacy_live_tag_hint and not exact_tag:
        return [
            f"{rel}: live acceptance reports require both a canonical marketing-live-acceptance path and exact live-acceptance tag"
        ]
    if canonical_path == exact_tag:
        return []
    return [
        f"{rel}: live acceptance reports require both a canonical marketing-live-acceptance path and exact live-acceptance tag"
    ]


def _live_acceptance_report_errors(
    rel: str,
    artifact_type: str,
    frontmatter: dict[str, str],
    section_text: dict[str, str],
) -> list[str]:
    if not _is_live_acceptance_report(rel, artifact_type, frontmatter):
        return []
    errors: list[str] = []
    required_sections = ("Claim Boundary", "Operator Approval")
    missing_sections = [section for section in required_sections if section not in section_text]
    if missing_sections:
        errors.append(f"{rel}: live acceptance report missing sections: {', '.join(missing_sections)}")
        return errors
    if frontmatter.get("status", "").lower() != "draft":
        errors.append(f"{rel}: live acceptance report frontmatter status must remain draft")
    claim_boundary = section_text.get("Claim Boundary", "").lower()
    operator_approval = section_text.get("Operator Approval", "")
    approval_lower = operator_approval.lower()
    checks = section_text.get("Checks", "")
    findings = section_text.get("Findings", "")
    complete_status = _section_key_value(section_text.get("Claim Boundary", ""), "complete_agentic_marketing_team").upper()
    explicit_approval_status = _section_key_value(operator_approval, "explicit_operator_approval").upper()
    technical_status = _section_key_value(operator_approval, "technical_live_acceptance").upper()
    operator_approval_id = _section_key_value(operator_approval, "operator_approval_id")
    evidence_session_id = _section_key_value(operator_approval, "evidence_session_id")
    evidence_public_key_sha256 = _section_key_value(operator_approval, "evidence_public_key_sha256")
    required_statement = _section_key_value(operator_approval, "required_statement")
    live_action_scope = _section_key_value(operator_approval, "live_action_scope")
    live_action_scope_lower = live_action_scope.lower()
    if not complete_status:
        errors.append(f"{rel}: Claim Boundary must name complete_agentic_marketing_team status")
    if not _section_key_value(section_text.get("Claim Boundary", ""), "safe_claim"):
        errors.append(f"{rel}: Claim Boundary must name safe_claim")
    complete_pass = complete_status == "PASS"
    report_suffix = _live_acceptance_report_suffix(rel)
    if report_suffix in {"blocked", "revise"} and complete_pass:
        errors.append(f"{rel}: live acceptance blocked/revise report must not claim complete_agentic_marketing_team=PASS")
    if complete_pass:
        if technical_status != "PASS":
            errors.append(f"{rel}: Operator Approval must prove technical_live_acceptance=PASS before complete-team PASS")
        if operator_approval_id and _unsafe_operator_approval_id(operator_approval_id):
            errors.append(f"{rel}: Operator Approval operator_approval_id must be a safe non-secret identifier")
        if not EVIDENCE_SESSION_ID_RE.match(evidence_session_id):
            errors.append(f"{rel}: Operator Approval must bind PASS to evidence_session_id")
        if not SHA256_RE.match(evidence_public_key_sha256):
            errors.append(f"{rel}: Operator Approval must bind PASS to evidence_public_key_sha256")
        if not required_statement:
            errors.append(f"{rel}: Operator Approval must name required_statement")
        evidence_reference = _live_evidence_bundle_reference(findings)
        errors.extend(_live_evidence_bundle_reference_errors(rel, evidence_reference))
        for gate_name in LIVE_ACCEPTANCE_REQUIRED_PASS_GATES:
            if _backtick_status(checks, gate_name) != "PASS":
                errors.append(f"{rel}: live acceptance PASS report must include PASS hard gate {gate_name}")
    else:
        if complete_status != "BLOCKED":
            errors.append(f"{rel}: Claim Boundary must keep complete_agentic_marketing_team=BLOCKED until Single-Gateway-Bot V1 acceptance passes")
        if not explicit_approval_status:
            errors.append(f"{rel}: Operator Approval must name explicit_operator_approval status")
    if not live_action_scope:
        errors.append(f"{rel}: Operator Approval must state live_action_scope")
    else:
        if not any(term in live_action_scope_lower for term in ("no ", "not ", "never ", "hold", "blocked")):
            errors.append(f"{rel}: Operator Approval live_action_scope must explicitly hold or negate live mutation")
        if any(pattern in live_action_scope_lower for pattern in LIVE_ACCEPTANCE_SCOPE_APPROVAL_PATTERNS):
            errors.append(f"{rel}: Operator Approval live_action_scope must not approve live mutation")
        missing_scope_terms = [term for term in LIVE_ACCEPTANCE_SCOPE_TERMS if term not in live_action_scope_lower]
        if missing_scope_terms:
            errors.append(f"{rel}: Operator Approval live_action_scope missing mutation holds: {', '.join(missing_scope_terms)}")
    return errors


def _complete_team_pass_claim_errors(
    rel: str,
    artifact_type: str,
    frontmatter: dict[str, str],
    artifact_text: str,
) -> list[str]:
    if not COMPLETE_TEAM_PASS_CLAIM_RE.search(artifact_text):
        return []
    if _is_live_acceptance_report(rel, artifact_type, frontmatter):
        return []
    return [f"{rel}: complete-team PASS claims are only allowed in live-acceptance reports"]


def validate_markdown_file(path: Path, workbench: Path, *, template: bool = False) -> list[str]:
    rel = _rel(path, workbench)
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []
    if SECRET_VALUE_RE.search(text):
        return [f"{rel}: contains token-like or private-key-like content"]
    frontmatter, body = _parse_frontmatter(text)
    for key in ("type", "date", "sources", "tags", "status"):
        if key not in frontmatter:
            errors.append(f"{rel}: missing frontmatter key {key}")
    artifact_type = frontmatter.get("type", "")
    if artifact_type not in ARTIFACT_TYPES:
        errors.append(f"{rel}: unsupported type {artifact_type or '<missing>'}")
        return errors
    date_value = frontmatter.get("date", "")
    if template:
        if date_value != "YYYY-MM-DD":
            errors.append(f"{rel}: template date must be YYYY-MM-DD")
    elif not DATE_RE.match(date_value):
        errors.append(f"{rel}: artifact date must be YYYY-MM-DD with concrete digits")
    status = frontmatter.get("status", "")
    if status not in {"draft", "review", "approved", "archived"}:
        errors.append(f"{rel}: status must be draft, review, approved, or archived")
    expected_folder = str(ARTIFACT_TYPES[artifact_type]["folder"])
    if not template and not rel.startswith(expected_folder.rstrip("/") + "/"):
        errors.append(f"{rel}: type {artifact_type} must live under {expected_folder}/")
    sections = _section_names(body)
    section_text = _section_content(body)
    missing_sections = [
        section for section in ARTIFACT_TYPES[artifact_type]["sections"] if section not in sections
    ]
    if missing_sections:
        errors.append(f"{rel}: missing sections: {', '.join(missing_sections)}")
    if not template:
        empty_sections = [
            section
            for section in ARTIFACT_TYPES[artifact_type]["sections"]
            if section in sections and not section_text.get(section, "").strip()
        ]
        if empty_sections:
            errors.append(f"{rel}: empty sections: {', '.join(empty_sections)}")
        errors.extend(_team_run_errors(rel, artifact_type, section_text, body, workbench))
        errors.extend(_handoff_log_errors(rel, artifact_type, section_text, body, workbench))
        errors.extend(_team_review_errors(rel, artifact_type, frontmatter, section_text, body))
        errors.extend(_approval_pack_errors(rel, artifact_type, section_text, workbench))
        errors.extend(_live_acceptance_identity_errors(rel, artifact_type, frontmatter))
        errors.extend(_live_acceptance_report_errors(rel, artifact_type, frontmatter, section_text))
        errors.extend(_complete_team_pass_claim_errors(rel, artifact_type, frontmatter, text))
    return errors


def validate_workbench(workbench: Path, *, require_artifacts: bool = False) -> Report:
    report = Report()
    report.data["workbench"] = str(workbench)
    if not workbench.is_dir():
        report.add("REVISE", "workbench.path", "Workbench directory is missing")
        report.action(f"Create workbench at {workbench}.")
        return report

    protected = _protected_paths(workbench)
    report.data["protected_paths"] = protected
    if protected:
        report.add("REVISE", "workbench.protected_paths", "Protected auth/raw-data paths are present")
        report.action("Move env/auth/secret/raw customer files outside the Markdown workbench.")
    else:
        report.add("PASS", "workbench.protected_paths", "No protected auth/raw-data paths found")

    missing_dirs = [
        spec["folder"]
        for spec in ARTIFACT_TYPES.values()
        if not (workbench / str(spec["folder"])).is_dir()
    ]
    missing_dirs = sorted(set(missing_dirs))
    report.data["missing_dirs"] = missing_dirs
    if missing_dirs:
        report.add("REVISE", "workbench.layout", "Artifact destination folders are missing")
        report.action("Restore missing marketing/content/support/kb workbench folders.")
    else:
        report.add("PASS", "workbench.layout", "All artifact destination folders exist")

    template_errors: list[str] = []
    for artifact_type in sorted(ARTIFACT_TYPES):
        template = workbench / "templates" / f"{artifact_type}.md"
        legacy_template_names = {
            "content-pack": "content-pack.md",
            "support-draft": "support-draft.md",
            "ops-report": "ops-report.md",
            "knowledge-entry": "knowledge-entry.md",
            "research-brief": "research-brief.md",
        }
        if artifact_type in legacy_template_names:
            template = workbench / "templates" / legacy_template_names[artifact_type]
        if not template.is_file():
            template_errors.append(f"templates/{template.name}: missing")
            continue
        template_errors.extend(validate_markdown_file(template, workbench, template=True))
    report.data["template_errors"] = template_errors
    if template_errors:
        report.add("REVISE", "workbench.templates", "Template contract errors found")
        report.action("Fix missing or invalid workbench templates.")
    else:
        report.add("PASS", "workbench.templates", "Workbench templates match artifact contracts")

    artifact_paths = [
        path for path in _safe_markdown_paths(workbench) if not _rel(path, workbench).startswith("templates/")
    ]
    artifact_errors: list[str] = []
    for path in artifact_paths:
        artifact_errors.extend(validate_markdown_file(path, workbench, template=False))
    report.data["artifact_count"] = len(artifact_paths)
    report.data["artifact_errors"] = artifact_errors
    if require_artifacts and not artifact_paths:
        report.add("REVISE", "workbench.artifacts", "At least one artifact is required for this validation run")
    elif artifact_errors:
        report.add("REVISE", "workbench.artifacts", "Artifact contract errors found")
        report.action("Fix invalid Markdown artifacts before treating the workbench as accepted.")
    else:
        report.add("PASS", "workbench.artifacts", f"{len(artifact_paths)} artifact(s) satisfy the contract")
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--require-artifacts", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report = validate_workbench(Path(args.workbench).expanduser(), require_artifacts=bool(args.require_artifacts))
    payload = report.as_dict()
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(f"status={payload['status']}")
        for check in payload["checks"]:
            print(f"{check['status']} {check['name']}: {check['message']}")
    return 0 if report.status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
