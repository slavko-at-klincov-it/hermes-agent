#!/usr/bin/env python3
"""Run the target-only marketing-team live evidence sequence.

Default mode is dry/fail-closed: the command reports the target sequence but
does not run Discord, Codex, connector HTTP, or env-reading commands. With
``--enable-live`` it executes the target-only validation commands, captures
their JSON without printing raw stdout/stderr, rejects secret-like output, writes
redacted evidence files, imports the evidence bundle, and regenerates final
acceptance.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:
    from . import operator_marketing_path_safety as path_safety
    from . import operator_marketing_live_acceptance_pack as acceptance_pack
    from . import operator_marketing_live_evidence_bundle as evidence_bundle
    from . import operator_marketing_live_evidence_signature as evidence_signature
    from . import operator_marketing_live_target_command as target_command
    from . import operator_marketing_connector_live_preflight as connector_live
    from . import operator_marketing_team_readiness as team_readiness
    from . import operator_marketing_team_visible_agents as visible_agents
    from . import operator_workbench_validate as validator
except ImportError:  # CLI execution via python scripts/<tool>.py
    import operator_marketing_path_safety as path_safety  # type: ignore
    import operator_marketing_live_acceptance_pack as acceptance_pack  # type: ignore
    import operator_marketing_live_evidence_bundle as evidence_bundle  # type: ignore
    import operator_marketing_live_evidence_signature as evidence_signature  # type: ignore
    import operator_marketing_live_target_command as target_command  # type: ignore
    import operator_marketing_connector_live_preflight as connector_live  # type: ignore
    import operator_marketing_team_readiness as team_readiness  # type: ignore
    import operator_marketing_team_visible_agents as visible_agents  # type: ignore
    import operator_workbench_validate as validator  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_EVIDENCE_DIR = evidence_bundle.DEFAULT_EVIDENCE_DIR
DEFAULT_BUNDLE_OUTPUT = DEFAULT_EVIDENCE_DIR / "marketing-live-evidence-bundle.json"
DEFAULT_EVIDENCE_SIGNING_KEY = PROJECT_HOME / target_command.DEFAULT_EVIDENCE_SIGNING_KEY
DEFAULT_EVIDENCE_PUBLIC_KEY = PROJECT_HOME / target_command.DEFAULT_EVIDENCE_PUBLIC_KEY
DEFAULT_DATE = dt.date.today().isoformat()
STATUS_ORDER = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
COMPLETE_TEAM_BLOCKED_GATES = [
    "guarded_target_runner_sequence",
    "signed_target_evidence_bundle",
    "final_live_acceptance_pack",
]
Runner = Callable[[list[str], float], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class TargetStep:
    id: str
    title: str
    command: list[str]
    output_path: Path
    required_before_live: bool = False


def _secret_policy(
    *,
    target_subcommands_executed: bool = False,
    evidence_signing_key_file_read: bool = False,
) -> dict[str, bool]:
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
        "target_subcommands_executed": target_subcommands_executed,
        "target_subcommands_may_read_private_env": target_subcommands_executed,
        "evidence_signing_key_file_read": evidence_signing_key_file_read,
        "private_key_material_printed": False,
    }


def _claim_boundary(status: str) -> dict[str, Any]:
    normalized = str(status or "REVISE").upper()
    blocked_gates = list(COMPLETE_TEAM_BLOCKED_GATES)
    if normalized == "PASS":
        for gate in (
            "guarded_target_runner_sequence",
            "signed_target_evidence_bundle",
            "final_live_acceptance_pack",
        ):
            blocked_gates.remove(gate)
    safe_claim = (
        "Guarded target runner passed signed Single-Gateway-Bot V1 evidence capture and final acceptance."
        if normalized == "PASS"
        else "No safe guarded target-runner claim yet."
    )
    return {
        "complete_agentic_marketing_team": "PASS" if normalized == "PASS" else "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim 15 visible sidecar bots, social publishing, customer sends, ticket closure, connector mutation, or external mutation from this V1 runner.",
        "execution_scope": "single_gateway_bot_v1_guarded_live_target_runner",
        "status_pass_meaning": (
            "PASS means the guarded target runner executed the approved Single-Gateway-Bot V1 Discord roundtrip, captured signed redacted "
            "evidence, built a PASS evidence bundle, and regenerated a PASS final acceptance pack. It does not publish, "
            "schedule, send, export, or mutate external systems."
        ),
        "blocked_gates": blocked_gates,
    }


def _attach_claim_boundary(payload: dict[str, Any]) -> None:
    payload["claim_boundary"] = _claim_boundary(str(payload.get("status") or "REVISE").upper())


def _status(payload: dict[str, Any]) -> str:
    return str(payload.get("status") or "REVISE").upper()


def _worst(statuses: list[str]) -> str:
    result = "PASS"
    for status in statuses:
        normalized = str(status or "REVISE").upper()
        if STATUS_ORDER.get(normalized, 2) > STATUS_ORDER.get(result, 0):
            result = normalized
    return result


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _project_path(path: Path) -> Path:
    expanded = path.expanduser()
    return expanded if expanded.is_absolute() else PROJECT_HOME / expanded


def _q(value: Path | str) -> str:
    text = str(value)
    if re.match(r"^[A-Za-z0-9_./:=@+-]+$", text):
        return text
    return "'" + text.replace("'", "'\"'\"'") + "'"


def _safe_command(command: list[str]) -> str:
    return " ".join(_q(part) for part in command)


def _unique(values: list[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = str(value or "").strip()
        if cleaned and cleaned not in seen:
            result.append(cleaned)
            seen.add(cleaned)
    return result


def _command_sha256(command: list[str]) -> str:
    encoded = json.dumps(command, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _symlink_component(path: Path) -> Path | None:
    return path_safety.symlink_component(path)


def _unsafe_evidence_path_error(path: Path) -> str | None:
    expanded = path.expanduser()
    if evidence_bundle._protected_path(expanded):
        return f"refusing protected or symlink evidence path: {expanded}"
    symlink = _symlink_component(expanded)
    if symlink is not None:
        return (
            f"refusing protected or symlink evidence path: {expanded} "
            f"(symlink component: {symlink})"
        )
    return None


def _keypair_next_action(*, signing_key: Path, public_key: Path) -> str:
    return _safe_command(
        [
            "runtime/hermes/hermes-agent/.venv/bin/python",
            "scripts/operator_marketing_live_evidence_signature.py",
            "--create-keypair",
            "--private-key",
            str(signing_key),
            "--public-key",
            str(public_key),
            "--json",
        ]
    )


def _guarded_target_action(
    *,
    workbench: Path,
    bundle_output: Path,
    evidence_signing_key: Path | None,
    evidence_public_key: Path | None,
    target_python: str | None = None,
) -> str:
    return target_command.guarded_target_runner_command(
        workbench=workbench,
        bundle_output=bundle_output,
        evidence_signing_key=evidence_signing_key,
        evidence_public_key=evidence_public_key,
        target_python=target_python,
    )


def _sync_operator_state(
    payload: dict[str, Any],
    *,
    fallback_command: str,
    force_fallback: bool = False,
) -> None:
    if _status(payload) == "PASS":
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


def _new_evidence_session_id() -> str:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"marketing-live-{stamp}-{uuid.uuid4().hex[:8]}"


def _annotate_evidence(payload: dict[str, Any], *, session_id: str, step: TargetStep) -> dict[str, Any]:
    annotated = dict(payload)
    annotated["evidence_session_id"] = session_id
    annotated["evidence_step_id"] = step.id
    annotated["captured_at"] = evidence_bundle._now_utc_iso()
    annotated["evidence_source"] = "operator_marketing_live_target_runner"
    annotated["evidence_command_argv"] = list(step.command)
    annotated["evidence_command_sha256"] = _command_sha256(step.command)
    return annotated


def _default_steps(
    *,
    python: str,
    workbench: Path,
    evidence_dir: Path,
    manifest: Path,
    profiles_root: Path,
    runtime_config: Path,
    launch_agent: Path | None,
    discord_env_file: Path,
    connector_env_file: Path,
    live_preflight_plan: Path,
) -> list[TargetStep]:
    return [
        TargetStep(
            id="single_gateway_roundtrip",
            title="Prove Single-Gateway-Bot V1 Discord -> Codex -> Workbench roundtrip",
            command=[
                python,
                "scripts/discord_codex_single_gateway_smoke.py",
                "--guild-id",
                "1516381327212019722",
                "--channel-id",
                "1519265058272575649",
                "--sender",
                "safari",
                "--workbench",
                str(workbench),
                "--timeout",
                "180",
                "--ui-delay",
                "1",
                "--json",
            ],
            output_path=evidence_dir / evidence_bundle.REQUIRED_EVIDENCE["single_gateway_roundtrip"],
        ),
    ]


def _run_subprocess(command: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=PROJECT_HOME,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _extract_json(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if not stripped:
        return None
    try:
        payload = json.loads(stripped)
        return payload if isinstance(payload, dict) else None
    except json.JSONDecodeError:
        return None


def _clear_stale_evidence(paths: list[Path]) -> list[str]:
    errors: list[str] = []
    for path in paths:
        expanded = path.expanduser()
        path_error = _unsafe_evidence_path_error(expanded)
        if path_error:
            errors.append(path_error)
            continue
        if not expanded.exists():
            continue
        if not expanded.is_file():
            errors.append(f"refusing non-file evidence path: {expanded}")
            continue
        try:
            expanded.unlink()
        except OSError as exc:
            errors.append(f"could not remove stale evidence path {expanded}: {exc}")
    return errors


def _fingerprint_text(value: str) -> dict[str, Any]:
    text = value or ""
    return {
        "redacted": True,
        "length": len(text),
        "sha256": hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest(),
    }


def _redact_saved_evidence(value: Any, *, key: str = "") -> Any:
    normalized = str(key or "").strip().lower()
    if isinstance(value, dict):
        return {
            child_key: _redact_saved_evidence(child_value, key=str(child_key))
            for child_key, child_value in value.items()
        }
    if isinstance(value, list):
        return [_redact_saved_evidence(item) for item in value]
    if isinstance(value, str) and (normalized.endswith("_preview") or normalized == "preview"):
        return _fingerprint_text(value)
    return value


def _write_redacted_json(path: Path, payload: dict[str, Any]) -> str | None:
    path_error = _unsafe_evidence_path_error(path)
    if path_error:
        return path_error
    safe_payload = _redact_saved_evidence(payload)
    text = json.dumps(safe_payload, indent=2, sort_keys=True, ensure_ascii=False)
    if evidence_bundle._secret_like_text(text):
        return "refusing to write target evidence because it appears to contain a secret"
    forbidden = evidence_bundle._walk_for_forbidden_fields(safe_payload)
    if forbidden:
        return "refusing to write target evidence with raw/auth field(s): " + ", ".join(forbidden[:12])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    return None


def _step_report(
    step: TargetStep,
    *,
    status: str,
    message: str,
    returncode: int | None = None,
    evidence_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report = {
        "id": step.id,
        "title": step.title,
        "status": status,
        "message": message,
        "returncode": returncode,
        "command": _safe_command(step.command),
        "output_path": str(step.output_path),
    }
    if evidence_identity:
        report["evidence_identity"] = evidence_identity
    return report


def _verify_written_evidence(
    path: Path,
    *,
    session_id: str,
    step: TargetStep,
    evidence_public_key: Path | None = None,
    expected_signing_key_id: str | None = None,
) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return {"status": "REVISE", "message": f"written evidence could not be read back: {exc}"}
    if evidence_bundle._secret_like_text(text):
        return {"status": "REVISE", "message": "written evidence appears to contain a secret"}
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return {"status": "REVISE", "message": "written evidence is not valid JSON"}
    if not isinstance(payload, dict):
        return {"status": "REVISE", "message": "written evidence is not a JSON object"}
    forbidden = evidence_bundle._walk_for_forbidden_fields(payload)
    if forbidden:
        return {
            "status": "REVISE",
            "message": "written evidence contains raw/auth field(s): " + ", ".join(forbidden[:12]),
        }
    captured_at = str(payload.get("captured_at") or "")
    try:
        dt.datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
        captured_ok = True
    except ValueError:
        captured_ok = False
    expected_source = "operator_marketing_live_target_runner"
    problems: list[str] = []
    if str(payload.get("evidence_session_id") or "") != session_id:
        problems.append("evidence_session_id mismatch")
    if str(payload.get("evidence_step_id") or "") != step.id:
        problems.append("evidence_step_id mismatch")
    if str(payload.get("evidence_source") or "") != expected_source:
        problems.append("evidence_source mismatch")
    if not captured_ok:
        problems.append("captured_at is missing or invalid")
    command_argv = payload.get("evidence_command_argv")
    if command_argv != step.command:
        problems.append("evidence_command_argv mismatch")
    command_sha = str(payload.get("evidence_command_sha256") or "")
    expected_sha = _command_sha256(step.command)
    if command_sha != expected_sha:
        problems.append("evidence_command_sha256 mismatch")
    signature_status = "not_required"
    signature = payload.get(evidence_signature.SIGNATURE_FIELD)
    signature_public_key_sha256 = ""
    if evidence_public_key is not None:
        signature_status = "PASS"
        signature_problems = evidence_signature.verify_evidence_payload(
            payload,
            evidence_public_key,
            expected_key_id=expected_signing_key_id,
        )
        if signature_problems:
            signature_status = "REVISE"
            problems.extend(signature_problems)
        if isinstance(signature, dict):
            signature_public_key_sha256 = str(signature.get("public_key_sha256") or "")
    identity = {
        "status": "PASS" if not problems else "REVISE",
        "message": "written evidence identity matches target step" if not problems else "; ".join(problems),
        "evidence_session_id": str(payload.get("evidence_session_id") or ""),
        "evidence_step_id": str(payload.get("evidence_step_id") or ""),
        "evidence_source": str(payload.get("evidence_source") or ""),
        "evidence_command_sha256": command_sha,
        "evidence_signature_status": signature_status,
        "evidence_signature_public_key_sha256": signature_public_key_sha256,
        "captured_at": captured_at,
        "path": str(path),
    }
    return identity


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, live-target-runner, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _step_lines(steps: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for step in steps:
        identity = step.get("evidence_identity") if isinstance(step.get("evidence_identity"), dict) else {}
        identity_text = ""
        if identity:
            identity_text = (
                f" Evidence: session `{identity.get('evidence_session_id', '')}`,"
                f" step `{identity.get('evidence_step_id', '')}`,"
                f" command hash `{identity.get('evidence_command_sha256', '')}`,"
                f" signature `{identity.get('evidence_signature_status', '')}`."
            )
        lines.append(
            f"- `{step.get('status')}` `{step.get('id')}`: {step.get('message')}{identity_text} Command: `{step.get('command')}`"
        )
    return "\n".join(lines)


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    steps = payload.get("target_steps") if isinstance(payload.get("target_steps"), list) else []
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    deferred = data.get("deferred_next_actions") if isinstance(data.get("deferred_next_actions"), list) else []
    errors = payload.get("errors") if isinstance(payload.get("errors"), list) else []
    return (
        _frontmatter(date)
        + "# Marketing Live Target Runner\n\n"
        + "## Summary\n\n"
        + f"Target runner status: `{payload.get('status')}`. "
        + f"Single-Gateway-Bot V1 target proof: `{payload.get('status')}`. "
        + f"Final acceptance claim: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`. "
        + f"Evidence bundle: `{data.get('evidence_bundle_status')}`. "
        + f"Final acceptance: `{data.get('acceptance_status')}`.\n\n"
        + "## Checks\n\n"
        + (_step_lines([step for step in steps if isinstance(step, dict)]) or "- No target steps were evaluated.")
        + "\n\n"
        + "## Findings\n\n"
        + f"- Evidence directory: `{data.get('evidence_dir', '')}`.\n"
        + f"- Bundle output: `{data.get('bundle_output', '')}`.\n"
        + f"- Target subcommands executed: `{payload.get('secret_policy', {}).get('target_subcommands_executed')}`.\n"
        + f"- Deferred operator actions: `{data.get('deferred_next_action_count', 0)}`.\n"
        + (
            "\n".join(f"- Payload error: `{item}`" for item in errors[:8]) + "\n"
            if errors
            else "- Payload errors: none.\n"
        )
        + "- Raw target stdout/stderr is captured and scanned, not printed into this report.\n\n"
        + "## Decisions\n\n"
        + "- Require explicit `--enable-live` before any target-only command can execute.\n"
        + "- Reject secret-like output, raw response bodies, auth fields, and raw customer data before writing evidence.\n"
        + "- Keep publish, schedule, send, export, connector auth, ads, CRM, support, and customer-data mutations outside V1.\n\n"
        + "## Open Questions\n\n"
        + "- Is the one Hermes Gateway Discord bot, Codex Bridge, and Workbench path available in this target environment?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in actions[:12]) if actions else "- No follow-up commands were produced.")
        + "\n\n"
        + "## Deferred Follow-ups\n\n"
        + (
            "\n".join(f"- `{item}`" for item in deferred[:12])
            if deferred
            else "- No deferred follow-up commands were produced."
        )
        + "\n"
    )


def build_target_runner(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    evidence_dir: Path = DEFAULT_EVIDENCE_DIR,
    bundle_output: Path = DEFAULT_BUNDLE_OUTPUT,
    manifest: Path = team_readiness.DEFAULT_MANIFEST,
    profiles_root: Path = team_readiness.DEFAULT_PROFILES_ROOT,
    runtime_config: Path = team_readiness.DEFAULT_RUNTIME_CONFIG,
    launch_agent: Path | None = visible_agents.DEFAULT_LAUNCH_AGENT,
    discord_env_file: Path = visible_agents.DEFAULT_ENV_FILE,
    connector_env_file: Path = connector_live.DEFAULT_ENV_FILE,
    live_preflight_plan: Path = connector_live.DEFAULT_PREFLIGHT_TEMPLATE,
    evidence_signing_key: Path | None = DEFAULT_EVIDENCE_SIGNING_KEY,
    evidence_public_key: Path | None = DEFAULT_EVIDENCE_PUBLIC_KEY,
    expected_signing_key_id: str | None = None,
    enable_live: bool = False,
    python: str = "python3",
    timeout: float = 900.0,
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
    command_runner: Runner = _run_subprocess,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    evidence_dir = _project_path(evidence_dir)
    bundle_output = _project_path(bundle_output)
    evidence_signing_key = _project_path(evidence_signing_key) if evidence_signing_key else None
    evidence_public_key = _project_path(evidence_public_key) if evidence_public_key else None
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        payload = {"status": "REVISE", "errors": ["date must be YYYY-MM-DD"], "secret_policy": _secret_policy()}
        _attach_claim_boundary(payload)
        return payload

    target_python_errors = target_command.approved_target_python_errors(python)
    command_python = python if not target_python_errors else target_command.DEFAULT_TARGET_RUNNER_PYTHON.as_posix()
    steps = _default_steps(
        python=command_python,
        workbench=workbench,
        evidence_dir=evidence_dir,
        manifest=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        runtime_config=runtime_config.expanduser(),
        launch_agent=launch_agent.expanduser() if launch_agent else None,
        discord_env_file=discord_env_file.expanduser(),
        connector_env_file=connector_env_file.expanduser(),
        live_preflight_plan=live_preflight_plan.expanduser(),
    )
    step_reports: list[dict[str, Any]] = []
    diagnostic_subcommands = [_safe_command(step.command) for step in steps]
    guarded_target_rerun = _guarded_target_action(
        workbench=workbench,
        bundle_output=bundle_output,
        evidence_signing_key=evidence_signing_key,
        evidence_public_key=evidence_public_key,
        target_python=python,
    )
    default_key_guarded_target_rerun = _guarded_target_action(
        workbench=workbench,
        bundle_output=bundle_output,
        evidence_signing_key=DEFAULT_EVIDENCE_SIGNING_KEY,
        evidence_public_key=DEFAULT_EVIDENCE_PUBLIC_KEY,
        target_python=python,
    )

    if target_python_errors:
        for step in steps:
            step_reports.append(
                _step_report(
                    step,
                    status="REVISE",
                    message="Target command not executed because target python is not approved",
                )
            )
        payload: dict[str, Any] = {
            "status": "REVISE",
            "workbench": str(workbench),
            "date": date,
            "target_steps": step_reports,
            "component_status": {
                "evidence_bundle": "not_run",
                "acceptance_pack": "not_run",
            },
            "data": {
                "evidence_dir": str(evidence_dir),
                "bundle_output": str(bundle_output),
                "evidence_bundle_status": "not_run",
                "acceptance_status": "not_run",
                "target_python": str(python),
                "target_python_errors": target_python_errors,
                "diagnostic_subcommands": diagnostic_subcommands,
                "deferred_next_action_count": 0,
                "deferred_next_actions": [],
            },
            "next_actions": [
                _guarded_target_action(
                    workbench=workbench,
                    bundle_output=bundle_output,
                    evidence_signing_key=evidence_signing_key,
                    evidence_public_key=evidence_public_key,
                )
            ],
            "secret_policy": _secret_policy(target_subcommands_executed=False),
        }
    elif not enable_live:
        for step in steps:
            step_reports.append(
                _step_report(
                    step,
                    status="BLOCKED",
                    message="Target command not executed; pass --enable-live after target inputs and credentials are ready",
                )
            )
        payload: dict[str, Any] = {
            "status": "BLOCKED",
            "workbench": str(workbench),
            "date": date,
            "target_steps": step_reports,
            "data": {
                "evidence_dir": str(evidence_dir),
                "bundle_output": str(bundle_output),
                "evidence_bundle_status": "not_run",
                "acceptance_status": "not_run",
                "diagnostic_subcommands": diagnostic_subcommands,
                "deferred_next_action_count": 0,
                "deferred_next_actions": [],
            },
            "next_actions": [guarded_target_rerun],
            "secret_policy": _secret_policy(target_subcommands_executed=False),
        }
    else:
        stop_live = False
        evidence_session_id = _new_evidence_session_id()
        signing_identity: dict[str, str] = {}
        signing_errors: list[str] = []
        evidence_signing_key_file_read = False
        if evidence_signing_key is None:
            signing_errors.append("evidence signing key is required before target commands execute")
        if evidence_public_key is None:
            signing_errors.append("trusted evidence public key path is required before target commands execute")
        if evidence_signing_key is not None or evidence_public_key is not None:
            signing_errors.extend(
                evidence_signature.evidence_key_path_errors(
                    private_key_path=evidence_signing_key,
                    public_key_path=evidence_public_key,
                    require_dedicated_paths=True,
                    project_home=PROJECT_HOME,
                )
            )
        if not signing_errors and evidence_signing_key and not evidence_signing_key.is_file():
            signing_errors.append(f"evidence signing key is missing: {evidence_signing_key}")
        if not signing_errors and evidence_signing_key and evidence_public_key:
            try:
                signing_identity = evidence_signature.ensure_public_key_for_private(evidence_signing_key, evidence_public_key)
                evidence_signing_key_file_read = True
            except evidence_signature.EvidenceSignatureError as exc:
                signing_errors.append(str(exc))
        if signing_errors:
            step_reports = [
                _step_report(
                    step,
                    status="BLOCKED",
                    message="Target command not executed because signed evidence cannot be produced",
                )
                for step in steps
            ]
            payload = {
                "status": "BLOCKED",
                "workbench": str(workbench),
                "date": date,
                "target_steps": step_reports,
                "component_status": {
                    "evidence_bundle": "not_run",
                    "acceptance_pack": "not_run",
                },
                "data": {
                    "evidence_dir": str(evidence_dir),
                    "bundle_output": str(bundle_output),
                    "evidence_session_id": evidence_session_id,
                    "evidence_signing_key": str(evidence_signing_key or ""),
                    "evidence_public_key": str(evidence_public_key or ""),
                    "evidence_bundle_status": "not_run",
                    "acceptance_status": "not_run",
                    "signing_errors": signing_errors,
                    "diagnostic_subcommands": diagnostic_subcommands,
                    "deferred_next_action_count": 1,
                    "deferred_next_actions": [default_key_guarded_target_rerun],
                },
                "next_actions": [
                    _keypair_next_action(
                        signing_key=DEFAULT_EVIDENCE_SIGNING_KEY,
                        public_key=DEFAULT_EVIDENCE_PUBLIC_KEY,
                    )
                ],
                "secret_policy": _secret_policy(
                    target_subcommands_executed=False,
                    evidence_signing_key_file_read=evidence_signing_key_file_read,
                ),
            }
        else:
            clear_errors = _clear_stale_evidence([step.output_path for step in steps] + [bundle_output])
            if clear_errors:
                step_reports = [
                    _step_report(
                        step,
                        status="REVISE",
                        message="Target command not executed because stale evidence paths could not be cleared",
                    )
                    for step in steps
                ]
                payload = {
                    "status": "REVISE",
                    "workbench": str(workbench),
                    "date": date,
                    "target_steps": step_reports,
                    "component_status": {
                        "evidence_bundle": "not_run",
                        "acceptance_pack": "not_run",
                    },
                    "data": {
                        "evidence_dir": str(evidence_dir),
                        "bundle_output": str(bundle_output),
                        "evidence_session_id": evidence_session_id,
                        "evidence_signing_key": str(evidence_signing_key or ""),
                        "evidence_public_key": str(evidence_public_key or ""),
                        "evidence_public_key_sha256": signing_identity.get("public_key_sha256", ""),
                        "evidence_bundle_status": "not_run",
                        "acceptance_status": "not_run",
                        "clear_errors": clear_errors,
                        "diagnostic_subcommands": diagnostic_subcommands,
                        "deferred_next_action_count": 0,
                        "deferred_next_actions": [],
                    },
                    "next_actions": [guarded_target_rerun],
                    "secret_policy": _secret_policy(
                        target_subcommands_executed=False,
                        evidence_signing_key_file_read=evidence_signing_key_file_read,
                    ),
                }
            else:
                for step in steps:
                    if stop_live and not step.required_before_live:
                        step_reports.append(_step_report(step, status="BLOCKED", message="Skipped because a previous target step did not PASS"))
                        continue
                    try:
                        completed = command_runner(step.command, timeout)
                    except subprocess.TimeoutExpired:
                        step_reports.append(_step_report(step, status="BLOCKED", message="Target command timed out"))
                        stop_live = True
                        continue
                    except OSError as exc:
                        step_reports.append(_step_report(step, status="BLOCKED", message=f"Target command could not start: {exc}"))
                        stop_live = True
                        continue
                    combined_output = (completed.stdout or "") + "\n" + (completed.stderr or "")
                    if evidence_bundle._secret_like_text(combined_output):
                        step_reports.append(
                            _step_report(
                                step,
                                status="REVISE",
                                message="Target command output appears to contain a secret; evidence was not written",
                                returncode=completed.returncode,
                            )
                        )
                        stop_live = True
                        continue
                    parsed = _extract_json(completed.stdout or "")
                    if parsed is None:
                        step_reports.append(
                            _step_report(
                                step,
                                status="REVISE",
                                message="Target command did not emit a JSON object on stdout",
                                returncode=completed.returncode,
                            )
                        )
                        stop_live = True
                        continue
                    parsed = _annotate_evidence(parsed, session_id=evidence_session_id, step=step)
                    try:
                        parsed = evidence_signature.sign_evidence_payload(
                            parsed,
                            evidence_signing_key,
                            key_id=expected_signing_key_id,
                        )
                    except evidence_signature.EvidenceSignatureError as exc:
                        step_reports.append(
                            _step_report(
                                step,
                                status="BLOCKED",
                                message=f"Target evidence could not be signed: {exc}",
                                returncode=completed.returncode,
                            )
                        )
                        stop_live = True
                        continue
                    write_error = _write_redacted_json(step.output_path, parsed)
                    if write_error:
                        step_reports.append(_step_report(step, status="REVISE", message=write_error, returncode=completed.returncode))
                        stop_live = True
                        continue
                    evidence_identity = _verify_written_evidence(
                        step.output_path,
                        session_id=evidence_session_id,
                        step=step,
                        evidence_public_key=evidence_public_key,
                        expected_signing_key_id=expected_signing_key_id,
                    )
                    if evidence_identity.get("status") != "PASS":
                        step_reports.append(
                            _step_report(
                                step,
                                status="REVISE",
                                message=str(evidence_identity.get("message") or "Written evidence identity did not match target step"),
                                returncode=completed.returncode,
                                evidence_identity=evidence_identity,
                            )
                        )
                        stop_live = True
                        continue
                    command_status = _status(parsed)
                    if completed.returncode == 0 and command_status == "PASS":
                        step_reports.append(
                            _step_report(
                                step,
                                status="PASS",
                                message="Target command PASS evidence captured",
                                returncode=0,
                                evidence_identity=evidence_identity,
                            )
                        )
                    else:
                        step_status = "BLOCKED" if command_status == "BLOCKED" or completed.returncode == 2 else "REVISE"
                        step_reports.append(
                            _step_report(
                                step,
                                status=step_status,
                                message=f"Target command evidence captured with status={command_status} returncode={completed.returncode}",
                                returncode=completed.returncode,
                                evidence_identity=evidence_identity,
                            )
                        )
                        stop_live = True

                bundle_payload = evidence_bundle.build_evidence_bundle(
                    workbench=workbench,
                    evidence_dir=evidence_dir,
                    single_gateway_roundtrip_result=evidence_dir / evidence_bundle.REQUIRED_EVIDENCE["single_gateway_roundtrip"],
                    bundle_output=bundle_output,
                    write_report=write_report,
                    date=date,
                    overwrite=overwrite,
                    evidence_public_key=evidence_public_key,
                    expected_signing_key_id=expected_signing_key_id,
                    require_signature=True,
                )
                acceptance_payload: dict[str, Any]
                if _status(bundle_payload) == "PASS" and all(str(step.get("status") or "") == "PASS" for step in step_reports):
                    acceptance_payload = acceptance_pack.build_acceptance_pack(
                        workbench=workbench,
                        manifest=manifest.expanduser(),
                        profiles_root=profiles_root.expanduser(),
                        runtime_config=runtime_config.expanduser(),
                        launch_agent=launch_agent.expanduser() if launch_agent else None,
                        live_preflight_plan=live_preflight_plan.expanduser(),
                        evidence_bundle=bundle_output if bundle_output.is_file() else None,
                        evidence_public_key=evidence_public_key,
                        expected_signing_key_id=expected_signing_key_id,
                        write_report=write_report,
                        date=date,
                        overwrite=overwrite,
                    )
                else:
                    acceptance_payload = {"status": "BLOCKED", "next_actions": []}
                status = _worst(
                    [str(step.get("status") or "REVISE") for step in step_reports]
                    + [_status(bundle_payload), _status(acceptance_payload)]
                )
                acceptance_next_actions = _unique(
                    [str(item) for item in acceptance_payload.get("next_actions", [])]
                    if isinstance(acceptance_payload.get("next_actions"), list)
                    else []
                )
                current_next_actions = acceptance_next_actions[:1] if _status(acceptance_payload) != "PASS" else []
                if status != "PASS" and not current_next_actions:
                    current_next_actions = [guarded_target_rerun]
                deferred_next_actions = [
                    item for item in acceptance_next_actions[1:] if item not in current_next_actions
                ]
                payload = {
                    "status": status,
                    "workbench": str(workbench),
                    "date": date,
                    "target_steps": step_reports,
                    "component_status": {
                        "evidence_bundle": _status(bundle_payload),
                        "acceptance_pack": _status(acceptance_payload),
                    },
                    "data": {
                        "evidence_dir": str(evidence_dir),
                        "bundle_output": str(bundle_output),
                        "evidence_session_id": evidence_session_id,
                        "evidence_signing_key": str(evidence_signing_key or ""),
                        "evidence_public_key": str(evidence_public_key or ""),
                        "evidence_public_key_sha256": signing_identity.get("public_key_sha256", ""),
                        "evidence_bundle_status": _status(bundle_payload),
                        "acceptance_status": _status(acceptance_payload),
                        "bundle_report": bundle_payload.get("report", {}),
                        "acceptance_report": acceptance_payload.get("report", {}),
                        "diagnostic_subcommands": diagnostic_subcommands,
                        "deferred_next_action_count": len(deferred_next_actions),
                        "deferred_next_actions": deferred_next_actions,
                    },
                    "next_actions": current_next_actions,
                    "secret_policy": _secret_policy(
                        target_subcommands_executed=True,
                        evidence_signing_key_file_read=evidence_signing_key_file_read,
                    ),
                }

    written_report_path: Path | None = None
    force_fallback_action = False
    _attach_claim_boundary(payload)
    if write_report:
        report_path = workbench / "ops" / "reports" / f"{date}-marketing-live-target-runner-{payload['status'].lower()}.md"
        if report_path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"report already exists: {_rel(report_path, workbench)}")
            force_fallback_action = True
            _attach_claim_boundary(payload)
        else:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
            payload["report"] = {"relative_path": _rel(report_path, workbench), "path": str(report_path)}
            written_report_path = report_path
            errors = validator.validate_markdown_file(report_path, workbench, template=False)
            if errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(errors)
                force_fallback_action = True
                _attach_claim_boundary(payload)
    _sync_operator_state(payload, fallback_command=guarded_target_rerun, force_fallback=force_fallback_action)
    _attach_claim_boundary(payload)
    if written_report_path is not None:
        written_report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    parser.add_argument("--bundle-output", type=Path, default=DEFAULT_BUNDLE_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=team_readiness.DEFAULT_MANIFEST)
    parser.add_argument("--profiles-root", type=Path, default=team_readiness.DEFAULT_PROFILES_ROOT)
    parser.add_argument("--runtime-config", type=Path, default=team_readiness.DEFAULT_RUNTIME_CONFIG)
    parser.add_argument("--launch-agent", type=Path, default=visible_agents.DEFAULT_LAUNCH_AGENT)
    parser.add_argument("--no-launch-agent-check", action="store_true")
    parser.add_argument("--discord-env-file", type=Path, default=visible_agents.DEFAULT_ENV_FILE)
    parser.add_argument("--connector-env-file", type=Path, default=connector_live.DEFAULT_ENV_FILE)
    parser.add_argument("--live-preflight-plan", type=Path, default=connector_live.DEFAULT_PREFLIGHT_TEMPLATE)
    parser.add_argument("--evidence-signing-key", type=Path, default=DEFAULT_EVIDENCE_SIGNING_KEY)
    parser.add_argument("--evidence-public-key", type=Path, default=DEFAULT_EVIDENCE_PUBLIC_KEY)
    parser.add_argument("--expected-signing-key-id")
    parser.add_argument("--enable-live", action="store_true")
    parser.add_argument("--python", default="python3")
    parser.add_argument("--timeout", type=float, default=900.0)
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_target_runner(
        workbench=Path(args.workbench),
        evidence_dir=args.evidence_dir,
        bundle_output=args.bundle_output,
        manifest=args.manifest,
        profiles_root=args.profiles_root,
        runtime_config=args.runtime_config,
        launch_agent=None if args.no_launch_agent_check else args.launch_agent,
        discord_env_file=args.discord_env_file,
        connector_env_file=args.connector_env_file,
        live_preflight_plan=args.live_preflight_plan,
        evidence_signing_key=args.evidence_signing_key,
        evidence_public_key=args.evidence_public_key,
        expected_signing_key_id=args.expected_signing_key_id,
        enable_live=bool(args.enable_live),
        python=str(args.python),
        timeout=float(args.timeout),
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
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe guarded target-runner claim yet.')}")
        for step in payload.get("target_steps", []):
            print(f"{step['status']} {step['id']}: {step['message']}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
