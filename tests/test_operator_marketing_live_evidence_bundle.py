import hashlib
import json
import shlex
from pathlib import Path

import pytest

from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_live_evidence_bundle as evidence_bundle
from scripts import operator_marketing_live_evidence_signature as evidence_signature
from scripts import operator_marketing_team_readiness as readiness
from scripts import operator_marketing_team_run as team_run
from scripts import operator_marketing_team_smoke as team_smoke
from scripts import operator_workbench_validate as validator


SESSION_ID = "marketing-live-test-session"
ROLE_BY_ARTIFACT_TYPE = {
    "marketing-strategy": "marketing-strategy",
    "audience-profile": "audience-research",
    "campaign-plan": "campaign-planner",
    "editorial-calendar": "campaign-planner",
    "brand-voice-guide": "copywriter",
    "social-draft-pack": "copywriter",
    "short-video-script-pack": "social-distribution",
    "repurposing-plan": "social-distribution",
    "distribution-plan": "social-distribution",
    "podcast-production-pack": "podcast-producer",
    "newsletter-issue": "newsletter-editor",
    "analytics-report": "growth-analytics",
    "experiment-plan": "growth-analytics",
    "customer-insight-brief": "customer-insights",
    "seo-content-brief": "seo-content",
    "ads-campaign-plan": "ads-planner",
    "email-lifecycle-plan": "email-lifecycle",
    "community-pr-plan": "community-pr",
    "revops-workflow-draft": "revops-automation",
    "marketing-handoff-log": "marketing-team",
    "campaign-sprint-pack": "marketing-team",
    "marketing-team-review": "marketing-reviewer",
    "marketing-team-iteration": "marketing-team",
    "marketing-approval-pack": "marketing-team",
    "ops-report": "marketing-team",
}


def _darwin_var_alias(path: Path) -> Path:
    var_path = Path("/var")
    private_var = Path("/private/var")
    if not var_path.is_symlink() or var_path.resolve(strict=False) != private_var:
        pytest.skip("Darwin /var alias is not present")
    resolved = path.resolve(strict=False)
    try:
        relative = resolved.relative_to(private_var)
    except ValueError:
        pytest.skip(f"path is not under {private_var}: {resolved}")
    return var_path / relative


def _command_for_step(step_id: str, *, workbench: Path | None = None) -> list[str]:
    workbench_path = str(workbench or Path("/tmp/HermesOperatorWorkbench"))
    if step_id == "input_doctor":
        return [
            "python3",
            "scripts/operator_marketing_live_input_doctor.py",
            "--workbench",
            workbench_path,
            "--manifest",
            "/tmp/hermes-discord-agent-members.json",
            "--profiles-root",
            "/tmp/profiles",
            "--runtime-config",
            "/tmp/config.yaml",
            "--discord-env-file",
            "/tmp/discord-agent-members.env",
            "--connector-env-file",
            "/tmp/marketing-connectors.env",
            "--live-preflight-plan",
            "/tmp/marketing-live-preflight.json",
            "--json",
        ]
    if step_id == "sidecar_readiness":
        command = [
            "python3",
            "scripts/hermes_discord_agent_members.py",
            "sidecar-readiness",
            "--manifest",
            "/tmp/hermes-discord-agent-members.json",
            "--env-file",
            "/tmp/discord-agent-members.env",
        ]
        for agent_id in readiness.REQUIRED_MARKETING_AGENT_IDS:
            command.extend(["--agent-id", agent_id])
        command.append("--json")
        return command
    if step_id == "visible_dispatch_bridge":
        return [
            "python3",
            "scripts/operator_marketing_visible_dispatch_smoke.py",
            "--manifest",
            "/tmp/hermes-discord-agent-members.json",
            "--profiles-root",
            "/tmp/profiles",
            "--hermes-executable",
            "/tmp/hermes",
            "--gateway-bot-user-id",
            "1517999999999999998",
            "--json",
        ]
    if step_id == "live_codex_smoke":
        return [
            "python3",
            "scripts/operator_marketing_team_live_codex_smoke.py",
            "--enable-live",
            "--require-loop",
            "--json",
        ]
    if step_id == "connector_live_preflight":
        return [
            "python3",
            "scripts/operator_marketing_connector_live_preflight.py",
            "--preflight-plan",
            "/tmp/marketing-live-preflight.json",
            "--env-file",
            "/tmp/marketing-connectors.env",
            "--enable-live",
            "--json",
        ]
    raise ValueError(f"unknown step id: {step_id}")


def _artifact_text(artifact_type: str, *, date: str = "YYYY-MM-DD", role_id: str = "") -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    parts = []
    for section in sections:
        content = f"Template {section}."
        if artifact_type == "marketing-approval-pack" and section == "Claim Boundary":
            content = (
                "- complete_agentic_marketing_team=BLOCKED\n"
                "- safe_claim=Draft approval pack prepared for human review; no explicit operator approval or live action is granted.\n"
                "- explicit_operator_approval remains BLOCKED until a separate target-environment approval workflow is run by the operator."
            )
        parts.append(f"## {section}\n\n{content}")
    body = "\n\n".join(parts)
    text = (
        "---\n"
        f"type: {artifact_type}\n"
        f"date: {date}\n"
        "sources: []\n"
        "tags: []\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
        "# Template\n\n"
        f"{body}\n"
    )
    if role_id:
        text += (
            "\n## Agentic Provenance\n\n"
            f"- role_id: `{role_id}`\n"
            f"- artifact_type: `{artifact_type}`\n"
            "- generation_mode: deterministic_builder\n"
            "- live_codex_worker: false\n"
        )
    return text


def _create_valid_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "HermesOperatorWorkbench"
    for artifact_type, spec in validator.ARTIFACT_TYPES.items():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
        template = workbench / "templates" / f"{artifact_type}.md"
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(_artifact_text(artifact_type), encoding="utf-8")
    return workbench


