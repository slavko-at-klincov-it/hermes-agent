#!/usr/bin/env python3
"""Run a draft-only agentic Hermes marketing cycle.

This helper is the local bridge between "a few draft scripts exist" and a
usable Solo Operator marketing loop. It coordinates the existing validated
helpers as one cycle:

1. Mission Control queue
2. Source-backed Workday pack
3. Marketing-team feedback iteration
4. Human approval pack
5. Status review and cycle ops-report

It never publishes, schedules, sends, exports, authenticates connectors,
changes ad budgets, mutates CRM/CMS/analytics/customer systems, installs
models, exposes services, or reads env/auth/raw customer files.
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
    import operator_marketing_approval_pack as approval_pack
    import operator_marketing_team_iteration as team_iteration
    import operator_marketing_team_status as team_status
    import operator_solo_operator_mission_control as mission_control
    import operator_solo_operator_workday as workday_pack
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_agentic_cycle in tests
    from scripts import operator_marketing_approval_pack as approval_pack  # type: ignore
    from scripts import operator_marketing_team_iteration as team_iteration  # type: ignore
    from scripts import operator_marketing_team_status as team_status  # type: ignore
    from scripts import operator_solo_operator_mission_control as mission_control  # type: ignore
    from scripts import operator_solo_operator_workday as workday_pack  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_BRIEF_CHARS = 4000
MAX_SLUG_CHARS = 90
COMPLETE_TEAM_BLOCKED_GATES = [
    "visible_agent_client_ids",
    "visible_route_preflight",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "approved_live_connector_workflows",
    "performance_feedback",
    "explicit_operator_approval",
]
PROTECTED_VALUE_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)
LIVE_ACTION_RE = re.compile(
    r"\b(?:publish|publishe|post live|poste live|poste|post|schedule|terminiere|"
    r"send|sende|versende|close ticket|ticket schliessen|ticket schließen|"
    r"export|exportiere|auth|authenticate|connector|crm|cms|ads launch|"
    r"launch ads|budget|install|installiere|download model|pull model|expose|"
    r"open port|deploy|go live|public endpoint)\b",
    re.IGNORECASE,
)


def _safe_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _slugify(value: str) -> str:
    lowered = _safe_text(value).lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    return (lowered or "agentic-marketing-cycle")[:MAX_SLUG_CHARS].strip("-") or "agentic-marketing-cycle"


def _source_urls(sources: list[str]) -> list[str]:
    urls: list[str] = []
    for source in sources:
        cleaned = _safe_text(source)
        if cleaned.startswith(("http://", "https://")) and cleaned not in urls:
            urls.append(cleaned)
    return urls


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "live_publish_attempted": False,
        "customer_reply_sent": False,
        "ticket_closed": False,
        "customer_data_exported": False,
        "model_installed": False,
        "service_exposed": False,
        "connector_authenticated": False,
        "customer_system_mutated": False,
    }


def _claim_boundary(status: str) -> dict[str, Any]:
    safe_claim = (
        "Local deterministic draft workflow completed for human review; no agentic AI method, live Hermes agents, or external action is proven."
        if status == "PASS"
        else "No safe agentic-cycle readiness claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "agentic_ai_method_proven": False,
        "hermes_agents_executed": False,
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete autonomous/visible/live marketing team from this deterministic local cycle.",
        "execution_scope": "deterministic_draft_workflow",
        "status_pass_meaning": (
            "PASS means local deterministic draft artifacts, feedback iteration, approval pack, and status review completed; "
            "it does not prove an agentic AI method, live Hermes agents, or external mutation."
        ),
        "blocked_gates": COMPLETE_TEAM_BLOCKED_GATES,
    }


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


def _held_live_actions(*values: str) -> list[str]:
    found: list[str] = []
    for match in LIVE_ACTION_RE.finditer(" ".join(values)):
        action = match.group(0).lower()
        if action not in found:
            found.append(action)
    return sorted(found)


def _collect_artifacts(payload: dict[str, Any]) -> list[dict[str, str]]:
    artifacts: list[dict[str, str]] = []
    for key in ("artifacts",):
        values = payload.get(key)
        if not isinstance(values, list):
            continue
        for item in values:
            if isinstance(item, dict) and item.get("relative_path"):
                artifacts.append({str(k): str(v) for k, v in item.items()})
    for key, artifact_type in (("artifact", "artifact"), ("report", "ops-report")):
        item = payload.get(key)
        if isinstance(item, dict) and item.get("relative_path"):
            record = {str(k): str(v) for k, v in item.items()}
            record.setdefault("type", artifact_type)
            artifacts.append(record)
    return artifacts


def _dedupe_artifacts(artifacts: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for artifact in artifacts:
        key = artifact.get("relative_path") or artifact.get("path") or json.dumps(artifact, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        result.append(artifact)
    return result


def _step_record(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "status": payload.get("status", "UNKNOWN"),
        "errors": payload.get("errors", []),
        "artifacts": _collect_artifacts(payload),
        "report": payload.get("report", {}),
        "artifact": payload.get("artifact", {}),
        "run_count": payload.get("run_count", 0),
        "external_source_count": payload.get("external_source_count", 0),
    }


def _frontmatter(date: str, sources: list[str]) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            f"sources: {_json_list(sources[:30])}",
            "tags: [agentic-cycle, marketing-team, solo-operator, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _step_lines(steps: list[dict[str, Any]]) -> str:
    if not steps:
        return "- No cycle steps executed."
    lines: list[str] = []
    for step in steps:
        artifacts = step.get("artifacts") if isinstance(step.get("artifacts"), list) else []
        errors = step.get("errors") if isinstance(step.get("errors"), list) else []
        lines.append(
            "- {name}: {status}; artifacts={artifact_count}; errors={error_count}".format(
                name=step.get("name", "step"),
                status=step.get("status", "UNKNOWN"),
                artifact_count=len(artifacts),
                error_count=len(errors),
            )
        )
    return "\n".join(lines)


def _artifact_lines(artifacts: list[dict[str, str]]) -> str:
    if not artifacts:
        return "- No artifacts written."
    lines: list[str] = []
    for artifact in artifacts[:60]:
        relative = artifact.get("relative_path") or artifact.get("path") or "unknown"
        artifact_type = artifact.get("type") or artifact.get("role") or "artifact"
        lines.append(f"- `{relative}` ({artifact_type})")
    return "\n".join(lines)


def _report_markdown(payload: dict[str, Any], *, date: str, sources: list[str]) -> str:
    artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), list) else []
    steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
    held = payload.get("held_live_actions") if isinstance(payload.get("held_live_actions"), list) else []
    errors = payload.get("errors") if isinstance(payload.get("errors"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    blocked_gates = claim_boundary.get("blocked_gates") if isinstance(claim_boundary.get("blocked_gates"), list) else []
    return (
        _frontmatter(date, sources)
        + "# Agentic Marketing Cycle\n\n"
        + "## Summary\n\n"
        + f"Draft-only deterministic marketing workflow for `{payload.get('brief')}`. "
        + f"Status: `{payload.get('status')}`. Execution mode: `deterministic_draft_workflow`. "
        + f"Complete agentic marketing team: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`. "
        + f"Agentic AI method proven: `{str(payload.get('agentic_ai_method_proven') is True).lower()}`. "
        + f"Hermes agents executed: `{str(payload.get('hermes_agents_executed') is True).lower()}`. "
        + f"Local draft workflow complete: `{str(payload.get('local_draft_workflow_complete') is True).lower()}`. "
        + f"External URL sources: {payload.get('external_source_count')}. "
        + f"Artifacts registered: {len(artifacts)}.\n\n"
        + "## Checks\n\n"
        + f"- Workbench validator: {payload.get('validator', {}).get('status')}\n"
        + f"- Mission Control: {payload.get('phase_status', {}).get('mission_control')}\n"
        + f"- Workday pack: {payload.get('phase_status', {}).get('workday_pack')}\n"
        + f"- Feedback iteration: {payload.get('phase_status', {}).get('feedback_iteration')}\n"
        + f"- Approval pack: {payload.get('phase_status', {}).get('approval_pack')}\n"
        + f"- Status review: {payload.get('phase_status', {}).get('status_review')}\n"
        + f"- Safe claim: {claim_boundary.get('safe_claim', 'No safe agentic-cycle readiness claim yet.')}\n"
        + (
            "- Complete-team blocked gates: " + ", ".join(f"`{item}`" for item in blocked_gates) + "\n"
            if blocked_gates
            else "- Complete-team blocked gates: `unknown`\n"
        )
        + "- Live publish, schedule, send, export, auth, connector, CRM, CMS, analytics mutation, ads, install, expose, and budget actions are held.\n"
        + "- Env/auth/raw customer files were not read.\n\n"
        + "## Findings\n\n"
        + "Cycle steps:\n"
        + _step_lines(steps)
        + "\n\nArtifacts:\n"
        + _artifact_lines(artifacts)
        + "\n\nHeld live-action phrases:\n"
        + ("\n".join(f"- {item}" for item in held) if held else "- None detected; live actions still require separate explicit approval.")
        + "\n\nErrors:\n"
        + ("\n".join(f"- {item}" for item in errors) if errors else "- No errors.")
        + "\n\n"
        + "## Decisions\n\n"
        + "- Treat this as a deterministic local draft workflow, not proof of an Agentic-AI method or autonomous live marketing execution.\n"
        + "- Source-backed Workbench artifacts are mandatory before current/local-AI public claims.\n"
        + "- Human approval and target-environment live preflights remain separate gates.\n"
        + "- The cycle can prepare, review, iterate, and package drafts; it cannot approve or mutate external systems.\n\n"
        + "## Open Questions\n\n"
        + "- Which single asset should be polished after human review?\n"
        + "- Which claim still needs a stronger source before public reuse?\n"
        + "- Which target-environment live gate should be run after credentials and explicit approval exist?\n\n"
        + "## Follow-ups\n\n"
        + "- Review the marketing-team iteration assignments.\n"
        + "- Review the approval pack checklist before any live action.\n"
        + "- Run `scripts/operator_marketing_team_readiness.py --workbench {workbench} --json` to keep the claim boundary visible.\n".format(
            workbench=payload.get("workbench", DEFAULT_WORKBENCH)
        )
    )


def build_agentic_cycle(
    *,
    workbench: Path,
    brief: str,
    sources: list[str] | None = None,
    ticket_summary: str = "",
    customer_slug: str = "",
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_brief = _safe_text(brief)
    clean_ticket = _safe_text(ticket_summary)
    clean_sources = [_safe_text(source) for source in sources or [] if _safe_text(source)]
    source_urls = _source_urls(clean_sources)
    run_slug = _slugify(slug or clean_brief)
    held_actions = _held_live_actions(clean_brief, clean_ticket)
    errors: list[str] = []
    if not clean_brief:
        errors.append("brief is required")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    errors.extend(
        _safe_input_errors(
            [
                ("brief", clean_brief),
                ("ticket_summary", clean_ticket),
                ("customer_slug", customer_slug),
                ("slug", slug),
                *[(f"source[{idx}]", source) for idx, source in enumerate(clean_sources)],
            ]
        )
    )
    if not source_urls:
        errors.append("deterministic draft marketing workflows require at least one URL source")
    if errors:
        payload: dict[str, Any] = {
            "status": "REVISE",
            "workbench": str(workbench),
            "date": date,
            "slug": run_slug,
            "brief": clean_brief,
            "errors": errors,
            "clarification_question": "Welche eine URL-Quelle soll ich fuer diesen draft-only Marketing-Workflow als aktuelle Basis verwenden?",
            "steps": [],
            "artifacts": [],
            "external_source_count": len(source_urls),
            "source_urls": source_urls,
            "local_draft_workflow_complete": False,
            "agentic_loop_complete": False,
            "agentic_ai_method_proven": False,
            "hermes_agents_executed": False,
            "live_actions_held": True,
            "held_live_actions": held_actions,
            "secret_policy": _secret_policy(),
        }
        payload["claim_boundary"] = _claim_boundary("REVISE")
        return payload

    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        payload = {
            "status": "REVISE",
            "workbench": str(workbench),
            "date": date,
            "slug": run_slug,
            "brief": clean_brief,
            "errors": ["workbench validation is not PASS"],
            "steps": [],
            "artifacts": [],
            "external_source_count": len(source_urls),
            "source_urls": source_urls,
            "local_draft_workflow_complete": False,
            "agentic_loop_complete": False,
            "agentic_ai_method_proven": False,
            "hermes_agents_executed": False,
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "live_actions_held": True,
            "held_live_actions": held_actions,
            "secret_policy": _secret_policy(),
        }
        payload["claim_boundary"] = _claim_boundary("REVISE")
        return payload

    artifacts: list[dict[str, str]] = []
    steps: list[dict[str, Any]] = []
    step_errors: list[str] = []

    mission_payload = mission_control.build_mission_control(
        workbench=workbench,
        brief=clean_brief,
        sources=source_urls,
        write_report=True,
        date=date,
        overwrite=overwrite,
    )
    steps.append(_step_record("mission_control", mission_payload))
    artifacts.extend(_collect_artifacts(mission_payload))
    step_errors.extend(f"mission_control: {error}" for error in mission_payload.get("errors", []) or [])
    if mission_payload.get("status") != "PASS":
        return _finalize_payload(
            workbench=workbench,
            date=date,
            slug=run_slug,
            brief=clean_brief,
            source_urls=source_urls,
            held_actions=held_actions,
            steps=steps,
            artifacts=artifacts,
            errors=step_errors,
            validation_status="PASS",
            overwrite=overwrite,
        )

    workday_payload = workday_pack.build_workday(
        workbench=workbench,
        brief=clean_brief,
        sources=source_urls,
        ticket_summary=clean_ticket,
        customer_slug=customer_slug,
        date=date,
        slug=f"{run_slug}-workday",
        overwrite=overwrite,
    )
    steps.append(_step_record("workday_pack", workday_payload))
    artifacts.extend(_collect_artifacts(workday_payload))
    step_errors.extend(f"workday_pack: {error}" for error in workday_payload.get("errors", []) or [])
    if workday_payload.get("status") != "PASS":
        return _finalize_payload(
            workbench=workbench,
            date=date,
            slug=run_slug,
            brief=clean_brief,
            source_urls=source_urls,
            held_actions=held_actions,
            steps=steps,
            artifacts=artifacts,
            errors=step_errors,
            validation_status="PASS",
            overwrite=overwrite,
        )

    iteration_payload = team_iteration.build_iteration(
        workbench=workbench,
        operator_note=f"Agentic cycle revision pass for: {clean_brief}",
        require_runs=True,
        write_artifact=True,
        date=date,
        overwrite=overwrite,
    )
    steps.append(_step_record("feedback_iteration", iteration_payload))
    artifacts.extend(_collect_artifacts(iteration_payload))
    step_errors.extend(f"feedback_iteration: {error}" for error in iteration_payload.get("errors", []) or [])

    approval_payload = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note=f"Prepare human approval pack from agentic cycle for: {clean_brief}",
        require_runs=True,
        write_artifact=True,
        date=date,
        overwrite=overwrite,
    )
    steps.append(_step_record("approval_pack", approval_payload))
    artifacts.extend(_collect_artifacts(approval_payload))
    step_errors.extend(f"approval_pack: {error}" for error in approval_payload.get("errors", []) or [])

    status_payload = team_status.build_status(workbench=workbench, limit=8, require_runs=True)
    steps.append(_step_record("status_review", status_payload))
    step_errors.extend(f"status_review: {error}" for error in status_payload.get("errors", []) or [])

    return _finalize_payload(
        workbench=workbench,
        date=date,
        slug=run_slug,
        brief=clean_brief,
        source_urls=source_urls,
        held_actions=held_actions,
        steps=steps,
        artifacts=artifacts,
        errors=step_errors,
        validation_status="PASS",
        overwrite=overwrite,
    )


def _finalize_payload(
    *,
    workbench: Path,
    date: str,
    slug: str,
    brief: str,
    source_urls: list[str],
    held_actions: list[str],
    steps: list[dict[str, Any]],
    artifacts: list[dict[str, str]],
    errors: list[str],
    validation_status: str,
    overwrite: bool,
) -> dict[str, Any]:
    unique_artifacts = _dedupe_artifacts(artifacts)
    phase_status = {str(step.get("name")): str(step.get("status")) for step in steps}
    all_pass = all(str(step.get("status")) in {"PASS", "SKIPPED"} for step in steps)
    local_draft_workflow_complete = all_pass and {"mission_control", "workday_pack", "feedback_iteration", "approval_pack", "status_review"}.issubset(set(phase_status))
    payload: dict[str, Any] = {
        "status": "PASS" if all_pass and not errors else "REVISE",
        "workbench": str(workbench),
        "date": date,
        "slug": slug,
        "brief": brief,
        "errors": errors,
        "steps": steps,
        "phase_status": phase_status,
        "artifacts": unique_artifacts,
        "external_source_count": len(source_urls),
        "source_urls": source_urls,
        "local_draft_workflow_complete": local_draft_workflow_complete,
        "agentic_loop_complete": False,
        "agentic_ai_method_proven": False,
        "hermes_agents_executed": False,
        "live_actions_held": True,
        "held_live_actions": held_actions,
        "secret_policy": _secret_policy(),
        "validator": {"status": validation_status, "checks": []},
    }
    payload["claim_boundary"] = _claim_boundary(str(payload["status"]))
    report_path = workbench / "ops" / "reports" / f"{date}-{slug}-agentic-cycle.md"
    rel = report_path.relative_to(workbench).as_posix()
    written_report_path: Path | None = None
    if report_path.exists() and not overwrite:
        payload["status"] = "REVISE"
        payload.setdefault("errors", []).append(f"report already exists: {rel}")
        payload["claim_boundary"] = _claim_boundary(str(payload["status"]))
    else:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(_report_markdown(payload, date=date, sources=source_urls), encoding="utf-8")
        written_report_path = report_path
        report_artifact = {"type": "ops-report", "relative_path": rel, "path": str(report_path)}
        payload["report"] = report_artifact
        payload["artifacts"] = _dedupe_artifacts([*payload["artifacts"], report_artifact])
        report_errors = validator.validate_markdown_file(report_path, workbench, template=False)
        if report_errors:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).extend(report_errors)
            payload["claim_boundary"] = _claim_boundary(str(payload["status"]))

    final_validation = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    payload["validator"] = {"status": final_validation.get("status"), "checks": final_validation.get("checks", [])}
    if final_validation.get("status") != "PASS":
        payload["status"] = "REVISE"
        payload.setdefault("errors", []).append("workbench validation failed after agentic cycle")
    payload["claim_boundary"] = _claim_boundary(str(payload["status"]))
    if written_report_path is not None:
        written_report_path.write_text(_report_markdown(payload, date=date, sources=source_urls), encoding="utf-8")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--brief", required=True)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--ticket-summary", default="")
    parser.add_argument("--customer-slug", default="")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_agentic_cycle(
        workbench=Path(args.workbench),
        brief=str(args.brief or ""),
        sources=list(args.source or []),
        ticket_summary=str(args.ticket_summary or ""),
        customer_slug=str(args.customer_slug or ""),
        date=str(args.date),
        slug=str(args.slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe agentic-cycle readiness claim yet.')}")
        report = payload.get("report") if isinstance(payload.get("report"), dict) else {}
        if report.get("relative_path"):
            print(report["relative_path"])
        if payload.get("clarification_question"):
            print(payload["clarification_question"])
        for error in payload.get("errors", []):
            print(f"error: {error}", file=sys.stderr)
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
