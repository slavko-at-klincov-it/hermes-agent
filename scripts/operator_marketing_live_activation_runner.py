#!/usr/bin/env python3
"""Run the archived no-secret 15-visible-bot activation status loop.

This is a legacy diagnostic path for the old visible sidecar team. Single-
Gateway-Bot V1 uses operator_marketing_live_target_runner.py instead. This
runner evaluates the current no-secret state, identifies the first phase that
is not PASS, and can write a Workbench ops report with the exact next command.
It never reads env/auth files, starts Discord clients, calls Codex, performs
HTTP, or mutates external systems.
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
    import operator_marketing_live_activation_runbook as activation_runbook
    import operator_marketing_live_target_command as target_command
    import operator_marketing_team_readiness as team_readiness
    import operator_marketing_team_visible_agents as visible_agents
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_live_activation_runner in tests
    from scripts import operator_marketing_live_activation_runbook as activation_runbook  # type: ignore
    from scripts import operator_marketing_live_target_command as target_command  # type: ignore
    from scripts import operator_marketing_team_readiness as team_readiness  # type: ignore
    from scripts import operator_marketing_team_visible_agents as visible_agents  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
STATUS_ORDER = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
COMPLETE_TEAM_BLOCKED_GATES = [
    "activation_runner_sequence",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "discord_client_started": False,
        "codex_called": False,
        "connector_auth_attempted": False,
        "read_only_http_attempted": False,
        "live_mutation_attempted": False,
    }


def _claim_boundary(status: str) -> dict[str, Any]:
    normalized = str(status or "REVISE").upper()
    blocked_gates = list(COMPLETE_TEAM_BLOCKED_GATES)
    if normalized == "PASS":
        blocked_gates.remove("activation_runner_sequence")
    safe_claim = (
        "Legacy activation runner sequence passed all guarded target phases; this is not the Single-Gateway-Bot V1 acceptance path."
        if normalized == "PASS"
        else "No safe activation-runner claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim Single-Gateway-Bot V1 PASS or a complete visible sidecar team from legacy activation-runner sequence status alone.",
        "execution_scope": "no_secret_activation_runner",
        "status_pass_meaning": (
            "PASS means the no-secret activation runner found no non-PASS activation phase. "
            "It does not itself read env/auth files, start Discord clients, call Codex, perform HTTP, mutate external systems, "
            "verify a public-launch decision, or grant operator approval for a complete-team claim."
        ),
        "blocked_gates": blocked_gates,
    }


def _attach_claim_boundary(payload: dict[str, Any]) -> None:
    payload["claim_boundary"] = _claim_boundary(str(payload.get("status") or "REVISE").upper())


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _worst(statuses: list[str]) -> str:
    result = "PASS"
    for status in statuses:
        normalized = str(status or "REVISE").upper()
        if STATUS_ORDER.get(normalized, 2) > STATUS_ORDER.get(result, 0):
            result = normalized
    return result


def _unique(values: list[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = str(value or "").strip()
        if cleaned and cleaned not in seen:
            result.append(cleaned)
            seen.add(cleaned)
    return result


def _q(value: Any) -> str:
    return shlex.quote(str(value))


def _script_matches(script: str, relative: str) -> bool:
    normalized = script.replace("\\", "/")
    suffix = "/" + relative
    return normalized == relative or normalized.endswith(suffix)


def _command_safety_errors(command: str) -> list[str]:
    cleaned = str(command or "").strip()
    if not cleaned:
        return ["command is empty"]
    try:
        parts = shlex.split(cleaned)
    except ValueError:
        return ["command is not parseable"]
    if len(parts) < 2:
        return ["command is incomplete"]
    executable = Path(parts[0])
    allowed_executables = {
        "python3",
        str(target_command.DEFAULT_TARGET_RUNNER_PYTHON),
        str((target_command.PROJECT_HOME / target_command.DEFAULT_TARGET_RUNNER_PYTHON).resolve()),
    }
    if str(executable) not in allowed_executables:
        return ["command executable is not approved"]
    script = parts[1].replace("\\", "/")
    scripts_root = str(target_command.PROJECT_HOME / "scripts").replace("\\", "/")
    if not script.startswith("scripts/") and not script.startswith(scripts_root):
        return ["command script is outside the approved scripts directory"]
    if _script_matches(script, "scripts/hermes_discord_agent_members.py") and "sidecar-readiness" in parts:
        return ["direct sidecar-readiness must run through operator_marketing_live_target_runner.py"]
    if _script_matches(script, "scripts/operator_marketing_team_live_codex_smoke.py") and "--enable-live" in parts:
        return ["direct live Codex smoke must run through operator_marketing_live_target_runner.py"]
    if _script_matches(script, "scripts/operator_marketing_connector_live_preflight.py") and "--enable-live" in parts:
        return ["direct live connector preflight must run through operator_marketing_live_target_runner.py"]
    return []


def _looks_like_machine_command(command: str) -> bool:
    try:
        parts = shlex.split(str(command or "").strip())
    except ValueError:
        return True
    if not parts:
        return False
    first = parts[0]
    return first in {"python3", "bash", "sh", "zsh"} or first.startswith(("/", "./", "runtime/", "scripts/"))


def _command_is_executable(command: str) -> bool:
    return _command_safety_errors(command) == []


def _runbook_review_command(workbench: Path) -> str:
    return (
        "python3 scripts/operator_marketing_live_activation_runbook.py --workbench "
        + _q(workbench.expanduser())
        + " --write-runbook --overwrite --json"
    )


def _activation_runner_rerun_command(
    *,
    workbench: Path,
    manifest: Path,
    profiles_root: Path,
    runtime_config: Path,
    launch_agent: Path | None,
    connector_config: Path | None,
    performance_snapshot: Path | None,
    live_preflight_plan: Path | None,
    evidence_bundle: Path | None,
) -> str:
    parts = [
        "python3",
        "scripts/operator_marketing_live_activation_runner.py",
        "--workbench",
        str(workbench.expanduser()),
        "--manifest",
        str(manifest.expanduser()),
        "--profiles-root",
        str(profiles_root.expanduser()),
        "--runtime-config",
        str(runtime_config.expanduser()),
    ]
    if launch_agent is None:
        parts.append("--no-launch-agent-check")
    else:
        parts.extend(["--launch-agent", str(launch_agent.expanduser())])
    if connector_config is not None:
        parts.extend(["--connector-config", str(connector_config.expanduser())])
    if performance_snapshot is not None:
        parts.extend(["--performance-snapshot", str(performance_snapshot.expanduser())])
    if live_preflight_plan is not None:
        parts.extend(["--live-preflight-plan", str(live_preflight_plan.expanduser())])
    if evidence_bundle is not None:
        parts.extend(["--evidence-bundle", str(evidence_bundle.expanduser())])
    parts.extend(["--write-report", "--overwrite", "--json"])
    return " ".join(_q(part) for part in parts)


def _sync_operator_state(payload: dict[str, Any], *, fallback_command: str) -> None:
    if str(payload.get("status") or "REVISE").upper() == "PASS":
        return
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    if next_actions:
        return
    payload["operator_next_command"] = fallback_command
    payload["next_command_executable"] = True
    payload["next_actions"] = [fallback_command]


def _filter_operator_actions(values: list[Any]) -> tuple[list[str], list[dict[str, str]], list[str]]:
    next_actions: list[str] = []
    rejected: list[dict[str, str]] = []
    suppressed: list[str] = []
    for action in _unique(values):
        errors = _command_safety_errors(action)
        if errors:
            if _looks_like_machine_command(action):
                rejected.append({"command": action, "reason": "; ".join(errors)})
            else:
                suppressed.append(action)
        else:
            next_actions.append(action)
    return next_actions, rejected, suppressed


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, live-activation, runner]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _phase_lines(phases: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"- `{phase.get('status')}` `{phase.get('id')}`: {phase.get('title')} - `{phase.get('command')}`"
        for phase in phases
    )


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    phases = payload.get("activation_phases") if isinstance(payload.get("activation_phases"), list) else []
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    current_phase = payload.get("current_phase") if isinstance(payload.get("current_phase"), dict) else {}
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    rejected = data.get("rejected_next_commands") if isinstance(data.get("rejected_next_commands"), list) else []
    suppressed = data.get("suppressed_non_command_followups") if isinstance(data.get("suppressed_non_command_followups"), list) else []
    rejected_lines = [
        f"- `{item.get('command')}`: {item.get('reason')}"
        for item in rejected
        if isinstance(item, dict)
    ]
    return (
        _frontmatter(date)
        + "# Marketing Live Activation Runner\n\n"
        + "## Summary\n\n"
        + f"Activation runner status: `{payload.get('status')}`. "
        + f"Complete agentic marketing team: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`. "
        + f"Current phase: `{current_phase.get('id', '')}`. "
        + f"Next command: `{payload.get('operator_next_command', '')}`.\n\n"
        + "## Checks\n\n"
        + (_phase_lines([phase for phase in phases if isinstance(phase, dict)]) or "- No activation phases were evaluated.")
        + "\n\n"
        + "## Findings\n\n"
        + f"- PASS phases: `{data.get('pass_phase_count')}`.\n"
        + f"- BLOCKED phases: `{len(data.get('blocked_phase_ids', []))}`.\n"
        + f"- REVISE phases: `{len(data.get('revise_phase_ids', []))}`.\n"
        + "- This runner executed only no-secret local aggregation; target-only commands are reported, not run.\n\n"
        + "## Decisions\n\n"
        + "- Continue from the first non-PASS phase instead of skipping ahead.\n"
        + "- Keep complete marketing-team claims blocked until this runner and the final acceptance pack return PASS.\n"
        + "- Keep all live mutations out of scope for V1.\n\n"
        + "## Open Questions\n\n"
        + "- Which target-only credentials, client IDs, and read-only connector endpoints are ready to run next?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in next_actions[:12]) if next_actions else "- No next action was produced.")
        + "\n\n"
        + "## Rejected Follow-ups\n\n"
        + (
            "\n".join(rejected_lines[:12])
            if rejected_lines
            else "- No follow-up commands were rejected."
        )
        + "\n\n"
        + "## Suppressed Non-Command Follow-ups\n\n"
        + (
            "\n".join(f"- {item}" for item in suppressed[:12])
            if suppressed
            else "- No prose follow-ups were suppressed."
        )
        + "\n"
    )


def build_activation_run(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    manifest: Path = team_readiness.DEFAULT_MANIFEST,
    profiles_root: Path = team_readiness.DEFAULT_PROFILES_ROOT,
    runtime_config: Path = team_readiness.DEFAULT_RUNTIME_CONFIG,
    launch_agent: Path | None = visible_agents.DEFAULT_LAUNCH_AGENT,
    connector_config: Path | None = None,
    performance_snapshot: Path | None = None,
    live_preflight_plan: Path | None = None,
    evidence_bundle: Path | None = None,
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        payload = {"status": "REVISE", "errors": ["date must be YYYY-MM-DD"], "secret_policy": _secret_policy()}
        _attach_claim_boundary(payload)
        return payload

    runbook_payload = activation_runbook.build_activation_runbook(
        workbench=workbench,
        manifest=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        runtime_config=runtime_config.expanduser(),
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        connector_config=connector_config.expanduser() if connector_config else None,
        performance_snapshot=performance_snapshot.expanduser() if performance_snapshot else None,
        live_preflight_plan=live_preflight_plan.expanduser() if live_preflight_plan else None,
        evidence_bundle=evidence_bundle.expanduser() if evidence_bundle else None,
        write_runbook=False,
        date=date,
    )
    phases = [
        phase
        for phase in runbook_payload.get("activation_phases", [])
        if isinstance(phase, dict)
    ]
    first_non_pass_phase = next((phase for phase in phases if str(phase.get("status")) != "PASS"), None)
    current_phase = first_non_pass_phase or {}
    current_index = phases.index(current_phase) if current_phase in phases else len(phases) if phases else -1
    status = _worst([str(phase.get("status") or "REVISE") for phase in phases] or ["REVISE"])
    command = str(current_phase.get("command") or "")
    command_errors = _command_safety_errors(command) if command else []
    command_executable = bool(command) and not command_errors
    if command and command_errors:
        status = "REVISE"
    runbook_next_actions = (
        runbook_payload.get("next_actions")
        if isinstance(runbook_payload.get("next_actions"), list)
        else []
    )
    next_actions, rejected_next_commands, suppressed_non_command_followups = _filter_operator_actions([command])
    deferred_next_actions, rejected_deferred_commands, suppressed_deferred_followups = _filter_operator_actions(
        [action for action in runbook_next_actions if str(action or "").strip() != command]
    )
    rejected_next_commands.extend(rejected_deferred_commands)
    suppressed_non_command_followups.extend(suppressed_deferred_followups)
    if command and command_errors and not next_actions:
        next_actions.append(_runbook_review_command(workbench))
    fallback_command = _activation_runner_rerun_command(
        workbench=workbench,
        manifest=manifest,
        profiles_root=profiles_root,
        runtime_config=runtime_config,
        launch_agent=launch_agent,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=live_preflight_plan,
        evidence_bundle=evidence_bundle,
    )
    phase_status = {
        str(phase.get("id") or ""): str(phase.get("status") or "REVISE")
        for phase in phases
        if str(phase.get("id") or "").strip()
    }
    payload: dict[str, Any] = {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "activation_phases": phases,
        "current_phase": current_phase,
        "current_phase_index": current_index,
        "operator_next_command": command if command_executable else "",
        "next_command_executable": command_executable,
        "next_actions": next_actions,
        "phase_status": phase_status,
        "component_status": runbook_payload.get("component_status", {}),
        "data": {
            "phase_count": len(phases),
            "current_phase_index": current_index,
            "pass_phase_count": sum(1 for phase in phases if str(phase.get("status")) == "PASS"),
            "passed_before_current_count": sum(
                1 for phase in phases[:current_index] if str(phase.get("status")) == "PASS"
            )
            if current_index >= 0
            else 0,
            "blocked_phase_ids": [str(phase.get("id")) for phase in phases if str(phase.get("status")) == "BLOCKED"],
            "revise_phase_ids": [str(phase.get("id")) for phase in phases if str(phase.get("status")) == "REVISE"],
            "first_non_pass_phase_id": str(current_phase.get("id") or ""),
            "target_only": str(current_phase.get("status")) == "BLOCKED",
            "rejected_next_commands": rejected_next_commands,
            "suppressed_non_command_followups": suppressed_non_command_followups,
            "deferred_next_action_count": len(deferred_next_actions),
            "operator_next_command_rejected_reason": "; ".join(command_errors),
        },
        "secret_policy": _secret_policy(),
    }
    _attach_claim_boundary(payload)
    written_report_path: Path | None = None
    if write_report:
        path = workbench / "ops" / "reports" / f"{date}-marketing-live-activation-runner.md"
        if path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"report already exists: {_rel(path, workbench)}")
            _attach_claim_boundary(payload)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
            payload["report"] = {"relative_path": _rel(path, workbench), "path": str(path)}
            written_report_path = path
            errors = validator.validate_markdown_file(path, workbench, template=False)
            if errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(errors)
                _attach_claim_boundary(payload)
    _sync_operator_state(payload, fallback_command=fallback_command)
    _attach_claim_boundary(payload)
    if written_report_path is not None:
        written_report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--manifest", type=Path, default=team_readiness.DEFAULT_MANIFEST)
    parser.add_argument("--profiles-root", type=Path, default=team_readiness.DEFAULT_PROFILES_ROOT)
    parser.add_argument("--runtime-config", type=Path, default=team_readiness.DEFAULT_RUNTIME_CONFIG)
    parser.add_argument("--launch-agent", type=Path, default=visible_agents.DEFAULT_LAUNCH_AGENT)
    parser.add_argument("--no-launch-agent-check", action="store_true")
    parser.add_argument("--connector-config", type=Path)
    parser.add_argument("--performance-snapshot", type=Path)
    parser.add_argument("--live-preflight-plan", type=Path)
    parser.add_argument("--evidence-bundle", type=Path)
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_activation_run(
        workbench=Path(args.workbench),
        manifest=args.manifest,
        profiles_root=args.profiles_root,
        runtime_config=args.runtime_config,
        launch_agent=None if args.no_launch_agent_check else args.launch_agent,
        connector_config=args.connector_config,
        performance_snapshot=args.performance_snapshot,
        live_preflight_plan=args.live_preflight_plan,
        evidence_bundle=args.evidence_bundle,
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
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe activation-runner claim yet.')}")
        current = payload.get("current_phase") if isinstance(payload.get("current_phase"), dict) else {}
        print(f"current_phase={current.get('id', '')}")
        print(f"next={payload.get('operator_next_command', '')}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
