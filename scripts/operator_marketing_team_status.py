#!/usr/bin/env python3
"""Summarize Hermes Operator Workbench marketing-team runs.

This script reads only Markdown artifacts allowed by the Workbench validator. It
does not read env files, auth files, raw attachments, or raw customer exports.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

try:
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_team_status in tests
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
EXPECTED_ARTIFACT_TYPES = set(validator.TEAM_RUN_REQUIRED_MANIFEST_TYPES.values())
LIVE_HOLD_TERMS = ("hold", "blocked", "revise_before_live", "human approval")
LIVE_APPROVAL_TERM = "approved_for_live"
COMPLETE_TEAM_BLOCKED_GATES = [
    "visible_agent_client_ids",
    "visible_route_preflight",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _read_artifact(path: Path) -> tuple[dict[str, str], str, dict[str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    frontmatter, body = validator._parse_frontmatter(text)
    return frontmatter, body, validator._section_content(body)


def _safe_artifact_type(path: Path, workbench: Path) -> str:
    try:
        if validator.PROTECTED_PATH_RE.search(_rel(path, workbench)):
            return ""
        frontmatter, _body, _sections = _read_artifact(path)
    except OSError:
        return ""
    return frontmatter.get("type", "")


def _bullet_lines(text: str, *, limit: int = 8) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        cleaned = raw.strip()
        if not cleaned:
            continue
        cleaned = re.sub(r"^[-*]\s+", "", cleaned)
        cleaned = re.sub(r"^\d+\.\s+", "", cleaned)
        if cleaned and cleaned not in lines:
            lines.append(cleaned)
        if len(lines) >= limit:
            break
    return lines


def _first_nonempty_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def _manifest_records(workbench: Path, manifest: str) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for manifest_path in validator._manifest_paths(manifest):
        record = {"relative_path": manifest_path, "type": "", "status": "missing"}
        if manifest_path.startswith("/") or ".." in Path(manifest_path).parts:
            record["status"] = "unsafe"
            records.append(record)
            continue
        target = workbench / manifest_path
        if target.is_file():
            record["type"] = _safe_artifact_type(target, workbench)
            record["status"] = "present" if record["type"] else "unreadable"
        records.append(record)
    return records


def _section_labeled_path(sections: dict[str, str], section: str, label: str) -> str:
    prefix = label.strip().lower()
    for raw in sections.get(section, "").splitlines():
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


def _section_labeled_value(sections: dict[str, str], section: str, label: str) -> str:
    prefix = label.strip().lower()
    for raw in sections.get(section, "").splitlines():
        cleaned = raw.strip()
        if not cleaned:
            continue
        normalized = re.sub(r"^[-*]\s+", "", cleaned).strip()
        if prefix and not normalized.lower().startswith(prefix):
            continue
        if ":" in normalized:
            value = normalized.split(":", 1)[1].strip()
        else:
            value = normalized
        value = value.strip("` ")
        return "" if value.lower() == "missing" else value
    return ""


def _review_summary(workbench: Path, records: list[dict[str, str]]) -> dict[str, Any]:
    review_paths = [
        record["relative_path"]
        for record in records
        if record.get("type") == "marketing-team-review" and record.get("status") == "present"
    ]
    if not review_paths:
        return {
            "path": "",
            "approval_verdict": "",
            "revision_queue": [],
            "safety_review": "",
        }
    path = workbench / review_paths[0]
    _frontmatter, _body, sections = _read_artifact(path)
    return {
        "path": review_paths[0],
        "approval_verdict": _first_nonempty_line(sections.get("Approval Verdict", "")),
        "revision_queue": _bullet_lines(sections.get("Revision Queue", "")),
        "safety_review": _first_nonempty_line(sections.get("Safety Review", "")),
    }


def _handoff_summary(workbench: Path, records: list[dict[str, str]]) -> dict[str, Any]:
    handoff_paths = [
        record["relative_path"]
        for record in records
        if record.get("type") == "marketing-handoff-log" and record.get("status") == "present"
    ]
    if not handoff_paths:
        return {"path": "", "open_loops": [], "run_state": ""}
    path = workbench / handoff_paths[0]
    _frontmatter, _body, sections = _read_artifact(path)
    return {
        "path": handoff_paths[0],
        "run_state": _first_nonempty_line(sections.get("Run State", "")),
        "open_loops": _bullet_lines(sections.get("Open Loops", "")),
    }


def _live_status(review: dict[str, Any], missing_types: list[str]) -> str:
    verdict = str(review.get("approval_verdict") or "").lower()
    safety = str(review.get("safety_review") or "").lower()
    if missing_types:
        return "incomplete"
    if LIVE_APPROVAL_TERM in verdict and not any(term in safety for term in LIVE_HOLD_TERMS):
        return "approved_for_live"
    return "blocked_until_human_approval"


def _claim_boundary(runs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": "Local draft scaffold and status dashboard only.",
        "status_pass_meaning": (
            "PASS means the dashboard and local draft artifacts are internally consistent; "
            "it does not prove a live, visible, complete agentic marketing team."
        ),
        "reason": "This status runner reads Workbench Markdown only and does not execute target live gates.",
        "run_live_statuses": [str(run.get("live_status") or "unknown") for run in runs],
        "blocked_gates": COMPLETE_TEAM_BLOCKED_GATES,
    }


def _run_summary(path: Path, workbench: Path) -> dict[str, Any]:
    frontmatter, body, sections = _read_artifact(path)
    manifest = sections.get("Artifact Manifest", "")
    records = _manifest_records(workbench, manifest)
    present_types = sorted({record["type"] for record in records if record.get("status") == "present" and record.get("type")})
    missing_types = sorted(EXPECTED_ARTIFACT_TYPES - set(present_types))
    review = _review_summary(workbench, records)
    handoff = _handoff_summary(workbench, records)
    open_questions = _bullet_lines(sections.get("Open Questions", ""), limit=4)
    followups = _bullet_lines(sections.get("Follow-ups", ""), limit=4)
    next_actions: list[str] = []
    if missing_types:
        next_actions.append("Restore missing run artifacts: " + ", ".join(missing_types))
    next_actions.extend(str(item) for item in review.get("revision_queue", [])[:4])
    next_actions.extend(str(item) for item in handoff.get("open_loops", [])[:3])
    if not next_actions:
        next_actions.append("Review draft package and request explicit human approval before any live action.")
    return {
        "path": _rel(path, workbench),
        "type": frontmatter.get("type", ""),
        "date": frontmatter.get("date", ""),
        "status": frontmatter.get("status", ""),
        "summary": _first_nonempty_line(sections.get("Summary", "")),
        "manifest_count": len(records),
        "manifest_artifacts": records,
        "present_types": present_types,
        "missing_types": missing_types,
        "review": review,
        "handoff": handoff,
        "live_status": _live_status(review, missing_types),
        "open_questions": open_questions,
        "followups": followups,
        "next_actions": next_actions[:10],
        "source_file": str(path),
    }


def _team_run_paths(workbench: Path) -> list[Path]:
    paths: list[Path] = []
    for path in validator._safe_markdown_paths(workbench):
        rel = _rel(path, workbench)
        if rel.startswith("templates/"):
            continue
        try:
            frontmatter, _body, _sections = _read_artifact(path)
        except OSError:
            continue
        if frontmatter.get("type") in validator.TEAM_RUN_TYPES:
            paths.append(path)
    paths.sort(key=lambda item: item.stat().st_mtime if item.exists() else 0, reverse=True)
    return paths


def _iteration_paths(workbench: Path) -> list[Path]:
    paths: list[Path] = []
    for path in validator._safe_markdown_paths(workbench):
        rel = _rel(path, workbench)
        if rel.startswith("templates/"):
            continue
        try:
            frontmatter, _body, _sections = _read_artifact(path)
        except OSError:
            continue
        if frontmatter.get("type") == "marketing-team-iteration":
            paths.append(path)
    paths.sort(key=lambda item: item.stat().st_mtime if item.exists() else 0, reverse=True)
    return paths


def _approval_paths(workbench: Path) -> list[Path]:
    paths: list[Path] = []
    for path in validator._safe_markdown_paths(workbench):
        rel = _rel(path, workbench)
        if rel.startswith("templates/"):
            continue
        try:
            frontmatter, _body, _sections = _read_artifact(path)
        except OSError:
            continue
        if frontmatter.get("type") == "marketing-approval-pack":
            paths.append(path)
    paths.sort(key=lambda item: item.stat().st_mtime if item.exists() else 0, reverse=True)
    return paths


def _iteration_summary(path: Path, workbench: Path) -> dict[str, Any]:
    frontmatter, _body, sections = _read_artifact(path)
    source_run_path = _section_labeled_path(sections, "Source Run", "Run")
    return {
        "path": _rel(path, workbench),
        "type": frontmatter.get("type", ""),
        "date": frontmatter.get("date", ""),
        "summary": _first_nonempty_line(sections.get("Summary", "")),
        "source_run": _first_nonempty_line(sections.get("Source Run", "")),
        "source_run_path": source_run_path,
        "top_assignment": _first_nonempty_line(sections.get("Agent Assignments", "")),
    }


def _approval_summary(path: Path, workbench: Path) -> dict[str, Any]:
    frontmatter, _body, sections = _read_artifact(path)
    source_run_path = _section_labeled_path(sections, "Source Run", "Run")
    source_iteration_path = _section_labeled_path(sections, "Source Run", "Iteration")
    selected_asset_path = _section_labeled_path(sections, "Selected Asset", "Path")
    claim_boundary = sections.get("Claim Boundary", "")
    validation_errors = validator.validate_markdown_file(path, workbench, template=False)
    claim_boundary_lower = claim_boundary.lower()
    claim_boundary_status = (
        "PASS"
        if "complete_agentic_marketing_team=blocked" in claim_boundary_lower
        and "explicit_operator_approval" in claim_boundary_lower
        and "blocked" in claim_boundary_lower
        else "REVISE"
    )
    return {
        "path": _rel(path, workbench),
        "type": frontmatter.get("type", ""),
        "date": frontmatter.get("date", ""),
        "summary": _first_nonempty_line(sections.get("Summary", "")),
        "selected_asset": _first_nonempty_line(sections.get("Selected Asset", "")),
        "source_run_path": source_run_path,
        "source_iteration_path": source_iteration_path,
        "selected_asset_path": selected_asset_path,
        "selected_asset_type": _section_labeled_value(sections, "Selected Asset", "Type"),
        "live_hold": _first_nonempty_line(sections.get("Live Action Hold", "")),
        "claim_boundary": _first_nonempty_line(claim_boundary),
        "claim_boundary_status": claim_boundary_status,
        "validation_status": "PASS" if not validation_errors else "REVISE",
        "validation_errors": validation_errors,
    }


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, status, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    runs = payload.get("runs") if isinstance(payload.get("runs"), list) else []
    iterations = payload.get("iterations") if isinstance(payload.get("iterations"), list) else []
    approvals = payload.get("approvals") if isinstance(payload.get("approvals"), list) else []
    findings: list[str] = []
    for run in runs:
        findings.append(
            f"- `{run['path']}`: live_status={run['live_status']}; missing={', '.join(run['missing_types']) or 'none'}"
        )
    for iteration in iterations[:5]:
        findings.append(f"- Iteration `{iteration['path']}`: {iteration.get('top_assignment') or 'no assignment found'}")
    for approval in approvals[:5]:
        findings.append(f"- Approval pack `{approval['path']}`: {approval.get('selected_asset') or 'no asset found'}")
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    blocked_gates = claim_boundary.get("blocked_gates") if isinstance(claim_boundary.get("blocked_gates"), list) else []
    return (
        _frontmatter(date)
        + "# Marketing Team Status\n\n"
        + "## Summary\n\n"
        + f"Marketing-team dashboard for {len(runs)} run(s). Dashboard status: {payload.get('status')}.\n"
        + f"Complete agentic marketing team: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`.\n\n"
        + "## Checks\n\n"
        + f"- Workbench validator: {payload.get('validator', {}).get('status')}\n"
        + f"- Team runs found: {len(runs)}\n"
        + f"- Iteration artifacts found: {len(iterations)}\n"
        + f"- Approval packs found: {len(approvals)}\n"
        + f"- Safe claim: {claim_boundary.get('safe_claim', 'Local draft scaffold and status dashboard only.')}\n"
        + (
            "- Complete-team blocked gates: " + ", ".join(f"`{item}`" for item in blocked_gates) + "\n"
            if blocked_gates
            else "- Complete-team blocked gates: `unknown`\n"
        )
        + "- Live actions remain blocked until explicit human approval.\n\n"
        + "## Findings\n\n"
        + ("\n".join(findings) if findings else "- No marketing-team runs found.")
        + "\n\n"
        + "## Decisions\n\n"
        + "- Treat status output as draft-only operational guidance.\n"
        + "- Do not publish, schedule, export, authenticate connectors, or mutate customer systems from this report.\n\n"
        + "## Open Questions\n\n"
        + "- Which run should be reviewed or revised first?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- {item}" for item in next_actions[:8]) if next_actions else "- Create or update a marketing-team run.")
        + "\n"
    )


def build_status(
    *,
    workbench: Path,
    limit: int = 10,
    require_runs: bool = False,
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    errors: list[str] = []
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    runs = [_run_summary(path, workbench) for path in _team_run_paths(workbench)[: max(1, limit)]]
    iterations = [_iteration_summary(path, workbench) for path in _iteration_paths(workbench)[: max(1, limit)]]
    approvals = [_approval_summary(path, workbench) for path in _approval_paths(workbench)[: max(1, limit)]]
    if require_runs and not runs:
        errors.append("no marketing-team runs found")
    incomplete = [run for run in runs if run.get("missing_types")]
    if incomplete:
        errors.append(f"{len(incomplete)} marketing-team run(s) have missing artifacts")
    invalid_approvals = [approval for approval in approvals if approval.get("validation_errors")]
    if invalid_approvals:
        errors.append(f"{len(invalid_approvals)} approval pack validation failed")
    next_actions: list[str] = []
    for run in runs:
        for action in run.get("next_actions", []):
            if action not in next_actions:
                next_actions.append(str(action))
    for approval in invalid_approvals:
        action = f"Regenerate or repair invalid approval pack: {approval.get('path')}"
        if action not in next_actions:
            next_actions.append(action)
    if require_runs and not runs:
        next_actions.append("Create a campaign sprint with scripts/operator_marketing_team_run.py.")

    payload: dict[str, Any] = {
        "status": "PASS" if not errors else "REVISE",
        "workbench": str(workbench),
        "run_count": len(runs),
        "iteration_count": len(iterations),
        "approval_count": len(approvals),
        "runs": runs,
        "iterations": iterations,
        "approvals": approvals,
        "errors": errors,
        "next_actions": next_actions,
        "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
        "claim_boundary": _claim_boundary(runs),
        "secret_policy": _secret_policy(),
    }
    if write_report:
        report_path = workbench / "ops" / "reports" / f"{date}-marketing-team-status.md"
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
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--require-runs", action="store_true")
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_status(
        workbench=Path(args.workbench),
        limit=max(1, int(args.limit)),
        require_runs=bool(args.require_runs),
        write_report=bool(args.write_report),
        date=str(args.date),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'Local draft scaffold and status dashboard only.')}")
        print(f"runs={payload['run_count']}")
        for action in payload.get("next_actions", [])[:5]:
            print(f"- {action}")
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
