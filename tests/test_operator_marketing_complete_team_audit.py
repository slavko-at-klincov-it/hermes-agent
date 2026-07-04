from pathlib import Path

from scripts import operator_marketing_complete_team_audit as audit


GATE_NAMES = (
    "visible_route_preflight",
    "visible_sidecar_readiness",
    "visible_dispatch_bridge",
    "non_simulated_codex_gateway_smoke",
    "connector_feedback_contract",
    "connector_read_only_live_preflight",
    "no_live_mutation_approval",
)


def _secret_policy(**overrides: bool) -> dict[str, bool]:
    payload = audit._secret_policy()
    payload.update(overrides)
    return payload


def _visible_payload(
    *,
    status: str = "PASS",
    policy_status: str = "PASS",
    client_status: str = "PASS",
    missing: list[str] | None = None,
    secret_policy: dict[str, bool] | None = None,
) -> dict:
    return {
        "status": status,
        "checks": [
            {
                "status": policy_status,
                "name": "discord_policy.guard",
                "message": "Policy guard result",
            },
            {
                "status": client_status,
                "name": "marketing_agents.client_ids",
                "message": "Client ID result",
            },
        ],
        "data": {
            "client_ids": {
                "configured": ["marketing-team"],
                "missing": missing or [],
                "malformed": [],
                "duplicates": [],
            }
        },
        "next_actions": ["python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json"],
        "secret_policy": secret_policy or _secret_policy(),
    }


def _runner_payload(
    *,
    status: str = "PASS",
    current_phase: str = "",
    secret_policy: dict[str, bool] | None = None,
) -> dict:
    return {
        "status": status,
        "current_phase": {"id": current_phase},
        "operator_next_command": "python3 scripts/operator_marketing_live_target_runner.py --enable-live --json"
        if status != "PASS"
        else "",
        "next_actions": [],
        "secret_policy": secret_policy or _secret_policy(),
    }


def _acceptance_payload(
    *,
    status: str = "PASS",
    gate_status: str = "PASS",
    evidence_status: str = "PASS",
    approval_status: str = "PASS",
    complete_status: str = "PASS",
    secret_policy: dict[str, bool] | None = None,
) -> dict:
    return {
        "status": status,
        "hard_gates": [
            {
                "name": name,
                "status": gate_status,
                "evidence": f"{name} evidence",
                "next_command": "python3 scripts/operator_marketing_live_target_runner.py --enable-live --json",
            }
            for name in GATE_NAMES
        ],
        "component_status": {"live_evidence_bundle": evidence_status},
        "data": {
            "technical_live_acceptance": status,
            "explicit_operator_approval": approval_status,
        },
        "claim_boundary": {"complete_agentic_marketing_team": complete_status},
        "next_actions": ["python3 scripts/operator_marketing_live_activation_runner.py --json"]
        if status != "PASS"
        else [],
        "secret_policy": secret_policy or _secret_policy(),
    }


def _patch_builders(monkeypatch, *, visible: dict, runner: dict, acceptance: dict) -> None:
    monkeypatch.setattr(audit.visible_agents, "build_visible_marketing_report", lambda **_: visible)
    monkeypatch.setattr(audit.activation_runner, "build_activation_run", lambda **_: runner)
    monkeypatch.setattr(audit.acceptance_pack, "build_acceptance_pack", lambda **_: acceptance)


def test_complete_team_audit_blocks_partial_real_client_ids(monkeypatch) -> None:
    missing = ["ads-planner", "email-lifecycle", "community-pr", "revops-automation"]
    _patch_builders(
        monkeypatch,
        visible=_visible_payload(status="BLOCKED", client_status="BLOCKED", missing=missing),
        runner=_runner_payload(status="BLOCKED", current_phase="sidecar_token_readiness"),
        acceptance=_acceptance_payload(
            status="BLOCKED",
            gate_status="BLOCKED",
            evidence_status="not_supplied",
            approval_status="BLOCKED",
            complete_status="BLOCKED",
        ),
    )

    payload = audit.build_complete_team_audit(workbench=Path("/tmp/workbench"), date="2026-06-29")

    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["data"]["missing_client_ids"] == missing
    assert payload["data"]["first_non_pass_requirement"] == "visible_agent_client_ids"
    assert "visible_agent_client_ids" in payload["claim_boundary"]["blocked_gates"]
    assert payload["secret_policy"]["env_files_read"] is False


