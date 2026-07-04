#!/usr/bin/env python3
"""Build a draft-only Solo Operator Mission Control report.

This helper turns an overloaded operator brief into a prioritized Hermes agent
queue. It reads only validator-approved Markdown artifacts from the Operator
Workbench and never reads env files, auth files, raw attachments, raw customer
exports, or token files.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shlex
from pathlib import Path
from typing import Any

try:
    import operator_marketing_team_status as team_status
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_solo_operator_mission_control in tests
    from scripts import operator_marketing_team_status as team_status  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_BRIEF_CHARS = 2600
MAX_COMMAND_BRIEF_CHARS = 140
PROTECTED_VALUE_HINT_RE = re.compile(r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])", re.IGNORECASE)
LIVE_ACTION_RE = re.compile(
    r"\b(?:publish|post live|schedule|send|sende|versende|export|exportiere|"
    r"authenticate|auth|connect connector|launch|starte|activate|aktiviere|"
    r"close ticket|schliesse|schließe|crm update|budget|mailchimp|buffer|hubspot|google ads)\b",
    re.IGNORECASE,
)
CURRENT_TECH_RE = re.compile(
    r"\b(?:latest|current|aktuell|neueste|heute|today|local[- ]?ai|lokale ki|llm|rag|vllm|ollama|mlx|llama\.cpp|open webui)\b",
    re.IGNORECASE,
)
SUPPORT_RE = re.compile(
    r"\b(?:kunde|kunden|kundenfragen?|kundenantwort(?:en)?|customer|client|support|ticket|faq|antwort|reply|frage|problem)\b",
    re.IGNORECASE,
)
CONTENT_RE = re.compile(r"\b(?:linkedin|instagram|tiktok|shorts?|podcast|toilet talk|newsletter|post|content|social)\b", re.IGNORECASE)
CAMPAIGN_RE = re.compile(r"\b(?:campaign|kampagne|marketing|strategie|positionierung|launch|angebot|offer)\b", re.IGNORECASE)
KB_RE = re.compile(r"\b(?:wissen|knowledge|kb|wiki|notiz|note|quelle|source|link|gelernt|gemerkt)\b", re.IGNORECASE)


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
    }


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    return (lowered or "mission-control")[:80].strip("-") or "mission-control"


def _brief_arg(brief: str) -> str:
    cleaned = re.sub(r"\s+", " ", brief.strip())
    if len(cleaned) > MAX_COMMAND_BRIEF_CHARS:
        cleaned = cleaned[:MAX_COMMAND_BRIEF_CHARS].rstrip() + " [truncated by Mission Control]"
    return cleaned


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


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


def _safe_input_errors(brief: str, sources: list[str]) -> list[str]:
    errors: list[str] = []
    if not brief.strip():
        errors.append("brief is required")
    if len(brief) > MAX_BRIEF_CHARS:
        errors.append(f"brief exceeds {MAX_BRIEF_CHARS} characters")
    for label, value in [("brief", brief), *[(f"source[{idx}]", source) for idx, source in enumerate(sources)]]:
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINT_RE.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _source_candidates(workbench: Path, *, limit: int) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for path in validator._safe_markdown_paths(workbench):
        rel = _rel(path, workbench)
        if rel.startswith("templates/") or rel.startswith("ops/reports/"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if validator.SECRET_VALUE_RE.search(text):
            continue
        frontmatter, body = validator._parse_frontmatter(text)
        artifact_type = frontmatter.get("type", "")
        if artifact_type not in validator.ARTIFACT_TYPES:
            continue
        sections = validator._section_content(body)
        sources = _parse_list_value(frontmatter.get("sources", ""))
        candidates.append(
            {
                "path": rel,
                "type": artifact_type,
                "date": frontmatter.get("date", ""),
                "summary": _section_line(sections.get("Summary", ""), fallback=Path(rel).stem.replace("-", " ")),
                "external_sources": [source for source in sources if source.startswith(("http://", "https://"))],
            }
        )
    candidates.sort(key=lambda item: (str(item.get("date") or ""), str(item.get("path") or "")), reverse=True)
    return candidates[: max(1, limit)]


def _command(script: str, workbench: Path, *args: str) -> str:
    return " ".join(
        shlex.quote(item)
        for item in ["python3", f"scripts/{script}", "--workbench", str(workbench), *args, "--json"]
    )


def _queue_item(
    rank: int,
    *,
    agent: str,
    intent: str,
    artifact_type: str,
    command: str,
    reason: str,
    approval: str = "draft-only",
) -> dict[str, Any]:
    return {
        "rank": rank,
        "agent": agent,
        "intent": intent,
        "artifact_type": artifact_type,
        "command": command,
        "reason": reason,
        "approval_gate": approval,
    }


def _build_queue(brief: str, workbench: Path, *, has_external_sources: bool, has_runs: bool) -> list[dict[str, Any]]:
    clean = _brief_arg(brief)
    lower = brief.lower()
    queue: list[dict[str, Any]] = []
    rank = 1

    if KB_RE.search(brief) or not has_external_sources:
        queue.append(
            _queue_item(
                rank,
                agent="capture",
                intent="source_or_knowledge_capture",
                artifact_type="knowledge-entry/research-brief",
                command=_command("operator_workbench_capture.py", workbench, "--artifact-type", "research-brief", "--title", clean, "--summary", clean, "--source", "SOURCE_URL"),
                reason="Capture the raw signal first so later content and support drafts have a source trail.",
            )
        )
        rank += 1

    if CURRENT_TECH_RE.search(brief):
        queue.append(
            _queue_item(
                rank,
                agent="local-ai",
                intent="current_local_ai_research",
                artifact_type="research-brief",
                command=_command("operator_local_ai_research_brief.py", workbench, "--topic", clean, "--source", "SOURCE_URL"),
                reason="Current/local-AI claims must be verified from URL sources before public or customer-facing reuse.",
            )
        )
        rank += 1

    if CAMPAIGN_RE.search(brief) or CONTENT_RE.search(brief) or "hilfe" in lower or "panic" in lower or "panik" in lower:
        queue.append(
            _queue_item(
                rank,
                agent="marketing-team",
                intent="coordinated_campaign_sprint",
                artifact_type="campaign-sprint-pack",
                command=_command("operator_marketing_team_run.py", workbench, "--brief", clean),
                reason="Coordinate the full specialist team into one draft campaign sprint package.",
            )
        )
        rank += 1

    if CONTENT_RE.search(brief) or has_external_sources:
        queue.append(
            _queue_item(
                rank,
                agent="content",
                intent="source_backed_content_drafts",
                artifact_type="social/short-video/repurposing/podcast/newsletter drafts",
                command=_command("operator_content_draft_pack.py", workbench, "--topic", clean, "--require-sources"),
                reason="Turn source-backed Workbench notes into channel drafts after capture/research exists.",
            )
        )
        rank += 1

    if SUPPORT_RE.search(brief):
        queue.append(
            _queue_item(
                rank,
                agent="support",
                intent="customer_safe_support_draft",
                artifact_type="support-draft",
                command=_command("operator_support_draft.py", workbench, "--ticket-summary", clean),
                reason="Customer-facing replies must stay redacted drafts until human approval.",
            )
        )
        rank += 1

    queue.append(
        _queue_item(
            rank,
            agent="marketing-team",
            intent="daily_queue_or_status",
            artifact_type="ops-report",
            command=(
                _command("operator_marketing_team_status.py", workbench, "--write-report")
                if has_runs
                else _command("operator_marketing_daily_brief.py", workbench, "--require-sources", "--write-report")
            ),
            reason="Close the loop with a dashboard or daily queue after artifacts exist.",
        )
    )
    return queue


def _frontmatter(date: str, sources: list[str]) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            f"sources: {_json_list(sources[:30])}",
            "tags: [mission-control, solo-operator, marketing-team, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _report_markdown(payload: dict[str, Any], *, date: str, sources: list[str]) -> str:
    queue = payload.get("queue") if isinstance(payload.get("queue"), list) else []
    live_actions = payload.get("held_live_actions") if isinstance(payload.get("held_live_actions"), list) else []
    source_lines = payload.get("source_paths") if isinstance(payload.get("source_paths"), list) else []
    queue_lines = [
        f"- P{item['rank']} `{item['agent']}` -> `{item['artifact_type']}`: {item['reason']}\n  Command: `{item['command']}`"
        for item in queue[:12]
        if isinstance(item, dict)
    ]
    return (
        _frontmatter(date, sources)
        + "# Solo Operator Mission Control\n\n"
        + "## Summary\n\n"
        + f"Draft-only mission control report for: {payload.get('brief')}\n\n"
        + f"Queue items: {len(queue)}. Workbench sources: {payload.get('source_count')}. "
        + f"External URL sources: {payload.get('external_source_count')}. Team runs: {payload.get('team_run_count')}.\n\n"
        + "## Checks\n\n"
        + f"- Workbench validator: {payload.get('validator', {}).get('status')}\n"
        + f"- Mission Control status: {payload.get('status')}\n"
        + f"- Live action requests held: {len(live_actions)}\n"
        + "- Env/auth/raw customer files were not read.\n\n"
        + "## Findings\n\n"
        + "Prioritized agent queue:\n"
        + ("\n".join(queue_lines) if queue_lines else "- No queue generated.")
        + "\n\nWorkbench source artifacts:\n"
        + ("\n".join(f"- `{path}`" for path in source_lines[:10]) if source_lines else "- No source artifacts available yet.")
        + "\n\nHeld live actions:\n"
        + ("\n".join(f"- {item}" for item in live_actions) if live_actions else "- None detected; live actions still require explicit approval.")
        + "\n\n"
        + "## Decisions\n\n"
        + "- Treat this report as dispatch guidance, not live execution.\n"
        + "- Run capture/research before public claims when sources are missing.\n"
        + "- Keep publish, schedule, send, export, auth, connector, CRM, ads, install, expose, and budget actions blocked.\n\n"
        + "## Open Questions\n\n"
        + "- Which queue item should the operator approve for the next Hermes run?\n"
        + "- Which source URL or redacted customer note is missing?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- Run P{item['rank']}: `{item['command']}`" for item in queue[:8] if isinstance(item, dict)) or "- Capture one source-backed note.")
        + "\n"
    )


def build_mission_control(
    *,
    workbench: Path,
    brief: str,
    sources: list[str] | None = None,
    limit: int = 12,
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_brief = re.sub(r"\s+", " ", brief.strip())
    clean_sources = [source.strip() for source in sources or [] if source.strip()]
    errors = _safe_input_errors(clean_brief, clean_sources)
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    if errors:
        return {"status": "REVISE", "errors": errors, "queue": [], "secret_policy": _secret_policy(), "live_actions_held": True}

    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        return {
            "status": "REVISE",
            "errors": ["workbench validation is not PASS"],
            "queue": [],
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "secret_policy": _secret_policy(),
            "live_actions_held": True,
        }

    candidates = _source_candidates(workbench, limit=limit)
    external_source_count = sum(len(item.get("external_sources", [])) for item in candidates) + len(
        [source for source in clean_sources if source.startswith(("http://", "https://"))]
    )
    status_payload = team_status.build_status(workbench=workbench, limit=5, require_runs=False)
    has_runs = int(status_payload.get("run_count") or 0) > 0
    held_live_actions = sorted(set(match.group(0).lower() for match in LIVE_ACTION_RE.finditer(clean_brief)))
    queue = _build_queue(clean_brief, workbench, has_external_sources=external_source_count > 0, has_runs=has_runs)
    if CURRENT_TECH_RE.search(clean_brief) and external_source_count == 0:
        queue[0:0] = [
            _queue_item(
                0,
                agent="local-ai",
                intent="missing_current_source_gate",
                artifact_type="source-required",
                command="Provide at least one URL source before public/customer claims.",
                reason="Latest/current technical claims are unverified until source-backed.",
                approval="blocked_until_source",
            )
        ]
    for idx, item in enumerate(queue, start=1):
        item["rank"] = idx

    payload: dict[str, Any] = {
        "status": "PASS",
        "workbench": str(workbench),
        "date": date,
        "brief": clean_brief,
        "errors": [],
        "queue": queue,
        "source_count": len(candidates),
        "external_source_count": external_source_count,
        "source_paths": [str(item["path"]) for item in candidates],
        "team_run_count": int(status_payload.get("run_count") or 0),
        "team_status": {
            "status": status_payload.get("status"),
            "next_actions": status_payload.get("next_actions", []),
        },
        "held_live_actions": held_live_actions,
        "live_actions_held": True,
        "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
        "secret_policy": _secret_policy(),
    }
    if write_report:
        slug = _slugify(clean_brief)
        report_path = workbench / "ops" / "reports" / f"{date}-mission-control-{slug}.md"
        if report_path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"report already exists: {_rel(report_path, workbench)}")
        else:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(_report_markdown(payload, date=date, sources=clean_sources), encoding="utf-8")
            payload["report"] = {"relative_path": _rel(report_path, workbench), "path": str(report_path)}
            report_errors = validator.validate_markdown_file(report_path, workbench, template=False)
            if report_errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(report_errors)
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--brief", required=True)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_mission_control(
        workbench=Path(args.workbench),
        brief=str(args.brief),
        sources=list(args.source or []),
        limit=max(1, int(args.limit)),
        write_report=bool(args.write_report),
        date=str(args.date),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        for item in payload.get("queue", []):
            print(f"P{item['rank']} {item['agent']}: {item['intent']}")
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
