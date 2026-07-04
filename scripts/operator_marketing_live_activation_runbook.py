#!/usr/bin/env python3
"""Build the archived no-secret 15-visible-bot activation runbook.

This is a legacy diagnostic path for the old visible sidecar team. Single-
Gateway-Bot V1 uses operator_marketing_live_target_runner.py and
operator_marketing_live_acceptance_pack.py instead. This runbook aggregates the
existing fail-closed legacy gates, writes an operator-facing Workbench workflow
artifact when requested, and never reads env/auth files, never starts Discord
clients, never calls Codex, never performs HTTP, and never mutates external
systems.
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
    import hermes_discord_agent_members as members
    import operator_marketing_live_acceptance_pack as acceptance
    import operator_marketing_live_target_command as target_command
    import operator_marketing_team_readiness as team_readiness
    import operator_marketing_team_visible_agents as visible_agents
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_live_activation_runbook in tests
    from scripts import operator_marketing_connector_live_preflight as connector_live  # type: ignore
    from scripts import operator_marketing_connector_readiness as connector_readiness  # type: ignore
    from scripts import hermes_discord_agent_members as members  # type: ignore
    from scripts import operator_marketing_live_acceptance_pack as acceptance  # type: ignore
    from scripts import operator_marketing_live_target_command as target_command  # type: ignore
    from scripts import operator_marketing_team_readiness as team_readiness  # type: ignore
    from scripts import operator_marketing_team_visible_agents as visible_agents  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_EVIDENCE_BUNDLE = (
    Path(__file__).resolve().parents[1]
    / "runtime"
    / "state"
    / "hermes-marketing-live-evidence"
    / "marketing-live-evidence-bundle.json"
)
DEFAULT_DATE = dt.date.today().isoformat()
STATUS_ORDER = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
COMPLETE_TEAM_BLOCKED_GATES = [
    "activation_runbook",
    "target_input_readiness",
    "discord_token_env_readiness",
    "visible_sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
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
        blocked_gates.remove("activation_runbook")
    safe_claim = (
        "Legacy activation runbook sequence is internally consistent; this is not the Single-Gateway-Bot V1 acceptance path."
        if normalized == "PASS"
        else "No safe activation-runbook claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim Single-Gateway-Bot V1 PASS or a complete visible sidecar team from legacy activation-runbook status alone.",
        "execution_scope": "no_secret_activation_runbook_builder",
        "status_pass_meaning": (
            "PASS means the no-secret activation runbook builder produced an internally consistent ordered workflow. "
            "It does not itself read env/auth files, start Discord clients, call Codex, perform HTTP, import signed target evidence, "
            "run the final live acceptance pack in the target environment, mutate external systems, or grant operator approval."
        ),
        "blocked_gates": blocked_gates,
    }


def _attach_claim_boundary(payload: dict[str, Any]) -> None:
    boundary = _claim_boundary(str(payload.get("status") or "REVISE").upper())
    payload["claim_boundary"] = boundary
    data = payload.get("data")
    if isinstance(data, dict):
        data["claim_boundary"] = boundary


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


def _check(payload: dict[str, Any], name: str) -> dict[str, Any] | None:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    for check in checks:
        if isinstance(check, dict) and check.get("name") == name:
            return check
    return None


def _gate(payload: dict[str, Any], name: str) -> dict[str, Any] | None:
    gates = payload.get("hard_gates") if isinstance(payload.get("hard_gates"), list) else []
    for gate in gates:
        if isinstance(gate, dict) and gate.get("name") == name:
            return gate
    return None


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = str(value or "").strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _command_or(default: str, values: list[Any]) -> str:
    for value in values:
        cleaned = str(value or "").strip()
        if cleaned.startswith("python3 "):
            return cleaned
    return default


def _q(value: Any) -> str:
    return shlex.quote(str(value))


def _activation_runbook_rerun_command(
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
    date: str,
) -> str:
    parts = [
        "python3",
        "scripts/operator_marketing_live_activation_runbook.py",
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
        ("--evidence-bundle", evidence_bundle),
    ):
        if path is not None:
            parts.extend([option, str(path.expanduser())])
    parts.extend(["--date", date, "--write-runbook", "--overwrite", "--json"])
    return " ".join(_q(part) for part in parts)


def _sync_operator_actions(payload: dict[str, Any], *, fallback_command: str) -> None:
    if _status(payload) == "PASS":
        return
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    cleaned = _unique([str(item) for item in next_actions])
    payload["next_actions"] = cleaned if cleaned else [fallback_command]


def _check_status(payload: dict[str, Any], name: str, *, default: str = "BLOCKED") -> str:
    check = _check(payload, name)
    if not check:
        return default
    return str(check.get("status") or default).upper()


def _connector_preflight_plan_status(payload: dict[str, Any]) -> str:
    required_names = (
        "live_preflight.plan",
        "live_preflight.required_connectors",
        "live_preflight.live_mutations",
        "live_preflight.configured",
        "live_preflight.modes",
        "live_preflight.owner_agents",
        "live_preflight.token_env",
        "live_preflight.human_approval",
        "live_preflight.read_checks",
    )
    statuses = [_check_status(payload, name) for name in required_names]
    if "REVISE" in statuses:
        return "REVISE"
    if "BLOCKED" in statuses:
        return "BLOCKED"
    return "PASS"


def _route_preflight_payload(*, manifest: Path, profiles_root: Path) -> dict[str, Any]:
    report = members.Report()
    try:
        manifest_payload, agents = members.load_agents(manifest)
        scoped = members.scoped_agents(agents, tuple(team_readiness.REQUIRED_MARKETING_AGENT_IDS), report)
        members.validate_manifest(
            manifest_payload,
            scoped,
            report,
            require_client_ids=True,
            require_tokens=False,
            env={},
            invite_next_action=False,
        )
        members.check_routing_contract(
            report,
            scoped,
            profiles_root=profiles_root,
            gateway_bot_user_id="",
        )
    except Exception as exc:
        report.add("REVISE", "routing.exception", f"route-preflight could not be evaluated: {exc}")
    payload = report.as_dict(env_file_read=False, env_file_metadata_inspected=False)
    payload.setdefault("data", {})["selected_agent_ids"] = list(team_readiness.REQUIRED_MARKETING_AGENT_IDS)
    return payload


def _phase(
    *,
    phase_id: str,
    title: str,
    status: str,
    evidence: str,
    command: str,
    operator_input: str = "",
) -> dict[str, str]:
    return {
        "id": phase_id,
        "title": title,
        "status": status,
        "evidence": evidence,
        "command": command,
        "operator_input": operator_input,
    }


def _phase_from_gate(
    acceptance_payload: dict[str, Any],
    gate_name: str,
    *,
    phase_id: str,
    title: str,
    fallback_command: str,
    operator_input: str = "",
) -> dict[str, str]:
    gate = _gate(acceptance_payload, gate_name) or {}
    return _phase(
        phase_id=phase_id,
        title=title,
        status=str(gate.get("status") or "BLOCKED"),
        evidence=str(gate.get("evidence") or "No gate evidence found"),
        command=str(gate.get("next_command") or fallback_command),
        operator_input=operator_input,
    )


def _check_by_name(payload: dict[str, Any], name: str) -> dict[str, Any] | None:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    for check in checks:
        if isinstance(check, dict) and str(check.get("name") or "") == name:
            return check
    return None


def _token_env_readiness_report_status(workbench: Path, *, date: str) -> tuple[str, str]:
    report_path = workbench / "ops" / "reports" / f"{date}-marketing-discord-token-env-readiness-pass.md"
    if not report_path.is_file():
        return "BLOCKED", f"Redacted token-env readiness PASS report is missing: {_rel(report_path, workbench)}"
    errors = validator.validate_markdown_file(report_path, workbench, template=False)
    if errors:
        return "REVISE", "Redacted token-env readiness report is invalid: " + "; ".join(errors[:4])
    text = report_path.read_text(encoding="utf-8", errors="replace")
    required_markers = (
        "Token env readiness status: `PASS`",
        "Token values were not printed",
        "Discord clients, Discord HTTP, Codex, connector auth, browser/session reads, and live mutations were not executed.",
    )
    missing = [marker for marker in required_markers if marker not in text]
    if missing:
        return "REVISE", "Redacted token-env readiness report is missing required marker(s)"
    return "PASS", f"Redacted token-env readiness PASS report validated at {_rel(report_path, workbench)}"


def _activation_phases(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    date: str = DEFAULT_DATE,
    acceptance_payload: dict[str, Any],
    visible_payload: dict[str, Any],
    route_preflight_payload: dict[str, Any],
    connector_payload: dict[str, Any],
    live_preflight_payload: dict[str, Any],
    evidence_bundle: Path | None = None,
) -> list[dict[str, str]]:
    draft_gate = _gate(acceptance_payload, "draft_scaffold") or {}
    local_gate = _gate(acceptance_payload, "local_agentic_loop") or {}
    local_status = _worst([str(draft_gate.get("status") or "REVISE"), str(local_gate.get("status") or "REVISE")])
    local_evidence = (
        f"draft_scaffold={draft_gate.get('status')}; "
        f"local_agentic_loop={local_gate.get('status')}"
    )
    live_plan = str(live_preflight_payload.get("data", {}).get("preflight_plan") or connector_live.DEFAULT_PREFLIGHT_TEMPLATE)
    live_plan_command = (
        f"python3 scripts/operator_marketing_connector_live_preflight.py --preflight-plan {_q(live_plan)} --json"
        if live_plan
        else "python3 scripts/operator_marketing_connector_live_preflight.py --write-default-template --json"
    )
    visible_next = visible_payload.get("data", {}).get("next_commands") if isinstance(visible_payload.get("data"), dict) else []
    live_preflight_next = (
        live_preflight_payload.get("next_actions")
        if isinstance(live_preflight_payload.get("next_actions"), list)
        else []
    )
    component_status = acceptance_payload.get("component_status") if isinstance(acceptance_payload.get("component_status"), dict) else {}
    bundle_status = str(component_status.get("live_evidence_bundle") or "not_supplied").upper()
    if bundle_status == "PASS":
        evidence_phase_status = "PASS"
    elif bundle_status == "REVISE":
        evidence_phase_status = "REVISE"
    else:
        evidence_phase_status = "BLOCKED"
    bundle_path = evidence_bundle or DEFAULT_EVIDENCE_BUNDLE
    guarded_target_command = target_command.guarded_target_runner_command(workbench=workbench)
    token_env_report_status, token_env_report_evidence = _token_env_readiness_report_status(workbench, date=date)
    sidecar_gate_pass = (_gate(acceptance_payload, "visible_sidecar_readiness") or {}).get("status") == "PASS"
    token_env_phase_status = "PASS" if sidecar_gate_pass else token_env_report_status
    token_env_phase_evidence = (
        "Sidecar-readiness evidence passed, which proves every selected token env was present before Discord authentication."
        if sidecar_gate_pass
        else token_env_report_evidence
    )
    token_env_scope_args = " ".join(f"--agent-id {agent_id}" for agent_id in team_readiness.REQUIRED_MARKETING_AGENT_IDS)
    token_env_command = (
        "python3 scripts/operator_marketing_discord_token_env_readiness.py "
        f"--env-file {_q(visible_agents.DEFAULT_ENV_FILE)} "
        f"--expected-env-file {_q(visible_agents.DEFAULT_ENV_FILE)} "
        f"{token_env_scope_args} --enable-live --write-report --overwrite --json"
    )
    visible_client_check = _check_by_name(visible_payload, "marketing_agents.client_ids")
    visible_client_gate = _gate(acceptance_payload, "visible_discord_client_ids") or {}
    visible_client_status = str(
        (visible_client_check or {}).get("status")
        or visible_client_gate.get("status")
        or "BLOCKED"
    )
    visible_client_evidence = str(
        (visible_client_check or {}).get("message")
        or visible_client_gate.get("evidence")
        or "No visible client-ID check evidence found"
    )

    return [
        _phase(
            phase_id="baseline_local_readiness",
            title="Baseline local draft and agentic loop readiness",
            status=local_status,
            evidence=local_evidence,
            command="python3 scripts/operator_marketing_team_readiness.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --json",
        ),
        _phase(
            phase_id="visible_discord_identity",
            title="Create and apply Discord application client IDs",
            status=visible_client_status,
            evidence=visible_client_evidence,
            command="python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json",
            operator_input="Real Discord application client IDs for the 15 marketing agents.",
        ),
        _phase(
            phase_id="visible_route_preflight",
            title="Verify visible mention routing without token login",
            status=_status(route_preflight_payload),
            evidence="route-preflight evaluated no-secret visible mention routing, profile contracts, installed skills, and synthetic guards.",
            command=str(visible_next[1]) if isinstance(visible_next, list) and len(visible_next) > 1 else "python3 scripts/hermes_discord_agent_members.py route-preflight --agent-id marketing-team --json",
            operator_input="Filled visible-agent client IDs in the manifest.",
        ),
        _phase(
            phase_id="discord_token_env_readiness",
            title="Validate dedicated Discord token env file locally with redacted output",
            status=token_env_phase_status,
            evidence=token_env_phase_evidence,
            command=token_env_command,
            operator_input="Private chmod 600 Discord token env file; token values remain local and redacted.",
        ),
        _phase_from_gate(
            acceptance_payload,
            "visible_sidecar_readiness",
            phase_id="sidecar_token_readiness",
            title="Authenticate dedicated visible bot tokens and guild presence",
            fallback_command=guarded_target_command,
            operator_input="Private chmod 600 Discord token env file, never committed and never pasted into chat.",
        ),
        _phase_from_gate(
            acceptance_payload,
            "non_simulated_codex_gateway_smoke",
            phase_id="non_simulated_worker_smoke",
            title="Run a non-simulated Discord/Codex/Gateway marketing smoke",
            fallback_command=guarded_target_command,
            operator_input="Explicit operator approval for live Discord worker smoke.",
        ),
        _phase(
            phase_id="connector_feedback_contract",
            title="Fill no-secret connector metadata and redacted performance snapshot",
            status=_status(connector_payload),
            evidence="Connector readiness metadata and redacted performance snapshot were evaluated.",
            command="python3 scripts/operator_marketing_connector_readiness.py --json",
            operator_input="No-secret connector metadata and redacted aggregate channel metrics.",
        ),
        _phase(
            phase_id="connector_preflight_plan",
            title="Create or validate read-only connector live-preflight plan",
            status=_connector_preflight_plan_status(live_preflight_payload),
            evidence=f"Live preflight plan path: {live_plan}",
            command=_command_or(
                live_plan_command,
                live_preflight_next,
            ),
            operator_input="Official read-only endpoints, no secrets in JSON.",
        ),
        _phase_from_gate(
            acceptance_payload,
            "connector_read_only_live_preflight",
            phase_id="read_only_connector_preflight",
            title="Run approved read-only connector live preflight",
            fallback_command=guarded_target_command,
            operator_input="Private chmod 600 connector token env file and explicit --enable-live.",
        ),
        _phase(
            phase_id="live_evidence_bundle_import",
            title="Import saved redacted target evidence",
            status=evidence_phase_status,
            evidence=f"Evidence bundle path: {bundle_path}",
            command=(
                str(target_command.DEFAULT_TARGET_RUNNER_PYTHON)
                + " scripts/operator_marketing_live_evidence_bundle.py "
                "--evidence-public-key config/hermes/marketing-live-evidence-ed25519-public.pem "
                "--require-signature "
                "--bundle-output runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json "
                "--write-report --overwrite --json"
            ),
            operator_input="Saved JSON outputs from sidecar-readiness, live Codex smoke, read-only connector preflight, and input doctor.",
        ),
        _phase(
            phase_id="final_acceptance_claim",
            title="Regenerate final complete-team acceptance pack",
            status=_status(acceptance_payload),
            evidence="Final claim is allowed only if the acceptance pack returns PASS.",
            command=(
                str(target_command.DEFAULT_TARGET_RUNNER_PYTHON)
                + " scripts/operator_marketing_live_acceptance_pack.py "
                "--workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench "
                "--evidence-bundle runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json "
                "--evidence-public-key config/hermes/marketing-live-evidence-ed25519-public.pem "
                "--write-report --overwrite --json"
            ),
            operator_input="All previous phases PASS.",
        ),
    ]


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: marketing-team-workflow",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, live-activation, workflow]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _phase_lines(phases: list[dict[str, str]]) -> str:
    return "\n".join(
        f"- `{phase['status']}` `{phase['id']}`: {phase['title']}. Command: `{phase['command']}`"
        for phase in phases
    )


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    phases = payload.get("activation_phases") if isinstance(payload.get("activation_phases"), list) else []
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    agents = ", ".join(team_readiness.REQUIRED_MARKETING_AGENT_IDS)
    return (
        _frontmatter(date)
        + "# Marketing Live Activation Runbook\n\n"
        + "## Summary\n\n"
        + f"Activation status: `{payload.get('status')}`. "
        + f"Complete agentic marketing team: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`. "
        + "This workflow is the no-secret target-environment sequence for turning the local draft-only marketing team into a proven visible/live team.\n\n"
        + "## Operating Principles\n\n"
        + "- No env/auth/token files are read by this runbook builder.\n"
        + "- Live Discord, Codex, connector HTTP, publish, schedule, send, export, ads, CRM, support, and customer-data mutations stay held until an explicit target command is run by the operator.\n"
        + "- A complete-team claim is forbidden until the final acceptance pack returns `PASS`.\n\n"
        + "## Team Roles\n\n"
        + f"Marketing agents covered: {agents}.\n\n"
        + "## Workflow Phases\n\n"
        + (_phase_lines([phase for phase in phases if isinstance(phase, dict)]) or "- No activation phases were generated.")
        + "\n\n"
        + "## Artifact Contract\n\n"
        + "- Workbench artifacts stay in `/Users/slavkoklincov/Code/HermesOperatorWorkbench`.\n"
        + "- Activation evidence is captured as Workbench Markdown, not as secrets or raw customer data.\n"
        + "- Connector and Discord credential files live only in private `secrets/hermes/*.env` paths with `chmod 600`.\n\n"
        + "## Source Discipline\n\n"
        + "- Local campaign runs must keep URL sources and Agentic Provenance before live acceptance can pass.\n"
        + "- Read-only connector metrics must be redacted aggregate snapshots, not raw customer exports.\n\n"
        + "## Approval Gates\n\n"
        + "- Visible Discord identity, sidecar-readiness, non-simulated worker smoke, connector feedback, read-only connector preflight, and final acceptance must all be `PASS`.\n"
        + "- Live mutations remain out of scope for V1 even when read-only checks pass.\n\n"
        + "## Escalation Rules\n\n"
        + "- `REVISE` means local source/config/report shape is wrong and must be fixed before target execution.\n"
        + "- `BLOCKED` means a target-only input or approval is missing; run the phase command after supplying that input.\n"
        + "- Any command that prints, stores, or commits token values invalidates the evidence.\n\n"
        + "## Open Questions\n\n"
        + "- Which real Discord applications and dedicated bot tokens should represent the 15 marketing roles?\n"
        + "- Which official read-only connector endpoints and redacted performance metrics are approved for the feedback loop?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in next_actions[:12]) if next_actions else "- No follow-up commands were produced.")
        + "\n"
    )


def build_activation_runbook(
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
    write_runbook: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        payload = {"status": "REVISE", "errors": ["date must be YYYY-MM-DD"], "secret_policy": _secret_policy()}
        _attach_claim_boundary(payload)
        return payload

    visible_payload = visible_agents.build_visible_marketing_report(
        manifest_path=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        env_file=None,
        launch_agent=launch_agent.expanduser() if launch_agent else None,
    )
    route_preflight_payload = _route_preflight_payload(
        manifest=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
    )
    connector_payload = connector_readiness.build_connector_readiness(
        connector_config=connector_config.expanduser() if connector_config else None,
        performance_snapshot=performance_snapshot.expanduser() if performance_snapshot else None,
        use_default_inputs=connector_config is None and performance_snapshot is None,
    )
    plan = live_preflight_plan
    if plan is None and connector_live.DEFAULT_PREFLIGHT_TEMPLATE.is_file():
        plan = connector_live.DEFAULT_PREFLIGHT_TEMPLATE
    live_preflight_payload = connector_live.build_connector_live_preflight(
        preflight_plan=plan.expanduser() if plan else None,
        enable_live=False,
    )
    acceptance_payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        runtime_config=runtime_config.expanduser(),
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        connector_config=connector_config.expanduser() if connector_config else None,
        performance_snapshot=performance_snapshot.expanduser() if performance_snapshot else None,
        live_preflight_plan=plan.expanduser() if plan else None,
        evidence_bundle=evidence_bundle.expanduser() if evidence_bundle else None,
        date=date,
        write_report=False,
    )
    phases = _activation_phases(
        workbench=workbench,
        date=date,
        acceptance_payload=acceptance_payload,
        visible_payload=visible_payload,
        route_preflight_payload=route_preflight_payload,
        connector_payload=connector_payload,
        live_preflight_payload=live_preflight_payload,
        evidence_bundle=evidence_bundle.expanduser() if evidence_bundle else None,
    )
    status = _worst([phase["status"] for phase in phases] + [_status(acceptance_payload)])
    next_actions = _unique(
        [
            phase["command"]
            for phase in phases
            if phase["status"] != "PASS"
        ]
        + [str(item) for item in acceptance_payload.get("next_actions", [])]
    )
    fallback_command = _activation_runbook_rerun_command(
        workbench=workbench,
        manifest=manifest,
        profiles_root=profiles_root,
        runtime_config=runtime_config,
        launch_agent=launch_agent,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=live_preflight_plan,
        evidence_bundle=evidence_bundle,
        date=date,
    )
    payload: dict[str, Any] = {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "activation_phases": phases,
        "component_status": {
            "acceptance_pack": _status(acceptance_payload),
            "visible_agents": _status(visible_payload),
            "route_preflight": _status(route_preflight_payload),
            "connector_readiness": _status(connector_payload),
            "connector_live_preflight": _status(live_preflight_payload),
        },
        "data": {
            "phase_count": len(phases),
            "blocked_phase_ids": [phase["id"] for phase in phases if phase["status"] == "BLOCKED"],
            "revise_phase_ids": [phase["id"] for phase in phases if phase["status"] == "REVISE"],
            "live_preflight_plan": str(plan) if plan else str(connector_live.DEFAULT_PREFLIGHT_TEMPLATE),
            "route_preflight_check_count": len(route_preflight_payload.get("checks", []))
            if isinstance(route_preflight_payload.get("checks"), list)
            else 0,
        },
        "next_actions": next_actions,
        "secret_policy": _secret_policy(),
    }
    _attach_claim_boundary(payload)
    written_runbook_path: Path | None = None
    if write_runbook:
        path = workbench / "ops" / "workflows" / f"{date}-marketing-live-activation-runbook.md"
        if path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"runbook already exists: {_rel(path, workbench)}")
            _attach_claim_boundary(payload)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
            payload["runbook"] = {"relative_path": _rel(path, workbench), "path": str(path)}
            written_runbook_path = path
            errors = validator.validate_markdown_file(path, workbench, template=False)
            if errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(errors)
                _attach_claim_boundary(payload)
    _sync_operator_actions(payload, fallback_command=fallback_command)
    _attach_claim_boundary(payload)
    if written_runbook_path is not None:
        written_runbook_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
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
    parser.add_argument("--write-runbook", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_activation_runbook(
        workbench=Path(args.workbench),
        manifest=args.manifest,
        profiles_root=args.profiles_root,
        runtime_config=args.runtime_config,
        launch_agent=None if args.no_launch_agent_check else args.launch_agent,
        connector_config=args.connector_config,
        performance_snapshot=args.performance_snapshot,
        live_preflight_plan=args.live_preflight_plan,
        evidence_bundle=args.evidence_bundle,
        write_runbook=bool(args.write_runbook),
        date=str(args.date),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe activation-runbook claim yet.')}")
        for phase in payload.get("activation_phases", []):
            print(f"{phase['status']} {phase['id']}: {phase['title']}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