def _artifact_relative_path(artifact_type: str) -> str:
    folder = str(validator.ARTIFACT_TYPES[artifact_type]["folder"]).rstrip("/")
    return f"{folder}/2026-06-27-live-codex-{artifact_type}.md"


def _materialize_live_codex_artifacts(workbench: Path, codex: dict, *, date: str = "2026-06-27") -> None:
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Source-backed local AI consulting sprint for live Codex evidence",
        slug="live-codex-evidence",
        date=date,
        sources=["https://example.com/local-ai"],
        require_sources=True,
        overwrite=True,
    )
    assert created["status"] == "PASS"
    by_type = {
        str(item["type"]): str(item["relative_path"])
        for item in created["artifacts"]
        if isinstance(item, dict)
    }
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare live Codex evidence approval pack.",
        source_run=by_type.get("campaign-sprint-pack", ""),
        require_runs=True,
        write_artifact=True,
        date=date,
        overwrite=True,
    )
    assert approval["status"] == "PASS"
    by_type["marketing-approval-pack"] = str(approval["artifact"]["relative_path"])
    changed_artifacts = codex["evaluation"]["orchestrator_validation"].get("changed_artifacts", [])
    for artifact in changed_artifacts:
        artifact_type = str(artifact["type"])
        relative_path = by_type.get(artifact_type) or _artifact_relative_path(artifact_type)
        path = workbench / relative_path
        if artifact_type not in by_type:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                _artifact_text(
                    artifact_type,
                    date=date,
                    role_id=str(artifact.get("role_id") or ""),
                ),
                encoding="utf-8",
            )
        raw = path.read_bytes()
        artifact["relative_path"] = relative_path
        artifact["file_name"] = path.name
        artifact["size"] = len(raw)
        artifact["sha256"] = hashlib.sha256(raw).hexdigest()


def _sidecar_payload() -> dict:
    checks = [{"name": "sidecar.ready", "status": "PASS", "message": "ready"}]
    live = {}
    agents = []
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        bot_id = str(1517000000000000000 + idx)
        agents.append(
            {
                "id": agent_id,
                "display_name": f"Hermes {agent_id}",
                "profile": agent_id,
                "skills": ["plan"],
                "token_env": f"HERMES_MARKETING_{agent_id.upper().replace('-', '_')}_TOKEN",
                "client_id_configured": True,
                "token_env_present": True,
            }
        )
        live[agent_id] = {"bot_user_id": bot_id, "username": f"{agent_id}-bot", "guild_member": "member"}
        checks.extend(
            [
                {"name": f"live.{agent_id}.auth", "status": "PASS", "message": "authenticated"},
                {"name": f"live.{agent_id}.identity_unique", "status": "PASS", "message": "unique"},
                {"name": f"live.{agent_id}.identity_matches_client_id", "status": "PASS", "message": "matches"},
                {"name": f"live.{agent_id}.guild_member", "status": "PASS", "message": "member"},
            ]
        )
    return {
        "status": "PASS",
        "checks": checks,
        "data": {"agents": agents, "live": live},
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": True,
            "env_file_metadata_inspected": True,
            "raw_customer_files_read": False,
            "token_printed": False,
        },
    }


def _visible_dispatch_payload(*, simulated_client_ids: bool = False) -> dict:
    routes = {}
    command_shapes = {}
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        bot_id = str(1518000000000000000 + idx)
        routes[agent_id] = {
            "bot_user_id": bot_id,
            "profile": agent_id,
            "skills": ["plan"],
        }
        command_shapes[agent_id] = ["/tmp/hermes", "-p", agent_id, "-z", "draft-only specialist task"]
    checks = [
        {"name": "visible_dispatch.roster", "status": "PASS", "message": "15 enabled marketing visible-agent(s) are declared"},
        {"name": "visible_dispatch.profiles", "status": "PASS", "message": "Marketing agent profile files exist"},
        {"name": "visible_dispatch.client_ids", "status": "PASS", "message": "Marketing agents have unique Discord snowflake client IDs for routing"},
        {"name": "visible_dispatch.route_table", "status": "PASS", "message": "Built 15 visible marketing mention route(s)"},
        {"name": "visible_dispatch.profile_handoffs", "status": "PASS", "message": "Every marketing visible-agent mention builds the matching profile oneshot handoff plan"},
        {"name": "visible_dispatch.hermes_executable", "status": "PASS", "message": "Hermes executable exists for future visible-agent profile handoff"},
        {"name": "visible_dispatch.runtime_disabled", "status": "PASS", "message": "Smoke proves dispatch-plan shape only"},
        {"name": "visible_dispatch.guards", "status": "PASS", "message": "Guards fail closed"},
    ]
    if simulated_client_ids:
        checks.append(
            {
                "name": "visible_dispatch.simulated_client_ids",
                "status": "INFO",
                "message": "Using synthetic Discord snowflake IDs for local dispatch proof",
            }
        )
    return {
        "status": "PASS",
        "checks": checks,
        "data": {
            "simulated_client_ids": simulated_client_ids,
            "client_ids": {
                "configured": list(readiness.REQUIRED_MARKETING_AGENT_IDS),
                "missing": [],
                "malformed": [],
                "duplicates": [],
            },
            "routes": routes,
            "dispatch_command_shapes": command_shapes,
            "guard_results": {
                "bot_author_guard": {"status": "ignore", "reason": "bot_author_guard"},
                "gateway_author_guard": {"status": "ignore", "reason": "bot_author_guard"},
                "ambiguous_mentions": {"status": "hold", "reason": "ambiguous_visible_agent_mention"},
                "empty_after_mention": {"status": "hold", "reason": "empty_request_after_visible_agent_mention"},
                "secret_hint": {"status": "hold", "reason": "message_contains_secret_or_auth_path_hint"},
            },
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "raw_customer_files_read": False,
            "token_printed": False,
            "discord_client_started": False,
            "codex_called": False,
        },
    }


