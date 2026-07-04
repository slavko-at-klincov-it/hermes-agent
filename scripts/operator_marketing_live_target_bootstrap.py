#!/usr/bin/env python3
"""Bootstrap the no-secret target input packet for live marketing-team checks.

This command prepares the operator-facing files that sit between the handoff
pack and real target-only validation. It can create only missing no-secret
templates, then runs the handoff pack and input doctor to produce one Workbench
report. It never reads env/auth file contents, starts Discord clients, calls
Codex, performs HTTP, authenticates connectors, or mutates external systems.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import operator_marketing_connector_live_preflight as connector_live
    import operator_marketing_connector_readiness as connector_readiness
    import operator_marketing_live_handoff_pack as handoff_pack
    import operator_marketing_live_input_doctor as input_doctor
    import operator_marketing_live_target_command as target_command
    import operator_marketing_team_readiness as team_readiness
    import operator_marketing_team_visible_agents as visible_agents
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_live_target_bootstrap in tests
    from scripts import operator_marketing_connector_live_preflight as connector_live  # type: ignore
    from scripts import operator_marketing_connector_readiness as connector_readiness  # type: ignore
    from scripts import operator_marketing_live_handoff_pack as handoff_pack  # type: ignore
    from scripts import operator_marketing_live_input_doctor as input_doctor  # type: ignore
    from scripts import operator_marketing_live_target_command as target_command  # type: ignore
    from scripts import operator_marketing_team_readiness as team_readiness  # type: ignore
    from scripts import operator_marketing_team_visible_agents as visible_agents  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
DEFAULT_CONNECTOR_ENV_TEMPLATE = PROJECT_HOME / "secrets" / "hermes" / "marketing-connectors.env.template"
STATUS_ORDER = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
COMPLETE_TEAM_BLOCKED_GATES = [
    "target_bootstrap",
    "target_input_readiness",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "guarded_target_runner_sequence",
    "signed_target_evidence_bundle",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]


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
        order = STATUS_ORDER
        if order.get(status, 2) > order.get(self.status, 0):
            self.status = status
        self.checks.append(Check(status, name, message))

    def action(self, message: str) -> None:
        if message and message not in self.next_actions:
            self.next_actions.append(message)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [check.__dict__ for check in self.checks],
            "next_actions": self.next_actions,
            "data": self.data,
            "secret_policy": _secret_policy(env_file_metadata_inspected=True),
        }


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


def _claim_boundary(status: str, *, target_input_status: str = "") -> dict[str, Any]:
    normalized = str(status or "REVISE").upper()
    normalized_target_input = str(target_input_status or "").upper()
    blocked_gates = list(COMPLETE_TEAM_BLOCKED_GATES)
    if normalized == "PASS":
        blocked_gates.remove("target_bootstrap")
    if normalized == "PASS" or normalized_target_input == "PASS":
        if "target_input_readiness" in blocked_gates:
            blocked_gates.remove("target_input_readiness")
    safe_claim = (
        "Target bootstrap passed no-secret template/input readiness; no complete visible/live marketing team is proven."
        if normalized == "PASS"
        else "No safe target-bootstrap claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete visible/live marketing team from target-bootstrap status alone.",
        "execution_scope": "no_secret_target_bootstrap",
        "status_pass_meaning": (
            "PASS means the bootstrap packet and target-input metadata are ready for the guarded target runner. "
            "It does not execute sidecar-readiness, start Discord clients, call Codex, perform HTTP, authenticate "
            "connectors, capture signed target evidence, pass final acceptance, or grant operator approval."
        ),
        "blocked_gates": blocked_gates,
    }


def _attach_claim_boundary(payload: dict[str, Any]) -> None:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    payload["claim_boundary"] = _claim_boundary(
        str(payload.get("status") or "REVISE").upper(),
        target_input_status=str(data.get("target_input_status") or ""),
    )


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _worst(statuses: list[str]) -> str:
    result = "PASS"
    for status in statuses:
        normalized = str(status or "REVISE").upper()
        if STATUS_ORDER.get(normalized, 2) > STATUS_ORDER.get(result, 0):
            result = normalized
    return result


def _payload_status(payload: dict[str, Any]) -> str:
    return str(payload.get("status") or "REVISE").upper()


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


def _looks_like_machine_command(action: str) -> bool:
    try:
        parts = shlex.split(str(action or "").strip())
    except ValueError:
        return True
    if not parts:
        return False
    first = parts[0]
    return first in {"python3", "bash", "sh", "zsh"} or first.startswith(("/", "./", "runtime/", "scripts/"))


def _raw_target_child_command(action: str) -> bool:
    return (
        ("scripts/hermes_discord_agent_members.py sidecar-readiness" in action)
        or ("scripts/operator_marketing_team_live_codex_smoke.py" in action and "--enable-live" in action)
        or ("scripts/operator_marketing_connector_live_preflight.py" in action and "--enable-live" in action)
    )


def _operator_safe_action(action: str, *, workbench: Path) -> str:
    if _raw_target_child_command(action):
        return target_command.guarded_target_runner_command(workbench=workbench)
    return action


def _bootstrap_template_command(workbench: Path) -> str:
    return (
        "python3 scripts/operator_marketing_live_target_bootstrap.py --workbench "
        + _q(workbench.expanduser())
        + " --write-missing-templates --write-report --overwrite --json"
    )


def _input_doctor_command(workbench: Path) -> str:
    return (
        "python3 scripts/operator_marketing_live_input_doctor.py --workbench "
        + _q(workbench.expanduser())
        + " --write-report --overwrite --json"
    )


def _acceptance_pack_command(workbench: Path) -> str:
    return (
        "python3 scripts/operator_marketing_live_acceptance_pack.py --workbench "
        + _q(workbench.expanduser())
        + " --write-report --overwrite --json"
    )


def _target_bootstrap_rerun_command(
    *,
    workbench: Path,
    manifest: Path,
    profiles_root: Path,
    runtime_config: Path,
    launch_agent: Path | None,
    discord_env_file: Path,
    discord_env_template: Path,
    client_ids_template: Path,
    connector_config: Path,
    performance_snapshot: Path,
    connector_env_file: Path,
    connector_env_template: Path,
    live_preflight_plan: Path,
    write_missing_templates: bool,
    date: str,
) -> str:
    parts = [
        "python3",
        "scripts/operator_marketing_live_target_bootstrap.py",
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
        "--discord-env-template",
        str(discord_env_template.expanduser()),
        "--client-ids-template",
        str(client_ids_template.expanduser()),
        "--connector-config",
        str(connector_config.expanduser()),
        "--performance-snapshot",
        str(performance_snapshot.expanduser()),
        "--connector-env-file",
        str(connector_env_file.expanduser()),
        "--connector-env-template",
        str(connector_env_template.expanduser()),
        "--live-preflight-plan",
        str(live_preflight_plan.expanduser()),
        "--date",
        date,
    ]
    if launch_agent is None:
        parts.append("--no-launch-agent-check")
    else:
        parts.extend(["--launch-agent", str(launch_agent.expanduser())])
    if write_missing_templates:
        parts.append("--write-missing-templates")
    parts.extend(["--write-report", "--overwrite", "--json"])
    return " ".join(_q(part) for part in parts)


def _sync_operator_state(
    payload: dict[str, Any],
    *,
    fallback_command: str,
    force_fallback: bool = False,
) -> None:
    if _payload_status(payload) == "PASS":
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


def _operator_next_command(*, target_input_status: str, write_missing_templates: bool, workbench: Path) -> str:
    if target_input_status == "PASS":
        return target_command.guarded_target_runner_command(workbench=workbench)
    if not write_missing_templates:
        return _bootstrap_template_command(workbench)
    return _input_doctor_command(workbench)


def _maybe_template_path(path: Path, *, write_missing_templates: bool, overwrite: bool, report: Report, name: str) -> Path | None:
    expanded = path.expanduser()
    if not write_missing_templates:
        report.add("INFO", name, f"Template writing not requested: {expanded}")
        return None
    if expanded.exists() and not overwrite:
        report.add("PASS", name, f"Template already exists and was not overwritten: {expanded}")
        return None
    return expanded


def _write_connector_env_template(path: Path, *, write_missing_templates: bool, overwrite: bool, report: Report) -> None:
    expanded = path.expanduser()
    if not write_missing_templates:
        report.add("INFO", "templates.connector_env", f"Template writing not requested: {expanded}")
        return
    if not expanded.name.endswith(".template"):
        report.add("REVISE", "templates.connector_env", f"Connector env template path must end with .template: {expanded}")
        return
    if expanded.exists() and not overwrite:
        report.add("PASS", "templates.connector_env", f"Connector env template already exists and was not overwritten: {expanded}")
        return
    if expanded.is_symlink():
        report.add("REVISE", "templates.connector_env", f"Refusing to write symlink path: {expanded}")
        return
    lines = [
        "# No-secret template. Copy to secrets/hermes/marketing-connectors.env after approval.",
        "# Keep the real file chmod 600. Do not commit token values.",
    ]
    for item in connector_readiness.connector_template_payload()["connectors"].values():
        lines.append(f"{item['token_env']}=")
    expanded.parent.mkdir(parents=True, exist_ok=True)
    expanded.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(expanded, 0o600)
    report.add("PASS", "templates.connector_env", f"Wrote no-secret connector env template to {expanded}")


def _input_lines(inputs: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in inputs:
        file_text = f" `{item.get('file')}`" if item.get("file") else ""
        scope = "sensitive" if item.get("sensitive") else "no-secret"
        gate_kind = str(item.get("gate_kind") or "unknown")
        lines.append(f"- `{item.get('status')}` `{item.get('id')}` ({scope}, {gate_kind}){file_text}: {item.get('message')}")
    return "\n".join(lines)


def _component_lines(component_status: dict[str, Any]) -> str:
    return "\n".join(f"- `{status}` `{name}`" for name, status in sorted(component_status.items()))


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, live-activation, target-bootstrap]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    component_status = payload.get("component_status") if isinstance(payload.get("component_status"), dict) else {}
    inputs = data.get("target_inputs") if isinstance(data.get("target_inputs"), list) else []
    actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    suppressed = data.get("suppressed_non_command_followups") if isinstance(data.get("suppressed_non_command_followups"), list) else []
    return (
        _frontmatter(date)
        + "# Marketing Live Target Bootstrap\n\n"
        + "## Summary\n\n"
        + f"Bootstrap status: `{payload.get('status')}`. "
        + f"Complete agentic marketing team: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`. "
        + f"Target input status: `{data.get('target_input_status')}`. "
        + f"Complete team status remains target-only until live commands pass.\n\n"
        + "## Checks\n\n"
        + (_component_lines(component_status) or "- No component status was recorded.")
        + "\n\n"
        + (_input_lines([item for item in inputs if isinstance(item, dict)]) or "- No target inputs were evaluated.")
        + "\n\n"
        + "## Findings\n\n"
        + f"- Templates present or created: `{len(data.get('template_paths', []))}`.\n"
        + f"- PASS target inputs: `{len(data.get('pass_input_ids', []))}`.\n"
        + f"- BLOCKED target inputs: `{len(data.get('blocked_input_ids', []))}`.\n"
        + f"- REVISE target inputs: `{len(data.get('revise_input_ids', []))}`.\n"
        + f"- Deferred follow-up commands: `{data.get('deferred_next_action_count')}`.\n"
        + "- Private env files were checked by metadata only; contents were not read.\n"
        + "- Discord clients, Codex workers, connector auth, HTTP, and live mutations were not executed.\n\n"
        + "## Decisions\n\n"
        + "- Create or preserve only no-secret templates in bootstrap mode.\n"
        + "- Treat input-doctor PASS as target input readiness only, not as live marketing-team completion.\n"
        + "- Keep final acceptance blocked until sidecar-readiness, non-simulated Codex/Gateway smoke, read-only connector preflight, and acceptance pack pass.\n\n"
        + "## Open Questions\n\n"
        + "- Which real Discord applications, dedicated bot tokens, read-only connector endpoints, and redacted performance snapshots are approved for the next target run?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in actions[:14]) if actions else "- No follow-up commands were produced.")
        + "\n\n"
        + "## Suppressed Non-Command Follow-ups\n\n"
        + (
            "\n".join(f"- {item}" for item in suppressed[:14])
            if suppressed
            else "- No prose follow-ups were suppressed."
        )
        + "\n"
    )


def build_target_bootstrap(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    manifest: Path = team_readiness.DEFAULT_MANIFEST,
    profiles_root: Path = team_readiness.DEFAULT_PROFILES_ROOT,
    runtime_config: Path = team_readiness.DEFAULT_RUNTIME_CONFIG,
    launch_agent: Path | None = visible_agents.DEFAULT_LAUNCH_AGENT,
    discord_env_file: Path = visible_agents.DEFAULT_ENV_FILE,
    discord_env_template: Path = visible_agents.DEFAULT_ENV_TEMPLATE,
    client_ids_template: Path = visible_agents.DEFAULT_CLIENT_IDS_TEMPLATE,
    connector_config: Path = connector_readiness.DEFAULT_CONNECTOR_TEMPLATE,
    performance_snapshot: Path = connector_readiness.DEFAULT_PERFORMANCE_TEMPLATE,
    connector_env_file: Path = connector_live.DEFAULT_ENV_FILE,
    connector_env_template: Path = DEFAULT_CONNECTOR_ENV_TEMPLATE,
    live_preflight_plan: Path = connector_live.DEFAULT_PREFLIGHT_TEMPLATE,
    write_missing_templates: bool = False,
    overwrite: bool = False,
    write_report: bool = False,
    date: str = DEFAULT_DATE,
) -> dict[str, Any]:
    report = Report()
    workbench = workbench.expanduser()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        payload = {"status": "REVISE", "errors": ["date must be YYYY-MM-DD"], "secret_policy": _secret_policy()}
        _attach_claim_boundary(payload)
        return payload

    manifest = manifest.expanduser()
    profiles_root = profiles_root.expanduser()
    runtime_config = runtime_config.expanduser()
    discord_env_file = discord_env_file.expanduser()
    connector_config = connector_config.expanduser()
    performance_snapshot = performance_snapshot.expanduser()
    connector_env_file = connector_env_file.expanduser()
    live_preflight_plan = live_preflight_plan.expanduser()

    fallback_command = _target_bootstrap_rerun_command(
        workbench=workbench,
        manifest=manifest,
        profiles_root=profiles_root,
        runtime_config=runtime_config,
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        discord_env_file=discord_env_file,
        discord_env_template=discord_env_template.expanduser(),
        client_ids_template=client_ids_template.expanduser(),
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        connector_env_file=connector_env_file,
        connector_env_template=connector_env_template.expanduser(),
        live_preflight_plan=live_preflight_plan,
        write_missing_templates=write_missing_templates,
        date=date,
    )
    visible_payload = visible_agents.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles_root,
        env_file=discord_env_file,
        expected_env_file=discord_env_file,
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        env_template=_maybe_template_path(discord_env_template, write_missing_templates=write_missing_templates, overwrite=overwrite, report=report, name="templates.discord_env"),
        client_ids_template=_maybe_template_path(client_ids_template, write_missing_templates=write_missing_templates, overwrite=overwrite, report=report, name="templates.discord_client_ids"),
        overwrite=overwrite,
    )

    connector_template_path = _maybe_template_path(connector_config, write_missing_templates=write_missing_templates, overwrite=overwrite, report=report, name="templates.connector_config")
    performance_template_path = _maybe_template_path(performance_snapshot, write_missing_templates=write_missing_templates, overwrite=overwrite, report=report, name="templates.performance_snapshot")
    connector_payload = connector_readiness.build_connector_readiness(
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        connector_template=connector_template_path,
        performance_template=performance_template_path,
        overwrite=overwrite,
        use_default_inputs=False,
    )
    _write_connector_env_template(connector_env_template, write_missing_templates=write_missing_templates, overwrite=overwrite, report=report)

    preflight_template_path = _maybe_template_path(live_preflight_plan, write_missing_templates=write_missing_templates, overwrite=overwrite, report=report, name="templates.live_preflight")
    live_preflight_payload = connector_live.build_connector_live_preflight(
        preflight_plan=live_preflight_plan,
        template_path=preflight_template_path,
        enable_live=False,
        overwrite=overwrite,
    )

    handoff_payload = handoff_pack.build_handoff_pack(
        workbench=workbench,
        manifest=manifest,
        profiles_root=profiles_root,
        runtime_config=runtime_config,
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=live_preflight_plan,
        write_report=False,
        date=date,
    )
    doctor_payload = input_doctor.build_input_doctor(
        workbench=workbench,
        manifest=manifest,
        profiles_root=profiles_root,
        runtime_config=runtime_config,
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        discord_env_file=discord_env_file,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        connector_env_file=connector_env_file,
        live_preflight_plan=live_preflight_plan,
        write_report=False,
        date=date,
    )

    component_status = {
        "visible_agents": _payload_status(visible_payload),
        "connector_readiness": _payload_status(connector_payload),
        "connector_live_preflight": _payload_status(live_preflight_payload),
        "handoff_pack": _payload_status(handoff_payload),
        "input_doctor": _payload_status(doctor_payload),
    }
    for name, status in component_status.items():
        report.add(status, f"component.{name}", f"{name} returned {status}")

    doctor_data = doctor_payload.get("data") if isinstance(doctor_payload.get("data"), dict) else {}
    template_paths = [
        str(discord_env_template.expanduser()),
        str(client_ids_template.expanduser()),
        str(connector_config),
        str(performance_snapshot),
        str(connector_env_template.expanduser()),
        str(live_preflight_plan),
    ]
    target_input_status = _payload_status(doctor_payload)
    source_actions: list[str] = [
        "Fill the generated no-secret templates and create private env files from the .template files only after approval."
    ]
    for payload in (doctor_payload, handoff_payload, live_preflight_payload, connector_payload, visible_payload):
        for action in payload.get("next_actions", []):
            if isinstance(action, str):
                safe_action = _operator_safe_action(action, workbench=workbench)
                source_actions.append(safe_action)
    source_actions.append(_input_doctor_command(workbench))
    source_actions.append(_acceptance_pack_command(workbench))
    operator_next_command = _operator_next_command(
        target_input_status=target_input_status,
        write_missing_templates=write_missing_templates,
        workbench=workbench,
    )
    report.action(operator_next_command)
    deferred_next_actions = [
        action
        for action in _unique(source_actions)
        if action != operator_next_command and _looks_like_machine_command(action)
    ]
    suppressed_non_command_followups = [
        action
        for action in _unique(source_actions)
        if action != operator_next_command and not _looks_like_machine_command(action)
    ]

    payload: dict[str, Any] = {
        "status": _worst([report.status, *component_status.values()]),
        "workbench": str(workbench),
        "date": date,
        "component_status": component_status,
        "checks": [check.__dict__ for check in report.checks],
        "data": {
            "template_paths": template_paths,
            "write_missing_templates": write_missing_templates,
            "overwrite": overwrite,
            "target_input_status": target_input_status,
            "handoff_status": _payload_status(handoff_payload),
            "target_inputs": doctor_data.get("target_inputs", []),
            "pass_input_ids": doctor_data.get("pass_input_ids", []),
            "blocked_input_ids": doctor_data.get("blocked_input_ids", []),
            "revise_input_ids": doctor_data.get("revise_input_ids", []),
            "gate_kind_counts": doctor_data.get("gate_kind_counts", {}),
            "local_only_input_ids": doctor_data.get("local_only_input_ids", []),
            "target_only_input_ids": doctor_data.get("target_only_input_ids", []),
            "sensitive_input_ids": doctor_data.get("sensitive_input_ids", []),
            "discord_input_readiness": doctor_data.get("discord_input_readiness", ""),
            "connector_input_readiness": doctor_data.get("connector_input_readiness", ""),
            "operator_next_command": operator_next_command,
            "deferred_next_action_count": len(deferred_next_actions),
            "deferred_next_actions": deferred_next_actions,
            "suppressed_non_command_followups": suppressed_non_command_followups,
        },
        "next_actions": report.next_actions,
        "secret_policy": _secret_policy(env_file_metadata_inspected=True),
    }
    _attach_claim_boundary(payload)
    written_report_path: Path | None = None
    force_fallback_action = False
    if write_report:
        path = workbench / "ops" / "reports" / f"{date}-marketing-live-target-bootstrap.md"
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
    parser.add_argument("--workbench", type=Path, default=DEFAULT_WORKBENCH)
    parser.add_argument("--manifest", type=Path, default=team_readiness.DEFAULT_MANIFEST)
    parser.add_argument("--profiles-root", type=Path, default=team_readiness.DEFAULT_PROFILES_ROOT)
    parser.add_argument("--runtime-config", type=Path, default=team_readiness.DEFAULT_RUNTIME_CONFIG)
    parser.add_argument("--launch-agent", type=Path, default=visible_agents.DEFAULT_LAUNCH_AGENT)
    parser.add_argument("--no-launch-agent-check", action="store_true")
    parser.add_argument("--discord-env-file", type=Path, default=visible_agents.DEFAULT_ENV_FILE)
    parser.add_argument("--discord-env-template", type=Path, default=visible_agents.DEFAULT_ENV_TEMPLATE)
    parser.add_argument("--client-ids-template", type=Path, default=visible_agents.DEFAULT_CLIENT_IDS_TEMPLATE)
    parser.add_argument("--connector-config", type=Path, default=connector_readiness.DEFAULT_CONNECTOR_TEMPLATE)
    parser.add_argument("--performance-snapshot", type=Path, default=connector_readiness.DEFAULT_PERFORMANCE_TEMPLATE)
    parser.add_argument("--connector-env-file", type=Path, default=connector_live.DEFAULT_ENV_FILE)
    parser.add_argument("--connector-env-template", type=Path, default=DEFAULT_CONNECTOR_ENV_TEMPLATE)
    parser.add_argument("--live-preflight-plan", type=Path, default=connector_live.DEFAULT_PREFLIGHT_TEMPLATE)
    parser.add_argument("--write-missing-templates", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_target_bootstrap(
        workbench=args.workbench,
        manifest=args.manifest,
        profiles_root=args.profiles_root,
        runtime_config=args.runtime_config,
        launch_agent=None if args.no_launch_agent_check else args.launch_agent,
        discord_env_file=args.discord_env_file,
        discord_env_template=args.discord_env_template,
        client_ids_template=args.client_ids_template,
        connector_config=args.connector_config,
        performance_snapshot=args.performance_snapshot,
        connector_env_file=args.connector_env_file,
        connector_env_template=args.connector_env_template,
        live_preflight_plan=args.live_preflight_plan,
        write_missing_templates=bool(args.write_missing_templates),
        overwrite=bool(args.overwrite),
        write_report=bool(args.write_report),
        date=str(args.date),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe target-bootstrap claim yet.')}")
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        print(f"target_input_status={data.get('target_input_status', '')}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
