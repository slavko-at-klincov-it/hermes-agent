import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_live_evidence_bundle as evidence_bundle
from scripts import operator_marketing_live_evidence_signature as evidence_signature
from scripts import operator_marketing_live_target_runner as target_runner
from scripts import operator_marketing_team_iteration as team_iteration
from scripts import operator_marketing_team_readiness as readiness
from scripts import operator_marketing_team_smoke as team_smoke
from scripts import operator_marketing_team_run as team_run
from scripts import operator_workbench_validate as validator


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


def test_write_redacted_json_fingerprints_preview_fields(tmp_path: Path) -> None:
    output = tmp_path / "evidence.json"
    error = target_runner._write_redacted_json(
        output,
        {
            "status": "PASS",
            "data": {
                "message_preview": "private operator prompt",
                "nested": {"bot_reply_preview": "private bot reply"},
            },
            "secret_policy": {"token_printed": False},
        },
    )

    assert error is None
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["data"]["message_preview"]["redacted"] is True
    assert saved["data"]["nested"]["bot_reply_preview"]["redacted"] is True
    assert "private operator prompt" not in output.read_text(encoding="utf-8")
    assert "private bot reply" not in output.read_text(encoding="utf-8")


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
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the live Codex evidence campaign sprint.",
        source_run=by_type.get("campaign-sprint-pack", ""),
        require_runs=True,
        write_artifact=True,
        date=date,
        overwrite=True,
    )
    assert iteration["status"] == "PASS"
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


def _create_complete_local_loop(workbench: Path) -> None:
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with source evidence",
        slug="local-ai-sprint",
        date="2026-06-27",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-27",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-27",
    )
    assert iteration["status"] == "PASS"
    assert approval["status"] == "PASS"


def _write_manifest(tmp_path: Path) -> Path:
    agents = []
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        agents.append(
            {
                "id": agent_id,
                "display_name": f"Hermes {agent_id}",
                "profile": agent_id,
                "skills": ["plan"],
                "token_env": f"HERMES_MARKETING_{agent_id.upper().replace('-', '_')}_TOKEN",
                "client_id": str(1510000000000000000 + idx),
                "permissions": "0",
            }
        )
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "guild_id": "1516381327212019722",
                "channel_ids": ["1516381329984327763"],
                "agents": agents,
            }
        ),
        encoding="utf-8",
    )
    return manifest


def _write_profiles(tmp_path: Path) -> Path:
    profiles = tmp_path / "profiles"
    agents = json.loads((tmp_path / "members.json").read_text(encoding="utf-8"))["agents"]
    for agent in agents:
        profile = profiles / agent["profile"]
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "profile.yaml").write_text(
            json.dumps(
                {
                    "description": agent.get("description", ""),
                    "agent": {
                        "id": agent["id"],
                        "display_name": agent["display_name"],
                        "profile": agent["profile"],
                        "token_env": agent["token_env"],
                        "preferred_skills": agent["skills"],
                        "routing": {"uses_codex_orchestrator_gateway": True},
                    },
                }
            ),
            encoding="utf-8",
        )
        for skill in agent["skills"]:
            skill_dir = profile / "skills" / skill
            skill_dir.mkdir(parents=True, exist_ok=True)
            (skill_dir / "SKILL.md").write_text(
                f"---\nname: {skill}\ndescription: Test skill\n---\n\n# {skill}\n",
                encoding="utf-8",
            )
    return profiles


def _write_runtime_config(tmp_path: Path, workbench: Path) -> Path:
    config = tmp_path / "config.yaml"
    project_workdirs = {
        alias: {"workdir": str(workbench), "allow_dirty": True}
        for alias in readiness.WORKBENCH_ALIASES
    }
    config.write_text(json.dumps({"codex_orchestrator": {"project_workdirs": project_workdirs}}), encoding="utf-8")
    return config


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
            "raw_customer_files_read": False,
            "token_printed": False,
        },
    }