def _live_codex_payload(*, require_loop: bool = True, workbench: Path | None = None) -> dict:
    required = set(team_smoke.EXPECTED_ARTIFACT_TYPES)
    if require_loop:
        required.update(evidence_bundle.REQUIRED_LIVE_CODEX_LOOP_TYPES)
    changed_types = sorted(required)
    changed_artifacts = [
        _artifact_identity(artifact_type, index=index)
        for index, artifact_type in enumerate(changed_types, start=1)
    ]
    payload = {
        "status": "PASS",
        "result": {"completed": True, "final_response": "MARKETING_TEAM_SMOKE_PASS"},
        "evaluation": {
            "status": "PASS",
            "delegate": {
                "expected_marker_found": True,
                "simulated_codex_cli": False,
                "status": "completed",
                "error": "",
                "next_action": "",
            },
            "orchestrator_validation": {
                "status": "PASS",
                "require_loop": require_loop,
                "changed_record_count": len(changed_types),
                "changed_types": changed_types,
                "changed_artifacts": changed_artifacts,
                "missing_types": [],
            },
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "raw_customer_files_read": False,
            "token_printed": False,
            "codex_auth_required": True,
            "network_required": True,
        },
    }
    if workbench is not None:
        _materialize_live_codex_artifacts(workbench, payload)
    return payload


def _artifact_identity(artifact_type: str, *, index: int = 1, role_id: str | None = None) -> dict:
    return {
        "type": artifact_type,
        "relative_path": _artifact_relative_path(artifact_type),
        "file_name": f"{artifact_type}.md",
        "size": 100 + index,
        "role_id": ROLE_BY_ARTIFACT_TYPE.get(artifact_type, "marketing-team") if role_id is None else role_id,
        "provenance_artifact_type": artifact_type,
        "generation_mode": "deterministic_builder",
        "live_codex_worker": "false",
        "sha256": f"{index:064x}"[-64:],
    }


def _connector_live_payload() -> dict:
    results = [
        {
            "connector_id": connector_id,
            "name": "health",
            "method": "GET",
            "url": f"https://example.com/{connector_id}/health",
            "status_code": 200,
            "expected_status": [200],
            "passed": True,
        }
        for connector_id in connectors.REQUIRED_CONNECTORS
    ]
    return {
        "status": "PASS",
        "checks": [{"name": "live_preflight.ready", "status": "PASS", "message": "ready"}],
        "data": {"read_check_results": results},
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": True,
            "env_file_opt_in": True,
            "raw_customer_files_read": False,
            "token_printed": False,
            "response_body_printed": False,
            "live_enabled": True,
            "read_only_http_attempted": True,
            "live_mutation_attempted": False,
        },
    }


def _target_inputs() -> list[dict]:
    return [
        {
            "id": "discord_client_ids",
            "status": "PASS",
            "gate_kind": "no_secret_input",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "discord_private_env_metadata",
            "status": "PASS",
            "gate_kind": "private_metadata",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": True,
        },
        {
            "id": "connector_metadata",
            "status": "PASS",
            "gate_kind": "no_secret_input",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "redacted_performance_snapshot",
            "status": "PASS",
            "gate_kind": "no_secret_input",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "connector_feedback_contract",
            "status": "PASS",
            "gate_kind": "local_contract",
            "operator_supplied": False,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "read_only_preflight_plan",
            "status": "PASS",
            "gate_kind": "no_secret_input",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "connector_private_env_metadata",
            "status": "PASS",
            "gate_kind": "private_metadata",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": True,
        },
    ]


def _input_doctor_payload() -> dict:
    return {
        "status": "PASS",
        "data": {
            "discord_input_readiness": "PASS",
            "connector_input_readiness": "PASS",
            "blocked_input_ids": [],
            "revise_input_ids": [],
            "target_inputs": _target_inputs(),
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "env_file_metadata_inspected": True,
            "raw_customer_files_read": False,
            "token_printed": False,
            "discord_client_started": False,
            "read_only_http_attempted": False,
            "live_mutation_attempted": False,
        },
    }


def _with_context(
    payload: dict,
    *,
    session_id: str = SESSION_ID,
    captured_at: str | None = None,
    step_id: str = "",
    workbench: Path | None = None,
) -> dict:
    copy = dict(payload)
    copy["evidence_session_id"] = session_id
    copy["evidence_step_id"] = step_id
    copy["captured_at"] = captured_at or evidence_bundle._now_utc_iso()
    copy["evidence_source"] = "operator_marketing_live_target_runner"
    if step_id in {
        "input_doctor",
        "sidecar_readiness",
        "visible_dispatch_bridge",
        "live_codex_smoke",
        "connector_live_preflight",
    }:
        command = _command_for_step(step_id, workbench=workbench)
        copy["evidence_command_argv"] = command
        copy["evidence_command_sha256"] = evidence_bundle._command_sha256(command)
    return copy


def _write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _create_keypair(tmp_path: Path) -> tuple[Path, Path]:
    private_key = tmp_path / "keys" / "marketing-live-evidence-signing-key.pem"
    public_key = tmp_path / "keys" / "marketing-live-evidence-public.pem"
    evidence_signature.generate_keypair(private_key, public_key)
    return private_key, public_key


def _sign_existing_evidence_set(paths: dict[str, Path], private_key: Path) -> None:
    for path in paths.values():
        payload = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(evidence_signature.sign_evidence_payload(payload, private_key)), encoding="utf-8")


