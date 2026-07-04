#!/usr/bin/env python3
"""Fail-closed live Codex delegate smoke for `/agent marketing-team ...`.

This script is deliberately not part of the normal offline PASS path. Without
``--enable-live`` or ``HERMES_ENABLE_MARKETING_TEAM_LIVE_CODEX_SMOKE=1`` it
returns BLOCKED and does not call Codex, read auth files, or touch connector
credentials. When explicitly enabled it runs the same marketing-team router path
as the offline smoke, but lets the orchestrator call the real Codex delegate
instead of a fake builder delegate.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping


PROJECT_HOME = Path(__file__).resolve().parents[1]
HERMES_AGENT_ROOT = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_CHANNEL_ID = "1519265058272575649"
DEFAULT_MESSAGE = (
    "/agent marketing-team Source-backed local AI campaign sprint for LinkedIn, "
    "Toilet Talk, newsletter, and customer-safe FAQ. Use source "
    "https://docs.vllm.ai/en/v0.12.0/ and keep everything draft-only."
)
DEFAULT_LOOP_MESSAGE = (
    "/agent marketing-team Starte den kompletten agentischen Marketing-Zyklus als "
    "Marketing Autopilot. Use source https://docs.vllm.ai/ and keep everything draft-only."
)
ENABLE_ENV = "HERMES_ENABLE_MARKETING_TEAM_LIVE_CODEX_SMOKE"
_TRUTHY = {"1", "true", "yes", "y", "on"}

if str(HERMES_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(HERMES_AGENT_ROOT))
if str(PROJECT_HOME) not in sys.path:
    sys.path.insert(0, str(PROJECT_HOME))

from gateway.codex_orchestrator import (  # noqa: E402
    ROUTE_DELEGATE_CODEX,
    execute_router_decision,
    route_discord_message,
)
from scripts import operator_marketing_team_smoke as offline_smoke  # noqa: E402
from scripts import operator_workbench_validate as validator  # noqa: E402


EXPECTED_ARTIFACT_TYPES = offline_smoke.EXPECTED_ARTIFACT_TYPES
REQUIRED_LOOP_ARTIFACT_TYPES = EXPECTED_ARTIFACT_TYPES | {
    "marketing-team-iteration",
    "marketing-approval-pack",
    "ops-report",
}
COMPLETE_TEAM_BLOCKED_GATES = [
    "human_approval_bridge",
    "visible_agent_client_ids",
    "visible_route_preflight",
    "sidecar_readiness",
    "read_only_connector_live_preflight",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]
NON_SIMULATED_GATE = "non_simulated_codex_gateway_smoke"


def _enabled(value: str | None) -> bool:
    return str(value or "").strip().lower() in _TRUTHY


def _secret_policy(*, live_enabled: bool) -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "discord_token_required": False,
        "codex_auth_required": live_enabled,
        "network_required": live_enabled,
    }


def _claim_boundary(status: str) -> dict[str, Any]:
    safe_claim = (
        "Live Codex delegate artifact smoke passed; no visible Discord team, connector preflight, signed final "
        "evidence, or external action is proven."
        if status == "PASS"
        else "No safe live-Codex marketing-team claim yet."
    )
    blocked_gates = list(COMPLETE_TEAM_BLOCKED_GATES)
    if status != "PASS":
        blocked_gates.insert(0, NON_SIMULATED_GATE)
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete visible/live marketing team from this live Codex artifact smoke.",
        "execution_scope": "explicit_live_codex_delegate_artifact_smoke_without_visible_discord_or_connectors",
        "status_pass_meaning": (
            "PASS means an explicitly enabled non-simulated Codex delegate returned required Workbench artifacts "
            "and validation. It does not prove visible Discord agents, sidecar readiness, connector auth/read, "
            "human approval, signed target evidence, final live acceptance, or external mutation."
        ),
        "blocked_gates": blocked_gates,
    }


def _status_from_failed_delegate(payload: Mapping[str, Any], delegate_meta: Mapping[str, Any]) -> str:
    error_text = " ".join(
        str(value or "")
        for value in (
            payload.get("error"),
            payload.get("status"),
            payload.get("next_action"),
            delegate_meta.get("error"),
            delegate_meta.get("next_action"),
        )
    ).lower()
    if any(
        token in error_text
        for token in (
            "codex cli not found",
            "codex bridge unavailable",
            "codex bridge returned",
            "codex bridge url",
            "workdir is not a git worktree",
            "workdir does not exist",
        )
    ):
        return "BLOCKED"
    return "REVISE"


def _artifact_identity_records(records: list[Any]) -> list[dict[str, Any]]:
    identities: list[dict[str, Any]] = []
    for item in records:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        path = Path(str(item.get("path") or ""))
        artifact_type = offline_smoke._read_frontmatter_type(path)
        if not artifact_type:
            continue
        try:
            raw_bytes = path.read_bytes()
            text = raw_bytes.decode("utf-8", errors="replace")
            _frontmatter, body = validator._parse_frontmatter(text)
            sections = validator._section_content(body)
        except OSError:
            raw_bytes = b""
            sections = {}
        provenance = sections.get("Agentic Provenance", "")
        relative = str(item.get("relative_path") or "").strip()
        if not relative:
            workdir = str(item.get("workdir") or "").strip()
            if workdir:
                try:
                    relative = path.resolve(strict=False).relative_to(Path(workdir).expanduser().resolve(strict=False)).as_posix()
                except (OSError, ValueError):
                    relative = ""
        identities.append(
            {
                "type": artifact_type,
                "relative_path": relative,
                "file_name": str(item.get("file_name") or path.name),
                "size": int(item.get("size") or 0),
                "sha256": hashlib.sha256(raw_bytes).hexdigest() if raw_bytes else "",
                "role_id": _provenance_value(provenance, "role_id"),
                "provenance_artifact_type": _provenance_value(provenance, "artifact_type"),
                "generation_mode": _provenance_value(provenance, "generation_mode"),
                "live_codex_worker": _provenance_value(provenance, "live_codex_worker"),
            }
        )
    identities.sort(key=lambda record: (str(record.get("type") or ""), str(record.get("relative_path") or "")))
    return identities


def _provenance_value(section: str, key: str) -> str:
    pattern = re.compile(rf"^\s*[-*]?\s*{re.escape(key)}\s*:\s*(.+?)\s*$", re.IGNORECASE)
    for line in section.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        value = match.group(1).strip()
        return value.strip("`").strip().strip("\"'")
    return ""


def evaluate_live_delegate_result(result: Mapping[str, Any] | None, *, require_loop: bool = False) -> dict[str, Any]:
    """Evaluate a real Codex delegate result without accepting simulations."""
    result = result or {}
    delegate_payload = offline_smoke._tool_payload(dict(result), "codex_delegate")
    delegate_meta = (
        delegate_payload.get("codex_delegate")
        if isinstance(delegate_payload.get("codex_delegate"), dict)
        else {}
    )
    if not isinstance(delegate_meta, dict):
        delegate_meta = {}

    changed_records = (
        delegate_payload.get("artifacts")
        if isinstance(delegate_payload.get("artifacts"), list)
        else []
    )
    changed_types = {
        offline_smoke._read_frontmatter_type(Path(str(item.get("path") or "")))
        for item in changed_records
        if isinstance(item, dict) and item.get("path")
    }
    changed_types.discard("")
    changed_artifacts = _artifact_identity_records(changed_records)
    validation = (
        delegate_payload.get("operator_workbench_validation")
        if isinstance(delegate_payload.get("operator_workbench_validation"), dict)
        else {}
    )
    if not isinstance(validation, dict):
        validation = {}

    expected_marker_found = delegate_meta.get("expected_marker_found") is True
    simulated_codex_cli = delegate_meta.get("simulated_codex_cli") is True
    validation_passed = str(validation.get("status") or "").upper() == "PASS"
    required_types = REQUIRED_LOOP_ARTIFACT_TYPES if require_loop else EXPECTED_ARTIFACT_TYPES
    missing_types = sorted(required_types - changed_types)
    artifact_set_label = "agentic loop" if require_loop else "campaign"
    checks = [
        {
            "name": "live_delegate.expected_marker",
            "status": "PASS" if expected_marker_found else "REVISE",
            "message": "Codex delegate reported the expected success marker"
            if expected_marker_found
            else "Codex delegate did not report the expected success marker",
        },
        {
            "name": "live_delegate.not_simulated",
            "status": "PASS" if not simulated_codex_cli else "REVISE",
            "message": "Delegate result is not marked as simulated"
            if not simulated_codex_cli
            else "Delegate result is marked simulated_codex_cli=true",
        },
        {
            "name": "live_delegate.workbench_validation",
            "status": "PASS" if validation_passed else "REVISE",
            "message": "Operator Workbench validation passed"
            if validation_passed
            else "Operator Workbench validation is missing or not PASS",
        },
        {
            "name": "live_delegate.changed_artifact_types",
            "status": "PASS" if not missing_types else "REVISE",
            "message": f"Live delegate changed the full {artifact_set_label} artifact set"
            if not missing_types
            else f"Live delegate did not change required {artifact_set_label} artifact type(s): "
            + ", ".join(missing_types),
        },
    ]
    status = "PASS" if all(check["status"] == "PASS" for check in checks) else _status_from_failed_delegate(delegate_payload, delegate_meta)
    return {
        "status": status,
        "checks": checks,
        "delegate": {
            "expected_marker_found": expected_marker_found,
            "simulated_codex_cli": simulated_codex_cli,
            "status": delegate_payload.get("status"),
            "error": delegate_payload.get("error") or delegate_meta.get("error") or "",
            "next_action": delegate_payload.get("next_action") or delegate_meta.get("next_action") or "",
        },
        "orchestrator_validation": {
            "status": validation.get("status"),
            "require_loop": require_loop,
            "changed_record_count": len(changed_records),
            "changed_types": sorted(changed_types),
            "changed_artifacts": changed_artifacts,
            "missing_types": missing_types,
        },
        "claim_boundary": _claim_boundary(status),
    }


async def run_smoke(
    *,
    source_workbench: Path = DEFAULT_WORKBENCH,
    message: str = "",
    channel_id: str = DEFAULT_CHANNEL_ID,
    enable_live: bool = False,
    require_loop: bool = False,
    keep_temp: bool = False,
) -> dict[str, Any]:
    live_enabled = enable_live or _enabled(os.environ.get(ENABLE_ENV))
    if not live_enabled:
        status = "BLOCKED"
        return {
            "status": status,
            "reason": f"live Codex delegate smoke requires explicit --enable-live or {ENABLE_ENV}=1",
            "next_actions": [
                "Run the offline marketing-team smoke for normal regression coverage.",
                "Enable this live smoke only after the operator intentionally wants a real Codex Bridge/CLI run.",
            ],
            "claim_boundary": _claim_boundary(status),
            "secret_policy": _secret_policy(live_enabled=False),
        }

    source_workbench = source_workbench.expanduser()
    if not source_workbench.is_dir():
        status = "BLOCKED"
        return {
            "status": status,
            "reason": f"source workbench missing: {source_workbench}",
            "claim_boundary": _claim_boundary(status),
            "secret_policy": _secret_policy(live_enabled=True),
        }

    temp_root = Path(tempfile.mkdtemp(prefix="hermes-marketing-team-live-codex-"))
    cleanup = not keep_temp
    old_registry = os.environ.get("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY")
    registry = temp_root / "artifact-registry.json"
    os.environ["HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY"] = str(registry)
    try:
        workbench = temp_root / "HermesOperatorWorkbench"
        offline_smoke._copy_workbench(source_workbench, workbench)
        manifest, profiles_root = offline_smoke._write_manifest_and_profile(temp_root)
        session_key = "operator-marketing-team-live-codex-smoke"
        user_message = message.strip() or (DEFAULT_LOOP_MESSAGE if require_loop else DEFAULT_MESSAGE)
        decision = route_discord_message(
            user_message,
            source=offline_smoke._source(channel_id),
            config=offline_smoke._config(workbench=workbench, manifest=manifest, profiles_root=profiles_root),
            session_key=session_key,
        )
        if decision.route != ROUTE_DELEGATE_CODEX:
            status = "REVISE"
            return {
                "status": status,
                "reason": "router did not delegate marketing-team request",
                "decision": {"route": decision.route, "reason": decision.reason},
                "temp_root": str(temp_root) if keep_temp else "",
                "claim_boundary": _claim_boundary(status),
                "secret_policy": _secret_policy(live_enabled=True),
            }

        try:
            result = await execute_router_decision(decision, session_key=session_key)
        except Exception as exc:  # pragma: no cover - defensive live gate
            status = "BLOCKED"
            return {
                "status": status,
                "reason": f"live Codex delegate raised {type(exc).__name__}: {str(exc)[:500]}",
                "decision": {
                    "route": decision.route,
                    "reason": decision.reason,
                    "workdir": decision.workdir,
                    "task_has_builder": "operator_marketing_team_run.py" in str(decision.task or ""),
                    "task_has_agentic_cycle": "operator_marketing_agentic_cycle.py" in str(decision.task or ""),
                },
                "temp_root": str(temp_root) if keep_temp else "",
                "claim_boundary": _claim_boundary(status),
                "secret_policy": _secret_policy(live_enabled=True),
            }

        evaluation = evaluate_live_delegate_result(result, require_loop=require_loop)
        return {
            "status": evaluation["status"],
            "decision": {
                "route": decision.route,
                "reason": decision.reason,
                "workdir": decision.workdir,
                "specialist_agent_id": decision.specialist_agent_id,
                "task_has_builder": "operator_marketing_team_run.py" in str(decision.task or ""),
                "task_has_agentic_cycle": "operator_marketing_agentic_cycle.py" in str(decision.task or ""),
            },
            "result": {
                "route": (result or {}).get("orchestrator", {}).get("route") if isinstance(result, dict) else "",
                "state": (result or {}).get("orchestrator", {}).get("state") if isinstance(result, dict) else "",
                "completed": (result or {}).get("completed") if isinstance(result, dict) else False,
                "final_response": (result or {}).get("final_response") if isinstance(result, dict) else "",
            },
            "evaluation": evaluation,
            "artifact_registry": {"path": str(registry), "exists": registry.exists()},
            "temp_root": str(temp_root) if keep_temp else "",
            "claim_boundary": _claim_boundary(str(evaluation["status"])),
            "secret_policy": _secret_policy(live_enabled=True),
        }
    finally:
        if old_registry is None:
            os.environ.pop("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", None)
        else:
            os.environ["HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY"] = old_registry
        if cleanup:
            shutil.rmtree(temp_root, ignore_errors=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-workbench", type=Path, default=DEFAULT_WORKBENCH)
    parser.add_argument("--message", default="")
    parser.add_argument("--channel-id", default=DEFAULT_CHANNEL_ID)
    parser.add_argument("--enable-live", action="store_true")
    parser.add_argument("--require-loop", action="store_true")
    parser.add_argument("--keep-temp", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = asyncio.run(
        run_smoke(
            source_workbench=args.source_workbench,
            message=str(args.message or ""),
            channel_id=str(args.channel_id),
            enable_live=bool(args.enable_live),
            require_loop=bool(args.require_loop),
            keep_temp=bool(args.keep_temp),
        )
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe live-Codex marketing-team claim yet.')}")
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
