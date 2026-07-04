#!/usr/bin/env python3
"""Build the no-secret operator handoff pack for live marketing-team activation.

This command aggregates the activation runner, visible-agent setup, connector
contracts, and read-only preflight plan into one Workbench ops report. It is
designed for the moment where local gates are green but the complete
visible/live marketing-team claim still needs target-environment input from the
operator. It never reads env/auth files, starts Discord clients, calls Codex,
performs HTTP, authenticates connectors, or mutates external systems.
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
    import operator_marketing_connector_live_preflight as connector_live
    import operator_marketing_connector_readiness as connector_readiness
    import operator_marketing_live_activation_runner as activation_runner
    import operator_marketing_live_target_command as target_command
    import operator_marketing_team_readiness as team_readiness
    import operator_marketing_team_visible_agents as visible_agents
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_live_handoff_pack in tests
    from scripts import operator_marketing_connector_live_preflight as connector_live  # type: ignore
    from scripts import operator_marketing_connector_readiness as connector_readiness  # type: ignore
    from scripts import operator_marketing_live_activation_runner as activation_runner  # type: ignore
    from scripts import operator_marketing_live_target_command as target_command  # type: ignore
    from scripts import operator_marketing_team_readiness as team_readiness  # type: ignore
    from scripts import operator_marketing_team_visible_agents as visible_agents  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
STATUS_ORDER = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
COMPLETE_TEAM_BLOCKED_GATES = [
    "live_handoff_pack",
    "target_input_readiness",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "guarded_target_runner_sequence",
    "signed_target_evidence_bundle",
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
        blocked_gates.remove("live_handoff_pack")
    safe_claim = (
        "Handoff pack passed no-secret target-input inventory; no complete visible/live marketing team is proven."
        if normalized == "PASS"
        else "No safe live-handoff claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete visible/live marketing team from operator handoff-pack status alone.",
        "execution_scope": "no_secret_live_handoff_pack",
        "status_pass_meaning": (
            "PASS means the handoff pack gathered the current no-secret operator inputs and component status. "
            "It does not inspect private env contents, start Discord clients, call Codex, perform HTTP, authenticate "
            "connectors, capture signed target evidence, pass final acceptance, or grant operator approval."
        ),
        "blocked_gates": blocked_gates,
    }


def _attach_claim_boundary(payload: dict[str, Any]) -> None:
    payload["claim_boundary"] = _claim_boundary(str(payload.get("status") or "REVISE").upper())


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _status(payload: dict[str, Any]) -> str:
    return str(payload.get("status") or "REVISE").upper()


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


def _handoff_rerun_command(
    *,
    workbench: Path,
    manifest: Path,
    profiles_root: Path,
    runtime_config: Path,
    launch_agent: Path | None,
    connector_config: Path | None,
    performance_snapshot: Path | None,
    live_preflight_plan: Path | None,
    date: str,
) -> str:
    parts = [
        "python3",
        "scripts/operator_marketing_live_handoff_pack.py",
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
    for option, path in (
        ("--connector-config", connector_config),
        ("--performance-snapshot", performance_snapshot),
        ("--live-preflight-plan", live_preflight_plan),
    ):
        if path is not None:
            parts.extend([option, str(path.expanduser())])
    parts.extend(["--date", date, "--write-report", "--overwrite", "--json"])
    return " ".join(_q(part) for part in parts)


def _sync_operator_actions(payload: dict[str, Any], *, fallback_command: str) -> None:
    if _status(payload) == "PASS":
        return
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    cleaned = _unique([str(item) for item in next_actions])
    payload["next_actions"] = cleaned if cleaned else [fallback_command]


def _looks_like_machine_command(command: str) -> bool:
    try:
        parts = shlex.split(str(command or "").strip())
    except ValueError:
        return True
    if not parts:
        return False
    first = parts[0]
    return first in {"python3", "bash", "sh", "zsh"} or first.startswith(("/", "./", "runtime/", "scripts/"))


def _check(payload: dict[str, Any], name: str) -> dict[str, Any] | None:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    for check in checks:
        if isinstance(check, dict) and check.get("name") == name:
            return check
    return None


def _state_from_check(check: dict[str, Any] | None, *, default: str = "BLOCKED") -> str:
    return str((check or {}).get("status") or default).upper()


def _short_message(check: dict[str, Any] | None, fallback: str) -> str:
    return str((check or {}).get("message") or fallback)


def _classified_input(
    *,
    input_id: str,
    status: str,
    file: str,
    sensitive: bool,
    evidence: str,
    next_command: str,
    gate_kind: str,
    operator_supplied: bool,
    local_only: bool,
    target_only: bool,
    approval_required: bool,
    diagnostic_command: str = "",
) -> dict[str, Any]:
    return {
        "id": input_id,
        "status": status,
        "file": file,
        "sensitive": sensitive,
        "evidence": evidence,
        "next_command": next_command,
        "gate_kind": gate_kind,
        "operator_supplied": operator_supplied,
        "local_only": local_only,
        "target_only": target_only,
        "approval_required": approval_required,
        "diagnostic_command": diagnostic_command,
    }


def _gate_kind_counts(inputs: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in inputs:
        kind = str(item.get("gate_kind") or "unknown")
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def _performance_snapshot_status(connector_payload: dict[str, Any]) -> tuple[str, str]:
    snapshot = _check(connector_payload, "performance_feedback.snapshot")
    if snapshot:
        return _state_from_check(snapshot), _short_message(snapshot, "A real redacted aggregate performance snapshot is required.")
    checks = [
        _check(connector_payload, "performance_feedback.date"),
        _check(connector_payload, "performance_feedback.channels"),
        _check(connector_payload, "performance_feedback.metrics"),
        _check(connector_payload, "performance_feedback.decisions"),
        _check(connector_payload, "performance_feedback.redaction"),
    ]
    if any(check is None for check in checks):
        return "BLOCKED", "A real redacted aggregate performance snapshot is required."
    status = _worst([_state_from_check(check) for check in checks if check is not None])
    return status, "Redacted performance snapshot date, channels, metrics, decisions, followups, and redaction checks are evaluated."


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, live-activation, handoff]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _required_inputs(
    *,
    workbench: Path,
    visible_payload: dict[str, Any],
    connector_payload: dict[str, Any],
    live_preflight_payload: dict[str, Any],
) -> list[dict[str, Any]]:
    guarded_target_command = target_command.guarded_target_runner_command(workbench=workbench)
    visible_client_ids = _check(visible_payload, "marketing_agents.client_ids")
    visible_env_file = _check(visible_payload, "marketing_agents.env_file")
    sidecar = _check(visible_payload, "marketing_agents.sidecar_readiness")
    live_dispatch = _check(visible_payload, "marketing_agents.live_codex_dispatch")
    connector_config = _check(connector_payload, "connectors.configured")
    performance_status, performance_evidence = _performance_snapshot_status(connector_payload)
    connector_contract = _check(connector_payload, "local_feedback.contract")
    live_configured = _check(live_preflight_payload, "live_preflight.configured")
    live_checks = _check(live_preflight_payload, "live_preflight.read_checks")
    live_enabled = _check(live_preflight_payload, "live_preflight.enabled")
    return [
        _classified_input(
            input_id="discord_client_ids",
            status=_state_from_check(visible_client_ids),
            file=str(visible_agents.DEFAULT_CLIENT_IDS_TEMPLATE),
            sensitive=False,
            evidence=_short_message(visible_client_ids, "Real Discord application client IDs are required."),
            next_command="python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json",
            gate_kind="no_secret_input",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
        _classified_input(
            input_id="discord_bot_tokens",
            status=_worst([_state_from_check(visible_env_file), _state_from_check(sidecar)]),
            file=str(visible_agents.DEFAULT_ENV_FILE),
            sensitive=True,
            evidence="Dedicated private token env file plus sidecar-readiness are required.",
            next_command=guarded_target_command,
            gate_kind="target_live_private",
            operator_supplied=True,
            local_only=False,
            target_only=True,
            approval_required=True,
            diagnostic_command="python3 scripts/hermes_discord_agent_members.py sidecar-readiness --env-file secrets/hermes/discord-agent-members.env --agent-id marketing-team --agent-id marketing-strategy --agent-id audience-research --agent-id campaign-planner --agent-id copywriter --agent-id social-distribution --agent-id podcast-producer --agent-id newsletter-editor --agent-id growth-analytics --agent-id customer-insights --agent-id seo-content --agent-id ads-planner --agent-id email-lifecycle --agent-id community-pr --agent-id revops-automation --json",
        ),
        _classified_input(
            input_id="non_simulated_codex_gateway_smoke",
            status=_state_from_check(live_dispatch),
            file="",
            sensitive=False,
            evidence=_short_message(live_dispatch, "A real Discord/Codex/Gateway smoke must pass."),
            next_command=guarded_target_command,
            gate_kind="target_live_validation",
            operator_supplied=False,
            local_only=False,
            target_only=True,
            approval_required=True,
            diagnostic_command="python3 scripts/operator_marketing_team_live_codex_smoke.py --enable-live --require-loop --json",
        ),
        _classified_input(
            input_id="connector_metadata",
            status=_state_from_check(connector_config),
            file=str(connector_readiness.DEFAULT_CONNECTOR_TEMPLATE),
            sensitive=False,
            evidence=_short_message(connector_config, "No-secret connector metadata must be configured."),
            next_command="python3 scripts/operator_marketing_connector_readiness.py --json",
            gate_kind="no_secret_input",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
        _classified_input(
            input_id="redacted_performance_snapshot",
            status=performance_status,
            file=str(connector_readiness.DEFAULT_PERFORMANCE_TEMPLATE),
            sensitive=False,
            evidence=performance_evidence,
            next_command="python3 scripts/operator_marketing_connector_readiness.py --json",
            gate_kind="no_secret_input",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
        _classified_input(
            input_id="connector_feedback_contract",
            status=_state_from_check(connector_contract),
            file="",
            sensitive=False,
            evidence=_short_message(connector_contract, "Local connector feedback contract must pass."),
            next_command="python3 scripts/operator_marketing_connector_readiness.py --json",
            gate_kind="local_contract",
            operator_supplied=False,
            local_only=True,
            target_only=False,
            approval_required=False,
        ),
        _classified_input(
            input_id="read_only_connector_preflight_plan",
            status=_worst([_state_from_check(live_configured), _state_from_check(live_checks)]),
            file=str(connector_live.DEFAULT_PREFLIGHT_TEMPLATE),
            sensitive=False,
            evidence="Read-only connector preflight plan needs approved target endpoints and runnable checks.",
            next_command="python3 scripts/operator_marketing_connector_live_preflight.py --preflight-plan runtime/state/hermes-marketing-connectors/marketing-live-preflight.json --json",
            gate_kind="no_secret_input",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
        _classified_input(
            input_id="connector_private_env_and_enable_live",
            status=_state_from_check(live_enabled),
            file="secrets/hermes/marketing-connectors.env",
            sensitive=True,
            evidence=_short_message(live_enabled, "Read-only live connector preflight requires explicit --enable-live and private env."),
            next_command=guarded_target_command,
            gate_kind="target_live_private",
            operator_supplied=True,
            local_only=False,
            target_only=True,
            approval_required=True,
            diagnostic_command="python3 scripts/operator_marketing_connector_live_preflight.py --preflight-plan runtime/state/hermes-marketing-connectors/marketing-live-preflight.json --env-file secrets/hermes/marketing-connectors.env --enable-live --json",
        ),
    ]


def _input_lines(inputs: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in inputs:
        sensitive = "sensitive" if item.get("sensitive") else "no-secret"
        gate_kind = str(item.get("gate_kind") or "unknown")
        file_text = f" `{item.get('file')}`" if item.get("file") else ""
        lines.append(
            f"- `{item.get('status')}` `{item.get('id')}` ({sensitive}, {gate_kind}){file_text}: {item.get('evidence')}"
        )
    return "\n".join(lines)


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    inputs = data.get("required_inputs") if isinstance(data.get("required_inputs"), list) else []
    followups = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    activation = payload.get("activation") if isinstance(payload.get("activation"), dict) else {}
    current_phase = activation.get("current_phase") if isinstance(activation.get("current_phase"), dict) else {}
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    deferred_count = data.get("deferred_next_action_count")
    suppressed = data.get("suppressed_non_command_followups") if isinstance(data.get("suppressed_non_command_followups"), list) else []
    return (
        _frontmatter(date)
        + "# Marketing Live Handoff Pack\n\n"
        + "## Summary\n\n"
        + f"Handoff status: `{payload.get('status')}`. "
        + f"Complete agentic marketing team: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`. "
        + f"Activation current phase: `{current_phase.get('id', '')}`. "
        + f"Next target command: `{activation.get('operator_next_command', '')}`.\n\n"
        + "## Checks\n\n"
        + (_input_lines([item for item in inputs if isinstance(item, dict)]) or "- No target inputs were evaluated.")
        + "\n\n"
        + "## Findings\n\n"
        + f"- Required target inputs: `{data.get('required_input_count')}`.\n"
        + f"- BLOCKED target inputs: `{len(data.get('blocked_input_ids', []))}`.\n"
        + f"- REVISE target inputs: `{len(data.get('revise_input_ids', []))}`.\n"
        + f"- Deferred input-level commands: `{deferred_count}`.\n"
        + "- This pack reads only no-secret manifests, JSON contracts, LaunchAgent metadata, and Workbench Markdown.\n"
        + "- Private env files, token values, raw customer exports, Discord clients, Codex, HTTP, and live mutations stay untouched.\n\n"
        + "## Decisions\n\n"
        + "- Treat this pack as the operator handoff for target-environment input, not as live approval.\n"
        + "- Keep the complete marketing-team claim blocked until the activation runner and final acceptance pack return PASS.\n"
        + "- Keep V1 draft-only for publish, send, schedule, export, connector auth, ads, CRM, support, and customer data.\n\n"
        + "## Open Questions\n\n"
        + "- Which real Discord application client IDs and dedicated bot tokens are approved for the 15 visible marketing agents?\n"
        + "- Which read-only connector endpoints and redacted aggregate metrics are approved for feedback loops?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in followups[:12]) if followups else "- No follow-up commands were produced.")
        + "\n\n"
        + "## Suppressed Non-Command Follow-ups\n\n"
        + (
            "\n".join(f"- {item}" for item in suppressed[:12])
            if suppressed
            else "- No prose follow-ups were suppressed."
        )
        + "\n"
    )


def build_handoff_pack(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    manifest: Path = team_readiness.DEFAULT_MANIFEST,
    profiles_root: Path = team_readiness.DEFAULT_PROFILES_ROOT,
    runtime_config: Path = team_readiness.DEFAULT_RUNTIME_CONFIG,
    launch_agent: Path | None = visible_agents.DEFAULT_LAUNCH_AGENT,
    connector_config: Path | None = None,
    performance_snapshot: Path | None = None,
    live_preflight_plan: Path | None = None,
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        payload = {"status": "REVISE", "errors": ["date must be YYYY-MM-DD"], "secret_policy": _secret_policy()}
        _attach_claim_boundary(payload)
        return payload

    fallback_command = _handoff_rerun_command(
        workbench=workbench,
        manifest=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        runtime_config=runtime_config.expanduser(),
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        connector_config=connector_config.expanduser() if connector_config else None,
        performance_snapshot=performance_snapshot.expanduser() if performance_snapshot else None,
        live_preflight_plan=live_preflight_plan.expanduser() if live_preflight_plan else None,
        date=date,
    )
    activation_payload = activation_runner.build_activation_run(
        workbench=workbench,
        manifest=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        runtime_config=runtime_config.expanduser(),
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        connector_config=connector_config.expanduser() if connector_config else None,
        performance_snapshot=performance_snapshot.expanduser() if performance_snapshot else None,
        live_preflight_plan=live_preflight_plan.expanduser() if live_preflight_plan else None,
        write_report=False,
        date=date,
    )
    visible_payload = visible_agents.build_visible_marketing_report(
        manifest_path=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        launch_agent=launch_agent.expanduser() if launch_agent else None,
    )
    connector_path = connector_config.expanduser() if connector_config else connector_readiness.DEFAULT_CONNECTOR_TEMPLATE
    snapshot_path = performance_snapshot.expanduser() if performance_snapshot else connector_readiness.DEFAULT_PERFORMANCE_TEMPLATE
    connector_payload = connector_readiness.build_connector_readiness(
        connector_config=connector_path if connector_path.is_file() else None,
        performance_snapshot=snapshot_path if snapshot_path.is_file() else None,
    )
    plan_path = live_preflight_plan.expanduser() if live_preflight_plan else connector_live.DEFAULT_PREFLIGHT_TEMPLATE
    live_preflight_payload = connector_live.build_connector_live_preflight(
        preflight_plan=plan_path if plan_path.is_file() else None,
        enable_live=False,
    )
    required_inputs = _required_inputs(
        workbench=workbench,
        visible_payload=visible_payload,
        connector_payload=connector_payload,
        live_preflight_payload=live_preflight_payload,
    )
    status = _worst([_status(activation_payload), _status(visible_payload), _status(connector_payload), _status(live_preflight_payload)])
    activation_next = str(activation_payload.get("operator_next_command") or "").strip()
    next_actions = [activation_next] if activation_next else []
    input_next_commands = _unique([item.get("next_command") for item in required_inputs])
    deferred_next_actions = [
        command
        for command in input_next_commands
        if command not in next_actions and _looks_like_machine_command(command)
    ]
    suppressed_non_commands = [
        command
        for command in input_next_commands
        if command not in next_actions and not _looks_like_machine_command(command)
    ]
    payload: dict[str, Any] = {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "activation": {
            "status": activation_payload.get("status"),
            "current_phase": activation_payload.get("current_phase", {}),
            "current_phase_index": activation_payload.get("current_phase_index", -1),
            "operator_next_command": activation_payload.get("operator_next_command", ""),
            "next_command_executable": activation_payload.get("next_command_executable", False),
            "next_actions": activation_payload.get("next_actions", []),
            "phase_status": activation_payload.get("phase_status", {}),
        },
        "component_status": {
            "activation_runner": activation_payload.get("status"),
            "visible_agents": visible_payload.get("status"),
            "connector_readiness": connector_payload.get("status"),
            "connector_live_preflight": live_preflight_payload.get("status"),
        },
        "data": {
            "required_inputs": required_inputs,
            "required_input_count": len(required_inputs),
            "blocked_input_ids": [str(item.get("id")) for item in required_inputs if str(item.get("status")) == "BLOCKED"],
            "revise_input_ids": [str(item.get("id")) for item in required_inputs if str(item.get("status")) == "REVISE"],
            "gate_kind_counts": _gate_kind_counts(required_inputs),
            "local_only_input_ids": [str(item.get("id")) for item in required_inputs if bool(item.get("local_only"))],
            "target_only_input_ids": [str(item.get("id")) for item in required_inputs if bool(item.get("target_only"))],
            "sensitive_input_ids": [str(item.get("id")) for item in required_inputs if bool(item.get("sensitive"))],
            "diagnostic_subcommands": [
                str(item.get("diagnostic_command"))
                for item in required_inputs
                if str(item.get("diagnostic_command") or "").strip()
            ],
            "deferred_next_action_count": len(deferred_next_actions),
            "deferred_next_action_sources": [
                str(item.get("id"))
                for item in required_inputs
                if str(item.get("next_command") or "").strip() in deferred_next_actions
            ],
            "suppressed_non_command_followups": suppressed_non_commands,
            "no_secret_templates": {
                "discord_client_ids": str(visible_agents.DEFAULT_CLIENT_IDS_TEMPLATE),
                "discord_token_env_template": str(visible_agents.DEFAULT_ENV_TEMPLATE),
                "connector_contract": str(connector_readiness.DEFAULT_CONNECTOR_TEMPLATE),
                "performance_snapshot": str(connector_readiness.DEFAULT_PERFORMANCE_TEMPLATE),
                "connector_live_preflight": str(connector_live.DEFAULT_PREFLIGHT_TEMPLATE),
            },
            "private_env_targets": {
                "discord_agent_members": str(visible_agents.DEFAULT_ENV_FILE),
                "marketing_connectors": "secrets/hermes/marketing-connectors.env",
            },
        },
        "next_actions": next_actions,
        "secret_policy": _secret_policy(),
    }
    _attach_claim_boundary(payload)
    written_report_path: Path | None = None
    if write_report:
        path = workbench / "ops" / "reports" / f"{date}-marketing-live-handoff-pack.md"
        if path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"report already exists: {_rel(path, workbench)}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
            payload["report"] = {"relative_path": _rel(path, workbench), "path": str(path)}
            written_report_path = path
            errors = validator.validate_markdown_file(path, workbench, template=False)
            if errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(errors)
    _sync_operator_actions(payload, fallback_command=fallback_command)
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
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_handoff_pack(
        workbench=Path(args.workbench),
        manifest=args.manifest,
        profiles_root=args.profiles_root,
        runtime_config=args.runtime_config,
        launch_agent=None if args.no_launch_agent_check else args.launch_agent,
        connector_config=args.connector_config,
        performance_snapshot=args.performance_snapshot,
        live_preflight_plan=args.live_preflight_plan,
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
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe live-handoff claim yet.')}")
        activation = payload.get("activation") if isinstance(payload.get("activation"), dict) else {}
        current = activation.get("current_phase") if isinstance(activation.get("current_phase"), dict) else {}
        print(f"current_phase={current.get('id', '')}")
        print(f"next={activation.get('operator_next_command', '')}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
