#!/usr/bin/env python3
"""Import redacted target evidence for the live marketing-team claim.

This command never runs Discord, Codex, connector HTTP, or auth flows. It reads
saved JSON output from the target-only validation commands, rejects secret-like
or raw-response evidence, and produces a no-secret Workbench ops report. A PASS
means the supplied target evidence is internally consistent; it is not a live
runner by itself.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shlex
from pathlib import Path
from typing import Any

try:
    from . import operator_marketing_path_safety as path_safety
    from . import operator_marketing_live_evidence_signature as evidence_signature
    from . import operator_marketing_live_target_command as target_command
    from . import operator_marketing_connector_readiness as connector_readiness
    from . import operator_marketing_team_readiness as team_readiness
    from . import operator_workbench_validate as validator
except ImportError:  # CLI execution via python scripts/<tool>.py
    import operator_marketing_path_safety as path_safety  # type: ignore
    import operator_marketing_live_evidence_signature as evidence_signature  # type: ignore
    import operator_marketing_live_target_command as target_command  # type: ignore
    import operator_marketing_connector_readiness as connector_readiness  # type: ignore
    import operator_marketing_team_readiness as team_readiness  # type: ignore
    import operator_workbench_validate as validator  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_EVIDENCE_DIR = PROJECT_HOME / "runtime" / "state" / "hermes-marketing-live-evidence"
DEFAULT_EVIDENCE_PUBLIC_KEY = PROJECT_HOME / "config" / "hermes" / "marketing-live-evidence-ed25519-public.pem"
DEFAULT_DATE = dt.date.today().isoformat()
STATUS_ORDER = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
COMPLETE_TEAM_BLOCKED_GATES = [
    "final_live_acceptance_pack",
]
DISCORD_TOKEN_RE = re.compile(
    r"(?:mfa\.[A-Za-z0-9_-]{20,}|[MN][A-Za-z0-9_-]{23}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,})"
)
GENERIC_SECRET_RE = re.compile(
    r"(?:"
    r"sk-[A-Za-z0-9_-]{16,}|"
    r"ghp_[A-Za-z0-9_]{20,}|"
    r"xox[baprs]-[A-Za-z0-9-]{20,}|"
    r"BEGIN [A-Z ]*PRIVATE KEY"
    r")",
    re.IGNORECASE,
)
DISCORD_ID_RE = re.compile(r"^\d{15,25}$")
FORBIDDEN_NONEMPTY_KEYS = {
    "api_key",
    "access_token",
    "auth_json",
    "authorization",
    "body",
    "bot_token",
    "customer_data",
    "headers",
    "raw_body",
    "raw_customer",
    "raw_customer_data",
    "raw_response",
    "refresh_token",
    "request_body",
    "response_body",
    "secret",
    "token",
}
ALLOWED_TOKEN_METADATA_KEYS = {"token_env", "missing_token_env", "token_env_present", "token_printed"}
REQUIRED_EVIDENCE = {
    "single_gateway_roundtrip": "single-gateway-roundtrip.json",
    "sidecar_readiness": "sidecar-readiness.json",
    "visible_dispatch_bridge": "visible-dispatch-bridge.json",
    "live_codex_smoke": "live-codex-smoke.json",
    "connector_live_preflight": "connector-live-preflight.json",
    "input_doctor": "input-doctor.json",
}
V1_REQUIRED_EVIDENCE = ("single_gateway_roundtrip",)
REQUIRED_LIVE_CODEX_LOOP_TYPES = {
    "marketing-team-iteration",
    "marketing-approval-pack",
    "ops-report",
}
EVIDENCE_SESSION_RE = re.compile(r"^[A-Za-z0-9_.:-]{8,128}$")
COMMAND_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
DEFAULT_MAX_EVIDENCE_AGE_HOURS = 24.0
EXPECTED_EVIDENCE_SOURCE = "operator_marketing_live_target_runner"
EXPECTED_EVIDENCE_STEPS = {
    "single_gateway_roundtrip": "single_gateway_roundtrip",
    "sidecar_readiness": "sidecar_readiness",
    "visible_dispatch_bridge": "visible_dispatch_bridge",
    "live_codex_smoke": "live_codex_smoke",
    "connector_live_preflight": "connector_live_preflight",
    "input_doctor": "input_doctor",
}
EXPECTED_COMMAND_SCRIPTS = {
    "single_gateway_roundtrip": "scripts/discord_codex_single_gateway_smoke.py",
    "sidecar_readiness": "scripts/hermes_discord_agent_members.py",
    "visible_dispatch_bridge": "scripts/operator_marketing_visible_dispatch_smoke.py",
    "live_codex_smoke": "scripts/operator_marketing_team_live_codex_smoke.py",
    "connector_live_preflight": "scripts/operator_marketing_connector_live_preflight.py",
    "input_doctor": "scripts/operator_marketing_live_input_doctor.py",
}
EXPECTED_INPUT_DOCTOR_TARGET_INPUTS = {
    "discord_client_ids": {
        "gate_kind": "no_secret_input",
        "operator_supplied": True,
        "local_only": True,
        "target_only": False,
        "sensitive": False,
    },
    "discord_private_env_metadata": {
        "gate_kind": "private_metadata",
        "operator_supplied": True,
        "local_only": True,
        "target_only": False,
        "sensitive": True,
    },
    "connector_metadata": {
        "gate_kind": "no_secret_input",
        "operator_supplied": True,
        "local_only": True,
        "target_only": False,
        "sensitive": False,
    },
    "redacted_performance_snapshot": {
        "gate_kind": "no_secret_input",
        "operator_supplied": True,
        "local_only": True,
        "target_only": False,
        "sensitive": False,
    },
    "connector_feedback_contract": {
        "gate_kind": "local_contract",
        "operator_supplied": False,
        "local_only": True,
        "target_only": False,
        "sensitive": False,
    },
    "read_only_preflight_plan": {
        "gate_kind": "no_secret_input",
        "operator_supplied": True,
        "local_only": True,
        "target_only": False,
        "sensitive": False,
    },
    "connector_private_env_metadata": {
        "gate_kind": "private_metadata",
        "operator_supplied": True,
        "local_only": True,
        "target_only": False,
        "sensitive": True,
    },
}
DIRECT_DIAGNOSTIC_SUBCOMMANDS = {
    "single_gateway_roundtrip": (
        "python3 scripts/discord_codex_single_gateway_smoke.py "
        "--sender safari --json"
    ),
    "input_doctor": "python3 scripts/operator_marketing_live_input_doctor.py --json",
    "sidecar_readiness": (
        "python3 scripts/hermes_discord_agent_members.py sidecar-readiness "
        "--env-file secrets/hermes/discord-agent-members.env "
        "--agent-id marketing-team --agent-id marketing-strategy "
        "--agent-id audience-research --agent-id campaign-planner "
        "--agent-id copywriter --agent-id social-distribution "
        "--agent-id podcast-producer --agent-id newsletter-editor "
        "--agent-id growth-analytics --agent-id customer-insights "
        "--agent-id seo-content --agent-id ads-planner "
        "--agent-id email-lifecycle --agent-id community-pr "
        "--agent-id revops-automation --json"
    ),
    "visible_dispatch_bridge": (
        "python3 scripts/operator_marketing_visible_dispatch_smoke.py "
        "--manifest config/hermes-discord-agent-members.json "
        "--profiles-root runtime/hermes/profiles "
        "--hermes-executable runtime/hermes/hermes-agent/hermes "
        "--gateway-bot-user-id 1517999999999999998 --json"
    ),
    "live_codex_smoke": "python3 scripts/operator_marketing_team_live_codex_smoke.py --enable-live --require-loop --json",
    "connector_live_preflight": (
        "python3 scripts/operator_marketing_connector_live_preflight.py "
        "--preflight-plan runtime/state/hermes-marketing-connectors/marketing-live-preflight.json "
        "--env-file secrets/hermes/marketing-connectors.env --enable-live --json"
    ),
}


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
    safe_claim = (
        "Saved redacted Single-Gateway-Bot V1 target evidence is internally consistent; final live acceptance is still required."
        if normalized == "PASS"
        else ""
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim Single-Gateway-Bot V1 completion from saved evidence-bundle status alone.",
        "execution_scope": "saved_redacted_target_evidence_bundle",
        "status_pass_meaning": (
            "PASS means saved redacted Single-Gateway-Bot V1 target JSON evidence is internally consistent for the bundle import. "
            "It does not execute the live target runner, pass the final live acceptance pack, publish, schedule, send, "
            "export, or mutate external systems."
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


def _command_sha256(command: list[str]) -> str:
    encoded = json.dumps(command, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _safe_command(command: list[str]) -> str:
    return " ".join(shlex.quote(str(part)) for part in command)


def _acceptance_pack_command(
    *,
    workbench: Path,
    bundle_output: Path,
    evidence_public_key: Path | None,
    expected_signing_key_id: str | None,
) -> str:
    command = [
        str(target_command.DEFAULT_TARGET_RUNNER_PYTHON),
        "scripts/operator_marketing_live_acceptance_pack.py",
        "--workbench",
        str(workbench.expanduser()),
        "--evidence-bundle",
        str(bundle_output),
        "--evidence-public-key",
        str(evidence_public_key.expanduser() if evidence_public_key else DEFAULT_EVIDENCE_PUBLIC_KEY),
    ]
    if expected_signing_key_id:
        command.extend(["--expected-signing-key-id", expected_signing_key_id])
    command.extend(["--write-report", "--overwrite", "--json"])
    return _safe_command(command)


def _evidence_next_actions(
    *,
    status: str,
    workbench: Path,
    bundle_output: Path,
    evidence_public_key: Path | None,
    expected_signing_key_id: str | None,
) -> list[str]:
    if status == "PASS":
        return [
            _acceptance_pack_command(
                workbench=workbench,
                bundle_output=bundle_output,
                evidence_public_key=evidence_public_key,
                expected_signing_key_id=expected_signing_key_id,
            )
        ]
    return [
        target_command.guarded_target_runner_command(
            workbench=workbench,
            bundle_output=bundle_output,
            evidence_public_key=evidence_public_key.expanduser() if evidence_public_key else target_command.DEFAULT_EVIDENCE_PUBLIC_KEY,
        )
    ]


def _sync_operator_state(
    payload: dict[str, Any],
    *,
    workbench: Path,
    bundle_output: Path,
    evidence_public_key: Path | None,
    expected_signing_key_id: str | None,
) -> None:
    status = _status(payload)
    payload["next_actions"] = _evidence_next_actions(
        status=status,
        workbench=workbench,
        bundle_output=bundle_output,
        evidence_public_key=evidence_public_key,
        expected_signing_key_id=expected_signing_key_id,
    )
    claim_boundary = payload.get("claim_boundary")
    if isinstance(claim_boundary, dict):
        payload["claim_boundary"] = _claim_boundary(status)


def _command_script_index(command: list[str], script: str) -> int | None:
    suffix = "/" + script
    for index, part in enumerate(command):
        normalized = part.replace("\\", "/")
        if normalized == script or normalized.endswith(suffix):
            return index
    return None


def _flag_values(command: list[str], flag: str) -> list[str]:
    return [command[index + 1] for index, part in enumerate(command[:-1]) if part == flag]


def _first_flag_value(command: list[str], flag: str) -> str:
    values = _flag_values(command, flag)
    return values[0] if values else ""


def _command_argv(payload: dict[str, Any] | None) -> list[str]:
    if not isinstance(payload, dict):
        return []
    raw = payload.get("evidence_command_argv")
    if not isinstance(raw, list) or not all(isinstance(item, str) and item.strip() for item in raw):
        return []
    return list(raw)


def _normalize_path_text(value: str) -> str:
    return str(Path(value).expanduser()) if value else ""


def _validate_target_command_context(
    present: dict[str, dict[str, Any]],
    checks: list[dict[str, str]],
    *,
    workbench: Path,
) -> dict[str, Any]:
    commands = {label: _command_argv(payload) for label, payload in present.items()}
    if set(commands) == {"single_gateway_roundtrip"}:
        command = commands["single_gateway_roundtrip"]
        context = {
            "workbench": _normalize_path_text(_first_flag_value(command, "--workbench")),
            "guild_id": str(_first_flag_value(command, "--guild-id") or "").strip(),
            "channel_id": str(_first_flag_value(command, "--channel-id") or "").strip(),
            "sender": str(_first_flag_value(command, "--sender") or "safari").strip(),
        }
        problems: list[str] = []
        if context["workbench"] != _normalize_path_text(str(workbench)):
            problems.append("single_gateway_roundtrip --workbench does not match bundle workbench")
        if context["guild_id"] and not DISCORD_ID_RE.match(context["guild_id"]):
            problems.append("single_gateway_roundtrip --guild-id is malformed")
        if context["channel_id"] and not DISCORD_ID_RE.match(context["channel_id"]):
            problems.append("single_gateway_roundtrip --channel-id is malformed")
        if context["sender"] not in {"safari", "discord-app"}:
            problems.append("single_gateway_roundtrip --sender is not approved")
        if problems:
            _add(checks, "REVISE", "evidence.target_context", "; ".join(problems))
            return {"status": "REVISE", "message": "; ".join(problems), "context": context}
        _add(checks, "PASS", "evidence.target_context", "Single-gateway evidence is bound to the acceptance Workbench and Discord UI sender")
        return {
            "status": "PASS",
            "message": "Single-gateway target context is valid",
            "context": context,
        }

    legacy_expected = sorted(set(EXPECTED_EVIDENCE_STEPS) - {"single_gateway_roundtrip"})
    if not all(commands.get(label) for label in legacy_expected):
        missing = sorted(label for label in legacy_expected if not commands.get(label))
        message = "target command context cannot be correlated until every command is present"
        if missing:
            message += ": " + ", ".join(missing)
        _add(checks, "BLOCKED", "evidence.target_context", message)
        return {"status": "BLOCKED", "message": message}

    doctor = commands["input_doctor"]
    sidecar = commands["sidecar_readiness"]
    visible_dispatch = commands["visible_dispatch_bridge"]
    connector = commands["connector_live_preflight"]

    context = {
        "workbench": _normalize_path_text(_first_flag_value(doctor, "--workbench")),
        "manifest": _normalize_path_text(_first_flag_value(doctor, "--manifest")),
        "profiles_root": _normalize_path_text(_first_flag_value(doctor, "--profiles-root")),
        "runtime_config": _normalize_path_text(_first_flag_value(doctor, "--runtime-config")),
        "launch_agent": _normalize_path_text(_first_flag_value(doctor, "--launch-agent")),
        "discord_env_file": _normalize_path_text(_first_flag_value(doctor, "--discord-env-file")),
        "connector_env_file": _normalize_path_text(_first_flag_value(doctor, "--connector-env-file")),
        "live_preflight_plan": _normalize_path_text(_first_flag_value(doctor, "--live-preflight-plan")),
    }
    sidecar_context = {
        "manifest": _normalize_path_text(_first_flag_value(sidecar, "--manifest")),
        "launch_agent": _normalize_path_text(_first_flag_value(sidecar, "--launch-agent")),
        "discord_env_file": _normalize_path_text(_first_flag_value(sidecar, "--env-file")),
    }
    visible_dispatch_context = {
        "manifest": _normalize_path_text(_first_flag_value(visible_dispatch, "--manifest")),
        "profiles_root": _normalize_path_text(_first_flag_value(visible_dispatch, "--profiles-root")),
        "hermes_executable": _normalize_path_text(_first_flag_value(visible_dispatch, "--hermes-executable")),
        "gateway_bot_user_id": str(_first_flag_value(visible_dispatch, "--gateway-bot-user-id") or "").strip(),
    }
    connector_context = {
        "connector_env_file": _normalize_path_text(_first_flag_value(connector, "--env-file")),
        "live_preflight_plan": _normalize_path_text(_first_flag_value(connector, "--preflight-plan")),
    }

    problems: list[str] = []
    expected_workbench = _normalize_path_text(str(workbench))
    if context["workbench"] != expected_workbench:
        problems.append("input_doctor --workbench does not match bundle workbench")
    for key in (
        "manifest",
        "profiles_root",
        "runtime_config",
        "discord_env_file",
        "connector_env_file",
        "live_preflight_plan",
    ):
        if not context[key]:
            problems.append(f"input_doctor missing {key}")
    if sidecar_context["manifest"] != context["manifest"]:
        problems.append("sidecar --manifest does not match input_doctor --manifest")
    if sidecar_context["discord_env_file"] != context["discord_env_file"]:
        problems.append("sidecar --env-file does not match input_doctor --discord-env-file")
    if sidecar_context["launch_agent"] != context["launch_agent"]:
        problems.append("sidecar --launch-agent does not match input_doctor --launch-agent")
    if visible_dispatch_context["manifest"] != context["manifest"]:
        problems.append("visible dispatch --manifest does not match input_doctor --manifest")
    if visible_dispatch_context["profiles_root"] != context["profiles_root"]:
        problems.append("visible dispatch --profiles-root does not match input_doctor --profiles-root")
    if not visible_dispatch_context["hermes_executable"]:
        problems.append("visible dispatch missing --hermes-executable")
    if not DISCORD_ID_RE.match(visible_dispatch_context["gateway_bot_user_id"]):
        problems.append("visible dispatch --gateway-bot-user-id is missing or malformed")
    if connector_context["connector_env_file"] != context["connector_env_file"]:
        problems.append("connector --env-file does not match input_doctor --connector-env-file")
    if connector_context["live_preflight_plan"] != context["live_preflight_plan"]:
        problems.append("connector --preflight-plan does not match input_doctor --live-preflight-plan")

    if problems:
        _add(checks, "REVISE", "evidence.target_context", "; ".join(problems[:10]))
        return {
            "status": "REVISE",
            "message": "; ".join(problems[:10]),
            "context": context,
        }
    _add(checks, "PASS", "evidence.target_context", "Target evidence commands share one Workbench, manifest, env, and live-preflight context")
    return {
        "status": "PASS",
        "message": "Target evidence commands share one target context",
        "context": context,
    }


def _validate_flag_shape(
    *,
    label: str,
    command_tail: list[str],
    required_flags: set[str],
    allowed_flags: set[str],
    flags_with_values: set[str],
    allowed_positionals: set[str] | None = None,
    forbidden_flags: set[str] | None = None,
    repeatable_flags: set[str] | None = None,
) -> list[str]:
    problems: list[str] = []
    allowed_positionals = allowed_positionals or set()
    forbidden_flags = forbidden_flags or set()
    repeatable_flags = repeatable_flags or set()
    for flag in sorted(required_flags):
        if flag not in command_tail:
            problems.append(f"{label} command missing {flag}")
    for flag in sorted(forbidden_flags):
        if flag in command_tail:
            problems.append(f"{label} command must not include {flag}")
    flag_counts: dict[str, int] = {}
    for part in command_tail:
        if part.startswith("--"):
            flag_counts[part] = flag_counts.get(part, 0) + 1
    for flag, count in sorted(flag_counts.items()):
        if count > 1 and flag not in repeatable_flags:
            problems.append(f"{label} command has duplicate {flag}")

    index = 0
    while index < len(command_tail):
        part = command_tail[index]
        if part.startswith("--"):
            if part not in allowed_flags:
                problems.append(f"{label} command includes unapproved flag {part}")
            if part in flags_with_values:
                if index + 1 >= len(command_tail) or command_tail[index + 1].startswith("--"):
                    problems.append(f"{label} command flag {part} is missing a value")
                else:
                    index += 2
                    continue
            index += 1
            continue
        if part not in allowed_positionals:
            problems.append(f"{label} command includes unapproved positional {part}")
        index += 1
    return problems


def _validate_evidence_command(
    label: str,
    payload: dict[str, Any],
    checks: list[dict[str, str]],
) -> str:
    problems: list[str] = []
    raw_command = payload.get("evidence_command_argv")
    command: list[str] = []
    if not isinstance(raw_command, list) or not raw_command:
        problems.append("evidence_command_argv must be a non-empty list of strings")
    elif not all(isinstance(item, str) and item.strip() for item in raw_command):
        problems.append("evidence_command_argv must contain only non-empty strings")
    else:
        command = list(raw_command)
        if len(command) > 120:
            problems.append("evidence_command_argv is unexpectedly long")
        if _secret_like_text(json.dumps(command, ensure_ascii=False)):
            problems.append("evidence_command_argv appears secret-like")
        problems.extend(target_command.approved_target_python_errors(command[0]))

    command_sha = str(payload.get("evidence_command_sha256") or "").strip()
    if not COMMAND_SHA256_RE.match(command_sha):
        problems.append("evidence_command_sha256 is missing or malformed")
    elif command and command_sha != _command_sha256(command):
        problems.append("evidence_command_sha256 does not match evidence_command_argv")

    expected_script = EXPECTED_COMMAND_SCRIPTS.get(label)
    script_index = _command_script_index(command, expected_script) if command and expected_script else None
    command_tail: list[str] = []
    if expected_script and command and script_index is None:
        problems.append(f"command must run {expected_script}")
    elif script_index is not None:
        if script_index != 1:
            problems.append("command must run the approved target python directly before the script")
        command_tail = command[script_index + 1 :]

    if label == "input_doctor" and command_tail:
        problems.extend(
            _validate_flag_shape(
                label=label,
                command_tail=command_tail,
                required_flags={
                    "--workbench",
                    "--manifest",
                    "--profiles-root",
                    "--runtime-config",
                    "--discord-env-file",
                    "--connector-env-file",
                    "--live-preflight-plan",
                    "--json",
                },
                allowed_flags={
                    "--workbench",
                    "--manifest",
                    "--profiles-root",
                    "--runtime-config",
                    "--launch-agent",
                    "--discord-env-file",
                    "--connector-env-file",
                    "--live-preflight-plan",
                    "--json",
                },
                flags_with_values={
                    "--workbench",
                    "--manifest",
                    "--profiles-root",
                    "--runtime-config",
                    "--launch-agent",
                    "--discord-env-file",
                    "--connector-env-file",
                    "--live-preflight-plan",
                },
                forbidden_flags={"--enable-live"},
            )
        )
    elif label == "sidecar_readiness" and command_tail:
        problems.extend(
            _validate_flag_shape(
                label=label,
                command_tail=command_tail,
                required_flags={"--manifest", "--env-file", "--json"},
                allowed_flags={"--manifest", "--env-file", "--launch-agent", "--agent-id", "--json"},
                flags_with_values={"--manifest", "--env-file", "--launch-agent", "--agent-id"},
                allowed_positionals={"sidecar-readiness"},
                repeatable_flags={"--agent-id"},
            )
        )
        if "sidecar-readiness" not in command_tail:
            problems.append("sidecar command must use sidecar-readiness")
        agent_ids = _flag_values(command_tail, "--agent-id")
        required_agents = set(team_readiness.REQUIRED_MARKETING_AGENT_IDS)
        missing_agents = sorted(required_agents - set(agent_ids))
        unexpected_agents = sorted(set(agent_ids) - required_agents)
        if missing_agents:
            problems.append("sidecar command missing marketing agents: " + ", ".join(missing_agents))
        if unexpected_agents:
            problems.append("sidecar command includes unapproved agent ids: " + ", ".join(unexpected_agents))
    elif label == "visible_dispatch_bridge" and command_tail:
        problems.extend(
            _validate_flag_shape(
                label=label,
                command_tail=command_tail,
                required_flags={"--manifest", "--profiles-root", "--hermes-executable", "--gateway-bot-user-id", "--json"},
                allowed_flags={"--manifest", "--profiles-root", "--hermes-executable", "--gateway-bot-user-id", "--json"},
                flags_with_values={"--manifest", "--profiles-root", "--hermes-executable", "--gateway-bot-user-id"},
                forbidden_flags={"--simulate-client-ids"},
            )
        )
    elif label == "live_codex_smoke" and command_tail:
        problems.extend(
            _validate_flag_shape(
                label=label,
                command_tail=command_tail,
                required_flags={"--enable-live", "--require-loop", "--json"},
                allowed_flags={"--enable-live", "--require-loop", "--json"},
                flags_with_values=set(),
            )
        )
    elif label == "connector_live_preflight" and command_tail:
        problems.extend(
            _validate_flag_shape(
                label=label,
                command_tail=command_tail,
                required_flags={"--preflight-plan", "--env-file", "--enable-live", "--json"},
                allowed_flags={"--preflight-plan", "--env-file", "--enable-live", "--json"},
                flags_with_values={"--preflight-plan", "--env-file"},
            )
        )
    elif label == "single_gateway_roundtrip" and command_tail:
        problems.extend(
            _validate_flag_shape(
                label=label,
                command_tail=command_tail,
                required_flags={"--workbench", "--sender", "--json"},
                allowed_flags={
                    "--guild-id",
                    "--channel-id",
                    "--bot-id",
                    "--sender",
                    "--env-path",
                    "--gateway-log",
                    "--workbench",
                    "--timeout",
                    "--ui-delay",
                    "--run-id",
                    "--json",
                },
                flags_with_values={
                    "--guild-id",
                    "--channel-id",
                    "--bot-id",
                    "--sender",
                    "--env-path",
                    "--gateway-log",
                    "--workbench",
                    "--timeout",
                    "--ui-delay",
                    "--run-id",
                },
            )
        )

    if problems:
        _add(checks, "REVISE", f"evidence.{label}.command_shape", "; ".join(problems[:10]))
        return "REVISE"
    _add(checks, "PASS", f"evidence.{label}.command_shape", "Evidence command provenance matches approved target step shape")
    return "PASS"


def _add(checks: list[dict[str, str]], status: str, name: str, message: str) -> None:
    checks.append({"status": status, "name": name, "message": message})


def _check(payload: dict[str, Any], name: str) -> dict[str, Any] | None:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    for check in checks:
        if isinstance(check, dict) and check.get("name") == name:
            return check
    return None


def _check_status(payload: dict[str, Any], name: str) -> str:
    found = _check(payload, name)
    return str((found or {}).get("status") or "REVISE").upper()


def _validate_evidence_signature(
    label: str,
    payload: dict[str, Any],
    checks: list[dict[str, str]],
    *,
    evidence_public_key: Path | None,
    expected_signing_key_id: str | None,
    require_signature: bool,
) -> str:
    signature = payload.get(evidence_signature.SIGNATURE_FIELD)
    if not isinstance(signature, dict):
        if require_signature:
            _add(checks, "REVISE", f"evidence.{label}.signature", "Evidence is missing an Ed25519 evidence_signature")
            return "REVISE"
        return "INFO"

    if evidence_public_key is None:
        if require_signature:
            _add(checks, "BLOCKED", f"evidence.{label}.signature", "Trusted evidence public key is required")
            return "BLOCKED"
        _add(checks, "INFO", f"evidence.{label}.signature", "Evidence signature is present but no trusted public key was supplied")
        return "INFO"

    public_key_path = evidence_public_key.expanduser()
    if _protected_path(public_key_path):
        _add(checks, "REVISE", f"evidence.{label}.signature", f"Refusing protected evidence public key path: {public_key_path}")
        return "REVISE"
    if public_key_path.is_symlink():
        _add(checks, "REVISE", f"evidence.{label}.signature", f"Refusing symlink evidence public key path: {public_key_path}")
        return "REVISE"
    if not public_key_path.is_file():
        _add(checks, "BLOCKED", f"evidence.{label}.signature", f"Evidence public key is missing: {public_key_path}")
        return "BLOCKED"

    problems = evidence_signature.verify_evidence_payload(
        payload,
        public_key_path,
        expected_key_id=expected_signing_key_id,
    )
    if problems:
        _add(checks, "REVISE", f"evidence.{label}.signature", "; ".join(problems[:8]))
        return "REVISE"
    _add(checks, "PASS", f"evidence.{label}.signature", "Evidence Ed25519 signature verifies against trusted public key")
    return "PASS"


def _default_path(evidence_dir: Path, key: str) -> Path:
    return evidence_dir / REQUIRED_EVIDENCE[key]


def _protected_path(path: Path) -> bool:
    return connector_readiness._protected_path(path)


def _symlink_component(path: Path) -> Path | None:
    return path_safety.symlink_component(path)


def _unsafe_evidence_path_error(path: Path) -> str | None:
    expanded = path.expanduser()
    if _protected_path(expanded):
        return f"refusing protected/symlink evidence path: {expanded}"
    symlink = _symlink_component(expanded)
    if symlink is not None:
        return (
            f"refusing protected/symlink evidence path: {expanded} "
            f"(symlink component: {symlink})"
        )
    return None


def _secret_like_text(text: str) -> bool:
    return bool(DISCORD_TOKEN_RE.search(text) or GENERIC_SECRET_RE.search(text))


def _now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _now_utc_iso() -> str:
    return _now_utc().isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_utc_timestamp(value: Any) -> dt.datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        parsed = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(dt.timezone.utc)


def _nonempty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return True


def _walk_for_forbidden_fields(value: Any, *, path: str = "$") -> list[str]:
    findings: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            normalized = key_text.strip().lower()
            child_path = f"{path}.{key_text}"
            if normalized in FORBIDDEN_NONEMPTY_KEYS and normalized not in ALLOWED_TOKEN_METADATA_KEYS and _nonempty(child):
                findings.append(child_path)
            findings.extend(_walk_for_forbidden_fields(child, path=child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            findings.extend(_walk_for_forbidden_fields(child, path=f"{path}[{index}]"))
    return findings


def _read_evidence_file(path: Path | None, *, label: str, checks: list[dict[str, str]]) -> dict[str, Any] | None:
    if path is None:
        _add(checks, "BLOCKED", f"evidence.{label}.path", f"Missing {label} evidence path")
        return None
    expanded = path.expanduser()
    path_error = _unsafe_evidence_path_error(expanded)
    if path_error:
        _add(checks, "REVISE", f"evidence.{label}.path", path_error)
        return None
    if not expanded.is_file():
        _add(checks, "BLOCKED", f"evidence.{label}.path", f"Evidence JSON is missing: {expanded}")
        return None
    try:
        text = expanded.read_text(encoding="utf-8")
    except OSError as exc:
        _add(checks, "REVISE", f"evidence.{label}.read", f"Cannot read evidence JSON: {exc}")
        return None
    if _secret_like_text(text):
        _add(checks, "REVISE", f"evidence.{label}.secret_free", "Evidence JSON appears to contain a token or private key")
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        _add(checks, "REVISE", f"evidence.{label}.json", f"Evidence JSON is malformed: {exc}")
        return None
    if not isinstance(payload, dict):
        _add(checks, "REVISE", f"evidence.{label}.json", "Evidence JSON root must be an object")
        return None
    forbidden_fields = _walk_for_forbidden_fields(payload)
    if forbidden_fields:
        _add(
            checks,
            "REVISE",
            f"evidence.{label}.raw_fields",
            "Evidence JSON contains non-empty forbidden raw/auth field(s): " + ", ".join(forbidden_fields[:12]),
        )
        return None
    _add(checks, "PASS", f"evidence.{label}.json", "Evidence JSON is readable, secret-free, and redacted")
    return payload


def _validate_evidence_context(
    raw: dict[str, dict[str, Any] | None],
    checks: list[dict[str, str]],
    *,
    workbench: Path,
    max_evidence_age_hours: float | None,
    evidence_public_key: Path | None,
    expected_signing_key_id: str | None,
    require_signature: bool,
) -> dict[str, Any]:
    present = {label: payload for label, payload in raw.items() if payload is not None}
    if not present:
        return {
            "status": "BLOCKED",
            "session_id": "",
            "captured_at_min": "",
            "captured_at_max": "",
            "component_count": 0,
            "missing_components": sorted(raw),
        }

    session_ids: dict[str, str] = {}
    public_key_sha256_values: dict[str, str] = {}
    captured_at: dict[str, str] = {}
    parsed_times: dict[str, dt.datetime] = {}
    statuses: list[str] = []
    now = _now_utc()
    for label, payload in present.items():
        session_id = str(payload.get("evidence_session_id") or "").strip()
        captured = str(payload.get("captured_at") or "").strip()
        source = str(payload.get("evidence_source") or "").strip()
        step_id = str(payload.get("evidence_step_id") or "").strip()
        if source != EXPECTED_EVIDENCE_SOURCE:
            _add(
                checks,
                "REVISE",
                f"evidence.{label}.source",
                "Evidence was not stamped by operator_marketing_live_target_runner",
            )
            statuses.append("REVISE")
        else:
            _add(checks, "PASS", f"evidence.{label}.source", "Evidence source is the target runner")
        expected_step = EXPECTED_EVIDENCE_STEPS.get(label, label)
        if step_id != expected_step:
            _add(
                checks,
                "REVISE",
                f"evidence.{label}.step_id",
                f"Evidence step id must be {expected_step}",
            )
            statuses.append("REVISE")
        else:
            _add(checks, "PASS", f"evidence.{label}.step_id", "Evidence step id matches the imported file")

        command_status = _validate_evidence_command(label, payload, checks)
        if command_status != "PASS":
            statuses.append(command_status)

        signature_status = _validate_evidence_signature(
            label,
            payload,
            checks,
            evidence_public_key=evidence_public_key,
            expected_signing_key_id=expected_signing_key_id,
            require_signature=require_signature,
        )
        if signature_status not in {"PASS", "INFO"}:
            statuses.append(signature_status)
        signature = payload.get(evidence_signature.SIGNATURE_FIELD)
        if isinstance(signature, dict):
            public_key_sha256 = str(signature.get("public_key_sha256") or "").strip().lower()
            if COMMAND_SHA256_RE.match(public_key_sha256):
                public_key_sha256_values[label] = public_key_sha256

        if not session_id:
            _add(checks, "REVISE", f"evidence.{label}.session_id", "Evidence is missing top-level evidence_session_id")
            statuses.append("REVISE")
        elif not EVIDENCE_SESSION_RE.match(session_id) or _secret_like_text(session_id):
            _add(checks, "REVISE", f"evidence.{label}.session_id", "Evidence session id is malformed or secret-like")
            statuses.append("REVISE")
        else:
            session_ids[label] = session_id
            _add(checks, "PASS", f"evidence.{label}.session_id", "Evidence session id is present and safe")

        parsed = _parse_utc_timestamp(captured)
        if parsed is None:
            _add(checks, "REVISE", f"evidence.{label}.captured_at", "Evidence is missing a timezone-aware captured_at timestamp")
            statuses.append("REVISE")
        else:
            captured_at[label] = parsed.isoformat(timespec="seconds").replace("+00:00", "Z")
            parsed_times[label] = parsed
            if max_evidence_age_hours is not None:
                age_hours = (now - parsed).total_seconds() / 3600
                if age_hours < -0.1:
                    _add(checks, "REVISE", f"evidence.{label}.freshness", "Evidence captured_at is in the future")
                    statuses.append("REVISE")
                elif age_hours > max_evidence_age_hours:
                    _add(
                        checks,
                        "REVISE",
                        f"evidence.{label}.freshness",
                        f"Evidence is older than {max_evidence_age_hours:g} hour(s)",
                    )
                    statuses.append("REVISE")
                else:
                    _add(checks, "PASS", f"evidence.{label}.freshness", "Evidence timestamp is fresh enough for the live claim")
            else:
                _add(checks, "PASS", f"evidence.{label}.captured_at", "Evidence captured_at timestamp is parseable")

    missing = sorted(set(raw) - set(present))
    if missing:
        _add(checks, "BLOCKED", "evidence.session_correlation", "Cannot correlate a partial evidence set; missing: " + ", ".join(missing))
        statuses.append("BLOCKED")
    elif len(set(session_ids.values())) == 1 and len(session_ids) == len(raw):
        _add(checks, "PASS", "evidence.session_correlation", "All target evidence files belong to one captured target-runner session")
    else:
        _add(checks, "REVISE", "evidence.session_correlation", "Target evidence files have missing or mismatched evidence_session_id values")
        statuses.append("REVISE")

    if parsed_times and len(parsed_times) == len(present):
        sorted_times = sorted(parsed_times.values())
        spread_seconds = (sorted_times[-1] - sorted_times[0]).total_seconds()
        if spread_seconds > 900:
            _add(checks, "REVISE", "evidence.capture_window", "Target evidence capture window exceeds 15 minutes")
            statuses.append("REVISE")
        elif not missing:
            _add(checks, "PASS", "evidence.capture_window", "Target evidence was captured in one tight window")

    public_key_sha256 = ""
    if public_key_sha256_values:
        public_hashes = set(public_key_sha256_values.values())
        if len(public_hashes) == 1 and len(public_key_sha256_values) == len(present):
            public_key_sha256 = next(iter(public_hashes))
            _add(checks, "PASS", "evidence.public_key_fingerprint", "All target evidence signatures share one trusted public key fingerprint")
        else:
            _add(checks, "REVISE", "evidence.public_key_fingerprint", "Target evidence signatures have missing or mismatched public key fingerprints")
            statuses.append("REVISE")

    target_context = _validate_target_command_context(present, checks, workbench=workbench)
    if target_context.get("status") != "PASS":
        statuses.append(str(target_context.get("status") or "REVISE"))

    status = _worst(statuses or ["PASS"])
    values = list(session_ids.values())
    return {
        "status": status,
        "session_id": values[0] if values and len(set(values)) == 1 else "",
        "captured_at_min": min(captured_at.values()) if captured_at else "",
        "captured_at_max": max(captured_at.values()) if captured_at else "",
        "component_count": len(present),
        "missing_components": missing,
        "max_evidence_age_hours": max_evidence_age_hours,
        "evidence_signature_required": require_signature,
        "evidence_public_key": str(evidence_public_key.expanduser()) if evidence_public_key else "",
        "evidence_public_key_sha256": public_key_sha256,
        "target_context": target_context,
    }


def _validate_secret_policy(
    payload: dict[str, Any],
    *,
    label: str,
    checks: list[dict[str, str]],
    env_files_allowed: bool,
    require_env_files_read: bool = False,
    require_live_enabled: bool = False,
    require_read_only_http: bool = False,
) -> None:
    policy = payload.get("secret_policy") if isinstance(payload.get("secret_policy"), dict) else {}
    if not isinstance(policy, dict):
        _add(checks, "REVISE", f"{label}.secret_policy", "secret_policy object is missing")
        return
    blocked_flags = [
        "auth_files_read",
        "raw_customer_files_read",
        "token_printed",
        "live_mutation_attempted",
        "response_body_printed",
        "connector_auth_attempted",
        "discord_client_started",
    ]
    bad = [flag for flag in blocked_flags if policy.get(flag) is True]
    if policy.get("env_files_read") is True and not env_files_allowed:
        bad.append("env_files_read")
    if require_env_files_read and policy.get("env_files_read") is not True:
        bad.append("env_files_read:not_true")
    if require_live_enabled and policy.get("live_enabled") is not True:
        bad.append("live_enabled:not_true")
    if require_read_only_http and policy.get("read_only_http_attempted") is not True:
        bad.append("read_only_http_attempted:not_true")
    if bad:
        _add(checks, "REVISE", f"{label}.secret_policy", "secret_policy is incompatible with redacted evidence: " + ", ".join(bad))
    else:
        _add(checks, "PASS", f"{label}.secret_policy", "secret_policy proves no printed tokens, raw bodies, auth files, or live mutations")


def _validate_single_gateway_roundtrip(payload: dict[str, Any] | None, checks: list[dict[str, str]]) -> dict[str, Any]:
    if payload is None:
        return {"status": "BLOCKED", "user_message_id": "", "bot_reply_id": ""}
    _validate_secret_policy(payload, label="single_gateway_roundtrip", checks=checks, env_files_allowed=True)
    if _status(payload) == "PASS":
        _add(checks, "PASS", "single_gateway_roundtrip.status", "single-gateway Discord roundtrip output is PASS")
    else:
        _add(checks, "BLOCKED", "single_gateway_roundtrip.status", "single-gateway Discord roundtrip output is not PASS")

    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    gateway_log = data.get("gateway_log") if isinstance(data.get("gateway_log"), dict) else {}
    user_message_id = str(data.get("user_message_id") or "").strip()
    bot_reply_id = str(data.get("bot_reply_id") or "").strip()
    problems: list[str] = []
    if data.get("single_gateway_bot_v1") is not True:
        problems.append("single_gateway_bot_v1 flag missing")
    if data.get("visible_sidecar_required") is not False:
        problems.append("visible_sidecar_required must be false")
    if data.get("internal_profiles_only") is not True:
        problems.append("internal_profiles_only flag missing")
    if not DISCORD_ID_RE.match(user_message_id):
        problems.append("user_message_id missing or malformed")
    if not DISCORD_ID_RE.match(bot_reply_id):
        problems.append("bot_reply_id missing or malformed")
    if str(data.get("route") or "") != "delegate_codex":
        problems.append("route is not delegate_codex")
    if str(data.get("routing_reason") or "") != "discord_agent_fallback":
        problems.append("routing_reason is not discord_agent_fallback")
    if data.get("expected_marker_found") is not True:
        problems.append("expected_marker_found is not true")
    if data.get("start_error") is True:
        problems.append("start_error is true")
    if gateway_log.get("delegate_codex_count", 0) < 1:
        problems.append("gateway delegate_codex_count is < 1")
    if gateway_log.get("contains_qwen") is True:
        problems.append("gateway log contains qwen")
    if data.get("workbench_validation_status") != "PASS":
        problems.append("workbench_validation_status is not PASS")
    if problems:
        _add(checks, "REVISE", "single_gateway_roundtrip.identity", "; ".join(problems))
        status = "REVISE"
    else:
        _add(checks, "PASS", "single_gateway_roundtrip.identity", "One Gateway bot, internal profile routing, Codex delegation, and Workbench validation are proven")
        status = "PASS"
    return {
        "status": status if _status(payload) == "PASS" else _worst([status, _status(payload)]),
        "user_message_id": user_message_id,
        "bot_reply_id": bot_reply_id,
        "route": str(data.get("route") or ""),
        "routing_reason": str(data.get("routing_reason") or ""),
        "expected_marker_found": data.get("expected_marker_found") is True,
        "workbench_validation_status": str(data.get("workbench_validation_status") or ""),
        "workdir": str(data.get("workdir") or ""),
    }


def _validate_sidecar(payload: dict[str, Any] | None, checks: list[dict[str, str]]) -> dict[str, Any]:
    if payload is None:
        return {"status": "BLOCKED", "covered_agents": [], "missing_agents": list(team_readiness.REQUIRED_MARKETING_AGENT_IDS)}
    _validate_secret_policy(payload, label="sidecar_readiness", checks=checks, env_files_allowed=True, require_env_files_read=True)
    if _status(payload) == "PASS":
        _add(checks, "PASS", "sidecar_readiness.status", "sidecar-readiness target output is PASS")
    else:
        _add(checks, "BLOCKED", "sidecar_readiness.status", "sidecar-readiness target output is not PASS")

    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    agents = data.get("agents") if isinstance(data.get("agents"), list) else []
    agent_records: dict[str, list[dict[str, Any]]] = {}
    for agent in agents:
        if isinstance(agent, dict):
            agent_id = str(agent.get("id") or "").strip()
            if agent_id:
                agent_records.setdefault(agent_id, []).append(agent)
    covered = sorted(
        str(agent.get("id") or "")
        for agent in agents
        if isinstance(agent, dict) and str(agent.get("id") or "") in team_readiness.REQUIRED_MARKETING_AGENT_IDS
    )
    missing = [agent_id for agent_id in team_readiness.REQUIRED_MARKETING_AGENT_IDS if agent_id not in covered]
    live = data.get("live") if isinstance(data.get("live"), dict) else {}
    identity_problems: list[str] = []
    bot_user_ids: dict[str, str] = {}
    duplicate_bot_user_ids: list[str] = []
    malformed_bot_user_ids: list[str] = []
    for agent_id in team_readiness.REQUIRED_MARKETING_AGENT_IDS:
        records = agent_records.get(agent_id, [])
        if len(records) > 1:
            identity_problems.append(f"{agent_id}: duplicate agent record")
        record = records[0] if records else {}
        if record:
            if str(record.get("profile") or "").strip() != agent_id:
                identity_problems.append(f"{agent_id}: profile does not match agent id")
            if record.get("client_id_configured") is not True:
                identity_problems.append(f"{agent_id}: client_id not configured")
            if record.get("token_env_present") is not True:
                identity_problems.append(f"{agent_id}: token env not present")
        live_record = live.get(agent_id)
        if not isinstance(live_record, dict):
            continue
        bot_user_id = str(live_record.get("bot_user_id") or "").strip()
        if not DISCORD_ID_RE.match(bot_user_id):
            malformed_bot_user_ids.append(agent_id)
            identity_problems.append(f"{agent_id}: bot_user_id is missing or malformed")
        elif bot_user_id in bot_user_ids:
            duplicate_bot_user_ids.append(agent_id)
            identity_problems.append(f"{agent_id}: bot_user_id duplicates {bot_user_ids[bot_user_id]}")
        else:
            bot_user_ids[bot_user_id] = agent_id
        if not str(live_record.get("username") or "").strip():
            identity_problems.append(f"{agent_id}: username missing")
        if str(live_record.get("guild_member") or "").strip() != "member":
            identity_problems.append(f"{agent_id}: guild_member is not member")
    missing_live = [agent_id for agent_id in team_readiness.REQUIRED_MARKETING_AGENT_IDS if agent_id not in live]
    failing_live_checks = [
        name
        for agent_id in team_readiness.REQUIRED_MARKETING_AGENT_IDS
        for name in (
            f"live.{agent_id}.auth",
            f"live.{agent_id}.identity_unique",
            f"live.{agent_id}.identity_matches_client_id",
            f"live.{agent_id}.guild_member",
        )
        if _check_status(payload, name) != "PASS"
    ]
    if (
        not missing
        and not missing_live
        and not failing_live_checks
        and not identity_problems
        and _check_status(payload, "sidecar.ready") == "PASS"
    ):
        _add(checks, "PASS", "sidecar_readiness.agent_coverage", "All 15 marketing agents authenticated and proved guild membership")
        _add(checks, "PASS", "sidecar_readiness.identity_shape", "Sidecar evidence contains unique bot identities matching configured visible agents")
        status = "PASS"
    else:
        details = []
        if missing:
            details.append("missing agents: " + ", ".join(missing))
        if missing_live:
            details.append("missing live entries: " + ", ".join(missing_live))
        if failing_live_checks:
            details.append("failing live checks: " + ", ".join(failing_live_checks[:8]))
        if identity_problems:
            details.append("identity problems: " + "; ".join(identity_problems[:8]))
        if _check_status(payload, "sidecar.ready") != "PASS":
            details.append("sidecar.ready is not PASS")
        _add(checks, "REVISE", "sidecar_readiness.agent_coverage", "; ".join(details))
        _add(checks, "REVISE", "sidecar_readiness.identity_shape", "; ".join(identity_problems[:8]) or "Sidecar identity evidence is incomplete")
        status = "REVISE"
    return {
        "status": status if _status(payload) == "PASS" else _worst([status, _status(payload)]),
        "covered_agents": covered,
        "missing_agents": missing,
        "missing_live_agents": missing_live,
        "duplicate_bot_user_ids": duplicate_bot_user_ids,
        "malformed_bot_user_ids": malformed_bot_user_ids,
    }


def _validate_visible_dispatch(payload: dict[str, Any] | None, checks: list[dict[str, str]]) -> dict[str, Any]:
    if payload is None:
        return {
            "status": "BLOCKED",
            "covered_agent_ids": [],
            "missing_agent_ids": list(team_readiness.REQUIRED_MARKETING_AGENT_IDS),
            "simulated_client_ids": False,
            "profile_handoffs": False,
            "runtime_disabled": False,
        }
    _validate_secret_policy(payload, label="visible_dispatch_bridge", checks=checks, env_files_allowed=False)
    if _status(payload) == "PASS":
        _add(checks, "PASS", "visible_dispatch_bridge.status", "visible dispatch target output is PASS")
    else:
        _add(checks, "BLOCKED", "visible_dispatch_bridge.status", "visible dispatch target output is not PASS")

    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    simulated_client_ids = data.get("simulated_client_ids") is True
    if simulated_client_ids:
        _add(
            checks,
            "REVISE",
            "visible_dispatch_bridge.non_simulated_client_ids",
            "Visible dispatch bridge was run with simulated client IDs; live evidence must use configured real Discord client IDs",
        )
    else:
        _add(
            checks,
            "PASS",
            "visible_dispatch_bridge.non_simulated_client_ids",
            "Visible dispatch bridge used configured real Discord client IDs, not synthetic local IDs",
        )

    routes = data.get("routes") if isinstance(data.get("routes"), dict) else {}
    command_shapes = (
        data.get("dispatch_command_shapes")
        if isinstance(data.get("dispatch_command_shapes"), dict)
        else {}
    )
    required_agents = set(team_readiness.REQUIRED_MARKETING_AGENT_IDS)
    covered_agent_ids: set[str] = set()
    route_problems: list[str] = []
    command_shape_problems: list[str] = []
    bot_user_ids: dict[str, str] = {}
    for agent_id in team_readiness.REQUIRED_MARKETING_AGENT_IDS:
        route = routes.get(agent_id)
        if not isinstance(route, dict):
            route_problems.append(f"{agent_id}: missing route")
            continue
        covered_agent_ids.add(agent_id)
        if str(route.get("profile") or "").strip() != agent_id:
            route_problems.append(f"{agent_id}: profile does not match agent id")
        bot_user_id = str(route.get("bot_user_id") or "").strip()
        if not DISCORD_ID_RE.match(bot_user_id):
            route_problems.append(f"{agent_id}: bot_user_id is missing or malformed")
        elif bot_user_id in bot_user_ids:
            route_problems.append(f"{agent_id}: bot_user_id duplicates {bot_user_ids[bot_user_id]}")
        else:
            bot_user_ids[bot_user_id] = agent_id
        command_shape = command_shapes.get(agent_id)
        if not isinstance(command_shape, list) or not all(isinstance(item, str) and item.strip() for item in command_shape):
            command_shape_problems.append(f"{agent_id}: dispatch command shape missing")
        elif "-p" not in command_shape:
            command_shape_problems.append(f"{agent_id}: dispatch command shape missing -p profile flag")
        else:
            profile_index = command_shape.index("-p")
            if profile_index + 1 >= len(command_shape) or command_shape[profile_index + 1] != agent_id:
                command_shape_problems.append(f"{agent_id}: dispatch command profile does not match agent id")
    additional_agents = sorted(str(agent_id) for agent_id in routes if str(agent_id) not in required_agents)
    missing_agent_ids = [agent_id for agent_id in team_readiness.REQUIRED_MARKETING_AGENT_IDS if agent_id not in covered_agent_ids]
    if additional_agents:
        route_problems.append("additional route agent ids: " + ", ".join(additional_agents[:8]))

    required_check_names = [
        "visible_dispatch.roster",
        "visible_dispatch.profiles",
        "visible_dispatch.client_ids",
        "visible_dispatch.route_table",
        "visible_dispatch.profile_handoffs",
        "visible_dispatch.runtime_disabled",
        "visible_dispatch.guards",
    ]
    failing_checks = [name for name in required_check_names if _check_status(payload, name) != "PASS"]
    profile_handoffs = _check_status(payload, "visible_dispatch.profile_handoffs") == "PASS"
    runtime_disabled = _check_status(payload, "visible_dispatch.runtime_disabled") == "PASS"

    if not missing_agent_ids and not route_problems and not command_shape_problems and not failing_checks:
        _add(
            checks,
            "PASS",
            "visible_dispatch_bridge.profile_handoffs",
            "Visible dispatch bridge covers all 15 marketing mention-to-profile handoffs",
        )
    else:
        problems = []
        if missing_agent_ids:
            problems.append("missing routes: " + ", ".join(missing_agent_ids))
        if route_problems:
            problems.append("route problems: " + "; ".join(route_problems[:8]))
        if command_shape_problems:
            problems.append("command shape problems: " + "; ".join(command_shape_problems[:8]))
        if failing_checks:
            problems.append("failing bridge checks: " + ", ".join(failing_checks))
        _add(checks, "REVISE", "visible_dispatch_bridge.profile_handoffs", "; ".join(problems))

    if runtime_disabled:
        _add(
            checks,
            "PASS",
            "visible_dispatch_bridge.runtime_disabled",
            "Visible dispatch bridge proves the handoff shape without enabling runtime mutation",
        )
    else:
        _add(
            checks,
            "REVISE",
            "visible_dispatch_bridge.runtime_disabled",
            "visible_dispatch.runtime_disabled is not PASS",
        )

    status = "PASS"
    if (
        _status(payload) != "PASS"
        or simulated_client_ids
        or missing_agent_ids
        or route_problems
        or command_shape_problems
        or failing_checks
        or not runtime_disabled
    ):
        status = "REVISE"
    return {
        "status": status if _status(payload) == "PASS" else _worst([status, _status(payload)]),
        "covered_agent_ids": sorted(covered_agent_ids),
        "missing_agent_ids": missing_agent_ids,
        "simulated_client_ids": simulated_client_ids,
        "profile_handoffs": profile_handoffs and not missing_agent_ids and not route_problems and not command_shape_problems,
        "runtime_disabled": runtime_disabled,
    }


def _safe_relative_markdown_path(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip() or not value.endswith(".md"):
        return False
    path = Path(value)
    return not value.startswith("/") and not path.is_absolute() and ".." not in path.parts


def _provenance_value(section: str, key: str) -> str:
    pattern = re.compile(rf"^\s*[-*]?\s*{re.escape(key)}\s*:\s*(.+?)\s*$", re.IGNORECASE)
    for line in section.splitlines():
        match = pattern.match(line)
        if match:
            return match.group(1).strip().strip("`").strip().strip("\"'")
    return ""


def _validate_changed_artifact_file(
    *,
    workbench: Path,
    artifact_type: str,
    relative_path: str,
    file_name: str,
    role_id: str,
    provenance_artifact_type: str,
    generation_mode: str,
    live_codex_worker: str,
    sha256: str,
) -> list[str]:
    problems: list[str] = []
    if validator.PROTECTED_PATH_RE.search(relative_path):
        return [f"{relative_path}: changed artifact path is protected"]

    path = workbench / relative_path
    if _protected_path(path):
        return [f"{relative_path}: changed artifact path is protected"]
    if not path.exists():
        return [f"{relative_path}: changed artifact file is missing"]
    if path.is_symlink() or not path.is_file():
        return [f"{relative_path}: changed artifact path must be a regular file, not a symlink or directory"]
    try:
        root = workbench.resolve(strict=True)
        resolved = path.resolve(strict=True)
    except OSError as exc:
        return [f"{relative_path}: changed artifact path could not be resolved: {exc}"]
    if resolved != root and root not in resolved.parents:
        return [f"{relative_path}: changed artifact resolves outside the Workbench"]
    try:
        raw_bytes = path.read_bytes()
        text = raw_bytes.decode("utf-8", errors="replace")
    except OSError as exc:
        return [f"{relative_path}: changed artifact file could not be read: {exc}"]

    if not COMMAND_SHA256_RE.match(sha256):
        problems.append(f"{relative_path}: sha256 missing or invalid")
    else:
        actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha256 != sha256:
            problems.append(f"{relative_path}: sha256 does not match Workbench file")
    if file_name and file_name != path.name:
        problems.append(f"{relative_path}: file_name does not match Workbench file name")

    contract_errors = validator.validate_markdown_file(path, workbench, template=False)
    problems.extend(contract_errors[:6])
    frontmatter, body = validator._parse_frontmatter(text)
    frontmatter_type = str(frontmatter.get("type") or "").strip()
    if frontmatter_type != artifact_type:
        problems.append(f"{relative_path}: frontmatter type {frontmatter_type or '<missing>'} does not match evidence type {artifact_type}")

    sections = validator._section_content(body)
    provenance = sections.get("Agentic Provenance", "")
    if any(value for value in (role_id, provenance_artifact_type, generation_mode, live_codex_worker)):
        if not provenance.strip():
            problems.append(f"{relative_path}: Agentic Provenance section missing for claimed artifact identity")
        else:
            expected = {
                "role_id": role_id,
                "artifact_type": provenance_artifact_type,
                "generation_mode": generation_mode,
                "live_codex_worker": live_codex_worker,
            }
            for key, value in expected.items():
                if not value:
                    continue
                actual = _provenance_value(provenance, key)
                if key == "live_codex_worker":
                    actual = actual.lower()
                    value = value.lower()
                if not actual:
                    problems.append(f"{relative_path}: Agentic Provenance missing {key}")
                elif actual != value:
                    problems.append(f"{relative_path}: Agentic Provenance {key} does not match evidence")
    return problems


def _validate_live_codex_artifact_identity(
    changed_artifacts: list[Any],
    *,
    require_loop: bool,
    workbench: Path,
) -> dict[str, Any]:
    if not changed_artifacts:
        return {"status": "REVISE", "message": "changed_artifacts identity list missing", "changed_artifacts": []}
    required = REQUIRED_LIVE_CODEX_LOOP_TYPES if require_loop else set(team_readiness.REQUIRED_MARKETING_AGENT_IDS)
    if not require_loop:
        try:
            import operator_marketing_team_smoke as team_smoke
        except ModuleNotFoundError:  # imported as scripts.operator_marketing_live_evidence_bundle in tests
            from scripts import operator_marketing_team_smoke as team_smoke  # type: ignore

        required = set(team_smoke.EXPECTED_ARTIFACT_TYPES)
    identities: list[dict[str, str]] = []
    problems: list[str] = []
    seen_paths: set[str] = set()
    required_agent_ids = set(team_readiness.REQUIRED_MARKETING_AGENT_IDS)
    covered_agent_ids: set[str] = set()
    additional_role_ids: set[str] = set()
    artifact_file_errors: list[str] = []
    for item in changed_artifacts:
        if not isinstance(item, dict):
            problems.append("non-object artifact identity")
            continue
        artifact_type = str(item.get("type") or "").strip()
        relative_path = str(item.get("relative_path") or "").strip()
        file_name = str(item.get("file_name") or "").strip()
        role_id = str(item.get("role_id") or "").strip()
        provenance_artifact_type = str(item.get("provenance_artifact_type") or "").strip()
        generation_mode = str(item.get("generation_mode") or "").strip()
        live_codex_worker = str(item.get("live_codex_worker") or "").strip().lower()
        sha256 = str(item.get("sha256") or "").strip().lower()
        if not artifact_type:
            problems.append("missing artifact type")
            continue
        if not _safe_relative_markdown_path(relative_path):
            problems.append(f"unsafe or missing relative path for {artifact_type}")
            continue
        if relative_path in seen_paths:
            problems.append(f"duplicate artifact path {relative_path}")
            continue
        seen_paths.add(relative_path)
        file_problems = _validate_changed_artifact_file(
            workbench=workbench,
            artifact_type=artifact_type,
            relative_path=relative_path,
            file_name=file_name,
            role_id=role_id,
            provenance_artifact_type=provenance_artifact_type,
            generation_mode=generation_mode,
            live_codex_worker=live_codex_worker,
            sha256=sha256,
        )
        artifact_file_errors.extend(file_problems)
        if role_id:
            if provenance_artifact_type and provenance_artifact_type != artifact_type:
                problems.append(f"{relative_path}: provenance artifact_type does not match frontmatter type")
            if role_id in required_agent_ids:
                if not generation_mode:
                    problems.append(f"{relative_path}: generation_mode missing for required role {role_id}")
                if live_codex_worker not in {"true", "false"}:
                    problems.append(f"{relative_path}: live_codex_worker missing or invalid for required role {role_id}")
                if not COMMAND_SHA256_RE.match(sha256):
                    problems.append(f"{relative_path}: sha256 missing or invalid for required role {role_id}")
                covered_agent_ids.add(role_id)
            else:
                additional_role_ids.add(role_id)
        identities.append(
            {
                "type": artifact_type,
                "relative_path": relative_path,
                "file_name": file_name,
                "role_id": role_id,
                "provenance_artifact_type": provenance_artifact_type,
                "generation_mode": generation_mode,
                "live_codex_worker": live_codex_worker,
                "sha256": sha256,
            }
        )
    covered = {item["type"] for item in identities}
    missing = sorted(required - covered)
    if missing:
        problems.append("missing artifact identities: " + ", ".join(missing))
    missing_agent_ids = sorted(required_agent_ids - covered_agent_ids)
    if missing_agent_ids:
        problems.append("missing live Codex specialist coverage: " + ", ".join(missing_agent_ids))
    if artifact_file_errors:
        problems.extend(artifact_file_errors)
    if problems:
        return {
            "status": "REVISE",
            "message": "; ".join(problems[:6]),
            "changed_artifacts": identities,
            "artifact_file_errors": artifact_file_errors,
            "missing_artifact_identities": missing,
            "covered_agent_ids": sorted(covered_agent_ids),
            "missing_agent_ids": missing_agent_ids,
            "additional_role_ids": sorted(additional_role_ids),
        }
    return {
        "status": "PASS",
        "message": "changed artifact identities cover the required live Codex artifact set and specialist roles",
        "changed_artifacts": identities,
        "artifact_file_errors": [],
        "missing_artifact_identities": [],
        "covered_agent_ids": sorted(covered_agent_ids),
        "missing_agent_ids": [],
        "additional_role_ids": sorted(additional_role_ids),
    }


def _validate_live_codex(payload: dict[str, Any] | None, checks: list[dict[str, str]], *, workbench: Path) -> dict[str, Any]:
    if payload is None:
        return {"status": "BLOCKED"}
    _validate_secret_policy(payload, label="live_codex_smoke", checks=checks, env_files_allowed=False)
    if _status(payload) == "PASS":
        _add(checks, "PASS", "live_codex_smoke.status", "live Codex smoke target output is PASS")
    else:
        _add(checks, "BLOCKED", "live_codex_smoke.status", "live Codex smoke target output is not PASS")
    evaluation = payload.get("evaluation") if isinstance(payload.get("evaluation"), dict) else {}
    delegate = evaluation.get("delegate") if isinstance(evaluation.get("delegate"), dict) else {}
    validation = evaluation.get("orchestrator_validation") if isinstance(evaluation.get("orchestrator_validation"), dict) else {}
    expected_marker = delegate.get("expected_marker_found") is True
    not_simulated = delegate.get("simulated_codex_cli") is False
    validation_passed = str(validation.get("status") or "").upper() == "PASS"
    missing_types = validation.get("missing_types") if isinstance(validation.get("missing_types"), list) else []
    changed_types = set(str(item) for item in validation.get("changed_types", []) if item) if isinstance(validation.get("changed_types"), list) else set()
    changed_artifacts = validation.get("changed_artifacts") if isinstance(validation.get("changed_artifacts"), list) else []
    require_loop = validation.get("require_loop") is True
    missing_loop_types = sorted(REQUIRED_LIVE_CODEX_LOOP_TYPES - changed_types)
    completed = payload.get("result", {}).get("completed") is True if isinstance(payload.get("result"), dict) else False
    artifact_identity = _validate_live_codex_artifact_identity(changed_artifacts, require_loop=require_loop, workbench=workbench)
    artifact_file_errors = artifact_identity.get("artifact_file_errors") if isinstance(artifact_identity.get("artifact_file_errors"), list) else []
    if artifact_file_errors:
        _add(
            checks,
            "REVISE",
            "live_codex_smoke.artifact_files",
            "Changed artifact file(s) do not match Workbench evidence: " + "; ".join(str(item) for item in artifact_file_errors[:6]),
        )
    elif changed_artifacts:
        _add(checks, "PASS", "live_codex_smoke.artifact_files", "Changed artifact files exist, validate as Workbench Markdown, and match evidence SHA-256 values")
    else:
        _add(checks, "REVISE", "live_codex_smoke.artifact_files", "No changed artifact files were reported")
    base_ok = expected_marker and not_simulated and validation_passed and not missing_types and completed and artifact_identity["status"] == "PASS"
    if base_ok:
        _add(checks, "PASS", "live_codex_smoke.non_simulated", "Codex/Gateway smoke is non-simulated and changed the expected artifact set")
    else:
        problems = []
        if not expected_marker:
            problems.append("expected marker missing")
        if not not_simulated:
            problems.append("simulated_codex_cli is true or missing")
        if not validation_passed:
            problems.append("workbench validation not PASS")
        if missing_types:
            problems.append("missing artifact types: " + ", ".join(str(item) for item in missing_types))
        if not completed:
            problems.append("delegate result not completed")
        if artifact_identity["status"] != "PASS":
            problems.append(str(artifact_identity.get("message") or "artifact identity missing"))
        _add(checks, "REVISE", "live_codex_smoke.non_simulated", "; ".join(problems))
    loop_ok = require_loop and not missing_loop_types
    if loop_ok:
        _add(checks, "PASS", "live_codex_smoke.agentic_loop", "Codex/Gateway smoke required and changed agentic loop artifacts")
    else:
        problems = []
        if not require_loop:
            problems.append("live Codex smoke was not run with --require-loop")
        if missing_loop_types:
            problems.append("missing loop artifact types: " + ", ".join(missing_loop_types))
        _add(checks, "REVISE", "live_codex_smoke.agentic_loop", "; ".join(problems))
    if not artifact_identity.get("missing_agent_ids"):
        _add(checks, "PASS", "live_codex_smoke.agent_coverage", "Live Codex evidence covers all required marketing specialist role_ids")
    else:
        _add(
            checks,
            "REVISE",
            "live_codex_smoke.agent_coverage",
            "Missing live Codex specialist role_id coverage: "
            + ", ".join(str(item) for item in artifact_identity.get("missing_agent_ids", [])),
        )
    status = "PASS" if base_ok and loop_ok else "REVISE"
    return {
        "status": status if _status(payload) == "PASS" else _worst([status, _status(payload)]),
        "expected_marker_found": expected_marker,
        "simulated_codex_cli": not not_simulated,
        "agentic_loop": loop_ok,
        "missing_loop_types": missing_loop_types,
        "changed_record_count": validation.get("changed_record_count", 0),
        "artifact_identity_status": artifact_identity["status"],
        "artifact_file_errors": artifact_file_errors,
        "changed_artifacts": artifact_identity.get("changed_artifacts", []),
        "covered_agent_ids": artifact_identity.get("covered_agent_ids", []),
        "missing_agent_ids": artifact_identity.get("missing_agent_ids", []),
        "additional_role_ids": artifact_identity.get("additional_role_ids", []),
    }


def _validate_connector_live(payload: dict[str, Any] | None, checks: list[dict[str, str]]) -> dict[str, Any]:
    required = set(connector_readiness.REQUIRED_CONNECTORS)
    if payload is None:
        return {"status": "BLOCKED", "covered_connectors": [], "missing_connectors": sorted(required)}
    _validate_secret_policy(
        payload,
        label="connector_live_preflight",
        checks=checks,
        env_files_allowed=True,
        require_env_files_read=True,
        require_live_enabled=True,
        require_read_only_http=True,
    )
    if _status(payload) == "PASS":
        _add(checks, "PASS", "connector_live_preflight.status", "read-only connector live preflight target output is PASS")
    else:
        _add(checks, "BLOCKED", "connector_live_preflight.status", "read-only connector live preflight target output is not PASS")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    results = data.get("read_check_results") if isinstance(data.get("read_check_results"), list) else []
    covered = {
        str(item.get("connector_id") or "")
        for item in results
        if isinstance(item, dict) and item.get("passed") is True and str(item.get("method") or "").upper() in {"GET", "HEAD"}
    }
    missing = sorted(required - covered)
    failed = [
        str(item.get("connector_id") or "")
        for item in results
        if isinstance(item, dict) and item.get("passed") is not True
    ]
    unsafe_methods = [
        str(item.get("connector_id") or "")
        for item in results
        if isinstance(item, dict) and str(item.get("method") or "").upper() not in {"GET", "HEAD"}
    ]
    ready_check = _check_status(payload, "live_preflight.ready")
    if not missing and not failed and not unsafe_methods and ready_check == "PASS":
        _add(checks, "PASS", "connector_live_preflight.coverage", "All required connectors passed read-only live checks")
        status = "PASS"
    else:
        problems = []
        if missing:
            problems.append("missing connectors: " + ", ".join(missing))
        if failed:
            problems.append("failed connectors: " + ", ".join(sorted(set(failed))))
        if unsafe_methods:
            problems.append("unsafe methods: " + ", ".join(sorted(set(unsafe_methods))))
        if ready_check != "PASS":
            problems.append("live_preflight.ready is not PASS")
        _add(checks, "REVISE", "connector_live_preflight.coverage", "; ".join(problems))
        status = "REVISE"
    return {
        "status": status if _status(payload) == "PASS" else _worst([status, _status(payload)]),
        "covered_connectors": sorted(covered),
        "missing_connectors": missing,
    }


def _validate_input_doctor(payload: dict[str, Any] | None, checks: list[dict[str, str]]) -> dict[str, Any]:
    if payload is None:
        return {"status": "BLOCKED"}
    _validate_secret_policy(payload, label="input_doctor", checks=checks, env_files_allowed=False)
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    discord_ready = str(data.get("discord_input_readiness") or "").upper() == "PASS"
    connector_ready = str(data.get("connector_input_readiness") or "").upper() == "PASS"
    blocked = data.get("blocked_input_ids") if isinstance(data.get("blocked_input_ids"), list) else []
    revise = data.get("revise_input_ids") if isinstance(data.get("revise_input_ids"), list) else []
    target_inputs = data.get("target_inputs") if isinstance(data.get("target_inputs"), list) else []
    detail_status_problems: list[str] = []
    detail_schema_problems: list[str] = []
    seen_input_ids: list[str] = []
    if not target_inputs:
        detail_schema_problems.append("target_inputs missing")
    for item in target_inputs:
        if not isinstance(item, dict):
            detail_schema_problems.append("malformed target input")
            continue
        item_id = str(item.get("id") or "unknown")
        seen_input_ids.append(item_id)
        item_status = str(item.get("status") or "REVISE").upper()
        if item_status != "PASS":
            detail_status_problems.append(f"{item_id}={item_status}")
        missing_fields = [
            field
            for field in ("gate_kind", "operator_supplied", "local_only", "target_only", "sensitive")
            if field not in item
        ]
        if missing_fields:
            detail_schema_problems.append(f"{item_id} missing " + ",".join(missing_fields))
        expected = EXPECTED_INPUT_DOCTOR_TARGET_INPUTS.get(item_id)
        if expected is None:
            detail_schema_problems.append(f"{item_id} unexpected")
            continue
        for field, expected_value in expected.items():
            actual = item.get(field)
            if actual != expected_value:
                detail_schema_problems.append(f"{item_id}.{field} expected {expected_value!r} got {actual!r}")
    duplicate_ids = sorted({item_id for item_id in seen_input_ids if seen_input_ids.count(item_id) > 1})
    if duplicate_ids:
        detail_schema_problems.append("duplicate target inputs: " + ", ".join(duplicate_ids))
    missing_ids = sorted(set(EXPECTED_INPUT_DOCTOR_TARGET_INPUTS) - set(seen_input_ids))
    if missing_ids:
        detail_schema_problems.append("missing target inputs: " + ", ".join(missing_ids))
    detail_problems = detail_schema_problems + detail_status_problems
    details_ready = not detail_problems
    if details_ready:
        _add(checks, "PASS", "input_doctor.target_input_details", "All detailed target inputs are PASS and classified")
    else:
        detail_check_status = "REVISE"
        if not detail_schema_problems and _status(payload) != "PASS":
            detail_check_status = "BLOCKED"
        _add(checks, detail_check_status, "input_doctor.target_input_details", "; ".join(detail_problems[:12]))
    if _status(payload) == "PASS" and discord_ready and connector_ready and not blocked and not revise and details_ready:
        _add(checks, "PASS", "input_doctor.target_inputs", "Input doctor proved Discord and connector target inputs are ready")
        status = "PASS"
    else:
        problems = []
        if _status(payload) != "PASS":
            problems.append("input doctor status is not PASS")
        if not discord_ready:
            problems.append("discord_input_readiness is not PASS")
        if not connector_ready:
            problems.append("connector_input_readiness is not PASS")
        if blocked:
            problems.append("blocked inputs: " + ", ".join(str(item) for item in blocked))
        if revise:
            problems.append("revise inputs: " + ", ".join(str(item) for item in revise))
        if detail_problems:
            problems.append("detail problems: " + "; ".join(detail_problems[:12]))
        failure_status = "BLOCKED" if _status(payload) == "BLOCKED" or (blocked and details_ready) else "REVISE"
        _add(checks, failure_status, "input_doctor.target_inputs", "; ".join(problems))
        status = failure_status
    return {
        "status": status,
        "discord_input_readiness": "PASS" if discord_ready else "BLOCKED",
        "connector_input_readiness": "PASS" if connector_ready else "BLOCKED",
        "target_input_ids": sorted(set(seen_input_ids)),
        "missing_target_input_ids": missing_ids,
    }


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, live-evidence, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _check_lines(checks: list[dict[str, str]]) -> str:
    return "\n".join(
        f"- `{check.get('status')}` `{check.get('name')}`: {check.get('message')}"
        for check in checks
    )


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    diagnostic_subcommands = data.get("diagnostic_subcommands") if isinstance(data.get("diagnostic_subcommands"), list) else []
    errors = payload.get("errors") if isinstance(payload.get("errors"), list) else []
    return (
        _frontmatter(date)
        + "# Marketing Live Evidence Bundle\n\n"
        + "## Summary\n\n"
        + f"Evidence bundle status: `{payload.get('status')}`. "
        + f"Complete agentic marketing team: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`. "
        + "This report imports saved redacted target output for the Single-Gateway-Bot V1 Discord roundtrip. Legacy sidecar evidence is optional and non-blocking for V1 unless explicitly supplied.\n\n"
        + "## Checks\n\n"
        + (_check_lines([check for check in checks if isinstance(check, dict)]) or "- No checks were evaluated.")
        + "\n\n"
        + "## Findings\n\n"
        + f"- Single Gateway user message id: `{data.get('single_gateway_user_message_id', '')}`.\n"
        + f"- Single Gateway bot reply id: `{data.get('single_gateway_bot_reply_id', '')}`.\n"
        + f"- Single Gateway route: `{data.get('single_gateway_route', '')}` / `{data.get('single_gateway_routing_reason', '')}`.\n"
        + f"- Workbench validation after roundtrip: `{data.get('single_gateway_workbench_validation_status', '')}`.\n"
        + f"- Visible sidecar required for V1: `{data.get('visible_sidecar_required')}`.\n"
        + (
            "\n".join(f"- Payload error: `{item}`" for item in errors[:8]) + "\n"
            if errors
            else "- Payload errors: none.\n"
        )
        + "- This bundle read saved JSON evidence only; it did not read env/auth files or call live systems.\n\n"
        + "## Decisions\n\n"
        + "- Treat missing Single-Gateway-Bot V1 target evidence as `BLOCKED`, not as local success.\n"
        + "- Treat secret-like values, raw response bodies, customer raw data, or incomplete coverage as `REVISE`.\n"
        + "- Keep V1 draft-only: publish, schedule, send, export, ads, CRM, support replies, and customer-data mutations remain held.\n\n"
        + "## Open Questions\n\n"
        + "- Which operator-owned directory should retain the redacted JSON evidence files for the next final acceptance run?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in next_actions[:12]) if next_actions else "- No follow-up commands were produced.")
        + "\n\n"
        + "## Diagnostic Subcommands\n\n"
        + "- These are inspection-only subcommands; operator-facing execution stays on the guarded target runner.\n"
        + (
            "\n".join(f"- `{item}`" for item in diagnostic_subcommands[:12])
            if diagnostic_subcommands
            else "- No diagnostic subcommands were produced."
        )
        + "\n"
    )


def build_evidence_bundle(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    evidence_dir: Path = DEFAULT_EVIDENCE_DIR,
    single_gateway_roundtrip_result: Path | None = None,
    sidecar_readiness_result: Path | None = None,
    visible_dispatch_bridge_result: Path | None = None,
    live_codex_smoke_result: Path | None = None,
    connector_live_preflight_result: Path | None = None,
    input_doctor_result: Path | None = None,
    bundle_output: Path | None = None,
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
    max_evidence_age_hours: float | None = DEFAULT_MAX_EVIDENCE_AGE_HOURS,
    evidence_public_key: Path | None = None,
    expected_signing_key_id: str | None = None,
    require_signature: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    evidence_dir = evidence_dir.expanduser()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        payload = {"status": "REVISE", "errors": ["date must be YYYY-MM-DD"], "secret_policy": _secret_policy()}
        _attach_claim_boundary(payload)
        return payload

    optional_legacy_inputs = {
        "sidecar_readiness": sidecar_readiness_result,
        "visible_dispatch_bridge": visible_dispatch_bridge_result,
        "live_codex_smoke": live_codex_smoke_result,
        "connector_live_preflight": connector_live_preflight_result,
        "input_doctor": input_doctor_result,
    }
    legacy_inputs_supplied = any(value is not None for value in optional_legacy_inputs.values())
    paths = {}
    if single_gateway_roundtrip_result is not None or not legacy_inputs_supplied:
        paths["single_gateway_roundtrip"] = (
            single_gateway_roundtrip_result.expanduser()
            if single_gateway_roundtrip_result
            else _default_path(evidence_dir, "single_gateway_roundtrip")
        )
    for key, value in optional_legacy_inputs.items():
        if value is not None:
            paths[key] = value.expanduser()
    checks: list[dict[str, str]] = []
    raw = {
        key: _read_evidence_file(path, label=key, checks=checks)
        for key, path in paths.items()
    }
    evidence_context = _validate_evidence_context(
        raw,
        checks,
        workbench=workbench,
        max_evidence_age_hours=max_evidence_age_hours,
        evidence_public_key=evidence_public_key.expanduser() if evidence_public_key else None,
        expected_signing_key_id=expected_signing_key_id,
        require_signature=require_signature,
    )
    single_gateway: dict[str, Any] = {
        "status": "INFO",
        "user_message_id": "",
        "bot_reply_id": "",
        "route": "",
        "routing_reason": "",
        "expected_marker_found": False,
        "workbench_validation_status": "",
        "workdir": "",
    }
    sidecar: dict[str, Any] = {"status": "INFO", "covered_agents": [], "missing_agents": []}
    visible_dispatch: dict[str, Any] = {
        "status": "INFO",
        "covered_agent_ids": [],
        "missing_agent_ids": [],
        "simulated_client_ids": False,
        "profile_handoffs": False,
        "runtime_disabled": False,
    }
    live_codex: dict[str, Any] = {"status": "INFO"}
    connector_live: dict[str, Any] = {"status": "INFO", "covered_connectors": [], "missing_connectors": []}
    input_doctor: dict[str, Any] = {"status": "INFO"}
    if "single_gateway_roundtrip" in raw:
        single_gateway = _validate_single_gateway_roundtrip(raw.get("single_gateway_roundtrip"), checks)
    if "sidecar_readiness" in raw:
        sidecar = _validate_sidecar(raw["sidecar_readiness"], checks)
    if "visible_dispatch_bridge" in raw:
        visible_dispatch = _validate_visible_dispatch(raw["visible_dispatch_bridge"], checks)
    if "live_codex_smoke" in raw:
        live_codex = _validate_live_codex(raw["live_codex_smoke"], checks, workbench=workbench)
    if "connector_live_preflight" in raw:
        connector_live = _validate_connector_live(raw["connector_live_preflight"], checks)
    if "input_doctor" in raw:
        input_doctor = _validate_input_doctor(raw["input_doctor"], checks)
    component_status = {}
    if "single_gateway_roundtrip" in raw:
        component_status["single_gateway_roundtrip"] = single_gateway["status"]
    for key, component in (
        ("sidecar_readiness", sidecar),
        ("visible_dispatch_bridge", visible_dispatch),
        ("live_codex_smoke", live_codex),
        ("connector_live_preflight", connector_live),
        ("input_doctor", input_doctor),
    ):
        if key in raw:
            component_status[key] = component["status"]
    status = _worst([str(check["status"]) for check in checks] + list(component_status.values()) + [evidence_context["status"]])
    output_bundle_path = (bundle_output.expanduser() if bundle_output else evidence_dir / "marketing-live-evidence-bundle.json")
    diagnostic_subcommands = [
        DIRECT_DIAGNOSTIC_SUBCOMMANDS[key]
        for key, component_state in component_status.items()
        if component_state != "PASS" and key in DIRECT_DIAGNOSTIC_SUBCOMMANDS
    ]

    payload: dict[str, Any] = {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "evidence_files": {key: str(path) for key, path in paths.items()},
        "component_status": component_status,
        "evidence_context": evidence_context,
        "checks": checks,
        "data": {
            "evidence_session_id": evidence_context.get("session_id", ""),
            "evidence_captured_at_min": evidence_context.get("captured_at_min", ""),
            "evidence_captured_at_max": evidence_context.get("captured_at_max", ""),
            "v1_required_evidence": list(V1_REQUIRED_EVIDENCE),
            "optional_legacy_evidence": sorted(key for key in raw if key not in V1_REQUIRED_EVIDENCE),
            "single_gateway_bot_v1": "single_gateway_roundtrip" in raw,
            "visible_sidecar_required": "single_gateway_roundtrip" not in raw,
            "internal_profiles_only": "single_gateway_roundtrip" in raw,
            "single_gateway_user_message_id": single_gateway.get("user_message_id", ""),
            "single_gateway_bot_reply_id": single_gateway.get("bot_reply_id", ""),
            "single_gateway_route": single_gateway.get("route", ""),
            "single_gateway_routing_reason": single_gateway.get("routing_reason", ""),
            "single_gateway_expected_marker_found": single_gateway.get("expected_marker_found") is True,
            "single_gateway_workbench_validation_status": single_gateway.get("workbench_validation_status", ""),
            "single_gateway_workdir": single_gateway.get("workdir", ""),
            "covered_agents": sidecar.get("covered_agents", []),
            "missing_agents": sidecar.get("missing_agents", []),
            "visible_dispatch_covered_agent_ids": visible_dispatch.get("covered_agent_ids", []),
            "visible_dispatch_missing_agent_ids": visible_dispatch.get("missing_agent_ids", []),
            "visible_dispatch_simulated_client_ids": visible_dispatch.get("simulated_client_ids", False),
            "visible_dispatch_profile_handoffs": visible_dispatch.get("profile_handoffs") is True,
            "visible_dispatch_runtime_disabled": visible_dispatch.get("runtime_disabled") is True,
            "covered_connectors": connector_live.get("covered_connectors", []),
            "missing_connectors": connector_live.get("missing_connectors", []),
            "live_codex_non_simulated": live_codex.get("simulated_codex_cli") is False
            and live_codex.get("expected_marker_found") is True,
            "live_codex_agentic_loop": live_codex.get("agentic_loop") is True,
            "live_codex_artifact_identity_status": live_codex.get("artifact_identity_status", ""),
            "live_codex_artifact_file_errors": live_codex.get("artifact_file_errors", []),
            "live_codex_covered_agent_ids": live_codex.get("covered_agent_ids", []),
            "live_codex_missing_agent_ids": live_codex.get("missing_agent_ids", []),
            "live_codex_additional_role_ids": live_codex.get("additional_role_ids", []),
            "live_codex_changed_artifact_count": len(live_codex.get("changed_artifacts", []))
            if isinstance(live_codex.get("changed_artifacts"), list)
            else 0,
            "live_codex_missing_loop_types": live_codex.get("missing_loop_types", []),
            "discord_input_readiness": input_doctor.get("discord_input_readiness", ""),
            "connector_input_readiness": input_doctor.get("connector_input_readiness", ""),
            "input_doctor_target_input_ids": input_doctor.get("target_input_ids", []),
            "input_doctor_missing_target_input_ids": input_doctor.get("missing_target_input_ids", []),
            "diagnostic_subcommands": diagnostic_subcommands,
            "evidence_signature_required": require_signature,
            "evidence_public_key": str(evidence_public_key.expanduser()) if evidence_public_key else "",
            "evidence_public_key_sha256": evidence_context.get("evidence_public_key_sha256", ""),
        },
        "next_actions": [],
        "claim_boundary": _claim_boundary(status),
        "secret_policy": _secret_policy(),
    }
    _sync_operator_state(
        payload,
        workbench=workbench,
        bundle_output=output_bundle_path,
        evidence_public_key=evidence_public_key,
        expected_signing_key_id=expected_signing_key_id,
    )
    written_report_path: Path | None = None
    if write_report:
        report_path = workbench / "ops" / "reports" / f"{date}-marketing-live-evidence-bundle-{status.lower()}.md"
        if report_path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"report already exists: {_rel(report_path, workbench)}")
        else:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
            payload["report"] = {"relative_path": _rel(report_path, workbench), "path": str(report_path)}
            written_report_path = report_path
            report_errors = validator.validate_markdown_file(report_path, workbench, template=False)
            if report_errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(report_errors)
    _sync_operator_state(
        payload,
        workbench=workbench,
        bundle_output=output_bundle_path,
        evidence_public_key=evidence_public_key,
        expected_signing_key_id=expected_signing_key_id,
    )
    if bundle_output:
        output_path = bundle_output.expanduser()
        output_path_error = _unsafe_evidence_path_error(output_path)
        if output_path_error:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(output_path_error)
        elif output_path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"bundle output already exists: {output_path}")
        else:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_payload = dict(payload)
            output_payload["bundle_output"] = {"path": str(output_path)}
            text = json.dumps(output_payload, indent=2, sort_keys=True, ensure_ascii=False)
            if _secret_like_text(text):
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).append("refusing to write bundle output because it appears to contain a secret")
            else:
                output_path.write_text(text + "\n", encoding="utf-8")
                payload["bundle_output"] = {"path": str(output_path)}
    _sync_operator_state(
        payload,
        workbench=workbench,
        bundle_output=output_bundle_path,
        evidence_public_key=evidence_public_key,
        expected_signing_key_id=expected_signing_key_id,
    )
    if written_report_path is not None:
        written_report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    parser.add_argument("--single-gateway-roundtrip-result", type=Path)
    parser.add_argument("--sidecar-readiness-result", type=Path)
    parser.add_argument("--visible-dispatch-bridge-result", type=Path)
    parser.add_argument("--live-codex-smoke-result", type=Path)
    parser.add_argument("--connector-live-preflight-result", type=Path)
    parser.add_argument("--input-doctor-result", type=Path)
    parser.add_argument("--bundle-output", type=Path)
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--max-evidence-age-hours", type=float, default=DEFAULT_MAX_EVIDENCE_AGE_HOURS)
    parser.add_argument("--evidence-public-key", type=Path)
    parser.add_argument("--expected-signing-key-id")
    parser.add_argument("--require-signature", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_evidence_bundle(
        workbench=Path(args.workbench),
        evidence_dir=args.evidence_dir,
        single_gateway_roundtrip_result=args.single_gateway_roundtrip_result,
        sidecar_readiness_result=args.sidecar_readiness_result,
        visible_dispatch_bridge_result=args.visible_dispatch_bridge_result,
        live_codex_smoke_result=args.live_codex_smoke_result,
        connector_live_preflight_result=args.connector_live_preflight_result,
        input_doctor_result=args.input_doctor_result,
        bundle_output=args.bundle_output,
        write_report=bool(args.write_report),
        date=str(args.date),
        overwrite=bool(args.overwrite),
        max_evidence_age_hours=float(args.max_evidence_age_hours),
        evidence_public_key=args.evidence_public_key,
        expected_signing_key_id=args.expected_signing_key_id,
        require_signature=bool(args.require_signature),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', '')}")
        for check in payload.get("checks", []):
            print(f"{check['status']} {check['name']}: {check['message']}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
