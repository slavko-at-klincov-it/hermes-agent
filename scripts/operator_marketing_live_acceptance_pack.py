#!/usr/bin/env python3
"""Build the no-secret Single-Gateway-Bot V1 live acceptance pack.

This command is the operator-facing evidence matrix for the V1 claim: one real
Hermes Gateway Discord bot, internal specialist profiles, Codex delegation,
Workbench validation, and no external mutation. It aggregates existing readiness
gates without reading env/auth files, without authenticating connectors, and
without performing live mutations. Separate visible sidecar bots are legacy
diagnostics, not hard gates.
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
    from . import hermes_discord_agent_members as members
    from . import operator_marketing_live_evidence_bundle as evidence_bundle_tool
    from . import operator_marketing_live_target_command as target_command
    from . import operator_marketing_connector_live_preflight as connector_live
    from . import operator_marketing_connector_readiness as connector_readiness
    from . import operator_marketing_team_readiness as team_readiness
    from . import operator_marketing_team_status as team_status
    from . import operator_marketing_team_visible_agents as visible_agents
    from . import operator_workbench_validate as validator
except ImportError:  # CLI execution via python scripts/<tool>.py
    import hermes_discord_agent_members as members  # type: ignore
    import operator_marketing_live_evidence_bundle as evidence_bundle_tool  # type: ignore
    import operator_marketing_live_target_command as target_command  # type: ignore
    import operator_marketing_connector_live_preflight as connector_live  # type: ignore
    import operator_marketing_connector_readiness as connector_readiness  # type: ignore
    import operator_marketing_team_readiness as team_readiness  # type: ignore
    import operator_marketing_team_status as team_status  # type: ignore
    import operator_marketing_team_visible_agents as visible_agents  # type: ignore
    import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
STATUS_ORDER = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
REQUIRED_OPERATOR_APPROVAL_STATEMENT = (
    "I explicitly approve the public complete agentic marketing team claim after reviewing the signed target evidence."
)
SAFE_OPERATOR_APPROVAL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@:-]{0,79}$")


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "connector_auth_attempted": False,
        "live_mutation_attempted": False,
        "read_only_http_attempted": False,
    }


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    return (lowered or "marketing-live-acceptance")[:90].strip("-") or "marketing-live-acceptance"


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _q(value: Any) -> str:
    return shlex.quote(str(value))


def _report_evidence_bundle_reference(evidence_bundle: Path | None) -> str:
    if evidence_bundle is None:
        return ""
    parts = evidence_bundle.expanduser().parts
    root_parts = validator.LIVE_EVIDENCE_BUNDLE_ROOT.parts
    for idx in range(0, len(parts) - len(root_parts) + 1):
        if parts[idx : idx + len(root_parts)] == root_parts:
            return "/".join(parts[idx:])
    return str(evidence_bundle.expanduser())


def _bundle_root_start(parts: tuple[str, ...]) -> int | None:
    root_parts = validator.LIVE_EVIDENCE_BUNDLE_ROOT.parts
    for idx in range(0, len(parts) - len(root_parts) + 1):
        if (
            parts[idx : idx + len(root_parts)] == root_parts
            and len(parts) > idx + len(root_parts)
        ):
            return idx
    return None


def _has_symlink_component_from(path: Path, start_idx: int) -> bool:
    parts = path.parts
    for end_idx in range(start_idx + 1, len(parts) + 1):
        if Path(*parts[:end_idx]).is_symlink():
            return True
    return False


def _evidence_bundle_path_errors(path: Path) -> list[str]:
    expanded = path.expanduser()
    reference = str(expanded)
    parts = expanded.parts
    bundle_root_start = _bundle_root_start(parts)
    errors: list[str] = []
    if "\\" in reference or "~" in reference:
        errors.append("evidence bundle path must not contain backslashes or ~")
    if expanded.suffix != ".json":
        errors.append("evidence bundle path must be a JSON file")
    if bundle_root_start is None:
        errors.append(
            "evidence bundle path must be under "
            f"{validator.LIVE_EVIDENCE_BUNDLE_ROOT.as_posix()}/"
        )
    if validator.PROTECTED_PATH_RE.search(reference):
        errors.append(
            "evidence bundle path must not reference protected auth, token, secret, raw customer, or key paths"
        )
    if expanded.is_symlink():
        errors.append("evidence bundle path must not be a symlink")
    if bundle_root_start is not None and _has_symlink_component_from(
        expanded,
        bundle_root_start,
    ):
        errors.append(
            "evidence bundle path must not contain symlink components under the canonical evidence root"
        )
    return errors


def _check(payload: dict[str, Any], name: str) -> dict[str, Any] | None:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    for check in checks:
        if isinstance(check, dict) and check.get("name") == name:
            return check
    return None


def _status(payload: dict[str, Any]) -> str:
    return str(payload.get("status") or "REVISE").upper()


def _worst(statuses: list[str]) -> str:
    result = "PASS"
    for status in statuses:
        normalized = str(status or "REVISE").upper()
        if STATUS_ORDER.get(normalized, 2) > STATUS_ORDER.get(result, 0):
            result = normalized
    return result


def _gate(name: str, status: str, evidence: str, next_command: str) -> dict[str, str]:
    return {
        "name": name,
        "status": status,
        "evidence": evidence,
        "next_command": next_command,
    }


def _operator_approval_status(
    *,
    technical_status: str,
    operator_approval_id: str,
    operator_approval_statement: str,
    errors: list[str],
) -> str:
    if technical_status != "PASS":
        return "BLOCKED"
    has_id = bool(operator_approval_id.strip())
    has_statement = bool(operator_approval_statement.strip())
    if not has_id and not has_statement:
        return "PASS"
    if not has_id:
        errors.append("operator approval id is required when an approval statement is supplied")
        return "REVISE"
    operator_id = operator_approval_id.strip()
    if (
        not SAFE_OPERATOR_APPROVAL_ID_RE.fullmatch(operator_id)
        or evidence_bundle_tool._secret_like_text(operator_id)
        or validator.PROTECTED_PATH_RE.search(operator_id)
    ):
        errors.append("operator approval id must be a safe non-secret identifier")
        return "REVISE"
    if operator_approval_statement.strip() != REQUIRED_OPERATOR_APPROVAL_STATEMENT:
        errors.append("operator approval statement must match exactly")
        return "REVISE"
    return "PASS"


def _claim_boundary(
    *,
    technical_status: str,
    operator_approval_status: str,
    acceptance_status: str | None = None,
) -> dict[str, Any]:
    technical_pass = technical_status == "PASS" and (acceptance_status is None or acceptance_status == "PASS")
    complete_status = "PASS" if technical_pass else "BLOCKED"
    blocked_gates: list[str] = []
    if not technical_pass:
        blocked_gates.append("final_live_acceptance_pack")
    if complete_status == "PASS":
        safe_claim = (
            "Single-Gateway-Bot V1 live acceptance passed with one real Hermes Discord bot, internal specialist profiles, "
            "Codex delegation, and Workbench artifact validation. This still does not publish, schedule, send, export, or mutate external systems."
        )
    elif technical_pass:
        safe_claim = "Technical final live acceptance passed."
    else:
        safe_claim = "No safe complete-team claim yet."
    return {
        "complete_agentic_marketing_team": complete_status,
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim 15 visible sidecar bots, social publishing, customer sends, ticket closure, connector mutation, or external mutation from Single-Gateway-Bot V1 acceptance.",
        "execution_scope": "single_gateway_bot_v1_live_acceptance",
        "status_pass_meaning": (
            "status=PASS and complete_agentic_marketing_team=PASS mean the Single-Gateway-Bot V1 technical live acceptance gates passed."
        ),
        "required_operator_approval_statement": "not required for Single-Gateway-Bot V1 technical PASS",
        "blocked_gates": blocked_gates,
    }


def _route_preflight_payload(*, manifest: Path, profiles_root: Path) -> dict[str, Any]:
    report = members.Report()
    try:
        manifest_payload, agents = members.load_agents(manifest)
        scoped = members.scoped_agents(agents, tuple(team_readiness.REQUIRED_MARKETING_AGENT_IDS), report)
        members.validate_manifest(
            manifest_payload,
            scoped,
            report,
            require_client_ids=False,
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


def _read_evidence_bundle(
    path: Path | None,
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    evidence_public_key: Path | None = None,
    expected_signing_key_id: str | None = None,
) -> dict[str, Any] | None:
    if path is None:
        return None
    checks: list[dict[str, str]] = []
    path_errors = _evidence_bundle_path_errors(path)
    if path_errors:
        checks.append(
            {
                "status": "REVISE",
                "name": "live_evidence_bundle.path",
                "message": "; ".join(path_errors),
            }
        )
    else:
        checks.append(
            {
                "status": "PASS",
                "name": "live_evidence_bundle.path",
                "message": "Evidence bundle path is canonical for the live acceptance claim surface",
            }
        )
    payload = evidence_bundle_tool._read_evidence_file(path.expanduser(), label="live_evidence_bundle", checks=checks)
    status = _worst([str(check.get("status") or "REVISE") for check in checks] or ["REVISE"])
    if payload is None:
        return {"status": status, "checks": checks, "component_status": {}, "data": {}}
    if _status(payload) != "PASS":
        checks.append(
            {
                "status": _status(payload),
                "name": "live_evidence_bundle.status",
                "message": "Evidence bundle result is not PASS",
            }
        )
    component_status = payload.get("component_status") if isinstance(payload.get("component_status"), dict) else {}
    required_components = {"single_gateway_roundtrip"}
    missing_pass = sorted(
        component
        for component in required_components
        if str(component_status.get(component) or "").upper() != "PASS"
    )
    if missing_pass:
        checks.append(
            {
                "status": "REVISE",
                "name": "live_evidence_bundle.components",
                "message": "Evidence bundle component(s) are not PASS: " + ", ".join(missing_pass),
            }
        )
    else:
        checks.append(
            {
                "status": "PASS",
                "name": "live_evidence_bundle.components",
                "message": "Required Single-Gateway-Bot V1 evidence bundle component is PASS",
            }
        )
    evidence_context = payload.get("evidence_context") if isinstance(payload.get("evidence_context"), dict) else {}
    if evidence_context.get("status") == "PASS" and str(evidence_context.get("session_id") or "").strip():
        checks.append(
            {
                "status": "PASS",
                "name": "live_evidence_bundle.session_context",
                "message": "Evidence bundle proves one correlated target-runner session",
            }
        )
    else:
        checks.append(
            {
                "status": "REVISE",
                "name": "live_evidence_bundle.session_context",
                "message": "Evidence bundle is missing PASS evidence_context with a shared session id",
            }
        )
    data = payload.get("data", {}) if isinstance(payload.get("data"), dict) else {}
    bundle_checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []

    evidence_files = payload.get("evidence_files") if isinstance(payload.get("evidence_files"), dict) else {}
    required_evidence_files = {"single_gateway_roundtrip"}
    missing_evidence_files = sorted(
        key
        for key in required_evidence_files
        if not isinstance(evidence_files.get(key), str) or not str(evidence_files.get(key) or "").strip()
    )
    if evidence_public_key is None:
        checks.append(
            {
                "status": "REVISE",
                "name": "live_evidence_bundle.evidence_signatures",
                "message": "Trusted evidence public key is required for final acceptance",
            }
        )
    elif missing_evidence_files:
        checks.append(
            {
                "status": "REVISE",
                "name": "live_evidence_bundle.evidence_signatures",
                "message": "Evidence bundle is missing target evidence file references: "
                + ", ".join(missing_evidence_files),
            }
        )
    else:
        rebuilt_payload = evidence_bundle_tool.build_evidence_bundle(
            workbench=workbench,
            single_gateway_roundtrip_result=Path(str(evidence_files["single_gateway_roundtrip"])),
            evidence_public_key=evidence_public_key,
            expected_signing_key_id=expected_signing_key_id,
            require_signature=True,
        )
        rebuilt_signature_failures = [
            str(check.get("name") or "")
            for check in rebuilt_payload.get("checks", [])
            if isinstance(check, dict)
            and str(check.get("name") or "").startswith("evidence.")
            and str(check.get("name") or "").endswith(".signature")
            and str(check.get("status") or "").upper() != "PASS"
        ]
        if _status(rebuilt_payload) == "PASS":
            checks.append(
                {
                    "status": "PASS",
                    "name": "live_evidence_bundle.evidence_signatures",
                    "message": "Final acceptance independently verified signed target evidence files",
                }
            )
            payload = rebuilt_payload
            component_status = payload.get("component_status") if isinstance(payload.get("component_status"), dict) else {}
            evidence_context = payload.get("evidence_context") if isinstance(payload.get("evidence_context"), dict) else {}
            data = payload.get("data", {}) if isinstance(payload.get("data"), dict) else {}
            bundle_checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
        else:
            details = rebuilt_signature_failures[:8] or [f"rebuilt bundle status={_status(rebuilt_payload)}"]
            checks.append(
                {
                    "status": "REVISE",
                    "name": "live_evidence_bundle.evidence_signatures",
                    "message": "Signed target evidence did not independently verify: " + ", ".join(details),
                }
            )

    def bundle_check_status(name: str) -> str:
        for check in bundle_checks:
            if isinstance(check, dict) and check.get("name") == name:
                return str(check.get("status") or "REVISE").upper()
        return "MISSING"

    required_command_checks = [
        "evidence.single_gateway_roundtrip.command_shape",
    ]
    missing_command_checks = [
        name
        for name in required_command_checks
        if bundle_check_status(name) != "PASS"
    ]
    if missing_command_checks:
        checks.append(
            {
                "status": "REVISE",
                "name": "live_evidence_bundle.command_provenance",
                "message": "Evidence bundle is missing approved command provenance checks: "
                + ", ".join(missing_command_checks),
            }
        )
    else:
        checks.append(
            {
                "status": "PASS",
                "name": "live_evidence_bundle.command_provenance",
                    "message": "Evidence bundle includes approved command provenance for the Single-Gateway-Bot V1 target component",
            }
        )

    target_context = (
        evidence_context.get("target_context")
        if isinstance(evidence_context.get("target_context"), dict)
        else {}
    )
    target_context_values = (
        target_context.get("context")
        if isinstance(target_context.get("context"), dict)
        else {}
    )
    target_context_problems: list[str] = []
    if bundle_check_status("evidence.target_context") != "PASS":
        target_context_problems.append("missing PASS evidence.target_context check")
    if str(target_context.get("status") or "").upper() != "PASS":
        target_context_problems.append("evidence_context.target_context is not PASS")
    expected_workbench = str(workbench.expanduser())
    if str(target_context_values.get("workbench") or "") != expected_workbench:
        target_context_problems.append("target context workbench does not match acceptance workbench")
    if target_context_problems:
        checks.append(
            {
                "status": "REVISE",
                "name": "live_evidence_bundle.target_context",
                "message": "; ".join(target_context_problems),
            }
        )
    else:
        checks.append(
            {
                "status": "PASS",
                "name": "live_evidence_bundle.target_context",
                "message": "Evidence bundle imports one shared target command context bound to the acceptance Workbench",
            }
        )

    required_signature_checks = [
        "evidence.single_gateway_roundtrip.signature",
    ]
    missing_signature_checks = [
        name
        for name in required_signature_checks
        if bundle_check_status(name) != "PASS"
    ]
    if missing_signature_checks:
        checks.append(
            {
                "status": "REVISE",
                "name": "live_evidence_bundle.signature_provenance",
                "message": "Evidence bundle is missing verified Ed25519 signature checks: "
                + ", ".join(missing_signature_checks),
            }
        )
    else:
        checks.append(
            {
                "status": "PASS",
                "name": "live_evidence_bundle.signature_provenance",
                "message": "Evidence bundle includes verified Ed25519 signature for the Single-Gateway-Bot V1 target component",
            }
        )

    identity_problems: list[str] = []
    if bundle_check_status("single_gateway_roundtrip.identity") != "PASS":
        identity_problems.append("single_gateway_roundtrip.identity is not PASS")
    if data.get("single_gateway_bot_v1") is not True:
        identity_problems.append("single_gateway_bot_v1 flag missing")
    if data.get("visible_sidecar_required") is not False:
        identity_problems.append("visible_sidecar_required must be false")
    if data.get("internal_profiles_only") is not True:
        identity_problems.append("internal_profiles_only flag missing")
    if not re.fullmatch(r"\d{15,25}", str(data.get("single_gateway_user_message_id") or "")):
        identity_problems.append("single Gateway user message id missing or malformed")
    if not re.fullmatch(r"\d{15,25}", str(data.get("single_gateway_bot_reply_id") or "")):
        identity_problems.append("single Gateway bot reply id missing or malformed")
    if str(data.get("single_gateway_route") or "") != "delegate_codex":
        identity_problems.append("single Gateway route is not delegate_codex")
    if str(data.get("single_gateway_routing_reason") or "") != "discord_agent_fallback":
        identity_problems.append("single Gateway routing reason is not discord_agent_fallback")
    if data.get("single_gateway_expected_marker_found") is not True:
        identity_problems.append("Codex Bridge expected marker was not found")
    if str(data.get("single_gateway_workbench_validation_status") or "").upper() != "PASS":
        identity_problems.append("Workbench validation did not PASS after the single Gateway roundtrip")
    if str(data.get("evidence_session_id") or "") != str(evidence_context.get("session_id") or ""):
        identity_problems.append("data evidence_session_id does not match evidence_context")
    if identity_problems:
        checks.append(
            {
                "status": "REVISE",
                "name": "live_evidence_bundle.identity",
                "message": "; ".join(identity_problems),
            }
        )
    else:
        checks.append(
            {
                "status": "PASS",
                "name": "live_evidence_bundle.identity",
                "message": "Evidence bundle proves one real Hermes Gateway bot, internal specialist routing, Codex delegation, and Workbench validation",
            }
        )
    result_status = _worst([str(check.get("status") or "REVISE") for check in checks] + [_status(payload)])
    return {
        "status": result_status,
        "path": str(path.expanduser()),
        "checks": checks,
        "component_status": component_status,
        "data": payload.get("data", {}) if isinstance(payload.get("data"), dict) else {},
        "evidence_context": evidence_context,
        "secret_policy": payload.get("secret_policy", {}) if isinstance(payload.get("secret_policy"), dict) else {},
    }


def _evidence_component(evidence_payload: dict[str, Any] | None, component: str) -> bool:
    if not evidence_payload or _status(evidence_payload) != "PASS":
        return False
    component_status = evidence_payload.get("component_status") if isinstance(evidence_payload.get("component_status"), dict) else {}
    return str(component_status.get(component) or "").upper() == "PASS"


def _activation_runner_command(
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
        str(workbench),
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--runtime-config",
        str(runtime_config),
    ]
    if launch_agent is None:
        parts.append("--no-launch-agent-check")
    else:
        parts.extend(["--launch-agent", str(launch_agent)])
    if connector_config is not None:
        parts.extend(["--connector-config", str(connector_config)])
    if performance_snapshot is not None:
        parts.extend(["--performance-snapshot", str(performance_snapshot)])
    if live_preflight_plan is not None:
        parts.extend(["--live-preflight-plan", str(live_preflight_plan)])
    if evidence_bundle is not None:
        parts.extend(["--evidence-bundle", str(evidence_bundle)])
    parts.extend(["--write-report", "--overwrite", "--json"])
    return " ".join(_q(part) for part in parts)


def _sync_operator_state(
    payload: dict[str, Any],
    *,
    activation_command: str,
    readiness_tiers: dict[str, Any],
    gate_status: str,
    operator_approval_status: str,
) -> None:
    status = _status(payload)
    payload["next_actions"] = [] if status == "PASS" else [activation_command]
    data = payload.get("data")
    if isinstance(data, dict):
        fallback = readiness_tiers.get("complete_agentic_marketing_team")
        if not fallback:
            fallback = "BLOCKED" if status == "BLOCKED" else "REVISE"
        technical_status = str(data.get("technical_live_acceptance") or "")
        if not technical_status:
            technical_status = "PASS" if status == "PASS" and gate_status == "PASS" else fallback
        data["technical_live_acceptance"] = technical_status
        data["complete_agentic_marketing_team"] = (
            "PASS" if status == "PASS" and technical_status == "PASS" and operator_approval_status == "PASS" else fallback
        )
        payload["claim_boundary"] = _claim_boundary(
            technical_status=technical_status,
            operator_approval_status=operator_approval_status,
            acceptance_status=status,
        )


def _hard_gates(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    readiness_payload: dict[str, Any],
    visible_payload: dict[str, Any],
    route_preflight_payload: dict[str, Any],
    connector_payload: dict[str, Any],
    live_preflight_payload: dict[str, Any],
    status_payload: dict[str, Any],
    evidence_payload: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    tiers = readiness_payload.get("tiers") if isinstance(readiness_payload.get("tiers"), dict) else {}
    single_gateway_evidence_pass = _evidence_component(evidence_payload, "single_gateway_roundtrip")
    guarded_target_command = target_command.guarded_target_runner_command(workbench=workbench)

    return [
        _gate(
            "draft_scaffold",
            str(tiers.get("draft_scaffold") or "REVISE"),
            "operator_marketing_team_readiness.py tier",
            "python3 scripts/operator_marketing_team_readiness.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --target draft-scaffold --json",
        ),
        _gate(
            "local_agentic_loop",
            str(tiers.get("local_agentic_loop") or "REVISE"),
            "campaign run, iteration, approval, provenance, and draft-only safety tier",
            "python3 scripts/operator_marketing_team_status.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --require-runs --json",
        ),
        _gate(
            "internal_specialist_route_preflight",
            _status(route_preflight_payload),
            "No-secret route-preflight proved internal specialist aliases, profile contracts, installed skills, route table, and synthetic guards"
            if _status(route_preflight_payload) == "PASS"
            else "Internal specialist routing must pass route-preflight before Single-Gateway-Bot V1 acceptance is allowed",
            "python3 scripts/hermes_discord_agent_members.py route-preflight --agent-id marketing-team --agent-id marketing-strategy --agent-id audience-research --agent-id campaign-planner --agent-id copywriter --agent-id social-distribution --agent-id podcast-producer --agent-id newsletter-editor --agent-id growth-analytics --agent-id customer-insights --agent-id seo-content --agent-id ads-planner --agent-id email-lifecycle --agent-id community-pr --agent-id revops-automation --json",
        ),
        _gate(
            "single_gateway_discord_roundtrip",
            "PASS" if single_gateway_evidence_pass else "BLOCKED",
            "Signed evidence bundle proved a real Discord user message, Hermes Gateway bot reply, Codex delegation, and Workbench validation"
            if single_gateway_evidence_pass
            else "Single-Gateway-Bot V1 roundtrip has not been proven by signed target evidence",
            guarded_target_command,
        ),
        _gate(
            "no_live_mutation_approval",
            "PASS" if not any(run.get("live_status") == "approved_for_live" for run in status_payload.get("runs", []) if isinstance(run, dict)) else "REVISE",
            "V1 must remain draft-only until a separate live workflow is approved",
            "python3 scripts/operator_marketing_team_readiness.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --json",
        ),
    ]


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, live-acceptance, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    gates = payload.get("hard_gates") if isinstance(payload.get("hard_gates"), list) else []
    gate_lines = [
        f"- `{gate['name']}`: `{gate['status']}` - {gate['evidence']}"
        for gate in gates
        if isinstance(gate, dict)
    ]
    followups = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    errors = payload.get("errors") if isinstance(payload.get("errors"), list) else []
    blocked_gates = claim_boundary.get("blocked_gates") if isinstance(claim_boundary.get("blocked_gates"), list) else []
    blocked_gates_value = "[]" if not blocked_gates else ", ".join(str(gate) for gate in blocked_gates)
    operator_approval_id = str(data.get("operator_approval_id") or "").strip()
    approval_statement = str(data.get("operator_approval_required_statement") or REQUIRED_OPERATOR_APPROVAL_STATEMENT)
    evidence_session_id = str(data.get("live_evidence_session_id") or "").strip()
    evidence_public_key_sha256 = str(data.get("evidence_public_key_sha256") or "").strip()
    return (
        _frontmatter(date)
        + "# Single-Gateway-Bot V1 Live Acceptance Pack\n\n"
        + "## Summary\n\n"
        + f"Complete marketing-team acceptance status: `{payload.get('status')}`. "
        + f"Draft scaffold: `{data.get('draft_scaffold')}`. "
        + f"Local agentic loop: `{data.get('local_agentic_loop')}`. "
        + f"Technical live acceptance: `{data.get('technical_live_acceptance')}`. "
        + f"Operator approval gate: `{data.get('explicit_operator_approval')}`. "
        + f"Complete agentic marketing team: `{data.get('complete_agentic_marketing_team')}`.\n\n"
        + "## Claim Boundary\n\n"
        + f"- complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}\n"
        + f"- safe_claim={claim_boundary.get('safe_claim', 'No safe complete-team claim yet.')}\n"
        + f"- unsafe_claim={claim_boundary.get('unsafe_claim', 'Do not claim 15 visible sidecar bots or external mutations from Single-Gateway-Bot V1 acceptance.')}\n"
        + f"- status_pass_meaning={claim_boundary.get('status_pass_meaning', 'status=PASS is technical only unless complete_agentic_marketing_team=PASS is also present.')}\n"
        + f"- blocked_gates={blocked_gates_value}\n\n"
        + "## Operator Approval\n\n"
        + f"- technical_live_acceptance={data.get('technical_live_acceptance', 'BLOCKED')}\n"
        + f"- explicit_operator_approval={data.get('explicit_operator_approval', 'BLOCKED')} (not required for Single-Gateway-Bot V1 technical PASS)\n"
        + f"- operator_approval_id={operator_approval_id}\n"
        + f"- evidence_session_id={evidence_session_id}\n"
        + f"- evidence_public_key_sha256={evidence_public_key_sha256}\n"
        + "- required_statement=not required for Single-Gateway-Bot V1 technical PASS\n"
        + "- live_action_scope=No publish, schedule, send, export, connector auth, ads, CRM, support, customer-data, model-install, or model-exposure mutation is authorized by this approval.\n\n"
        + "## Checks\n\n"
        + ("\n".join(gate_lines) if gate_lines else "- No hard gates were evaluated.")
        + "\n\n"
        + "## Findings\n\n"
        + "- This pack aggregates existing no-secret readiness gates only.\n"
        + f"- Live evidence bundle: `{data.get('live_evidence_bundle_reference') or data.get('live_evidence_bundle_path', '')}`.\n"
        + (
            "\n".join(f"- Payload error: `{item}`" for item in errors[:8]) + "\n"
            if errors
            else "- Payload errors: none.\n"
        )
        + "- It does not read env/auth files, does not authenticate connectors, does not start Discord clients, and does not call Codex.\n"
        + "- PASS requires signed target-environment evidence for one real Hermes Gateway Discord bot roundtrip, internal specialist routing, Codex delegation, and Workbench validation.\n\n"
        + "## Decisions\n\n"
        + "- Keep specialist profiles and `/agent ...` aliases internal for V1; visible sidecar bots are archived as optional diagnostics, not PASS gates.\n"
        + "- Keep all publish, schedule, send, export, connector auth, ads, CRM, support, customer-data, model-install, and model-exposure actions held.\n"
        + "- Use this report as the operator checklist for the next live acceptance run.\n\n"
        + "## Open Questions\n\n"
        + "- Which optional archived sidecar diagnostics, if any, should be retained for a later multi-bot version?\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in followups[:10]) if followups else "- No follow-up commands were produced.")
        + "\n"
    )


def build_acceptance_pack(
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
    evidence_public_key: Path | None = evidence_bundle_tool.DEFAULT_EVIDENCE_PUBLIC_KEY,
    expected_signing_key_id: str | None = None,
    operator_approval_id: str = "",
    operator_approval_statement: str = "",
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    errors: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    if errors:
        return {"status": "REVISE", "errors": errors, "secret_policy": _secret_policy()}

    readiness_payload = team_readiness.build_readiness(
        workbench=workbench,
        manifest=manifest.expanduser(),
        profiles_root=profiles_root.expanduser(),
        runtime_config=runtime_config.expanduser(),
        target="complete-agentic-team",
    )
    status_payload = team_status.build_status(workbench=workbench, require_runs=False)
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
    evidence_payload = _read_evidence_bundle(
        evidence_bundle,
        workbench=workbench,
        evidence_public_key=evidence_public_key.expanduser() if evidence_public_key else None,
        expected_signing_key_id=expected_signing_key_id,
    )

    gates = _hard_gates(
        workbench=workbench,
        readiness_payload=readiness_payload,
        visible_payload=visible_payload,
        route_preflight_payload=route_preflight_payload,
        connector_payload=connector_payload,
        live_preflight_payload=live_preflight_payload,
        status_payload=status_payload,
        evidence_payload=evidence_payload,
    )
    gate_status = _worst([gate["status"] for gate in gates])
    readiness_gate_status = _worst(
        [
            str((next((gate for gate in gates if gate["name"] == "draft_scaffold"), {}) or {}).get("status") or "REVISE"),
            str((next((gate for gate in gates if gate["name"] == "local_agentic_loop"), {}) or {}).get("status") or "REVISE"),
        ]
    )
    visible_component_status = "INFO"
    connector_component_status = "INFO"
    live_preflight_component_status = "INFO"
    evidence_statuses = [_status(evidence_payload)] if evidence_payload else []
    component_status = _worst(
        [
            readiness_gate_status,
            _status(status_payload),
            _status(route_preflight_payload),
            visible_component_status,
            connector_component_status,
            live_preflight_component_status,
            gate_status,
        ]
        + evidence_statuses
    )
    technical_status = "PASS" if component_status == "PASS" and gate_status == "PASS" else component_status
    approval_errors: list[str] = []
    operator_approval_status = _operator_approval_status(
        technical_status=technical_status,
        operator_approval_id=operator_approval_id,
        operator_approval_statement=operator_approval_statement,
        errors=approval_errors,
    )
    if operator_approval_status == "REVISE":
        component_status = _worst([component_status, "REVISE"])
    evidence_data = evidence_payload.get("data", {}) if isinstance(evidence_payload, dict) and isinstance(evidence_payload.get("data"), dict) else {}
    evidence_context = (
        evidence_payload.get("evidence_context", {})
        if isinstance(evidence_payload, dict) and isinstance(evidence_payload.get("evidence_context"), dict)
        else {}
    )
    live_evidence_session_id = str(
        evidence_data.get("evidence_session_id") or evidence_context.get("session_id") or ""
    ).strip()
    evidence_public_key_sha256 = str(
        evidence_data.get("evidence_public_key_sha256")
        or evidence_context.get("evidence_public_key_sha256")
        or ""
    ).strip()
    first_non_pass_gate = next((gate for gate in gates if gate["status"] != "PASS"), None)
    deferred_gate_command_count = sum(1 for gate in gates if gate["status"] != "PASS")
    activation_command = target_command.guarded_target_runner_command(
        workbench=workbench,
        bundle_output=evidence_bundle.expanduser() if evidence_bundle else target_command.DEFAULT_BUNDLE_OUTPUT,
    )
    tiers = readiness_payload.get("tiers") if isinstance(readiness_payload.get("tiers"), dict) else {}
    payload: dict[str, Any] = {
        "status": component_status,
        "workbench": str(workbench),
        "date": date,
        "hard_gates": gates,
        "component_status": {
            "team_readiness": readiness_gate_status,
            "team_status": _status(status_payload),
            "visible_agents_archived_for_v1": _status(visible_payload),
            "route_preflight": _status(route_preflight_payload),
            "connector_readiness_optional": _status(connector_payload),
            "connector_live_preflight_optional": _status(live_preflight_payload),
            "live_evidence_bundle": _status(evidence_payload) if evidence_payload else "not_supplied",
        },
        "data": {
            "draft_scaffold": tiers.get("draft_scaffold"),
            "local_agentic_loop": tiers.get("local_agentic_loop"),
            "technical_live_acceptance": technical_status,
            "explicit_operator_approval": operator_approval_status,
            "operator_approval_id": operator_approval_id.strip(),
            "operator_approval_required_statement": REQUIRED_OPERATOR_APPROVAL_STATEMENT,
            "live_evidence_session_id": live_evidence_session_id,
            "evidence_public_key_sha256": evidence_public_key_sha256,
            "complete_agentic_marketing_team": (
                "PASS"
                if technical_status == "PASS" and operator_approval_status == "PASS"
                else tiers.get("complete_agentic_marketing_team")
            ),
            "team_run_count": status_payload.get("run_count"),
            "iteration_count": status_payload.get("iteration_count"),
            "approval_count": status_payload.get("approval_count"),
            "connector_local_feedback_contract": connector_payload.get("data", {}).get("local_feedback_contract_status")
            if isinstance(connector_payload.get("data"), dict)
            else None,
            "live_preflight_plan": str(plan) if plan else "",
            "live_evidence_bundle_path": str(evidence_bundle.expanduser()) if evidence_bundle else "",
            "live_evidence_bundle_reference": _report_evidence_bundle_reference(evidence_bundle),
            "evidence_public_key": str(evidence_public_key.expanduser()) if evidence_public_key else "",
            "first_non_pass_gate": str(first_non_pass_gate.get("name") or "") if first_non_pass_gate else "",
            "deferred_gate_command_count": deferred_gate_command_count,
            "route_preflight_check_count": len(route_preflight_payload.get("checks", []))
            if isinstance(route_preflight_payload.get("checks"), list)
            else 0,
        },
        "live_evidence_bundle": evidence_payload or {},
        "next_actions": [],
        "claim_boundary": _claim_boundary(
            technical_status=technical_status,
            operator_approval_status=operator_approval_status,
            acceptance_status=component_status,
        ),
        "secret_policy": _secret_policy(),
    }
    if approval_errors:
        payload.setdefault("errors", []).extend(approval_errors)
    _sync_operator_state(
        payload,
        activation_command=activation_command,
        readiness_tiers=tiers,
        gate_status=gate_status,
        operator_approval_status=operator_approval_status,
    )
    written_report_path: Path | None = None
    if write_report:
        report_path = workbench / "ops" / "reports" / f"{date}-marketing-live-acceptance-{_slugify(component_status.lower())}.md"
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
        activation_command=activation_command,
        readiness_tiers=tiers,
        gate_status=gate_status,
        operator_approval_status=operator_approval_status,
    )
    if written_report_path is not None:
        written_report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--manifest", default=str(team_readiness.DEFAULT_MANIFEST))
    parser.add_argument("--profiles-root", default=str(team_readiness.DEFAULT_PROFILES_ROOT))
    parser.add_argument("--runtime-config", default=str(team_readiness.DEFAULT_RUNTIME_CONFIG))
    parser.add_argument("--launch-agent", type=Path, default=visible_agents.DEFAULT_LAUNCH_AGENT)
    parser.add_argument("--no-launch-agent-check", action="store_true")
    parser.add_argument("--connector-config", type=Path)
    parser.add_argument("--performance-snapshot", type=Path)
    parser.add_argument("--live-preflight-plan", type=Path)
    parser.add_argument("--evidence-bundle", type=Path)
    parser.add_argument("--evidence-public-key", type=Path, default=evidence_bundle_tool.DEFAULT_EVIDENCE_PUBLIC_KEY)
    parser.add_argument("--expected-signing-key-id")
    parser.add_argument("--operator-approval-id", default="")
    parser.add_argument("--operator-approval-statement", default="")
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_acceptance_pack(
        workbench=Path(args.workbench),
        manifest=Path(args.manifest),
        profiles_root=Path(args.profiles_root),
        runtime_config=Path(args.runtime_config),
        launch_agent=None if args.no_launch_agent_check else args.launch_agent,
        connector_config=args.connector_config,
        performance_snapshot=args.performance_snapshot,
        live_preflight_plan=args.live_preflight_plan,
        evidence_bundle=args.evidence_bundle,
        evidence_public_key=args.evidence_public_key,
        expected_signing_key_id=args.expected_signing_key_id,
        operator_approval_id=str(args.operator_approval_id),
        operator_approval_statement=str(args.operator_approval_statement),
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
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe complete-team claim yet.')}")
        for gate in payload.get("hard_gates", []):
            print(f"{gate['status']} {gate['name']}: {gate['evidence']}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
