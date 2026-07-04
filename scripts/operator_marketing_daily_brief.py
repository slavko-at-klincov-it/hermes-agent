#!/usr/bin/env python3
"""Build a draft-only daily marketing operator brief from the Workbench.

The brief reads only validator-approved Markdown artifacts. It does not read
env files, auth files, raw attachments, raw customer exports, or token files.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

try:
    import operator_marketing_team_status as team_status
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_daily_brief in tests
    from scripts import operator_marketing_team_status as team_status  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
STALE_RESEARCH_DAYS = 14
SOURCE_ARTIFACT_TYPES = {
    "knowledge-entry",
    "research-brief",
    "content-pack",
    "social-draft-pack",
    "short-video-script-pack",
    "repurposing-plan",
    "podcast-production-pack",
    "newsletter-issue",
    "support-draft",
    "marketing-strategy",
    "audience-profile",
    "campaign-plan",
    "editorial-calendar",
    "analytics-report",
    "distribution-plan",
    "brand-voice-guide",
    "customer-insight-brief",
    "experiment-plan",
    "seo-content-brief",
    "ads-campaign-plan",
    "email-lifecycle-plan",
    "community-pr-plan",
    "revops-workflow-draft",
}
TYPE_PRIORITY = {
    "research-brief": 0,
    "knowledge-entry": 1,
    "customer-insight-brief": 2,
    "social-draft-pack": 3,
    "short-video-script-pack": 4,
    "repurposing-plan": 5,
    "campaign-plan": 6,
}
MAX_REPORT_SLUG_CHARS = 90


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _slugify(value: str) -> str:
    lowered = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return lowered[:MAX_REPORT_SLUG_CHARS].strip("-")


def _parse_list_value(value: str) -> list[str]:
    value = value.strip()
    if not value or value == "[]":
        return []
    if value.startswith("[") and value.endswith("]"):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    return [item.strip().strip("\"'") for item in value.strip("[]").split(",") if item.strip()]


def _section_line(text: str, *, fallback: str = "") -> str:
    for raw in text.splitlines():
        cleaned = re.sub(r"^[-*]\s+", "", raw.strip())
        cleaned = re.sub(r"^\d+\.\s+", "", cleaned)
        if cleaned:
            return cleaned[:220]
    return fallback


def _bullet_lines(text: str, *, limit: int = 5) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        cleaned = re.sub(r"^[-*]\s+", "", raw.strip())
        cleaned = re.sub(r"^\d+\.\s+", "", cleaned)
        if cleaned and cleaned not in lines:
            lines.append(cleaned[:220])
        if len(lines) >= limit:
            break
    return lines


def _date_value(value: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def _keywords(*values: str, limit: int = 6) -> list[str]:
    stopwords = {
        "und",
        "oder",
        "the",
        "and",
        "for",
        "with",
        "from",
        "draft",
        "status",
        "summary",
        "marketing",
        "content",
        "operator",
    }
    found: list[str] = []
    for value in values:
        for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9-]{2,}", value.lower()):
            if word in stopwords or word in found:
                continue
            found.append(word)
            if len(found) >= limit:
                return found
    return found


def _read_candidate(path: Path, workbench: Path) -> dict[str, Any] | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if validator.SECRET_VALUE_RE.search(text):
        return None
    frontmatter, body = validator._parse_frontmatter(text)
    artifact_type = frontmatter.get("type", "")
    if artifact_type not in SOURCE_ARTIFACT_TYPES:
        return None
    sections = validator._section_content(body)
    rel = _rel(path, workbench)
    sources = _parse_list_value(frontmatter.get("sources", ""))
    tags = _parse_list_value(frontmatter.get("tags", ""))
    summary = _section_line(sections.get("Summary", ""), fallback=Path(rel).stem.replace("-", " "))
    source_notes = sections.get("Source Notes") or sections.get("Evidence") or sections.get("Links / Sources", "")
    external_sources = [source for source in sources if source.startswith(("http://", "https://"))]
    source_note_lines = [
        line for line in _bullet_lines(source_notes, limit=4) if "no external sources" not in line.lower()
    ]
    candidate_keywords = _keywords(rel, " ".join(tags), summary, source_notes)
    return {
        "path": rel,
        "type": artifact_type,
        "date": frontmatter.get("date", ""),
        "status": frontmatter.get("status", ""),
        "summary": summary,
        "sources": sources,
        "external_sources": external_sources,
        "source_notes": source_note_lines,
        "tags": tags,
        "keywords": candidate_keywords,
        "source_file": str(path),
    }


def _candidate_sort_key(candidate: dict[str, Any]) -> tuple[int, int, str]:
    artifact_date = _date_value(str(candidate.get("date") or ""))
    return (
        TYPE_PRIORITY.get(str(candidate.get("type")), 20),
        -artifact_date.toordinal() if artifact_date else 0,
        str(candidate.get("path") or ""),
    )


def _source_candidates(workbench: Path, *, limit: int) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for path in validator._safe_markdown_paths(workbench):
        rel = _rel(path, workbench)
        if rel.startswith("templates/") or rel.startswith("ops/reports/"):
            continue
        candidate = _read_candidate(path, workbench)
        if candidate:
            candidates.append(candidate)
    candidates.sort(key=_candidate_sort_key)
    return candidates[: max(1, limit)]


def _freshness_warnings(candidates: list[dict[str, Any]], *, date: str) -> list[str]:
    today = _date_value(date) or dt.date.today()
    warnings: list[str] = []
    for candidate in candidates:
        artifact_date = _date_value(str(candidate.get("date") or ""))
        artifact_type = str(candidate.get("type") or "")
        topic_text = " ".join(
            [
                str(candidate.get("summary") or ""),
                " ".join(candidate.get("keywords") or []),
                " ".join(candidate.get("tags") or []),
            ]
        ).lower()
        is_current_sensitive = artifact_type == "research-brief" or any(
            term in topic_text for term in ("latest", "current", "local-ai", "llm", "rag", "vllm", "ollama", "mlx")
        )
        if is_current_sensitive and artifact_date and (today - artifact_date).days > STALE_RESEARCH_DAYS:
            warnings.append(
                f"`{candidate['path']}` is older than {STALE_RESEARCH_DAYS} days; verify current tool/model claims before publishing."
            )
        if is_current_sensitive and not candidate.get("external_sources"):
            warnings.append(f"`{candidate['path']}` has no external URL source; mark latest/current claims as unverified.")
    if not candidates:
        warnings.append("No source artifacts found; capture or research at least one Workbench note before source-backed content.")
    return warnings[:10]


def _topic_lines(candidates: list[dict[str, Any]]) -> list[str]:
    topics: list[str] = []
    for candidate in candidates:
        keyword_text = ", ".join(candidate.get("keywords") or []) or str(candidate.get("type") or "workbench")
        topics.append(f"{candidate['summary']} (`{candidate['path']}`, {keyword_text})")
        if len(topics) >= 5:
            break
    if not topics:
        topics.append("Capture one current operator question, source, or customer-safe insight before drafting.")
    return topics


def _content_queue(
    candidates: list[dict[str, Any]],
    status_payload: dict[str, Any],
    warnings: list[str],
) -> dict[str, list[str]]:
    topics = _topic_lines(candidates)
    lead = topics[0]
    second = topics[1] if len(topics) > 1 else lead
    next_actions = [str(item) for item in status_payload.get("next_actions", []) if str(item).strip()]
    revision = next_actions[0] if next_actions else "Select one draft and request explicit human approval before publishing."
    source_warning = warnings[0] if warnings else "Sources are present; still verify technical claims before approval."
    return {
        "LinkedIn": [
            f"Authority post: explain {lead} as a concrete solo-operator lesson with one tradeoff and one CTA.",
            f"Implementation note: turn {second} into a local-AI/RAG decision checklist.",
            f"Review-led post: address `{revision}` without implying any live action happened.",
        ],
        "TikTok / Shorts": [
            f"Hook: Stop choosing tools first. Start from {lead}.",
            "Hook: Your RAG demo is not ready until it can cite sources and admit uncertainty.",
            f"Hook: {source_warning}",
        ],
        "Short Video Scripts": [
            f"Script task: turn {lead} into a 15-second problem hook, a 20-second proof-loop script, and a 30-second Toilet Talk cutdown.",
            "Shot task: list one face-to-camera opener, one safe source/checklist visual, one tradeoff overlay, and one CTA.",
            "Approval task: verify no customer screen, private URL, unsupported benchmark, upload, schedule, boost, or connector auth is implied.",
        ],
        "Instagram": [
            f"Carousel: 5 decisions behind {lead}.",
            "Story poll: Should this stay local, hybrid, or cloud? Collect replies as future research notes.",
        ],
        "Podcast / Toilet Talk": [
            f"Record a short segment: what changed, what is risky, and what the operator would do next for {lead}.",
            "Clip one practical objection and answer it with a draft-only CTA.",
        ],
        "Newsletter": [
            f"Lead item: summarize {lead} with source notes, decisions, and open questions.",
            "Reuse block: list the week's safest draft assets and what still needs verification.",
        ],
        "Support / KB": [
            "Convert repeated customer questions into a redacted knowledge-entry draft.",
            "If a support draft exists, extract one customer-safe objection for audience research.",
        ],
    }


def _frontmatter(date: str, sources: list[str]) -> str:
    source_text = "[" + ", ".join(json.dumps(source, ensure_ascii=False) for source in sources[:20]) + "]"
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            f"sources: {source_text}",
            "tags: [marketing, daily-brief, operator-os, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    queue = payload.get("content_queue") if isinstance(payload.get("content_queue"), dict) else {}
    queue_lines: list[str] = []
    for channel, items in queue.items():
        queue_lines.append(f"- {channel}:")
        queue_lines.extend(f"  - {item}" for item in list(items)[:4])
    topic_lines = payload.get("topic_candidates") if isinstance(payload.get("topic_candidates"), list) else []
    warning_lines = payload.get("freshness_warnings") if isinstance(payload.get("freshness_warnings"), list) else []
    followups = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    return (
        _frontmatter(date, [str(source) for source in payload.get("source_paths", [])])
        + "# Marketing Daily Brief\n\n"
        + "## Summary\n\n"
        + f"Daily draft-only operator brief for {date}. "
        + f"Source artifacts: {payload.get('source_count')}; external URL sources: {payload.get('external_source_count')}; "
        + f"team runs: {payload.get('team_status', {}).get('run_count', 0)}.\n\n"
        + "## Checks\n\n"
        + f"- Workbench validator: {payload.get('validator', {}).get('status')}\n"
        + f"- Daily brief status: {payload.get('status')}\n"
        + "- Live publish/send/export/auth/install actions are held for human approval.\n"
        + f"- Source-backed mode: {'available' if payload.get('external_source_count') else 'missing'}.\n\n"
        + "## Findings\n\n"
        + "Topic candidates:\n"
        + ("\n".join(f"- {item}" for item in topic_lines) if topic_lines else "- No topic candidates.")
        + "\n\nFreshness warnings:\n"
        + ("\n".join(f"- {item}" for item in warning_lines) if warning_lines else "- No stale-source warnings.")
        + "\n\nContent queue:\n"
        + ("\n".join(queue_lines) if queue_lines else "- No content queue generated.")
        + "\n\n"
        + "## Decisions\n\n"
        + "- Treat this brief as planning and draft guidance only.\n"
        + "- Verify latest/current local-AI claims against fresh sources before approval.\n"
        + "- Do not publish, schedule, send, export, authenticate connectors, install services, or expose model endpoints from this report.\n\n"
        + "## Open Questions\n\n"
        + "- Which channel gets the first human-polished draft today?\n"
        + "- Which topic needs fresh source verification before it can become a public claim?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- {item}" for item in followups[:10]) if followups else "- Capture one source-backed note or create a campaign sprint.")
        + "\n"
    )


def build_daily_brief(
    *,
    workbench: Path,
    limit: int = 12,
    require_sources: bool = False,
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    report_slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    errors: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    clean_report_slug = _slugify(report_slug)
    if report_slug and not clean_report_slug:
        errors.append("report_slug must contain at least one alphanumeric character")
    if report_slug and (
        validator.SECRET_VALUE_RE.search(report_slug) or validator.PROTECTED_PATH_RE.search(report_slug)
    ):
        errors.append("report_slug references a protected or secret-like value")
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
        return {
            "status": "REVISE",
            "workbench": str(workbench),
            "errors": errors,
            "source_count": 0,
            "external_source_count": 0,
            "source_paths": [],
            "content_queue": {},
            "freshness_warnings": [],
            "team_status": {"status": "SKIPPED", "run_count": 0},
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "live_actions_held": True,
            "secret_policy": _secret_policy(),
        }

    candidates = _source_candidates(workbench, limit=limit)
    external_source_count = sum(len(candidate.get("external_sources", [])) for candidate in candidates)
    if require_sources and external_source_count == 0:
        errors.append("no source-backed Workbench artifacts found")
    status_payload = team_status.build_status(workbench=workbench, limit=5, require_runs=False)
    if status_payload.get("status") != "PASS":
        errors.append("marketing-team status has incomplete runs")
    warnings = _freshness_warnings(candidates, date=date)
    queue = _content_queue(candidates, status_payload, warnings)
    source_paths = [str(candidate["path"]) for candidate in candidates]
    next_actions: list[str] = []
    next_actions.extend(warnings[:4])
    for action in status_payload.get("next_actions", [])[:6]:
        if str(action) not in next_actions:
            next_actions.append(str(action))
    if not next_actions:
        next_actions.append("Pick one queue item, verify claims, and request human approval before any live action.")

    payload: dict[str, Any] = {
        "status": "PASS" if not errors else "REVISE",
        "workbench": str(workbench),
        "date": date,
        "errors": errors,
        "source_count": len(candidates),
        "external_source_count": external_source_count,
        "source_paths": source_paths,
        "topic_candidates": _topic_lines(candidates),
        "freshness_warnings": warnings,
        "content_queue": queue,
        "team_status": {
            "status": status_payload.get("status"),
            "run_count": status_payload.get("run_count", 0),
            "next_actions": status_payload.get("next_actions", []),
        },
        "next_actions": next_actions,
        "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }
    if write_report:
        report_name = f"{date}-{clean_report_slug}-marketing-daily-brief.md" if clean_report_slug else f"{date}-marketing-daily-brief.md"
        report_path = workbench / "ops" / "reports" / report_name
        if report_path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"report already exists: {_rel(report_path, workbench)}")
        else:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
            payload["report"] = {"relative_path": _rel(report_path, workbench), "path": str(report_path)}
            report_validation = validator.validate_markdown_file(report_path, workbench, template=False)
            if report_validation:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(report_validation)
    return payload


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--require-sources", action="store_true")
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--report-slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_daily_brief(
        workbench=Path(args.workbench),
        limit=max(1, int(args.limit)),
        require_sources=bool(args.require_sources),
        write_report=bool(args.write_report),
        date=str(args.date),
        report_slug=str(args.report_slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        print(f"sources={payload['source_count']} external_sources={payload['external_source_count']}")
        for channel, items in payload.get("content_queue", {}).items():
            first = items[0] if items else ""
            print(f"- {channel}: {first}")
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
