#!/usr/bin/env python3
"""Offline Discord-facing smoke for a full marketing-team agentic loop.

The Codex CLI boundary is simulated, but the Discord fallback router,
specialist task text, workdir mapping, operator Workbench validation, artifact
discovery, and causal links are exercised through the real orchestrator path.

The smoke runs three routed `/agent marketing-team ...` messages against one
temporary Workbench:

1. campaign sprint
2. review/iteration
3. approval pack

It never reads env/auth files, calls Discord, calls Codex, publishes, sends,
exports, authenticates connectors, mutates customer systems, installs models,
or exposes services.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
HERMES_AGENT_ROOT = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_CHANNEL_ID = "1519265058272575649"
DEFAULT_SOURCE_URL = "https://example.com/operator-marketing-loop-smoke"
DEFAULT_DATE = "2026-06-27"
STEP_MESSAGES = (
    (
        "campaign",
        "/agent marketing-team Erstelle einen koordinierten Campaign Sprint als Draft fuer lokale KI Beratung mit Quellen.",
    ),
    (
        "iteration",
        "/agent marketing-team Ueberarbeite die Review Queue vom letzten Campaign Sprint.",
    ),
    (
        "approval",
        "/agent marketing-team Erstelle ein Freigabe-Paket fuer den besten Lead Asset.",
    ),
)
SCRIPT_PAYLOAD_KEYS = {
    "operator_marketing_team_run.py": "operator_marketing_team_run",
    "operator_marketing_team_iteration.py": "operator_marketing_team_iteration",
    "operator_marketing_approval_pack.py": "operator_marketing_approval_pack",
}
STEP_EXPECTED_TYPES = {
    "campaign": {"campaign-sprint-pack"},
    "iteration": {"marketing-team-iteration"},
    "approval": {"marketing-approval-pack"},
}
COMPLETE_TEAM_BLOCKED_GATES = [
    "visible_agent_client_ids",
    "visible_route_preflight",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]

if str(HERMES_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(HERMES_AGENT_ROOT))
if str(PROJECT_HOME) not in sys.path:
    sys.path.insert(0, str(PROJECT_HOME))

from gateway.codex_orchestrator import (  # noqa: E402
    ROUTE_DELEGATE_CODEX,
    execute_router_decision,
    route_discord_message,
)
from scripts import operator_marketing_team_smoke as one_shot_smoke  # noqa: E402
from scripts import operator_marketing_team_status as team_status  # noqa: E402


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "discord_client_started": False,
        "codex_called": False,
        "connector_authenticated": False,
        "live_publish_attempted": False,
        "customer_reply_sent": False,
        "ticket_closed": False,
        "customer_data_exported": False,
        "model_installed": False,
        "service_exposed": False,
        "customer_system_mutated": False,
        "network_required": False,
    }


def _claim_boundary(status: str) -> dict[str, Any]:
    safe_claim = (
        "Discord fallback routing and local draft loop passed with simulated Codex; no live agentic marketing team is proven."
        if status == "PASS"
        else "No safe Discord-facing marketing-loop claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete visible/live marketing team from this offline smoke.",
        "execution_scope": "offline_discord_fallback_smoke_with_simulated_codex_cli",
        "status_pass_meaning": (
            "PASS means fallback routing, changed Workbench artifacts, and causal local loop links passed while Codex and Discord were not live."
        ),
        "blocked_gates": COMPLETE_TEAM_BLOCKED_GATES,
    }


def _script_name(command: list[str]) -> str:
    for part in command:
        name = Path(part).name
        if name in SCRIPT_PAYLOAD_KEYS:
            return name
    return ""


def _insert_before_json(command: list[str], extra: list[str]) -> list[str]:
    index = command.index("--json") if "--json" in command else len(command)
    return command[:index] + extra + command[index:]


def _command_has_arg(command: list[str], flag: str) -> bool:
    return any(part == flag for part in command)


def _extract_loop_command(task: str) -> tuple[str, list[str]]:
    candidates = re.findall(r"`([^`]+)`", str(task or ""))
    for candidate in candidates:
        if not any(script in candidate for script in SCRIPT_PAYLOAD_KEYS):
            continue
        command = [
            DEFAULT_SOURCE_URL if part == "SOURCE_URL" else part
            for part in shlex.split(candidate)
        ]
        script = _script_name(command)
        if not script:
            continue
        extras: list[str] = []
        if not _command_has_arg(command, "--date"):
            extras.extend(["--date", DEFAULT_DATE])
        if script == "operator_marketing_team_run.py" and not _command_has_arg(command, "--slug"):
            extras.extend(["--slug", "loop-smoke-campaign"])
        if extras:
            command = _insert_before_json(command, extras)
        return script, command
    raise ValueError("router task does not contain a supported marketing-team loop helper command")


def _run_helper(command: list[str]) -> tuple[dict[str, Any], bool, str]:
    try:
        completed = one_shot_smoke._run(command, cwd=PROJECT_HOME, timeout=180)
    except Exception as exc:  # pragma: no cover - defensive smoke guard
        return {}, False, str(exc)
    try:
        payload = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        payload = {}
    passed = completed.returncode == 0 and payload.get("status") == "PASS"
    error = "" if passed else (completed.stderr.strip() or completed.stdout.strip())[:1000]
    return payload, passed, error


def _loop_delegate_factory(calls: list[dict[str, Any]]):
    def fake_delegate(args: dict[str, Any], **kwargs: Any) -> str:
        marker = str(args["expected_marker"])
        try:
            script, command = _extract_loop_command(str(args.get("task") or ""))
            helper_payload, helper_passed, error = _run_helper(command)
        except Exception as exc:  # pragma: no cover - defensive smoke guard
            script = ""
            command = []
            helper_payload = {}
            helper_passed = False
            error = str(exc)
        calls.append({"args": dict(args), "kwargs": dict(kwargs), "script": script, "command": command})
        result: dict[str, Any] = {
            "output": marker if helper_passed else error,
            "codex_delegate": {
                "expected_marker": marker,
                "expected_marker_found": helper_passed,
                "mode": args.get("mode"),
                "workdir": args.get("workdir"),
                "command": command,
                "script": script,
                "simulated_codex_cli": True,
            },
            "error": error,
        }
        payload_key = SCRIPT_PAYLOAD_KEYS.get(script)
        if payload_key:
            result[payload_key] = helper_payload
        return json.dumps(result, ensure_ascii=False)

    return fake_delegate


def _changed_types(delegate_payload: dict[str, Any]) -> set[str]:
    records = delegate_payload.get("artifacts") if isinstance(delegate_payload.get("artifacts"), list) else []
    return {
        one_shot_smoke._read_frontmatter_type(Path(str(item.get("path") or "")))
        for item in records
        if isinstance(item, dict) and item.get("path")
    } - {""}


def _helper_artifact_path(helper_payload: dict[str, Any], artifact_type: str) -> str:
    artifacts = helper_payload.get("artifacts") if isinstance(helper_payload.get("artifacts"), list) else []
    for artifact in artifacts:
        if isinstance(artifact, dict) and artifact.get("type") == artifact_type:
            return str(artifact.get("relative_path") or "")
    artifact = helper_payload.get("artifact") if isinstance(helper_payload.get("artifact"), dict) else {}
    if artifact_type in {"marketing-team-iteration", "marketing-approval-pack"}:
        return str(artifact.get("relative_path") or "")
    return ""


def _step_report(
    *,
    step_id: str,
    decision: Any,
    result: dict[str, Any] | None,
    delegate_payload: dict[str, Any],
    calls: list[dict[str, Any]],
) -> dict[str, Any]:
    latest_call = calls[-1] if calls else {}
    script = str(latest_call.get("script") or "")
    payload_key = SCRIPT_PAYLOAD_KEYS.get(script, "")
    helper_payload = delegate_payload.get(payload_key) if payload_key else {}
    if not isinstance(helper_payload, dict):
        helper_payload = {}
    delegate_meta = delegate_payload.get("codex_delegate") if isinstance(delegate_payload.get("codex_delegate"), dict) else {}
    validation = delegate_payload.get("operator_workbench_validation")
    if not isinstance(validation, dict):
        validation = {}
    changed = _changed_types(delegate_payload)
    expected_types = STEP_EXPECTED_TYPES[step_id]
    missing_changed_types = sorted(expected_types - changed)
    status = (
        "PASS"
        if (
            decision.route == ROUTE_DELEGATE_CODEX
            and delegate_meta.get("expected_marker_found") is True
            and helper_payload.get("status") == "PASS"
            and validation.get("status") == "PASS"
            and not missing_changed_types
            and (result or {}).get("completed") is True
        )
        else "FAIL"
    )
    helper_artifacts = helper_payload.get("artifacts") if isinstance(helper_payload.get("artifacts"), list) else []
    return {
        "id": step_id,
        "status": status,
        "decision": {
            "route": decision.route,
            "reason": decision.reason,
            "workdir": decision.workdir,
            "specialist_agent_id": decision.specialist_agent_id,
            "task_script": script,
        },
        "result": {
            "state": (result or {}).get("orchestrator", {}).get("state") if isinstance(result, dict) else "",
            "completed": (result or {}).get("completed") if isinstance(result, dict) else False,
        },
        "helper": {
            "payload_key": payload_key,
            "status": helper_payload.get("status"),
            "artifact_count": len(helper_artifacts) + (1 if isinstance(helper_payload.get("artifact"), dict) else 0),
            "campaign_run_path": _helper_artifact_path(helper_payload, "campaign-sprint-pack"),
            "artifact_path": _helper_artifact_path(helper_payload, next(iter(expected_types))),
        },
        "orchestrator_validation": {
            "status": validation.get("status"),
            "changed_types": sorted(changed),
            "missing_changed_types": missing_changed_types,
            "changed_artifact_error": validation.get("changed_artifact_error", ""),
        },
        "delegate": {
            "expected_marker_found": delegate_meta.get("expected_marker_found") is True,
            "simulated_codex_cli": delegate_meta.get("simulated_codex_cli") is True,
            "command": latest_call.get("command", []),
        },
    }


def _manifest_paths(run: dict[str, Any]) -> set[str]:
    records = run.get("manifest_artifacts") if isinstance(run.get("manifest_artifacts"), list) else []
    return {
        str(record.get("relative_path") or "")
        for record in records
        if isinstance(record, dict) and record.get("relative_path")
    }


def _causal_chain(workbench: Path, steps: list[dict[str, Any]]) -> dict[str, Any]:
    campaign_step = next((step for step in steps if step.get("id") == "campaign"), {})
    campaign_path = str((campaign_step.get("helper") or {}).get("campaign_run_path") or "")
    status_payload = team_status.build_status(workbench=workbench, require_runs=True, limit=20)
    runs = status_payload.get("runs") if isinstance(status_payload.get("runs"), list) else []
    iterations = status_payload.get("iterations") if isinstance(status_payload.get("iterations"), list) else []
    approvals = status_payload.get("approvals") if isinstance(status_payload.get("approvals"), list) else []
    run = next((item for item in runs if isinstance(item, dict) and item.get("path") == campaign_path), {})
    iteration = next(
        (item for item in iterations if isinstance(item, dict) and item.get("source_run_path") == campaign_path),
        {},
    )
    approval = next(
        (item for item in approvals if isinstance(item, dict) and item.get("source_run_path") == campaign_path),
        {},
    )
    selected_asset = str(approval.get("selected_asset_path") or "")
    asset_ok = bool(selected_asset and selected_asset in _manifest_paths(run))
    ok = bool(campaign_path and run and iteration and approval and asset_ok and status_payload.get("status") == "PASS")
    return {
        "status": "PASS" if ok else "FAIL",
        "campaign_run_path": campaign_path,
        "iteration_path": str(iteration.get("path") or ""),
        "approval_path": str(approval.get("path") or ""),
        "selected_asset_path": selected_asset,
        "selected_asset_in_campaign_manifest": asset_ok,
        "team_status": {
            "status": status_payload.get("status"),
            "run_count": status_payload.get("run_count"),
            "iteration_count": status_payload.get("iteration_count"),
            "approval_count": status_payload.get("approval_count"),
            "errors": status_payload.get("errors", []),
        },
    }


async def run_smoke(
    *,
    source_workbench: Path = DEFAULT_WORKBENCH,
    channel_id: str = DEFAULT_CHANNEL_ID,
    keep_temp: bool = False,
) -> dict[str, Any]:
    source_workbench = source_workbench.expanduser()
    if not source_workbench.is_dir():
        status = "FAIL"
        return {
            "status": status,
            "reason": f"source workbench missing: {source_workbench}",
            "claim_boundary": _claim_boundary(status),
            "secret_policy": _secret_policy(),
        }

    temp_root = Path(tempfile.mkdtemp(prefix="hermes-marketing-team-loop-smoke-"))
    cleanup = not keep_temp
    old_registry = os.environ.get("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY")
    registry = temp_root / "artifact-registry.json"
    os.environ["HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY"] = str(registry)
    try:
        workbench = temp_root / "HermesOperatorWorkbench"
        one_shot_smoke._copy_workbench(source_workbench, workbench)
        manifest, profiles_root = one_shot_smoke._write_manifest_and_profile(temp_root)
        config = one_shot_smoke._config(workbench=workbench, manifest=manifest, profiles_root=profiles_root)
        calls: list[dict[str, Any]] = []
        delegate_handler = _loop_delegate_factory(calls)
        steps: list[dict[str, Any]] = []
        for step_id, message in STEP_MESSAGES:
            session_key = f"operator-marketing-team-loop-smoke-{step_id}"
            decision = route_discord_message(
                message,
                source=one_shot_smoke._source(channel_id),
                config=config,
                session_key=session_key,
            )
            if decision.route != ROUTE_DELEGATE_CODEX:
                steps.append(
                    {
                        "id": step_id,
                        "status": "FAIL",
                        "decision": {"route": decision.route, "reason": decision.reason},
                        "reason": "router did not delegate marketing-team loop step",
                    }
                )
                continue
            before_calls = len(calls)
            result = await execute_router_decision(
                decision,
                session_key=session_key,
                delegate_handler=delegate_handler,
            )
            delegate_payload = one_shot_smoke._tool_payload(result or {}, "codex_delegate")
            step_calls = calls[before_calls:]
            steps.append(
                _step_report(
                    step_id=step_id,
                    decision=decision,
                    result=result,
                    delegate_payload=delegate_payload,
                    calls=step_calls,
                )
            )
        causal_chain = _causal_chain(workbench, steps)
        status_ok = all(step.get("status") == "PASS" for step in steps) and causal_chain.get("status") == "PASS"
        status = "PASS" if status_ok else "FAIL"
        return {
            "status": status,
            "workbench": str(workbench),
            "steps": steps,
            "causal_chain": causal_chain,
            "delegate": {
                "calls": len(calls),
                "scripts": [str(call.get("script") or "") for call in calls],
                "simulated_codex_cli": True,
            },
            "artifact_registry": {"path": str(registry), "exists": registry.exists()},
            "temp_root": str(temp_root) if keep_temp else "",
            "claim_boundary": _claim_boundary(status),
            "secret_policy": _secret_policy(),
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
    parser.add_argument("--channel-id", default=DEFAULT_CHANNEL_ID)
    parser.add_argument("--keep-temp", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = asyncio.run(
        run_smoke(
            source_workbench=args.source_workbench,
            channel_id=str(args.channel_id),
            keep_temp=bool(args.keep_temp),
        )
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe Discord-facing marketing-loop claim yet.')}")
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