def test_complete_team_audit_revises_policy_violation_even_with_otherwise_pass(monkeypatch) -> None:
    _patch_builders(
        monkeypatch,
        visible=_visible_payload(status="REVISE", policy_status="REVISE"),
        runner=_runner_payload(),
        acceptance=_acceptance_payload(),
    )

    payload = audit.build_complete_team_audit(workbench=Path("/tmp/workbench"), date="2026-06-29")

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["data"]["requirement_status"]["discord_developer_policy_guard"] == "REVISE"


def test_complete_team_audit_blocks_technical_pass_without_operator_approval(monkeypatch) -> None:
    _patch_builders(
        monkeypatch,
        visible=_visible_payload(),
        runner=_runner_payload(),
        acceptance=_acceptance_payload(
            status="PASS",
            approval_status="BLOCKED",
            complete_status="BLOCKED",
        ),
    )

    payload = audit.build_complete_team_audit(workbench=Path("/tmp/workbench"), date="2026-06-29")

    assert payload["status"] == "BLOCKED"
    assert payload["data"]["technical_live_acceptance"] == "PASS"
    assert payload["data"]["explicit_operator_approval"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "explicit_operator_approval" in payload["claim_boundary"]["blocked_gates"]
    assert "live_claim_boundary" in payload["claim_boundary"]["blocked_gates"]


def test_complete_team_audit_passes_only_when_acceptance_claim_boundary_passes(monkeypatch) -> None:
    _patch_builders(
        monkeypatch,
        visible=_visible_payload(),
        runner=_runner_payload(),
        acceptance=_acceptance_payload(
            status="PASS",
            approval_status="PASS",
            complete_status="PASS",
        ),
    )

    payload = audit.build_complete_team_audit(workbench=Path("/tmp/workbench"), date="2026-06-29")

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "PASS"
    assert payload["claim_boundary"]["blocked_gates"] == []


def test_complete_team_audit_revises_any_secret_policy_violation(monkeypatch) -> None:
    _patch_builders(
        monkeypatch,
        visible=_visible_payload(),
        runner=_runner_payload(secret_policy=_secret_policy(codex_called=True)),
        acceptance=_acceptance_payload(),
    )

    payload = audit.build_complete_team_audit(workbench=Path("/tmp/workbench"), date="2026-06-29")

    assert payload["status"] == "REVISE"
    assert payload["data"]["secret_policy_failures"] == ["activation_runner.codex_called"]
    assert payload["data"]["requirement_status"]["secret_policy_no_reads"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"


def test_complete_team_audit_writes_valid_blocked_report_without_pass_claim(monkeypatch, tmp_path: Path) -> None:
    workbench = tmp_path / "HermesOperatorWorkbench"
    (workbench / "ops" / "reports").mkdir(parents=True)
    _patch_builders(
        monkeypatch,
        visible=_visible_payload(
            status="BLOCKED",
            client_status="BLOCKED",
            missing=["ads-planner"],
        ),
        runner=_runner_payload(status="BLOCKED", current_phase="sidecar_token_readiness"),
        acceptance=_acceptance_payload(
            status="BLOCKED",
            gate_status="BLOCKED",
            evidence_status="not_supplied",
            approval_status="BLOCKED",
            complete_status="BLOCKED",
        ),
    )

    payload = audit.build_complete_team_audit(
        workbench=workbench,
        date="2026-06-29",
        write_report=True,
    )

    assert payload["status"] == "BLOCKED"
    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert "complete_agentic_marketing_team=PASS" not in text
    assert "cookies, Keychain" in text
    assert not payload.get("errors")