def _write_evidence_set(tmp_path: Path, *, workbench: Path | None = None) -> dict[str, Path]:
    evidence_dir = tmp_path / "evidence"
    workbench = workbench or (tmp_path / "HermesOperatorWorkbench")
    return {
        "sidecar": _write_json(
            evidence_dir / "sidecar-readiness.json",
            _with_context(_sidecar_payload(), step_id="sidecar_readiness", workbench=workbench),
        ),
        "dispatch": _write_json(
            evidence_dir / "visible-dispatch-bridge.json",
            _with_context(_visible_dispatch_payload(), step_id="visible_dispatch_bridge", workbench=workbench),
        ),
        "codex": _write_json(
            evidence_dir / "live-codex-smoke.json",
            _with_context(_live_codex_payload(workbench=workbench), step_id="live_codex_smoke", workbench=workbench),
        ),
        "connector": _write_json(
            evidence_dir / "connector-live-preflight.json",
            _with_context(_connector_live_payload(), step_id="connector_live_preflight", workbench=workbench),
        ),
        "doctor": _write_json(
            evidence_dir / "input-doctor.json",
            _with_context(_input_doctor_payload(), step_id="input_doctor", workbench=workbench),
        ),
    }


def _build_bundle(
    tmp_path: Path,
    workbench: Path,
    paths: dict[str, Path],
    *,
    write_report: bool = False,
    evidence_public_key: Path | None = None,
    require_signature: bool = False,
) -> dict:
    return evidence_bundle.build_evidence_bundle(
        workbench=workbench,
        sidecar_readiness_result=paths["sidecar"],
        visible_dispatch_bridge_result=paths["dispatch"],
        live_codex_smoke_result=paths["codex"],
        connector_live_preflight_result=paths["connector"],
        input_doctor_result=paths["doctor"],
        write_report=write_report,
        date="2026-06-27",
        evidence_public_key=evidence_public_key,
        require_signature=require_signature,
    )


