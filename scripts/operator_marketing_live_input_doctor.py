#!/usr/bin/env python3
"""Validate target input readiness for live marketing-team activation.

The handoff pack lists what the operator must supply. This doctor verifies that
the supplied no-secret files and private env-file metadata are shaped correctly
before any target-only live command is run. It never reads private env-file
contents, starts Discord clients, calls Codex, performs HTTP, authenticates
connectors, or mutates external systems.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shlex
import stat
from pathlib import Path
from typing import Any

try:
    import operator_marketing_path_safety as path_safety
    import operator_marketing_connector_live_preflight as connector_live
    import operator_marketing_connector_readiness as connector_readiness
    import operator_marketing_live_activation_runner as activation_runner
    import operator_marketing_live_target_command as target_command
    import operator_marketing_team_readiness as team_readiness
    import operator_marketing_team_visible_agents as visible_agents
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_live_input_doctor in tests
    from scripts import operator_marketing_path_safety as path_safety  # type: ignore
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
    "target_input_readiness",
    "single_gateway_discord_roundtrip",
    "signed_target_evidence",
    "final_live_acceptance_pack",
]


def _secret_policy(*, env_file_metadata_inspected: bool = False) -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "env_file_metadata_inspected": env_file_metadata_inspected,
        "raw_customer_files_read": False,
        "token_printed": False,
        "discord_client_started": False,
        "codex_called": False,
        "connector_auth_attempted": False,
        "read_only_http_attempted": False,
        "live_mutation_attempted": False,
    }


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _worst(statuses: list[str]) -> str:
    result = "PASS"
    for status in statuses:
        normalized = str(status or "REVISE").upper()
        if STATUS_ORDER.get(normalized, 2) > STATUS_ORDER.get(result, 0):
            result = normalized
    return result


def _check(payload: dict[str, Any], name: str) -> dict[str, Any] | None:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    for check in checks:
        if isinstance(check, dict) and check.get("name") == name:
            return check
    return None


def _check_status(payload: dict[str, Any], name: str, *, default: str = "BLOCKED") -> str:
    check = _check(payload, name)
    return str((check or {}).get("status") or default).upper()


def _check_message(payload: dict[str, Any], name: str, fallback: str) -> str:
    check = _check(payload, name)
    return str((check or {}).get("message") or fallback)


def _classified_input(
    *,
    input_id: str,
    status: str,
    file: str,
    sensitive: bool,
    message: str,
    gate_kind: str,
    operator_supplied: bool,
    local_only: bool,
    target_only: bool,
    approval_required: bool,
) -> dict[str, Any]:
    return {
        "id": input_id,
        "status": status,
        "file": file,
        "sensitive": sensitive,
        "message": message,
        "gate_kind": gate_kind,
        "operator_supplied": operator_supplied,
        "local_only": local_only,
        "target_only": target_only,
        "approval_required": approval_required,
    }


def _gate_kind_counts(inputs: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in inputs:
        kind = str(item.get("gate_kind") or "unknown")
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def _q(value: Any) -> str:
    return shlex.quote(str(value))


def _unique(values: list[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = str(value or "").strip()
        if cleaned and cleaned not in seen:
            result.append(cleaned)
            seen.add(cleaned)
    return result


def _claim_boundary(status: str) -> dict[str, Any]:
    blocked_gates = list(COMPLETE_TEAM_BLOCKED_GATES)
    if status == "PASS":
        blocked_gates.remove("target_input_readiness")
    safe_claim = (
        "Target input doctor passed no-secret and private metadata checks; no Single-Gateway-Bot V1 live proof is proven by this doctor alone."
        if status == "PASS"
        else "No safe target-input readiness claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim Single-Gateway-Bot V1 completion from target-input metadata readiness alone.",
        "execution_scope": "target_input_readiness_doctor",
        "status_pass_meaning": (
            "PASS means no-secret target input files and private env-file metadata are ready for the next guarded target checks. "
            "It does not start Discord clients, call Codex, perform HTTP, authenticate connectors, mutate external systems, "
            "prove signed Single-Gateway-Bot V1 evidence, or pass final acceptance."
        ),
        "blocked_gates": blocked_gates,
    }


def _attach_claim_boundary(payload: dict[str, Any]) -> None:
    payload["claim_boundary"] = _claim_boundary(str(payload.get("status") or "REVISE").upper())


def _input_doctor_rerun_command(
    *,
    workbench: Path,
    manifest: Path,
    profiles_root: Path,
    runtime_config: Path,
    launch_agent: Path | None,
    discord_env_file: Path,
    connector_config: Path | None,
    performance_snapshot: Path | None,
    connector_env_file: Path,
    live_preflight_plan: Path | None,
    date: str,
) -> str:
    parts = [
        "python3",
        "scripts/operator_marketing_live_input_doctor.py",
        "--workbench",
        str(workbench.expanduser()),
        "--manifest",
        str(manifest.expanduser()),
        "--profiles-root",
        str(profiles_root.expanduser()),
        "--runtime-config",
        str(runtime_config.expanduser()),
        "--discord-env-file",
        str(discord_env_file.expanduser()),
        "--connector-env-file",
        str(connector_env_file.expanduser()),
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


def _sync_operator_state(
    payload: dict[str, Any],
    *,
    fallback_command: str,
    force_fallback: bool = False,
) -> None:
    if str(payload.get("status") or "REVISE").upper() == "PASS":
        return
    data = payload.get("data")
    if not isinstance(data, dict):
        data = {}
        payload["data"] = data
    if force_fallback:
        data["operator_next_command"] = fallback_command
        payload["next_actions"] = [fallback_command]
        return
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    cleaned = _unique([str(item) for item in next_actions])
    if cleaned:
        payload["next_actions"] = cleaned
        data["operator_next_command"] = cleaned[0]
    else:
        data["operator_next_command"] = fallback_command
        payload["next_actions"] = [fallback_command]


def _symlink_component(path: Path) -> Path | None:
    return path_safety.symlink_component(path)


def _private_env_metadata(path: Path) -> dict[str, Any]:
    expanded = path.expanduser()
    result: dict[str, Any] = {
        "path": str(expanded),
        "sensitive": True,
        "content_read": False,
    }
    symlink = _symlink_component(expanded)
    if symlink is not None:
        if symlink == expanded:
            message = f"Env file path must not be a symlink: {expanded}"
        else:
            message = f"Env file path must not contain symlink components: {expanded} (symlink component: {symlink})"
        result.update({"status": "REVISE", "message": message})
        return result
    try:
        info = expanded.stat()
    except FileNotFoundError:
        result.update({"status": "BLOCKED", "message": f"Private env file is missing: {expanded}"})
        return result
    if not stat.S_ISREG(info.st_mode):
        result.update({"status": "REVISE", "message": f"Env file path is not a regular file: {expanded}"})
        return result
    if info.st_mode & 0o077:
        result.update({"status": "REVISE", "message": f"Env file must be chmod 600: {expanded}"})
        return result
    result.update({"status": "PASS", "message": "Private env file exists with chmod 600 metadata"})
    return result


def _performance_status(connector_payload: dict[str, Any]) -> tuple[str, str]:
    snapshot = _check(connector_payload, "performance_feedback.snapshot")
    if snapshot:
        return str(snapshot.get("status") or "BLOCKED").upper(), str(snapshot.get("message") or "Redacted performance snapshot is required.")
    checks = [
        _check(connector_payload, "performance_feedback.date"),
        _check(connector_payload, "performance_feedback.channels"),
        _check(connector_payload, "performance_feedback.metrics"),
        _check(connector_payload, "performance_feedback.decisions"),
        _check(connector_payload, "performance_feedback.redaction"),
    ]
    if any(check is None for check in checks):
        return "BLOCKED", "Redacted performance snapshot checks are incomplete."
    return _worst([str(check.get("status") or "REVISE") for check in checks if check]), "Redacted performance snapshot shape and redaction checks are evaluated."


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, live-activation, input-doctor]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _input_lines(inputs: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in inputs:
        file_text = f" `{item.get('file')}`" if item.get("file") else ""
        scope = "sensitive" if item.get("sensitive") else "no-secret"
        gate_kind = str(item.get("gate_kind") or "unknown")
        lines.append(f"- `{item.get('status')}` `{item.get('id')}` ({scope}, {gate_kind}){file_text}: {item.get('message')}")
    return "\n".join(lines)


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    inputs = data.get("target_inputs") if isinstance(data.get("target_inputs"), list) else []
    next_commands = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    return (
        _frontmatter(date)
        + "# Marketing Live Input Doctor\n\n"
        + "## Summary\n\n"
        + f"Input doctor status: `{payload.get('status')}`. "
        + f"Discord input readiness: `{data.get('discord_input_readiness')}`. "
        + f"Connector input readiness: `{data.get('connector_input_readiness')}`. "
        + f"Complete agentic marketing team: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`.\n\n"
        + "## Checks\n\n"
        + (_input_lines([item for item in inputs if isinstance(item, dict)]) or "- No target inputs were evaluated.")
        + "\n\n"
        + "## Findings\n\n"
        + f"- PASS inputs: `{len(data.get('pass_input_ids', []))}`.\n"
        + f"- BLOCKED inputs: `{len(data.get('blocked_input_ids', []))}`.\n"
        + f"- REVISE inputs: `{len(data.get('revise_input_ids', []))}`.\n"
        + f"- Deferred follow-up commands: `{data.get('deferred_next_action_count')}`.\n"
        + "- Private env files were checked by metadata only; contents were not read.\n"
        + "- Discord clients, Codex workers, connector auth, HTTP, and live mutations were not executed.\n\n"
        + "## Decisions\n\n"
        + "- Treat PASS here only as input readiness for target-only validation commands.\n"
        + "- Keep Single-Gateway-Bot V1 status blocked until a real Discord roundtrip, signed evidence bundle, and final acceptance pass.\n"
        + "- Keep V1 draft-only and mutation-free.\n\n"
        + "## Open Questions\n\n"
        + "- Is the one Hermes Gateway Discord bot token available under the local secret policy for the next guarded live validation run?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in next_commands[:12]) if next_commands else "- No follow-up commands were produced.")
        + "\n"
    )


def build_input_doctor(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    manifest: Path = team_readiness.DEFAULT_MANIFEST,
    profiles_root: Path = team_readiness.DEFAULT_PROFILES_ROOT,
    runtime_config: Path = team_readiness.DEFAULT_RUNTIME_CONFIG,
    launch_agent: Path | None = visible_agents.DEFAULT_LAUNCH_AGENT,
    discord_env_file: Path = visible_agents.DEFAULT_ENV_FILE,
    connector_config: Path | None = None,
    performance_snapshot: Path | None = None,
    connector_env_file: Path = connector_live.DEFAULT_ENV_FILE,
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

    fallback_command = _input_doctor_rerun_command(
        workbench=workbench,
        manifest=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        runtime_config=runtime_config.expanduser(),
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        discord_env_file=discord_env_file.expanduser(),
        connector_config=connector_config.expanduser() if connector_config else None,
        performance_snapshot=performance_snapshot.expanduser() if performance_snapshot else None,
        connector_env_file=connector_env_file.expanduser(),
        live_preflight_plan=live_preflight_plan.expanduser() if live_preflight_plan else None,
        date=date,
    )
    visible_payload = visible_agents.build_visible_marketing_report(
        manifest_path=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        env_file=discord_env_file.expanduser(),
        expected_env_file=discord_env_file.expanduser(),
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
    activation_payload = activation_runner.build_activation_run(
        workbench=workbench,
        manifest=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        runtime_config=runtime_config.expanduser(),
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        connector_config=connector_path if connector_path.is_file() else None,
        performance_snapshot=snapshot_path if snapshot_path.is_file() else None,
        live_preflight_plan=plan_path if plan_path.is_file() else None,
        write_report=False,
        date=date,
    )
    discord_env_metadata = _private_env_metadata(discord_env_file)
    connector_env_metadata = _private_env_metadata(connector_env_file)
    performance_status, performance_message = _performance_status(connector_payload)

    target_inputs = [
        _classified_input(
            input_id="discord_client_ids",
            status=_check_status(visible_payload, "marketing_agents.client_ids"),
            file=str(visible_agents.DEFAULT_CLIENT_IDS_TEMPLATE),
            sensitive=False,
            message=_check_message(visible_payload, "marketing_agents.client_ids", "Discord client IDs are required."),
            gate_kind="no_secret_input",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
        _classified_input(
            input_id="discord_private_env_metadata",
            status=str(discord_env_metadata["status"]),
            file=str(discord_env_file),
            sensitive=True,
            message=str(discord_env_metadata["message"]),
            gate_kind="private_metadata",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
        _classified_input(
            input_id="connector_metadata",
            status=_check_status(connector_payload, "connectors.configured"),
            file=str(connector_path),
            sensitive=False,
            message=_check_message(connector_payload, "connectors.configured", "Connector metadata must be configured."),
            gate_kind="no_secret_input",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
        _classified_input(
            input_id="redacted_performance_snapshot",
            status=performance_status,
            file=str(snapshot_path),
            sensitive=False,
            message=performance_message,
            gate_kind="no_secret_input",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
        _classified_input(
            input_id="connector_feedback_contract",
            status=_check_status(connector_payload, "local_feedback.contract"),
            file="",
            sensitive=False,
            message=_check_message(connector_payload, "local_feedback.contract", "Connector feedback contract must pass."),
            gate_kind="local_contract",
            operator_supplied=False,
            local_only=True,
            target_only=False,
            approval_required=False,
        ),
        _classified_input(
            input_id="read_only_preflight_plan",
            status=_worst([
                _check_status(live_preflight_payload, "live_preflight.configured"),
                _check_status(live_preflight_payload, "live_preflight.read_checks"),
            ]),
            file=str(plan_path),
            sensitive=False,
            message="Read-only connector preflight plan must have configured safe runnable checks.",
            gate_kind="no_secret_input",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
        _classified_input(
            input_id="connector_private_env_metadata",
            status=str(connector_env_metadata["status"]),
            file=str(connector_env_file),
            sensitive=True,
            message=str(connector_env_metadata["message"]),
            gate_kind="private_metadata",
            operator_supplied=True,
            local_only=True,
            target_only=False,
            approval_required=True,
        ),
    ]
    input_status = _worst([str(item["status"]) for item in target_inputs])
    discord_input_readiness = _worst([
        str(target_inputs[0]["status"]),
        str(target_inputs[1]["status"]),
    ])
    connector_input_readiness = _worst([str(item["status"]) for item in target_inputs[2:]])
    candidate_actions: list[str] = []
    diagnostic_subcommands: list[str] = []
    if input_status == "PASS":
        candidate_actions.append(target_command.guarded_target_runner_command(workbench=workbench))
    if discord_input_readiness == "PASS":
        diagnostic_subcommands.append(
            "python3 scripts/discord_codex_single_gateway_smoke.py --sender safari --json"
        )
    else:
        candidate_actions.append("python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json")
    if connector_input_readiness == "PASS":
        diagnostic_subcommands.append(
            f"python3 scripts/operator_marketing_connector_live_preflight.py --preflight-plan {_q(plan_path)} --env-file {_q(connector_env_file.expanduser())} --enable-live --json"
        )
    else:
        candidate_actions.append("python3 scripts/operator_marketing_connector_readiness.py --json")
        candidate_actions.append(f"python3 scripts/operator_marketing_connector_live_preflight.py --preflight-plan {_q(plan_path)} --json")
    activation_next = str(activation_payload.get("operator_next_command") or "").strip()
    if activation_next and activation_next not in candidate_actions:
        if input_status == "PASS" and candidate_actions and "operator_marketing_live_target_runner.py" in candidate_actions[0]:
            candidate_actions.append(activation_next)
        else:
            candidate_actions.insert(0, activation_next)
    candidate_actions = _unique(candidate_actions)
    operator_next_command = candidate_actions[0] if candidate_actions else ""
    deferred_next_actions = candidate_actions[1:] if operator_next_command else []
    next_actions = [operator_next_command] if operator_next_command else []

    payload: dict[str, Any] = {
        "status": input_status,
        "workbench": str(workbench),
        "date": date,
        "component_status": {
            "visible_agents": visible_payload.get("status"),
            "connector_readiness": connector_payload.get("status"),
            "connector_live_preflight": live_preflight_payload.get("status"),
            "activation_runner": activation_payload.get("status"),
        },
        "data": {
            "target_inputs": target_inputs,
            "discord_input_readiness": discord_input_readiness,
            "connector_input_readiness": connector_input_readiness,
            "pass_input_ids": [str(item["id"]) for item in target_inputs if str(item["status"]) == "PASS"],
            "blocked_input_ids": [str(item["id"]) for item in target_inputs if str(item["status"]) == "BLOCKED"],
            "revise_input_ids": [str(item["id"]) for item in target_inputs if str(item["status"]) == "REVISE"],
            "gate_kind_counts": _gate_kind_counts(target_inputs),
            "local_only_input_ids": [str(item.get("id")) for item in target_inputs if bool(item.get("local_only"))],
            "target_only_input_ids": [str(item.get("id")) for item in target_inputs if bool(item.get("target_only"))],
            "sensitive_input_ids": [str(item.get("id")) for item in target_inputs if bool(item.get("sensitive"))],
            "diagnostic_subcommands": diagnostic_subcommands,
            "operator_next_command": operator_next_command,
            "deferred_next_action_count": len(deferred_next_actions),
            "deferred_next_actions": deferred_next_actions,
            "current_activation_phase": (activation_payload.get("current_phase") or {}).get("id") if isinstance(activation_payload.get("current_phase"), dict) else "",
        },
        "next_actions": next_actions,
        "secret_policy": _secret_policy(env_file_metadata_inspected=True),
    }
    _attach_claim_boundary(payload)
    written_report_path: Path | None = None
    force_fallback_action = False
    if write_report:
        path = workbench / "ops" / "reports" / f"{date}-marketing-live-input-doctor.md"
        if path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"report already exists: {_rel(path, workbench)}")
            force_fallback_action = True
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
            payload["report"] = {"relative_path": _rel(path, workbench), "path": str(path)}
            written_report_path = path
            errors = validator.validate_markdown_file(path, workbench, template=False)
            if errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(errors)
                force_fallback_action = True
    _sync_operator_state(payload, fallback_command=fallback_command, force_fallback=force_fallback_action)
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
    parser.add_argument("--discord-env-file", type=Path, default=visible_agents.DEFAULT_ENV_FILE)
    parser.add_argument("--connector-config", type=Path)
    parser.add_argument("--performance-snapshot", type=Path)
    parser.add_argument("--connector-env-file", type=Path, default=connector_live.DEFAULT_ENV_FILE)
    parser.add_argument("--live-preflight-plan", type=Path)
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_input_doctor(
        workbench=Path(args.workbench),
        manifest=args.manifest,
        profiles_root=args.profiles_root,
        runtime_config=args.runtime_config,
        launch_agent=None if args.no_launch_agent_check else args.launch_agent,
        discord_env_file=args.discord_env_file,
        connector_config=args.connector_config,
        performance_snapshot=args.performance_snapshot,
        connector_env_file=args.connector_env_file,
        live_preflight_plan=args.live_preflight_plan,
        write_report=bool(args.write_report),
        date=str(args.date),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"status={payload['status']}")
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe target-input readiness claim yet.')}")
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        print(f"discord_input_readiness={data.get('discord_input_readiness', '')}")
        print(f"connector_input_readiness={data.get('connector_input_readiness', '')}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
