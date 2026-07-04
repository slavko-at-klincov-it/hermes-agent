#!/usr/bin/env python3
"""Fail-closed legacy aggregate audit for the old visible-sidecar team claim.

This command is intentionally stricter than the individual setup, activation,
and acceptance helpers. It aggregates their no-secret reports and answers the
legacy question: is it safe to claim a complete visible/right-sidebar agentic
marketing team? Single-Gateway-Bot V1 uses the guarded target runner and live
acceptance pack instead.

It does not read env/auth files, token values, cookies, Keychain data, browser
session data, raw customer exports, start Discord clients, call Codex, perform
HTTP, or mutate external systems.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

try:
    import operator_marketing_live_acceptance_pack as acceptance_pack
    import operator_marketing_live_activation_runner as activation_runner
    import operator_marketing_team_readiness as team_readiness
    import operator_marketing_team_visible_agents as visible_agents
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_complete_team_audit in tests
    from scripts import operator_marketing_live_acceptance_pack as acceptance_pack  # type: ignore
    from scripts import operator_marketing_live_activation_runner as activation_runner  # type: ignore
    from scripts import operator_marketing_team_readiness as team_readiness  # type: ignore
    from scripts import operator_marketing_team_visible_agents as visible_agents  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
STATUS_ORDER = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
SECRET_TRUE_ALLOWED = {"env_file_metadata_inspected"}
REQUIREMENT_ORDER = (
    "discord_developer_policy_guard",
    "visible_agent_client_ids",
    "visible_route_preflight",
    "visible_sidecar_readiness",
    "visible_dispatch_bridge",
    "non_simulated_codex_gateway_smoke",
    "connector_feedback_contract",
    "connector_read_only_live_preflight",
    "signed_target_evidence",
    "activation_runner_sequence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
    "no_live_mutation_approval",
    "secret_policy_no_reads",
    "live_claim_boundary",
)


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "cookies_read": False,
        "keychain_read": False,
        "browser_session_data_read": False,
        "discord_client_started": False,
        "codex_called": False,
        "connector_auth_attempted": False,
        "read_only_http_attempted": False,
        "live_mutation_attempted": False,
    }


def _normalize_status(value: Any, *, missing: str = "REVISE") -> str:
    status = str(value or missing).upper()
    return status if status in STATUS_ORDER else missing


def _worst(statuses: list[str]) -> str:
    result = "PASS"
    for status in statuses:
        normalized = _normalize_status(status)
        if STATUS_ORDER[normalized] > STATUS_ORDER[result]:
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


def _requirement(
    name: str,
    status: str,
    evidence: str,
    *,
    source: str,
    next_command: str = "",
) -> dict[str, str]:
    return {
        "name": name,
        "status": _normalize_status(status),
        "source": source,
        "evidence": evidence,
        "next_command": next_command,
    }


def _requirement_by_name(requirements: list[dict[str, str]], name: str) -> dict[str, str]:
    return next((item for item in requirements if item.get("name") == name), {})


def _first_non_pass(requirements: list[dict[str, str]]) -> dict[str, str]:
    return next((item for item in requirements if item.get("status") != "PASS"), {})


def _secret_policy_failures(children: list[tuple[str, dict[str, Any]]]) -> list[str]:
    failures: list[str] = []
    for label, payload in children:
        policy = payload.get("secret_policy") if isinstance(payload.get("secret_policy"), dict) else {}
        for key, value in policy.items():
            if key in SECRET_TRUE_ALLOWED:
                continue
            if value is True:
                failures.append(f"{label}.{key}")
    return failures


def _safe_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _next_actions(*payloads: dict[str, Any]) -> list[str]:
    actions: list[str] = []
    seen: set[str] = set()
    for payload in payloads:
        if isinstance(payload.get("operator_next_command"), str) and payload["operator_next_command"].strip():
            raw_items: list[Any] = [payload["operator_next_command"]]
        else:
            raw_items = []
        if isinstance(payload.get("next_actions"), list):
            raw_items.extend(payload["next_actions"])
        for item in raw_items:
            command = str(item or "").strip()
            if command and command not in seen:
                actions.append(command)
                seen.add(command)
    return actions


def _client_id_data(visible_payload: dict[str, Any]) -> dict[str, Any]:
    data = visible_payload.get("data") if isinstance(visible_payload.get("data"), dict) else {}
    client_ids = data.get("client_ids") if isinstance(data.get("client_ids"), dict) else {}
    return {
        "configured": _safe_list(client_ids.get("configured")),
        "missing": _safe_list(client_ids.get("missing")),
        "malformed": _safe_list(client_ids.get("malformed")),
        "duplicates": _safe_list(client_ids.get("duplicates")),
    }


def _claim_boundary(
    *,
    status: str,
    complete_status: str,
    requirements: list[dict[str, str]],
) -> dict[str, Any]:
    blocked_gates = [item["name"] for item in requirements if item.get("status") != "PASS"]
    if complete_status == "PASS":
        safe_claim = (
            "All legacy aggregate requirements are PASS; this is not the Single-Gateway-Bot V1 acceptance path."
        )
    else:
        safe_claim = "No safe complete-team claim yet."
    return {
        "complete_agentic_marketing_team": complete_status,
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete agentic marketing team from local drafts, setup templates, partial Discord apps, or runner status alone.",
        "execution_scope": "no_secret_complete_team_aggregate_audit",
        "status_pass_meaning": (
            "PASS means every legacy visible-sidecar aggregate requirement is PASS. This command itself performs no live action."
        ),
        "blocked_gates": blocked_gates,
        "audit_status": status,
    }


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, complete-team-audit, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _slug(status: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", status.lower()).strip("-")
    return cleaned or "blocked"


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    requirements = payload.get("requirements") if isinstance(payload.get("requirements"), list) else []
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    requirement_lines = [
        f"- `{item.get('name')}`: `{item.get('status')}` - {item.get('evidence')}"
        for item in requirements
        if isinstance(item, dict)
    ]
    missing_ids = data.get("missing_client_ids") if isinstance(data.get("missing_client_ids"), list) else []
    first_non_pass = data.get("first_non_pass_requirement") if isinstance(data.get("first_non_pass_requirement"), str) else ""
    return (
        _frontmatter(date)
        + "# Marketing Complete-Team Audit\n\n"
        + "## Summary\n\n"
        + f"Aggregate audit status: `{payload.get('status')}`. "
        + f"Final claim state: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`. "
        + f"First non-PASS requirement: `{first_non_pass}`.\n\n"
        + "## Checks\n\n"
        + ("\n".join(requirement_lines) if requirement_lines else "- No requirements were evaluated.")
        + "\n\n"
        + "## Findings\n\n"
        + f"- Missing Discord application/client IDs: `{', '.join(missing_ids) if missing_ids else 'none'}`.\n"
        + f"- Visible-agent setup status: `{data.get('visible_agents_status')}`.\n"
        + f"- Activation runner status: `{data.get('activation_runner_status')}`.\n"
        + f"- Final acceptance pack status: `{data.get('acceptance_pack_status')}`.\n"
        + "- This audit read no env/auth files, token values, cookies, Keychain entries, browser storage, raw customer exports, or Discord session data.\n"
        + "- This audit is not the canonical live-acceptance artifact; a public PASS claim belongs only to the canonical live-acceptance report with exact operator approval.\n\n"
        + "## Decisions\n\n"
        + "- Keep the complete marketing-team claim fail-closed until every listed requirement is PASS.\n"
        + "- Keep all publish, schedule, send, export, ads, CRM, support, connector-auth, customer-data, model-install, and model-exposure actions blocked in V1.\n"
        + "- Use Safari only as an authenticated UI for the Developer Portal; do not read cookies, Keychain, tokens, or session data.\n\n"
        + "## Open Questions\n\n"
        + "- Which remaining Discord Developer Portal human-verification steps and dedicated bot-token provisioning steps are ready for the operator to complete?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in next_actions[:10]) if next_actions else "- No follow-up command was produced.")
        + "\n"
    )


def build_complete_team_audit(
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
    evidence_public_key: Path | None = acceptance_pack.evidence_bundle_tool.DEFAULT_EVIDENCE_PUBLIC_KEY,
    expected_signing_key_id: str | None = None,
    operator_approval_id: str = "",
    operator_approval_statement: str = "",
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        requirements = [
            _requirement(
                "input_contract",
                "REVISE",
                "date must be YYYY-MM-DD",
                source="operator_marketing_complete_team_audit",
            )
        ]
        return {
            "status": "REVISE",
            "date": date,
            "requirements": requirements,
            "data": {"complete_agentic_marketing_team": "BLOCKED"},
            "next_actions": [],
            "claim_boundary": _claim_boundary(status="REVISE", complete_status="BLOCKED", requirements=requirements),
            "secret_policy": _secret_policy(),
            "errors": ["date must be YYYY-MM-DD"],
        }

    expanded_manifest = manifest.expanduser()
    expanded_profiles_root = profiles_root.expanduser()
    expanded_runtime_config = runtime_config.expanduser()
    expanded_launch_agent = launch_agent.expanduser() if launch_agent else None
    expanded_connector_config = connector_config.expanduser() if connector_config else None
    expanded_performance_snapshot = performance_snapshot.expanduser() if performance_snapshot else None
    expanded_live_preflight_plan = live_preflight_plan.expanduser() if live_preflight_plan else None
    expanded_evidence_bundle = evidence_bundle.expanduser() if evidence_bundle else None
    expanded_evidence_public_key = evidence_public_key.expanduser() if evidence_public_key else None

    visible_payload = visible_agents.build_visible_marketing_report(
        manifest_path=expanded_manifest,
        profiles_root=expanded_profiles_root,
        env_file=None,
        launch_agent=expanded_launch_agent,
    )
    runner_payload = activation_runner.build_activation_run(
        workbench=workbench,
        manifest=expanded_manifest,
        profiles_root=expanded_profiles_root,
        runtime_config=expanded_runtime_config,
        launch_agent=expanded_launch_agent,
        connector_config=expanded_connector_config,
        performance_snapshot=expanded_performance_snapshot,
        live_preflight_plan=expanded_live_preflight_plan,
        evidence_bundle=expanded_evidence_bundle,
        write_report=False,
        date=date,
    )
    acceptance_payload = acceptance_pack.build_acceptance_pack(
        workbench=workbench,
        manifest=expanded_manifest,
        profiles_root=expanded_profiles_root,
        runtime_config=expanded_runtime_config,
        launch_agent=expanded_launch_agent,
        connector_config=expanded_connector_config,
        performance_snapshot=expanded_performance_snapshot,
        live_preflight_plan=expanded_live_preflight_plan,
        evidence_bundle=expanded_evidence_bundle,
        evidence_public_key=expanded_evidence_public_key,
        expected_signing_key_id=expected_signing_key_id,
        operator_approval_id=operator_approval_id,
        operator_approval_statement=operator_approval_statement,
        write_report=False,
        date=date,
    )

    policy_check = _check(visible_payload, "discord_policy.guard") or {}
    client_check = _check(visible_payload, "marketing_agents.client_ids") or {}
    client_data = _client_id_data(visible_payload)
    requirements: list[dict[str, str]] = [
        _requirement(
            "discord_developer_policy_guard",
            str(policy_check.get("status") or "REVISE"),
            str(policy_check.get("message") or "Discord Developer Policy guard did not run"),
            source="operator_marketing_team_visible_agents",
        ),
        _requirement(
            "visible_agent_client_ids",
            str(client_check.get("status") or "BLOCKED"),
            str(client_check.get("message") or "Visible Discord application/client IDs are not fully proven"),
            source="operator_marketing_team_visible_agents",
        ),
    ]

    for requirement_name, gate_name in (
        ("visible_route_preflight", "visible_route_preflight"),
        ("visible_sidecar_readiness", "visible_sidecar_readiness"),
        ("visible_dispatch_bridge", "visible_dispatch_bridge"),
        ("non_simulated_codex_gateway_smoke", "non_simulated_codex_gateway_smoke"),
        ("connector_feedback_contract", "connector_feedback_contract"),
        ("connector_read_only_live_preflight", "connector_read_only_live_preflight"),
        ("no_live_mutation_approval", "no_live_mutation_approval"),
    ):
        gate = _gate(acceptance_payload, gate_name) or {}
        requirements.append(
            _requirement(
                requirement_name,
                str(gate.get("status") or "BLOCKED"),
                str(gate.get("evidence") or f"{gate_name} is not proven by final acceptance"),
                source="operator_marketing_live_acceptance_pack",
                next_command=str(gate.get("next_command") or ""),
            )
        )

    acceptance_component_status = (
        acceptance_payload.get("component_status")
        if isinstance(acceptance_payload.get("component_status"), dict)
        else {}
    )
    evidence_status = _normalize_status(acceptance_component_status.get("live_evidence_bundle"), missing="BLOCKED")
    if str(acceptance_component_status.get("live_evidence_bundle")) == "not_supplied":
        evidence_status = "BLOCKED"
    requirements.append(
        _requirement(
            "signed_target_evidence",
            evidence_status,
            "Signed live evidence bundle is required for the final complete-team claim",
            source="operator_marketing_live_acceptance_pack",
        )
    )
    requirements.append(
        _requirement(
            "activation_runner_sequence",
            _normalize_status(runner_payload.get("status"), missing="BLOCKED"),
            str(
                (runner_payload.get("current_phase") if isinstance(runner_payload.get("current_phase"), dict) else {}).get("id")
                or "Activation runner has no current PASS-complete phase"
            ),
            source="operator_marketing_live_activation_runner",
            next_command=str(runner_payload.get("operator_next_command") or ""),
        )
    )
    requirements.append(
        _requirement(
            "final_live_acceptance_pack",
            _normalize_status(acceptance_payload.get("status"), missing="BLOCKED"),
            "Final live acceptance pack aggregate status",
            source="operator_marketing_live_acceptance_pack",
        )
    )
    acceptance_data = acceptance_payload.get("data") if isinstance(acceptance_payload.get("data"), dict) else {}
    explicit_operator_approval = _normalize_status(acceptance_data.get("explicit_operator_approval"), missing="BLOCKED")
    requirements.append(
        _requirement(
            "explicit_operator_approval",
            explicit_operator_approval,
            "Exact operator approval statement and safe operator id are required after signed evidence review",
            source="operator_marketing_live_acceptance_pack",
        )
    )
    secret_failures = _secret_policy_failures(
        [
            ("visible_agents", visible_payload),
            ("activation_runner", runner_payload),
            ("acceptance_pack", acceptance_payload),
        ]
    )
    requirements.append(
        _requirement(
            "secret_policy_no_reads",
            "REVISE" if secret_failures else "PASS",
            "Secret policy violation flags: " + ", ".join(secret_failures)
            if secret_failures
            else "Child reports confirm no env/auth/token/raw customer/browser secret reads or live mutations",
            source="operator_marketing_complete_team_audit",
        )
    )
    acceptance_claim = (
        acceptance_payload.get("claim_boundary")
        if isinstance(acceptance_payload.get("claim_boundary"), dict)
        else {}
    )
    acceptance_complete_status = _normalize_status(
        acceptance_claim.get("complete_agentic_marketing_team"),
        missing="BLOCKED",
    )
    requirements.append(
        _requirement(
            "live_claim_boundary",
            "PASS" if acceptance_complete_status == "PASS" else "BLOCKED",
            "Final live acceptance claim boundary status is " + acceptance_complete_status,
            source="operator_marketing_live_acceptance_pack",
        )
    )

    order = {name: idx for idx, name in enumerate(REQUIREMENT_ORDER)}
    requirements.sort(key=lambda item: order.get(item["name"], len(order)))
    status = _worst([item["status"] for item in requirements])
    all_requirements_pass = all(item["status"] == "PASS" for item in requirements)
    complete_status = "PASS" if status == "PASS" and all_requirements_pass and acceptance_complete_status == "PASS" else "BLOCKED"
    claim_boundary = _claim_boundary(status=status, complete_status=complete_status, requirements=requirements)
    first_non_pass = _first_non_pass(requirements)
    payload: dict[str, Any] = {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "requirements": requirements,
        "data": {
            "complete_agentic_marketing_team": complete_status,
            "visible_agents_status": _normalize_status(visible_payload.get("status"), missing="BLOCKED"),
            "activation_runner_status": _normalize_status(runner_payload.get("status"), missing="BLOCKED"),
            "acceptance_pack_status": _normalize_status(acceptance_payload.get("status"), missing="BLOCKED"),
            "technical_live_acceptance": acceptance_data.get("technical_live_acceptance", "BLOCKED"),
            "explicit_operator_approval": explicit_operator_approval,
            "configured_client_ids": client_data["configured"],
            "missing_client_ids": client_data["missing"],
            "malformed_client_ids": client_data["malformed"],
            "duplicate_client_ids": client_data["duplicates"],
            "first_non_pass_requirement": first_non_pass.get("name", ""),
            "secret_policy_failures": secret_failures,
            "acceptance_live_claim_boundary": acceptance_complete_status,
            "requirement_status": {item["name"]: item["status"] for item in requirements},
            "requirement_count": len(requirements),
        },
        "child_status": {
            "visible_agents": _normalize_status(visible_payload.get("status"), missing="BLOCKED"),
            "activation_runner": _normalize_status(runner_payload.get("status"), missing="BLOCKED"),
            "acceptance_pack": _normalize_status(acceptance_payload.get("status"), missing="BLOCKED"),
        },
        "next_actions": _next_actions(runner_payload, acceptance_payload, visible_payload),
        "claim_boundary": claim_boundary,
        "secret_policy": _secret_policy(),
    }

    written_report_path: Path | None = None
    if write_report:
        report_path = workbench / "ops" / "reports" / f"{date}-marketing-complete-team-audit-{_slug(status)}.md"
        if report_path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"report already exists: {_rel(report_path, workbench)}")
            payload["claim_boundary"] = _claim_boundary(status="REVISE", complete_status="BLOCKED", requirements=requirements)
        else:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
            payload["report"] = {"relative_path": _rel(report_path, workbench), "path": str(report_path)}
            written_report_path = report_path
            report_errors = validator.validate_markdown_file(report_path, workbench, template=False)
            if report_errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(report_errors)
                payload["claim_boundary"] = _claim_boundary(status="REVISE", complete_status="BLOCKED", requirements=requirements)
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
    parser.add_argument("--evidence-public-key", type=Path, default=acceptance_pack.evidence_bundle_tool.DEFAULT_EVIDENCE_PUBLIC_KEY)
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
    payload = build_complete_team_audit(
        workbench=Path(args.workbench),
        manifest=args.manifest,
        profiles_root=args.profiles_root,
        runtime_config=args.runtime_config,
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
        first = payload.get("data", {}).get("first_non_pass_requirement", "") if isinstance(payload.get("data"), dict) else ""
        print(f"first_non_pass_requirement={first}")
        for item in payload.get("requirements", []):
            if isinstance(item, dict):
                print(f"{item['status']} {item['name']}: {item['evidence']}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