def test_evidence_bundle_blocks_missing_default_files(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = evidence_bundle.build_evidence_bundle(
        workbench=workbench,
        evidence_dir=tmp_path / "missing-evidence",
        date="2026-06-27",
    )

    assert payload["status"] == "BLOCKED"
    assert payload["component_status"]["single_gateway_roundtrip"] == "BLOCKED"
    assert any(check["name"] == "evidence.single_gateway_roundtrip.path" for check in payload["checks"])
    assert payload["secret_policy"]["env_files_read"] is False
    assert len(payload["next_actions"]) == 1
    next_action = payload["next_actions"][0]
    assert "scripts/operator_marketing_live_target_runner.py" in next_action
    assert "--bundle-output" in next_action
    assert str(tmp_path / "missing-evidence" / "marketing-live-evidence-bundle.json") in next_action
    assert "scripts/hermes_discord_agent_members.py sidecar-readiness" not in next_action
    assert "scripts/operator_marketing_team_live_codex_smoke.py --enable-live" not in next_action
    assert "scripts/operator_marketing_connector_live_preflight.py --preflight-plan" not in next_action
    diagnostics = payload["data"]["diagnostic_subcommands"]
    assert any("scripts/discord_codex_single_gateway_smoke.py" in item for item in diagnostics)


def test_evidence_bundle_passes_redacted_target_evidence(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "PASS"
    assert payload["component_status"] == {
        "sidecar_readiness": "PASS",
        "visible_dispatch_bridge": "PASS",
        "live_codex_smoke": "PASS",
        "connector_live_preflight": "PASS",
        "input_doctor": "PASS",
    }
    assert len(payload["data"]["covered_agents"]) == len(readiness.REQUIRED_MARKETING_AGENT_IDS)
    assert len(payload["data"]["covered_connectors"]) == len(connectors.REQUIRED_CONNECTORS)
    assert payload["data"]["live_codex_non_simulated"] is True
    assert payload["data"]["live_codex_agentic_loop"] is True
    assert set(payload["data"]["input_doctor_target_input_ids"]) == set(evidence_bundle.EXPECTED_INPUT_DOCTOR_TARGET_INPUTS)
    assert payload["data"]["input_doctor_missing_target_input_ids"] == []
    assert payload["data"]["diagnostic_subcommands"] == []
    assert payload["evidence_context"]["session_id"] == SESSION_ID


def test_evidence_bundle_blocks_missing_visible_dispatch_bridge(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    paths["dispatch"].unlink()

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "BLOCKED"
    assert payload["component_status"]["visible_dispatch_bridge"] == "BLOCKED"
    assert any(
        check["name"] == "evidence.visible_dispatch_bridge.path"
        and check["status"] == "BLOCKED"
        for check in payload["checks"]
    )
    assert "visible_dispatch_bridge" in payload["evidence_context"]["missing_components"]


def test_evidence_bundle_revises_simulated_visible_dispatch_bridge(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    paths["dispatch"].write_text(
        json.dumps(
            _with_context(
                _visible_dispatch_payload(simulated_client_ids=True),
                step_id="visible_dispatch_bridge",
                workbench=workbench,
            )
        ),
        encoding="utf-8",
    )

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["visible_dispatch_bridge"] == "REVISE"
    assert payload["data"]["visible_dispatch_simulated_client_ids"] is True
    assert any(
        check["name"] == "visible_dispatch_bridge.non_simulated_client_ids"
        and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_passes_signed_target_evidence_when_required(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    private_key, public_key = _create_keypair(tmp_path)
    paths = _write_evidence_set(tmp_path)
    _sign_existing_evidence_set(paths, private_key)

    payload = _build_bundle(
        tmp_path,
        workbench,
        paths,
        evidence_public_key=public_key,
        require_signature=True,
    )

    assert payload["status"] == "PASS"
    assert payload["evidence_context"]["evidence_signature_required"] is True
    for label in {
        "sidecar_readiness",
        "visible_dispatch_bridge",
        "live_codex_smoke",
        "connector_live_preflight",
        "input_doctor",
    }:
        assert any(
            check["name"] == f"evidence.{label}.signature" and check["status"] == "PASS"
            for check in payload["checks"]
        )


def test_evidence_bundle_revises_symlinked_evidence_root(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    evidence_dir = paths["sidecar"].parent
    external_evidence_dir = tmp_path / "external-live-evidence-storage"
    evidence_dir.rename(external_evidence_dir)
    evidence_dir.symlink_to(external_evidence_dir, target_is_directory=True)

    payload = evidence_bundle.build_evidence_bundle(
        workbench=workbench,
        evidence_dir=evidence_dir,
        date="2026-06-27",
    )

    assert payload["status"] == "REVISE"
    assert all(status != "PASS" for status in payload["component_status"].values())
    assert any(
        check["name"] == "evidence.single_gateway_roundtrip.path" and check["status"] == "REVISE"
        for check in payload["checks"]
    )
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"


def test_evidence_bundle_revises_symlinked_bundle_output_parent(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    output_dir = tmp_path / "bundle-output"
    external_output_dir = tmp_path / "external-bundle-output"
    external_output_dir.mkdir(parents=True)
    output_dir.symlink_to(external_output_dir, target_is_directory=True)
    bundle_output = output_dir / "marketing-live-evidence-bundle.json"

    payload = evidence_bundle.build_evidence_bundle(
        workbench=workbench,
        sidecar_readiness_result=paths["sidecar"],
        visible_dispatch_bridge_result=paths["dispatch"],
        live_codex_smoke_result=paths["codex"],
        connector_live_preflight_result=paths["connector"],
        input_doctor_result=paths["doctor"],
        bundle_output=bundle_output,
        date="2026-06-27",
        overwrite=True,
    )

    assert payload["status"] == "REVISE"
    assert any("symlink" in error for error in payload["errors"])
    assert not (external_output_dir / "marketing-live-evidence-bundle.json").exists()
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"


def test_evidence_bundle_evidence_path_ignores_darwin_var_alias(tmp_path: Path) -> None:
    evidence_file = tmp_path / "sidecar-readiness.json"
    evidence_file.write_text("{}", encoding="utf-8")
    alias_path = _darwin_var_alias(evidence_file)

    assert evidence_bundle._unsafe_evidence_path_error(alias_path) is None


def test_evidence_bundle_pass_action_preserves_workbench_public_key_and_quoted_bundle_path(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path / "Hermes Operator Workbench")
    private_key, public_key = _create_keypair(tmp_path)
    paths = _write_evidence_set(tmp_path, workbench=workbench)
    _sign_existing_evidence_set(paths, private_key)
    bundle_output = tmp_path / "evidence with spaces" / "marketing live evidence bundle.json"

    payload = evidence_bundle.build_evidence_bundle(
        workbench=workbench,
        sidecar_readiness_result=paths["sidecar"],
        visible_dispatch_bridge_result=paths["dispatch"],
        live_codex_smoke_result=paths["codex"],
        connector_live_preflight_result=paths["connector"],
        input_doctor_result=paths["doctor"],
        bundle_output=bundle_output,
        evidence_public_key=public_key,
        require_signature=True,
    )

    assert payload["status"] == "PASS"
    assert len(payload["next_actions"]) == 1
    parts = shlex.split(payload["next_actions"][0])
    assert parts[:2] == [
        "runtime/hermes/hermes-agent/.venv/bin/python",
        "scripts/operator_marketing_live_acceptance_pack.py",
    ]
    assert parts[parts.index("--workbench") + 1] == str(workbench)
    assert parts[parts.index("--evidence-bundle") + 1] == str(bundle_output)
    assert parts[parts.index("--evidence-public-key") + 1] == str(public_key)
    assert "--write-report" in parts
    assert "--overwrite" in parts
    assert "--json" in parts
    saved = json.loads(bundle_output.read_text(encoding="utf-8"))
    saved_parts = shlex.split(saved["next_actions"][0])
    assert saved_parts[saved_parts.index("--workbench") + 1] == str(workbench)
    assert saved_parts[saved_parts.index("--evidence-bundle") + 1] == str(bundle_output)


def test_evidence_bundle_revises_signed_evidence_with_unapproved_target_python(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    private_key, public_key = _create_keypair(tmp_path)
    paths = _write_evidence_set(tmp_path)
    codex = json.loads(paths["codex"].read_text(encoding="utf-8"))
    command = list(codex["evidence_command_argv"])
    command[0] = str(tmp_path / "fake-python")
    codex["evidence_command_argv"] = command
    codex["evidence_command_sha256"] = evidence_bundle._command_sha256(command)
    paths["codex"].write_text(json.dumps(codex), encoding="utf-8")
    _sign_existing_evidence_set(paths, private_key)

    payload = _build_bundle(
        tmp_path,
        workbench,
        paths,
        evidence_public_key=public_key,
        require_signature=True,
    )

    assert payload["status"] == "REVISE"
    assert payload["evidence_context"]["status"] == "REVISE"
    assert any(
        check["name"] == "evidence.live_codex_smoke.command_shape"
        and check["status"] == "REVISE"
        and "target python is not approved" in check["message"]
        for check in payload["checks"]
    )


def test_evidence_bundle_requires_signatures_when_enabled(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _private_key, public_key = _create_keypair(tmp_path)
    paths = _write_evidence_set(tmp_path)

    payload = _build_bundle(
        tmp_path,
        workbench,
        paths,
        evidence_public_key=public_key,
        require_signature=True,
    )

    assert payload["status"] == "REVISE"
    assert payload["next_actions"][0].startswith("runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py")
    assert "--evidence-signing-key" in payload["next_actions"][0]
    assert str(public_key) in payload["next_actions"][0]
    assert any(
        check["name"] == "evidence.live_codex_smoke.signature" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_tampered_signed_evidence(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    private_key, public_key = _create_keypair(tmp_path)
    paths = _write_evidence_set(tmp_path)
    _sign_existing_evidence_set(paths, private_key)
    codex = json.loads(paths["codex"].read_text(encoding="utf-8"))
    codex["captured_at"] = "2000-01-01T00:00:00Z"
    paths["codex"].write_text(json.dumps(codex), encoding="utf-8")

    payload = _build_bundle(
        tmp_path,
        workbench,
        paths,
        evidence_public_key=public_key,
        require_signature=True,
    )

    assert payload["status"] == "REVISE"
    assert any(
        check["name"] == "evidence.live_codex_smoke.signature" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_one_shot_live_codex_evidence(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    paths["codex"].write_text(
        json.dumps(_with_context(_live_codex_payload(require_loop=False, workbench=workbench), step_id="live_codex_smoke")),
        encoding="utf-8",
    )

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_codex_smoke"] == "REVISE"
    assert payload["data"]["live_codex_agentic_loop"] is False
    assert any(
        check["name"] == "live_codex_smoke.agentic_loop" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_missing_command_provenance(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    codex = _with_context(_live_codex_payload(workbench=workbench), step_id="live_codex_smoke")
    codex.pop("evidence_command_argv")
    codex.pop("evidence_command_sha256")
    paths["codex"].write_text(json.dumps(codex), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["evidence_context"]["status"] == "REVISE"
    assert any(
        check["name"] == "evidence.live_codex_smoke.command_shape" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_wrong_live_codex_command_without_require_loop(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    codex = _with_context(_live_codex_payload(workbench=workbench), step_id="live_codex_smoke")
    command = [
        "python3",
        "scripts/operator_marketing_team_live_codex_smoke.py",
        "--enable-live",
        "--json",
    ]
    codex["evidence_command_argv"] = command
    codex["evidence_command_sha256"] = evidence_bundle._command_sha256(command)
    paths["codex"].write_text(json.dumps(codex), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["evidence_context"]["status"] == "REVISE"
    assert any(
        check["name"] == "evidence.live_codex_smoke.command_shape" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_duplicate_singleton_command_flags(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)

    doctor = json.loads(paths["doctor"].read_text(encoding="utf-8"))
    doctor_command = list(doctor["evidence_command_argv"])
    insert_at = doctor_command.index("--workbench") + 2
    doctor_command[insert_at:insert_at] = ["--workbench", str(tmp_path / "OtherWorkbench")]
    doctor["evidence_command_argv"] = doctor_command
    doctor["evidence_command_sha256"] = evidence_bundle._command_sha256(doctor_command)
    paths["doctor"].write_text(json.dumps(doctor), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["evidence_context"]["status"] == "REVISE"
    assert any(
        check["name"] == "evidence.input_doctor.command_shape"
        and check["status"] == "REVISE"
        and "duplicate --workbench" in check["message"]
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_mixed_target_command_context(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)

    doctor = json.loads(paths["doctor"].read_text(encoding="utf-8"))
    doctor_command = list(doctor["evidence_command_argv"])
    doctor_command[doctor_command.index("--workbench") + 1] = str(tmp_path / "OtherWorkbench")
    doctor["evidence_command_argv"] = doctor_command
    doctor["evidence_command_sha256"] = evidence_bundle._command_sha256(doctor_command)
    paths["doctor"].write_text(json.dumps(doctor), encoding="utf-8")

    sidecar = json.loads(paths["sidecar"].read_text(encoding="utf-8"))
    sidecar_command = list(sidecar["evidence_command_argv"])
    sidecar_command[sidecar_command.index("--manifest") + 1] = "/tmp/other-members.json"
    sidecar_command[sidecar_command.index("--env-file") + 1] = "/tmp/other-discord.env"
    sidecar["evidence_command_argv"] = sidecar_command
    sidecar["evidence_command_sha256"] = evidence_bundle._command_sha256(sidecar_command)
    paths["sidecar"].write_text(json.dumps(sidecar), encoding="utf-8")

    connector = json.loads(paths["connector"].read_text(encoding="utf-8"))
    connector_command = list(connector["evidence_command_argv"])
    connector_command[connector_command.index("--preflight-plan") + 1] = "/tmp/other-preflight.json"
    connector_command[connector_command.index("--env-file") + 1] = "/tmp/other-connectors.env"
    connector["evidence_command_argv"] = connector_command
    connector["evidence_command_sha256"] = evidence_bundle._command_sha256(connector_command)
    paths["connector"].write_text(json.dumps(connector), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["evidence_context"]["status"] == "REVISE"
    assert any(
        check["name"] == "evidence.target_context" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_live_codex_changed_types_without_artifact_identity(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    codex = _live_codex_payload()
    codex["evaluation"]["orchestrator_validation"].pop("changed_artifacts")
    paths["codex"].write_text(json.dumps(_with_context(codex, step_id="live_codex_smoke")), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_codex_smoke"] == "REVISE"
    assert payload["data"]["live_codex_artifact_identity_status"] == "REVISE"


def test_evidence_bundle_revises_live_codex_missing_changed_artifact_file(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    codex = json.loads(paths["codex"].read_text(encoding="utf-8"))
    artifact = codex["evaluation"]["orchestrator_validation"]["changed_artifacts"][0]
    (workbench / artifact["relative_path"]).unlink()
    paths["codex"].write_text(json.dumps(codex), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_codex_smoke"] == "REVISE"
    assert payload["data"]["live_codex_artifact_identity_status"] == "REVISE"
    assert any(
        check["name"] == "live_codex_smoke.artifact_files"
        and check["status"] == "REVISE"
        and "missing" in check["message"]
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_live_codex_changed_artifact_hash_mismatch(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    codex = json.loads(paths["codex"].read_text(encoding="utf-8"))
    artifact = codex["evaluation"]["orchestrator_validation"]["changed_artifacts"][0]
    artifact_path = workbench / artifact["relative_path"]
    artifact_path.write_text(artifact_path.read_text(encoding="utf-8") + "\nTampered after evidence.\n", encoding="utf-8")
    paths["codex"].write_text(json.dumps(codex), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_codex_smoke"] == "REVISE"
    assert payload["data"]["live_codex_artifact_identity_status"] == "REVISE"
    assert payload["data"]["live_codex_artifact_file_errors"]
    assert any(
        check["name"] == "live_codex_smoke.artifact_files"
        and check["status"] == "REVISE"
        and "sha256" in check["message"]
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_live_codex_missing_specialist_role_coverage(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    codex = _live_codex_payload(workbench=workbench)
    for artifact in codex["evaluation"]["orchestrator_validation"]["changed_artifacts"]:
        if artifact["role_id"] == "seo-content":
            artifact["role_id"] = "marketing-reviewer"
    paths["codex"].write_text(json.dumps(_with_context(codex, step_id="live_codex_smoke")), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_codex_smoke"] == "REVISE"
    assert "seo-content" in payload["data"]["live_codex_missing_agent_ids"]
    assert any(
        check["name"] == "live_codex_smoke.agent_coverage" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_token_leak(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    leaked = _sidecar_payload()
    leaked["debug_token"] = "mfa.AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    paths["sidecar"].write_text(json.dumps(_with_context(leaked, step_id="sidecar_readiness")), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "evidence.sidecar_readiness.secret_free" for check in payload["checks"])


def test_evidence_bundle_revises_duplicate_sidecar_bot_identity(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    sidecar = _sidecar_payload()
    first = readiness.REQUIRED_MARKETING_AGENT_IDS[0]
    second = readiness.REQUIRED_MARKETING_AGENT_IDS[1]
    sidecar["data"]["live"][second]["bot_user_id"] = sidecar["data"]["live"][first]["bot_user_id"]
    paths["sidecar"].write_text(json.dumps(_with_context(sidecar, step_id="sidecar_readiness")), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["sidecar_readiness"] == "REVISE"
    assert any(
        check["name"] == "sidecar_readiness.identity_shape" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_malformed_sidecar_bot_identity(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    sidecar = _sidecar_payload()
    first = readiness.REQUIRED_MARKETING_AGENT_IDS[0]
    sidecar["data"]["live"][first]["bot_user_id"] = "not-a-snowflake"
    paths["sidecar"].write_text(json.dumps(_with_context(sidecar, step_id="sidecar_readiness")), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["sidecar_readiness"] == "REVISE"
    assert any(
        check["name"] == "sidecar_readiness.identity_shape" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_incomplete_connector_coverage(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    connector = _connector_live_payload()
    connector["data"]["read_check_results"] = connector["data"]["read_check_results"][:-1]
    paths["connector"].write_text(json.dumps(_with_context(connector, step_id="connector_live_preflight")), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["connector_live_preflight"] == "REVISE"
    assert payload["data"]["missing_connectors"]


def test_evidence_bundle_revises_missing_session_context(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    paths["sidecar"].write_text(json.dumps(_sidecar_payload()), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["evidence_context"]["status"] == "REVISE"
    assert any(check["name"] == "evidence.sidecar_readiness.session_id" for check in payload["checks"])


def test_evidence_bundle_revises_mismatched_session_context(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    paths["connector"].write_text(
        json.dumps(_with_context(_connector_live_payload(), session_id="marketing-live-other-session", step_id="connector_live_preflight")),
        encoding="utf-8",
    )

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["evidence_context"]["status"] == "REVISE"
    assert any(check["name"] == "evidence.session_correlation" and check["status"] == "REVISE" for check in payload["checks"])


def test_evidence_bundle_revises_wrong_source_or_step_context(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    connector = _with_context(_connector_live_payload(), step_id="wrong_step")
    connector["evidence_source"] = "manual-copy"
    paths["connector"].write_text(json.dumps(connector), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "evidence.connector_live_preflight.source" and check["status"] == "REVISE" for check in payload["checks"])
    assert any(check["name"] == "evidence.connector_live_preflight.step_id" and check["status"] == "REVISE" for check in payload["checks"])


def test_evidence_bundle_revises_stale_evidence(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    paths["doctor"].write_text(
        json.dumps(_with_context(_input_doctor_payload(), captured_at="2000-01-01T00:00:00Z", step_id="input_doctor")),
        encoding="utf-8",
    )

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "evidence.input_doctor.freshness" and check["status"] == "REVISE" for check in payload["checks"])


def test_evidence_bundle_revises_input_doctor_summary_pass_with_blocked_detail(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    doctor = _with_context(_input_doctor_payload(), step_id="input_doctor")
    for item in doctor["data"]["target_inputs"]:
        if item["id"] == "connector_private_env_metadata":
            item["status"] = "BLOCKED"
    paths["doctor"].write_text(json.dumps(doctor), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["input_doctor"] == "REVISE"
    assert any(
        check["name"] == "input_doctor.target_input_details"
        and check["status"] == "REVISE"
        and "connector_private_env_metadata=BLOCKED" in check["message"]
        for check in payload["checks"]
    )


def test_evidence_bundle_revises_input_doctor_summary_pass_with_missing_detail_input(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    doctor = _with_context(_input_doctor_payload(), step_id="input_doctor")
    doctor["data"]["target_inputs"] = [
        item
        for item in doctor["data"]["target_inputs"]
        if item["id"] != "read_only_preflight_plan"
    ]
    paths["doctor"].write_text(json.dumps(doctor), encoding="utf-8")

    payload = _build_bundle(tmp_path, workbench, paths)

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["input_doctor"] == "REVISE"
    assert "read_only_preflight_plan" in payload["data"]["input_doctor_missing_target_input_ids"]
    assert any(
        check["name"] == "input_doctor.target_input_details"
        and check["status"] == "REVISE"
        and "missing target inputs: read_only_preflight_plan" in check["message"]
        for check in payload["checks"]
    )


def test_evidence_bundle_writes_valid_ops_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)

    payload = _build_bundle(tmp_path, workbench, paths, write_report=True)

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "saved_redacted_evidence_bundle" not in payload["claim_boundary"]["blocked_gates"]
    assert "final_live_acceptance_pack" in payload["claim_boundary"]["blocked_gates"]
    assert "explicit_operator_approval" not in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"].startswith("Saved redacted Single-Gateway-Bot V1 target evidence is internally consistent")
    report = workbench / payload["report"]["relative_path"]
    assert report.is_file()
    report_text = report.read_text(encoding="utf-8")
    assert "Evidence bundle status: `PASS`" in report_text
    assert "Complete agentic marketing team: `BLOCKED`" in report_text
    assert validator.validate_markdown_file(report, workbench, template=False) == []


def test_evidence_bundle_rerenders_written_report_after_late_validation_revise(
    tmp_path: Path,
    monkeypatch,
) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    original_validate = validator.validate_markdown_file

    def fail_evidence_bundle_report(path: Path, workbench_path: Path, *, template: bool) -> list[str]:
        if path.name.endswith("-marketing-live-evidence-bundle-pass.md"):
            return ["forced evidence bundle report validation error"]
        return original_validate(path, workbench_path, template=template)

    monkeypatch.setattr(validator, "validate_markdown_file", fail_evidence_bundle_report)

    payload = _build_bundle(tmp_path, workbench, paths, write_report=True)

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "final_live_acceptance_pack" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"] == ""
    assert len(payload["next_actions"]) == 1
    assert "operator_marketing_live_target_runner.py" in payload["next_actions"][0]
    assert "operator_marketing_live_acceptance_pack.py" not in payload["next_actions"][0]
    report = workbench / payload["report"]["relative_path"]
    report_text = report.read_text(encoding="utf-8")
    assert "Evidence bundle status: `REVISE`." in report_text
    assert "forced evidence bundle report validation error" in report_text
    assert "operator_marketing_live_target_runner.py" in report_text
    assert "operator_marketing_live_acceptance_pack.py" not in report_text


def test_evidence_bundle_report_conflict_recomputes_operator_next_action(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    report = workbench / "ops" / "reports" / "2026-06-27-marketing-live-evidence-bundle-pass.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("existing report", encoding="utf-8")
    bundle_output = tmp_path / "evidence" / "marketing-live-evidence-bundle.json"

    payload = evidence_bundle.build_evidence_bundle(
        workbench=workbench,
        sidecar_readiness_result=paths["sidecar"],
        visible_dispatch_bridge_result=paths["dispatch"],
        live_codex_smoke_result=paths["codex"],
        connector_live_preflight_result=paths["connector"],
        input_doctor_result=paths["doctor"],
        bundle_output=bundle_output,
        write_report=True,
        date="2026-06-27",
    )

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "final_live_acceptance_pack" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"] == ""
    assert len(payload["next_actions"]) == 1
    assert "operator_marketing_live_target_runner.py" in payload["next_actions"][0]
    assert "operator_marketing_live_acceptance_pack.py" not in payload["next_actions"][0]
    saved = json.loads(bundle_output.read_text(encoding="utf-8"))
    assert saved["status"] == "REVISE"
    assert saved["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert saved["claim_boundary"]["safe_claim"] == ""
    assert "operator_marketing_live_target_runner.py" in saved["next_actions"][0]
    assert "operator_marketing_live_acceptance_pack.py" not in saved["next_actions"][0]


def test_evidence_bundle_cli_json(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)
    bundle_output = tmp_path / "evidence" / "marketing-live-evidence-bundle.json"

    returncode = evidence_bundle.main(
        [
            "--workbench",
            str(workbench),
            "--sidecar-readiness-result",
            str(paths["sidecar"]),
            "--visible-dispatch-bridge-result",
            str(paths["dispatch"]),
            "--live-codex-smoke-result",
            str(paths["codex"]),
            "--connector-live-preflight-result",
            str(paths["connector"]),
            "--input-doctor-result",
            str(paths["doctor"]),
            "--bundle-output",
            str(bundle_output),
            "--date",
            "2026-06-27",
            "--json",
        ]
    )

    assert returncode == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "saved_redacted_evidence_bundle" not in payload["claim_boundary"]["blocked_gates"]
    assert "final_live_acceptance_pack" in payload["claim_boundary"]["blocked_gates"]
    assert payload["next_actions"]
    parts = shlex.split(payload["next_actions"][0])
    assert parts[parts.index("--workbench") + 1] == str(workbench)
    assert parts[parts.index("--evidence-bundle") + 1] == str(bundle_output)
    assert bundle_output.is_file()
    saved = json.loads(bundle_output.read_text(encoding="utf-8"))
    assert saved["status"] == "PASS"
    assert saved["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    saved_parts = shlex.split(saved["next_actions"][0])
    assert saved_parts[saved_parts.index("--workbench") + 1] == str(workbench)
    assert saved_parts[saved_parts.index("--evidence-bundle") + 1] == str(bundle_output)


def test_evidence_bundle_cli_text_exposes_complete_team_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    paths = _write_evidence_set(tmp_path)

    returncode = evidence_bundle.main(
        [
            "--workbench",
            str(workbench),
            "--sidecar-readiness-result",
            str(paths["sidecar"]),
            "--visible-dispatch-bridge-result",
            str(paths["dispatch"]),
            "--live-codex-smoke-result",
            str(paths["codex"]),
            "--connector-live-preflight-result",
            str(paths["connector"]),
            "--input-doctor-result",
            str(paths["doctor"]),
            "--date",
            "2026-06-27",
        ]
    )

    assert returncode == 0
    output = capsys.readouterr().out
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=Saved redacted Single-Gateway-Bot V1 target evidence is internally consistent" in output