def _visible_dispatch_payload(*, simulated_client_ids: bool = False) -> dict:
    routes = {}
    command_shapes = {}
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        routes[agent_id] = {
            "bot_user_id": str(1518000000000000000 + idx),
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


def _live_codex_payload(*, workbench: Path | None = None) -> dict:
    changed_types = sorted(team_smoke.EXPECTED_ARTIFACT_TYPES | evidence_bundle.REQUIRED_LIVE_CODEX_LOOP_TYPES)
    changed_artifacts = [
        {
            "type": artifact_type,
            "relative_path": _artifact_relative_path(artifact_type),
            "file_name": f"{artifact_type}.md",
            "size": 100 + index,
            "role_id": ROLE_BY_ARTIFACT_TYPE.get(artifact_type, "marketing-team"),
            "provenance_artifact_type": artifact_type,
            "generation_mode": "deterministic_builder",
            "live_codex_worker": "false",
            "sha256": f"{index:064x}"[-64:],
        }
        for index, artifact_type in enumerate(changed_types, start=1)
    ]
    payload = {
        "status": "PASS",
        "result": {"completed": True, "final_response": "MARKETING_TEAM_SMOKE_PASS"},
        "evaluation": {
            "delegate": {
                "expected_marker_found": True,
                "simulated_codex_cli": False,
                "status": "completed",
            },
            "orchestrator_validation": {
                "status": "PASS",
                "require_loop": True,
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
        },
    }
    if workbench is not None:
        _materialize_live_codex_artifacts(workbench, payload)
    return payload


def _connector_live_payload() -> dict:
    return {
        "status": "PASS",
        "checks": [{"name": "live_preflight.ready", "status": "PASS", "message": "ready"}],
        "data": {
            "read_check_results": [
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
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": True,
            "raw_customer_files_read": False,
            "token_printed": False,
            "response_body_printed": False,
            "live_enabled": True,
            "read_only_http_attempted": True,
            "live_mutation_attempted": False,
        },
    }


def _target_inputs(status: str = "PASS") -> list[dict]:
    private_status = status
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
            "status": private_status,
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
            "status": private_status,
            "gate_kind": "private_metadata",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": True,
        },
    ]


def _input_doctor_payload(status: str = "PASS") -> dict:
    blocked = [] if status == "PASS" else ["discord_private_env_metadata", "connector_private_env_metadata"]
    return {
        "status": status,
        "data": {
            "discord_input_readiness": status,
            "connector_input_readiness": status,
            "blocked_input_ids": blocked,
            "revise_input_ids": [],
            "target_inputs": _target_inputs(status),
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "raw_customer_files_read": False,
            "token_printed": False,
            "discord_client_started": False,
            "read_only_http_attempted": False,
            "live_mutation_attempted": False,
        },
    }


def _completed(command: list[str], payload: dict, returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(command, returncode, stdout=json.dumps(payload), stderr="")


def _single_gateway_payload(status: str = "PASS", *, workbench: Path | None = None) -> dict:
    return {
        "status": status,
        "checks": [
            {"name": "discord.user_message", "status": "PASS", "message": "observed"},
            {"name": "discord.gateway_bot_reply", "status": "PASS", "message": "observed"},
            {"name": "gateway.route", "status": "PASS", "message": "delegate"},
            {"name": "codex_bridge.delegate", "status": "PASS", "message": "marker"},
            {"name": "workbench.validation", "status": "PASS", "message": "valid"},
        ],
        "data": {
            "single_gateway_bot_v1": True,
            "visible_sidecar_required": False,
            "internal_profiles_only": True,
            "user_message_id": "1519000000000000001",
            "bot_reply_id": "1519000000000000002",
            "route": "delegate_codex",
            "routing_reason": "discord_agent_fallback",
            "expected_marker_found": True,
            "start_error": False,
            "workbench_validation_status": "PASS",
            "workdir": str(workbench or Path("/tmp/HermesOperatorWorkbench")),
            "gateway_log": {"delegate_codex_count": 1, "contains_qwen": False},
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": True,
            "raw_customer_files_read": False,
            "token_printed": False,
            "live_mutation_attempted": False,
            "external_mutation_attempted": False,
            "cookies_read": False,
            "keychain_read": False,
            "browser_session_data_read": False,
        },
    }


def _create_keypair(tmp_path: Path) -> tuple[Path, Path]:
    private_key = tmp_path / "secrets" / "hermes" / "marketing-live-evidence-ed25519-signing-key.pem"
    public_key = tmp_path / "config" / "hermes" / "marketing-live-evidence-ed25519-public.pem"
    evidence_signature.generate_keypair(private_key, public_key)
    return private_key, public_key


def _evidence_dir(tmp_path: Path) -> Path:
    return tmp_path / "runtime" / "state" / "hermes-marketing-live-evidence"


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


def _bundle_path(tmp_path: Path) -> Path:
    return _evidence_dir(tmp_path) / "marketing-live-evidence-bundle.json"


def _valid_runner_for_workbench(workbench: Path):
    def run(command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        text = " ".join(command)
        if "discord_codex_single_gateway_smoke.py" in text:
            return _completed(command, _single_gateway_payload(workbench=workbench))
        if "operator_marketing_live_input_doctor.py" in text:
            return _completed(command, _input_doctor_payload())
        if "hermes_discord_agent_members.py" in text:
            return _completed(command, _sidecar_payload())
        if "operator_marketing_visible_dispatch_smoke.py" in text:
            return _completed(command, _visible_dispatch_payload())
        if "operator_marketing_team_live_codex_smoke.py" in text:
            assert "--require-loop" in command
            return _completed(command, _live_codex_payload(workbench=workbench))
        if "operator_marketing_connector_live_preflight.py" in text:
            return _completed(command, _connector_live_payload())
        raise AssertionError(f"unexpected command: {command}")

    return run


def _build_payload(
    tmp_path: Path,
    *,
    enable_live: bool,
    runner=None,
    write_report: bool = False,
    signing_key_ready: bool = True,
    target_python: str = "python3",
) -> dict:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    active_runner = runner or _valid_runner_for_workbench(workbench)
    private_key, public_key = _create_keypair(tmp_path)
    if not signing_key_ready:
        private_key = tmp_path / "secrets" / "hermes" / "marketing-live-evidence-ed25519-signing-key.pem"
        private_key.unlink()
    original_project_home = target_runner.PROJECT_HOME
    target_runner.PROJECT_HOME = tmp_path
    try:
        return target_runner.build_target_runner(
            workbench=workbench,
            evidence_dir=_evidence_dir(tmp_path),
            bundle_output=_bundle_path(tmp_path),
            manifest=_write_manifest(tmp_path),
            profiles_root=_write_profiles(tmp_path),
            runtime_config=_write_runtime_config(tmp_path, workbench),
            launch_agent=None,
            discord_env_file=tmp_path / "discord-agent-members.env",
            connector_env_file=tmp_path / "marketing-connectors.env",
            live_preflight_plan=tmp_path / "marketing-live-preflight.json",
            evidence_signing_key=private_key,
            evidence_public_key=public_key,
            enable_live=enable_live,
            python=target_python,
            write_report=write_report,
            date="2026-06-27",
            overwrite=True,
            command_runner=active_runner,
        )
    finally:
        target_runner.PROJECT_HOME = original_project_home


def test_target_runner_blocks_without_enable_live(tmp_path: Path) -> None:
    def fail_runner(_command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        raise AssertionError("dry run must not execute target subcommands")

    payload = _build_payload(tmp_path, enable_live=False, runner=fail_runner)

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["target_subcommands_executed"] is False
    assert all(step["status"] == "BLOCKED" for step in payload["target_steps"])
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "guarded_target_runner_sequence" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"] == "No safe guarded target-runner claim yet."
    assert len(payload["next_actions"]) == 1
    assert payload["next_actions"][0].startswith("runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py")
    assert "--python python3" in payload["next_actions"][0]
    assert "--evidence-signing-key" in payload["next_actions"][0]
    assert "--evidence-public-key" in payload["next_actions"][0]
    assert any("discord_codex_single_gateway_smoke.py" in command for command in payload["data"]["diagnostic_subcommands"])


def test_target_runner_passes_with_redacted_fake_target_outputs(tmp_path: Path) -> None:
    payload = _build_payload(tmp_path, enable_live=True, write_report=True)

    assert payload["status"] == "PASS"
    assert payload["component_status"]["evidence_bundle"] == "PASS"
    assert payload["component_status"]["acceptance_pack"] == "PASS"
    assert all(step["status"] == "PASS" for step in payload["target_steps"])
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "PASS"
    assert "guarded_target_runner_sequence" not in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"].startswith("Guarded target runner passed")
    assert payload["next_actions"] == []
    assert any("discord_codex_single_gateway_smoke.py" in command for command in payload["data"]["diagnostic_subcommands"])
    evidence_dir = _evidence_dir(tmp_path)
    assert (evidence_dir / "single-gateway-roundtrip.json").is_file()
    assert _bundle_path(tmp_path).is_file()
    evidence_files = [
        evidence_dir / "single-gateway-roundtrip.json",
    ]
    evidence_payloads = [json.loads(path.read_text(encoding="utf-8")) for path in evidence_files]
    session_ids = {item["evidence_session_id"] for item in evidence_payloads}
    assert len(session_ids) == 1
    assert next(iter(session_ids)) == payload["data"]["evidence_session_id"]
    for evidence in evidence_payloads:
        command = evidence["evidence_command_argv"]
        assert isinstance(command, list)
        assert evidence["evidence_command_sha256"] == target_runner._command_sha256(command)
        assert evidence["evidence_signature"]["algorithm"] == "Ed25519"
        assert evidence["evidence_signature"]["signature_b64"]
    for step in payload["target_steps"]:
        identity = step["evidence_identity"]
        assert identity["status"] == "PASS"
        assert identity["evidence_session_id"] == payload["data"]["evidence_session_id"]
        assert identity["evidence_step_id"] == step["id"]
        assert identity["evidence_source"] == "operator_marketing_live_target_runner"
        assert identity["evidence_command_sha256"]
        assert identity["evidence_signature_status"] == "PASS"
        assert identity["captured_at"]
    bundle = json.loads(_bundle_path(tmp_path).read_text(encoding="utf-8"))
    assert bundle["evidence_context"]["status"] == "PASS"
    assert bundle["evidence_context"]["session_id"] == payload["data"]["evidence_session_id"]
    assert any(
        check["name"] == "evidence.single_gateway_roundtrip.signature" and check["status"] == "PASS"
        for check in bundle["checks"]
    )
    report = Path(payload["report"]["path"])
    assert report.is_file()
    report_text = report.read_text(encoding="utf-8")
    assert "Complete agentic marketing team: `PASS`" not in report_text
    assert validator.validate_markdown_file(report, Path(payload["workbench"]), template=False) == []


def test_target_runner_rerenders_written_report_after_late_validation_revise(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_validate = validator.validate_markdown_file

    def fail_target_runner_report(path: Path, workbench: Path, *, template: bool) -> list[str]:
        if path.name.endswith("-marketing-live-target-runner-pass.md"):
            return ["forced target runner report validation error"]
        return original_validate(path, workbench, template=template)

    monkeypatch.setattr(validator, "validate_markdown_file", fail_target_runner_report)

    payload = _build_payload(tmp_path, enable_live=True, write_report=True)

    assert payload["status"] == "REVISE"
    assert payload["errors"] == ["forced target runner report validation error"]
    assert len(payload["next_actions"]) == 1
    assert payload["next_actions"][0].startswith(
        "runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py"
    )
    report = Path(payload["report"]["path"])
    report_text = report.read_text(encoding="utf-8")
    assert "Target runner status: `REVISE`." in report_text
    assert "Final acceptance claim: `BLOCKED`" in report_text
    assert "forced target runner report validation error" in payload["errors"]
    assert "- No follow-up commands were produced." not in report_text


def test_target_runner_revises_unapproved_target_python_without_running_commands(tmp_path: Path) -> None:
    calls: list[list[str]] = []
    fake_python = tmp_path / "fake-python"
    fake_python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    def recording_runner(command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return _completed(command, _input_doctor_payload())

    payload = _build_payload(
        tmp_path,
        enable_live=True,
        runner=recording_runner,
        target_python=str(fake_python),
    )

    assert payload["status"] == "REVISE"
    assert calls == []
    assert payload["secret_policy"]["target_subcommands_executed"] is False
    assert any("target python is not approved" in error for error in payload["data"]["target_python_errors"])
    assert not (_evidence_dir(tmp_path) / "single-gateway-roundtrip.json").exists()
    assert str(fake_python) not in " ".join(payload["next_actions"])


def test_target_runner_blocks_live_without_evidence_signing_key(tmp_path: Path) -> None:
    def fail_runner(_command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        raise AssertionError("live target subcommands must not run without signing key")

    payload = _build_payload(
        tmp_path,
        enable_live=True,
        runner=fail_runner,
        signing_key_ready=False,
    )

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["target_subcommands_executed"] is False
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "signing_errors" in payload["data"]
    assert len(payload["next_actions"]) == 1
    assert "operator_marketing_live_evidence_signature.py" in payload["next_actions"][0]
    assert payload["data"]["deferred_next_action_count"] == 1
    assert payload["data"]["deferred_next_actions"][0].startswith(
        "runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py"
    )
    assert not (_evidence_dir(tmp_path) / "single-gateway-roundtrip.json").exists()


def test_evidence_signature_keypair_allows_dedicated_secret_path(tmp_path: Path) -> None:
    private_key = tmp_path / "secrets" / "hermes" / "marketing-live-evidence-ed25519-signing-key.pem"
    public_key = tmp_path / "config" / "hermes" / "marketing-live-evidence-ed25519-public.pem"

    payload = evidence_signature.generate_keypair(private_key, public_key)

    assert payload["private_key_path"] == str(private_key)
    assert payload["public_key_path"] == str(public_key)
    assert private_key.is_file()
    assert public_key.is_file()


def test_evidence_signature_keypair_rejects_protected_auth_path(tmp_path: Path) -> None:
    private_key = tmp_path / "secrets" / "auth.json"
    public_key = tmp_path / "keys" / "marketing-live-evidence-public.pem"

    with pytest.raises(evidence_signature.EvidenceSignatureError) as error:
        evidence_signature.generate_keypair(private_key, public_key)

    assert "refusing protected evidence signing key path" in str(error.value)
    assert not private_key.exists()


def test_evidence_signature_cli_rejects_non_dedicated_key_paths(tmp_path: Path, capsys) -> None:
    private_key = tmp_path / "keys" / "marketing-live-evidence-signing-key.pem"
    public_key = tmp_path / "keys" / "marketing-live-evidence-public.pem"

    returncode = evidence_signature.main(
        [
            "--create-keypair",
            "--private-key",
            str(private_key),
            "--public-key",
            str(public_key),
            "--json",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert returncode == 2
    assert payload["status"] == "BLOCKED"
    assert "dedicated path" in payload["errors"][0]
    assert not private_key.exists()
    assert not public_key.exists()


def test_evidence_signature_keypair_rejects_symlink_private_key_with_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "target.pem"
    target.write_text("leave-me-alone", encoding="utf-8")
    private_key = tmp_path / "secrets" / "hermes" / "marketing-live-evidence-ed25519-signing-key.pem"
    public_key = tmp_path / "config" / "hermes" / "marketing-live-evidence-ed25519-public.pem"
    private_key.parent.mkdir(parents=True)
    private_key.symlink_to(target)

    with pytest.raises(evidence_signature.EvidenceSignatureError) as error:
        evidence_signature.generate_keypair(private_key, public_key, overwrite=True)

    assert "refusing symlink evidence signing key path" in str(error.value)
    assert target.read_text(encoding="utf-8") == "leave-me-alone"
    assert not public_key.exists()


def test_evidence_signature_keypair_rejects_symlink_private_key_parent(tmp_path: Path) -> None:
    external = tmp_path / "external-secrets"
    external.mkdir()
    symlink_parent = tmp_path / "secrets" / "hermes"
    symlink_parent.parent.mkdir()
    symlink_parent.symlink_to(external, target_is_directory=True)
    private_key = symlink_parent / "marketing-live-evidence-ed25519-signing-key.pem"
    public_key = tmp_path / "config" / "hermes" / "marketing-live-evidence-ed25519-public.pem"

    with pytest.raises(evidence_signature.EvidenceSignatureError) as error:
        evidence_signature.generate_keypair(private_key, public_key, overwrite=True)

    assert "symlink" in str(error.value)
    assert str(symlink_parent) in str(error.value)
    assert not (external / private_key.name).exists()
    assert not public_key.exists()


def test_evidence_signature_keypair_rejects_symlink_public_key_parent(tmp_path: Path) -> None:
    external = tmp_path / "external-config"
    external.mkdir()
    symlink_parent = tmp_path / "config" / "hermes"
    symlink_parent.parent.mkdir()
    symlink_parent.symlink_to(external, target_is_directory=True)
    private_key = tmp_path / "secrets" / "hermes" / "marketing-live-evidence-ed25519-signing-key.pem"
    public_key = symlink_parent / "marketing-live-evidence-ed25519-public.pem"

    with pytest.raises(evidence_signature.EvidenceSignatureError) as error:
        evidence_signature.generate_keypair(private_key, public_key, overwrite=True)

    assert "symlink" in str(error.value)
    assert str(symlink_parent) in str(error.value)
    assert not private_key.exists()
    assert not (external / public_key.name).exists()


def test_evidence_signature_key_paths_ignore_darwin_var_alias(tmp_path: Path) -> None:
    private_key, public_key = _create_keypair(tmp_path)

    assert evidence_signature.evidence_key_path_errors(
        private_key_path=_darwin_var_alias(private_key),
        public_key_path=_darwin_var_alias(public_key),
    ) == []


def test_target_runner_blocks_protected_non_dedicated_signing_key_without_reading(
    tmp_path: Path,
) -> None:
    allowed_private_key, public_key = _create_keypair(tmp_path)
    protected_private_key = tmp_path / "secrets" / "auth.json"
    protected_private_key.parent.mkdir(parents=True, exist_ok=True)
    protected_private_key.write_bytes(allowed_private_key.read_bytes())

    def fail_runner(_command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        raise AssertionError("live target subcommands must not run with protected signing key path")

    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    payload = target_runner.build_target_runner(
        workbench=workbench,
        evidence_dir=_evidence_dir(tmp_path),
        bundle_output=_bundle_path(tmp_path),
        manifest=_write_manifest(tmp_path),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=tmp_path / "discord-agent-members.env",
        connector_env_file=tmp_path / "marketing-connectors.env",
        live_preflight_plan=tmp_path / "marketing-live-preflight.json",
        evidence_signing_key=protected_private_key,
        evidence_public_key=public_key,
        enable_live=True,
        python="python3",
        date="2026-06-27",
        overwrite=True,
        command_runner=fail_runner,
    )

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["target_subcommands_executed"] is False
    assert payload["secret_policy"]["evidence_signing_key_file_read"] is False
    assert any("refusing protected evidence signing key path" in error for error in payload["data"]["signing_errors"])
    assert "auth.json" not in " ".join(payload["next_actions"])
    assert "auth.json" not in " ".join(payload["data"]["deferred_next_actions"])
    assert not (_evidence_dir(tmp_path) / "single-gateway-roundtrip.json").exists()


def test_target_runner_blocks_symlinked_dedicated_signing_key_parent_without_running_commands(
    tmp_path: Path,
) -> None:
    external = tmp_path / "external-hermes-secrets"
    external.mkdir()
    symlink_parent = tmp_path / "secrets" / "hermes"
    symlink_parent.parent.mkdir()
    symlink_parent.symlink_to(external, target_is_directory=True)
    private_key = symlink_parent / "marketing-live-evidence-ed25519-signing-key.pem"
    public_key = tmp_path / "config" / "hermes" / "marketing-live-evidence-ed25519-public.pem"
    private_key_source, public_key_source = _create_keypair(tmp_path / "key-source")
    private_key.write_bytes(private_key_source.read_bytes())
    public_key.parent.mkdir(parents=True)
    public_key.write_bytes(public_key_source.read_bytes())

    def fail_runner(_command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        raise AssertionError("live target subcommands must not run with symlinked signing key parent")

    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    original_project_home = target_runner.PROJECT_HOME
    target_runner.PROJECT_HOME = tmp_path
    try:
        payload = target_runner.build_target_runner(
            workbench=workbench,
            evidence_dir=_evidence_dir(tmp_path),
            bundle_output=_bundle_path(tmp_path),
            manifest=_write_manifest(tmp_path),
            profiles_root=_write_profiles(tmp_path),
            runtime_config=_write_runtime_config(tmp_path, workbench),
            launch_agent=None,
            discord_env_file=tmp_path / "discord-agent-members.env",
            connector_env_file=tmp_path / "marketing-connectors.env",
            live_preflight_plan=tmp_path / "marketing-live-preflight.json",
            evidence_signing_key=private_key,
            evidence_public_key=public_key,
            enable_live=True,
            python="python3",
            date="2026-06-27",
            overwrite=True,
            command_runner=fail_runner,
        )
    finally:
        target_runner.PROJECT_HOME = original_project_home

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["target_subcommands_executed"] is False
    assert payload["secret_policy"]["evidence_signing_key_file_read"] is False
    assert any("symlink" in error for error in payload["data"]["signing_errors"])
    assert str(symlink_parent) in " ".join(payload["data"]["signing_errors"])
    assert not (_evidence_dir(tmp_path) / "single-gateway-roundtrip.json").exists()


def test_target_runner_blocks_non_dedicated_public_key_without_creating_it(tmp_path: Path) -> None:
    private_key, _public_key = _create_keypair(tmp_path)
    non_dedicated_public_key = tmp_path / "keys" / "marketing-live-evidence-public.pem"

    def fail_runner(_command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        raise AssertionError("live target subcommands must not run with non-dedicated public key path")

    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    original_project_home = target_runner.PROJECT_HOME
    target_runner.PROJECT_HOME = tmp_path
    try:
        payload = target_runner.build_target_runner(
            workbench=workbench,
            evidence_dir=_evidence_dir(tmp_path),
            bundle_output=_bundle_path(tmp_path),
            manifest=_write_manifest(tmp_path),
            profiles_root=_write_profiles(tmp_path),
            runtime_config=_write_runtime_config(tmp_path, workbench),
            launch_agent=None,
            discord_env_file=tmp_path / "discord-agent-members.env",
            connector_env_file=tmp_path / "marketing-connectors.env",
            live_preflight_plan=tmp_path / "marketing-live-preflight.json",
            evidence_signing_key=private_key,
            evidence_public_key=non_dedicated_public_key,
            enable_live=True,
            python="python3",
            date="2026-06-27",
            overwrite=True,
            command_runner=fail_runner,
        )
    finally:
        target_runner.PROJECT_HOME = original_project_home

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["target_subcommands_executed"] is False
    assert payload["secret_policy"]["evidence_signing_key_file_read"] is False
    assert any("evidence public key path must be the dedicated path" in error for error in payload["data"]["signing_errors"])
    assert not non_dedicated_public_key.exists()
    assert str(non_dedicated_public_key) not in " ".join(payload["next_actions"])
    assert str(non_dedicated_public_key) not in " ".join(payload["data"]["deferred_next_actions"])


def test_target_runner_clear_errors_do_not_expose_raw_target_steps(tmp_path: Path, monkeypatch) -> None:
    calls: list[list[str]] = []

    def fail_runner(command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        raise AssertionError("target commands must not run when stale evidence cannot be cleared")

    monkeypatch.setattr(
        target_runner,
        "_clear_stale_evidence",
        lambda _paths: ["refusing protected or symlink evidence path: stale-sidecar"],
    )

    payload = _build_payload(tmp_path, enable_live=True, runner=fail_runner)

    assert payload["status"] == "REVISE"
    assert calls == []
    assert payload["secret_policy"]["target_subcommands_executed"] is False
    assert payload["data"]["clear_errors"] == ["refusing protected or symlink evidence path: stale-sidecar"]
    assert len(payload["next_actions"]) == 1
    assert payload["next_actions"][0].startswith(
        "runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py"
    )
    assert not any("hermes_discord_agent_members.py sidecar-readiness" in action for action in payload["next_actions"])
    assert not any("operator_marketing_team_live_codex_smoke.py" in action for action in payload["next_actions"])
    assert any("discord_codex_single_gateway_smoke.py" in item for item in payload["data"]["diagnostic_subcommands"])


def test_target_runner_revises_symlinked_evidence_root_before_running_commands(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    private_key, public_key = _create_keypair(tmp_path)
    evidence_dir = _evidence_dir(tmp_path)
    external_evidence_dir = tmp_path / "external-live-evidence-storage"
    external_evidence_dir.mkdir(parents=True)
    evidence_dir.parent.mkdir(parents=True)
    evidence_dir.symlink_to(external_evidence_dir, target_is_directory=True)
    calls: list[list[str]] = []

    def recording_runner(command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return _completed(command, _single_gateway_payload(workbench=workbench))

    original_project_home = target_runner.PROJECT_HOME
    target_runner.PROJECT_HOME = tmp_path
    try:
        payload = target_runner.build_target_runner(
            workbench=workbench,
            evidence_dir=evidence_dir,
            bundle_output=evidence_dir / "marketing-live-evidence-bundle.json",
            manifest=_write_manifest(tmp_path),
            profiles_root=_write_profiles(tmp_path),
            runtime_config=_write_runtime_config(tmp_path, workbench),
            launch_agent=None,
            discord_env_file=tmp_path / "discord-agent-members.env",
            connector_env_file=tmp_path / "marketing-connectors.env",
            live_preflight_plan=tmp_path / "marketing-live-preflight.json",
            evidence_signing_key=private_key,
            evidence_public_key=public_key,
            enable_live=True,
            python="python3",
            date="2026-06-27",
            overwrite=True,
            command_runner=recording_runner,
        )
    finally:
        target_runner.PROJECT_HOME = original_project_home

    assert payload["status"] == "REVISE"
    assert calls == []
    assert payload["secret_policy"]["target_subcommands_executed"] is False
    assert any("symlink" in error for error in payload["data"]["clear_errors"])
    assert not (external_evidence_dir / "single-gateway-roundtrip.json").exists()
    assert len(payload["next_actions"]) == 1
    assert payload["next_actions"][0].startswith(
        "runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py"
    )


def test_target_runner_evidence_path_ignores_darwin_var_alias(tmp_path: Path) -> None:
    evidence_file = _evidence_dir(tmp_path) / "single-gateway-roundtrip.json"
    evidence_file.parent.mkdir(parents=True)
    evidence_file.write_text("{}", encoding="utf-8")

    assert target_runner._unsafe_evidence_path_error(_darwin_var_alias(evidence_file)) is None


def test_target_runner_revises_tampered_written_evidence_identity(tmp_path: Path, monkeypatch) -> None:
    original_write = target_runner._write_redacted_json

    def tampering_write(path: Path, payload: dict) -> str | None:
        error = original_write(path, payload)
        if error:
            return error
        written = json.loads(path.read_text(encoding="utf-8"))
        written["evidence_session_id"] = "stale-or-wrong-session"
        path.write_text(json.dumps(written), encoding="utf-8")
        return None

    monkeypatch.setattr(target_runner, "_write_redacted_json", tampering_write)

    payload = _build_payload(tmp_path, enable_live=True)

    assert payload["status"] == "REVISE"
    first_step = payload["target_steps"][0]
    assert first_step["id"] == "single_gateway_roundtrip"
    assert first_step["status"] == "REVISE"
    assert first_step["evidence_identity"]["status"] == "REVISE"
    assert "evidence_session_id mismatch" in first_step["message"]
    assert len(payload["target_steps"]) == 1


def test_target_runner_revises_secret_like_stdout_without_writing_evidence(tmp_path: Path) -> None:
    def leaking_runner(command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        text = " ".join(command)
        if "discord_codex_single_gateway_smoke.py" in text:
            return subprocess.CompletedProcess(command, 0, stdout='{"status":"PASS"}', stderr="mfa.AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
        raise AssertionError("runner should stop after secret-like gateway output")

    payload = _build_payload(tmp_path, enable_live=True, runner=leaking_runner)

    assert payload["status"] == "REVISE"
    gateway_step = next(step for step in payload["target_steps"] if step["id"] == "single_gateway_roundtrip")
    assert gateway_step["status"] == "REVISE"
    assert not (_evidence_dir(tmp_path) / "single-gateway-roundtrip.json").exists()


def test_target_runner_revises_json_with_stdout_prefix_without_writing_evidence(tmp_path: Path) -> None:
    def noisy_runner(command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, stdout="prefix\n" + json.dumps(_input_doctor_payload()) + "\nsuffix", stderr="")

    payload = _build_payload(tmp_path, enable_live=True, runner=noisy_runner)

    assert payload["status"] == "REVISE"
    assert payload["target_steps"][0]["id"] == "single_gateway_roundtrip"
    assert payload["target_steps"][0]["status"] == "REVISE"
    assert not (_evidence_dir(tmp_path) / "single-gateway-roundtrip.json").exists()


def test_target_runner_does_not_import_stale_pass_files_after_failed_sidecar(tmp_path: Path) -> None:
    evidence_dir = _evidence_dir(tmp_path)
    evidence_dir.mkdir(parents=True)
    stale_payloads = {
        "single-gateway-roundtrip.json": _single_gateway_payload(),
        "marketing-live-evidence-bundle.json": {"status": "PASS", "component_status": {"single_gateway_roundtrip": "PASS"}},
    }
    for filename, payload in stale_payloads.items():
        (evidence_dir / filename).write_text(json.dumps(payload), encoding="utf-8")

    def failing_gateway_runner(command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        text = " ".join(command)
        if "discord_codex_single_gateway_smoke.py" in text:
            return subprocess.CompletedProcess(command, 0, stdout='{"status":"PASS"}', stderr="mfa.AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
        raise AssertionError("runner should stop after gateway secret-like output")

    payload = _build_payload(tmp_path, enable_live=True, runner=failing_gateway_runner)

    assert payload["status"] == "REVISE"
    assert not (evidence_dir / "single-gateway-roundtrip.json").exists()
    bundle = json.loads((evidence_dir / "marketing-live-evidence-bundle.json").read_text(encoding="utf-8"))
    assert bundle["status"] != "PASS"
    assert payload["component_status"]["acceptance_pack"] == "BLOCKED"


def test_target_runner_stops_live_commands_when_input_doctor_blocks(tmp_path: Path) -> None:
    calls: list[str] = []

    def blocking_runner(command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        calls.append(" ".join(command))
        return _completed(command, _single_gateway_payload("BLOCKED"), returncode=2)

    payload = _build_payload(tmp_path, enable_live=True, runner=blocking_runner)

    assert payload["status"] == "BLOCKED"
    assert len(calls) == 1
    assert len(payload["next_actions"]) == 1
    assert payload["next_actions"][0].startswith(
        "runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py"
    )
    assert payload["target_steps"][0]["id"] == "single_gateway_roundtrip"
    assert payload["target_steps"][0]["status"] == "BLOCKED"
    assert len(payload["target_steps"]) == 1


def test_target_runner_stops_after_blocked_gateway_without_partial_live_evidence(tmp_path: Path) -> None:
    calls: list[str] = []

    def blocked_gateway_runner(command: list[str], _timeout: float) -> subprocess.CompletedProcess[str]:
        calls.append(" ".join(command))
        text = " ".join(command)
        if "discord_codex_single_gateway_smoke.py" in text:
            payload = _single_gateway_payload()
            payload["status"] = "BLOCKED"
            return _completed(command, payload, returncode=2)
        raise AssertionError("runner must stop after gateway BLOCKED evidence")

    payload = _build_payload(tmp_path, enable_live=True, runner=blocked_gateway_runner)

    assert payload["status"] == "BLOCKED"
    assert len(calls) == 1
    assert len(payload["next_actions"]) == 1
    assert payload["next_actions"][0].startswith(
        "runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py"
    )
    assert [step["id"] for step in payload["target_steps"]] == ["single_gateway_roundtrip"]
    assert payload["target_steps"][0]["status"] == "BLOCKED"
    assert (_evidence_dir(tmp_path) / "single-gateway-roundtrip.json").is_file()


def test_target_runner_cli_json_blocks_without_live(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)

    returncode = target_runner.main(
        [
            "--workbench",
            str(workbench),
            "--evidence-dir",
            str(_evidence_dir(tmp_path)),
            "--bundle-output",
            str(_bundle_path(tmp_path)),
            "--manifest",
            str(_write_manifest(tmp_path)),
            "--profiles-root",
            str(_write_profiles(tmp_path)),
            "--runtime-config",
            str(_write_runtime_config(tmp_path, workbench)),
            "--no-launch-agent-check",
            "--date",
            "2026-06-27",
            "--json",
        ]
    )

    assert returncode == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["target_subcommands_executed"] is False
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "guarded_target_runner_sequence" in payload["claim_boundary"]["blocked_gates"]
    assert len(payload["next_actions"]) == 1


def test_target_runner_invalid_date_exposes_complete_team_boundary(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = target_runner.build_target_runner(
        workbench=workbench,
        evidence_dir=_evidence_dir(tmp_path),
        bundle_output=_bundle_path(tmp_path),
        manifest=tmp_path / "missing-members.json",
        profiles_root=tmp_path / "profiles",
        runtime_config=tmp_path / "config.yaml",
        launch_agent=None,
        enable_live=False,
        date="today",
        write_report=True,
    )

    assert payload["status"] == "REVISE"
    assert "date must be YYYY-MM-DD" in payload["errors"]
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "guarded_target_runner_sequence" in payload["claim_boundary"]["blocked_gates"]
    assert "report" not in payload


def test_target_runner_cli_text_exposes_complete_team_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)

    returncode = target_runner.main(
        [
            "--workbench",
            str(workbench),
            "--evidence-dir",
            str(_evidence_dir(tmp_path)),
            "--bundle-output",
            str(_bundle_path(tmp_path)),
            "--manifest",
            str(_write_manifest(tmp_path)),
            "--profiles-root",
            str(_write_profiles(tmp_path)),
            "--runtime-config",
            str(_write_runtime_config(tmp_path, workbench)),
            "--no-launch-agent-check",
            "--date",
            "2026-06-27",
        ]
    )

    assert returncode == 2
    output = capsys.readouterr().out
    assert "status=BLOCKED" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=No safe guarded target-runner claim yet." in output
