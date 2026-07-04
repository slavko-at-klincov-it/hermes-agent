import json
import os
from pathlib import Path

import pytest

from scripts import operator_marketing_connector_live_preflight as live_preflight
from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_live_input_doctor as doctor
from scripts import operator_marketing_team_readiness as readiness
from scripts import operator_marketing_team_run as team_run
from scripts import operator_workbench_validate as validator


def _artifact_text(artifact_type: str, *, date: str = "YYYY-MM-DD") -> str:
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
    return (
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


def _create_valid_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "HermesOperatorWorkbench"
    for artifact_type, spec in validator.ARTIFACT_TYPES.items():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
        template = workbench / "templates" / f"{artifact_type}.md"
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(_artifact_text(artifact_type), encoding="utf-8")
    return workbench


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


def _write_manifest(tmp_path: Path, *, client_ids: bool = False) -> Path:
    agents = []
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        agents.append(
            {
                "id": agent_id,
                "display_name": f"Hermes {agent_id}",
                "profile": agent_id,
                "skills": ["plan"],
                "token_env": f"HERMES_MARKETING_{agent_id.upper().replace('-', '_')}_TOKEN",
                "client_id": str(1510000000000000000 + idx) if client_ids else "",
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


def _write_profiles(tmp_path: Path, manifest: Path | None = None) -> Path:
    profiles = tmp_path / "profiles"
    if manifest is None:
        for agent_id in readiness.REQUIRED_MARKETING_AGENT_IDS:
            profile = profiles / agent_id
            profile.mkdir(parents=True, exist_ok=True)
            (profile / "profile.yaml").write_text(f"name: {agent_id}\n", encoding="utf-8")
        return profiles
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for agent in data["agents"]:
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


def _configured_contract() -> dict:
    payload = connectors.connector_template_payload()
    for connector_id, item in payload["connectors"].items():
        item["status"] = "configured"
        item["mode"] = "read_only"
        item["human_approval_required"] = True
        item["token_env"] = f"HERMES_MARKETING_{connector_id.upper().replace('-', '_')}_READ_TOKEN"
    return payload


def _valid_snapshot() -> dict:
    payload = connectors.performance_snapshot_template_payload()
    payload["sample"] = False
    payload["snapshot_date"] = "2026-06-27"
    for item in payload["channels"]:
        item["metrics"] = {"impressions": 100, "engagements": 10, "clicks": 4, "leads": 1}
        item["decisions"] = [f"Keep testing {item['channel']} angle."]
        item["followups"] = [f"Create one new draft for {item['channel']}."]
    return payload


def _configured_preflight_plan() -> dict:
    payload = live_preflight.connector_live_preflight_template_payload()
    for item in payload["connectors"].values():
        item["status"] = "configured"
        item["mode"] = "read_only"
        item["human_approval_required"] = True
        item["auth_type"] = "bearer"
        item["read_checks"] = [
            {
                "name": "identity",
                "method": "GET",
                "url": "https://api.example.test/me",
                "expected_status": [200],
            }
        ]
    return payload


def _write_connector_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    connector_config = tmp_path / "marketing-connectors.json"
    performance_snapshot = tmp_path / "marketing-performance-snapshot.json"
    live_plan = tmp_path / "marketing-live-preflight.json"
    connector_config.write_text(json.dumps(_configured_contract()), encoding="utf-8")
    performance_snapshot.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")
    live_plan.write_text(json.dumps(_configured_preflight_plan()), encoding="utf-8")
    return connector_config, performance_snapshot, live_plan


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
    (workbench / "marketing" / "team-runs" / "2026-06-27-local-ai-sprint-iteration.md").write_text(
        _artifact_text("marketing-team-iteration", date="2026-06-27"),
        encoding="utf-8",
    )
    (workbench / "marketing" / "approvals" / "2026-06-27-local-ai-sprint-approval.md").write_text(
        _artifact_text("marketing-approval-pack", date="2026-06-27"),
        encoding="utf-8",
    )


def _write_private_env(path: Path) -> Path:
    path.write_text("THIS_CONTENT_MUST_NOT_BE_READ=mfa.fake-token-like-value\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def test_input_doctor_blocks_missing_inputs_without_reading_env(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=False)

    payload = doctor.build_input_doctor(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=tmp_path / "missing-discord.env",
        connector_config=tmp_path / "missing-connectors.json",
        performance_snapshot=tmp_path / "missing-snapshot.json",
        connector_env_file=tmp_path / "missing-connectors.env",
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        date="2026-06-27",
    )

    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "target_input_readiness" in payload["claim_boundary"]["blocked_gates"]
    input_ids = {item["id"]: item for item in payload["data"]["target_inputs"]}
    assert input_ids["discord_client_ids"]["status"] == "BLOCKED"
    assert input_ids["discord_client_ids"]["gate_kind"] == "no_secret_input"
    assert input_ids["discord_client_ids"]["local_only"] is True
    assert input_ids["discord_private_env_metadata"]["status"] == "BLOCKED"
    assert input_ids["discord_private_env_metadata"]["gate_kind"] == "private_metadata"
    assert input_ids["discord_private_env_metadata"]["target_only"] is False
    assert input_ids["connector_private_env_metadata"]["status"] == "BLOCKED"
    assert payload["data"]["gate_kind_counts"]["private_metadata"] == 2
    assert payload["data"]["target_only_input_ids"] == []
    assert "discord_private_env_metadata" in payload["data"]["sensitive_input_ids"]
    assert payload["next_actions"] == [payload["data"]["operator_next_command"]]
    assert payload["data"]["operator_next_command"].startswith("python3 scripts/")
    assert payload["data"]["deferred_next_action_count"] >= 1
    assert not any("--enable-live" in action for action in payload["next_actions"])
    all_actions = [payload["data"]["operator_next_command"], *payload["data"]["deferred_next_actions"]]
    assert "python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json" in all_actions
    assert not any("--write-default-templates --overwrite" in action for action in all_actions)
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["env_file_metadata_inspected"] is True
    assert payload["secret_policy"]["discord_client_started"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False


def test_input_doctor_passes_when_all_input_metadata_is_ready(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot, live_plan = _write_connector_inputs(tmp_path)
    discord_env = _write_private_env(tmp_path / "discord-agent-members.env")
    connector_env = _write_private_env(tmp_path / "marketing-connectors.env")
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = doctor.build_input_doctor(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=discord_env,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        connector_env_file=connector_env,
        live_preflight_plan=live_plan,
        date="2026-06-27",
    )

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Target input doctor passed no-secret and private metadata checks; no Single-Gateway-Bot V1 live proof is proven by this doctor alone."
    )
    assert "target_input_readiness" not in payload["claim_boundary"]["blocked_gates"]
    assert "single_gateway_discord_roundtrip" in payload["claim_boundary"]["blocked_gates"]
    assert payload["data"]["discord_input_readiness"] == "PASS"
    assert payload["data"]["connector_input_readiness"] == "PASS"
    assert payload["data"]["blocked_input_ids"] == []
    assert payload["data"]["target_only_input_ids"] == []
    assert set(payload["data"]["sensitive_input_ids"]) == {
        "discord_private_env_metadata",
        "connector_private_env_metadata",
    }
    input_ids = {item["id"]: item for item in payload["data"]["target_inputs"]}
    assert input_ids["read_only_preflight_plan"]["gate_kind"] == "no_secret_input"
    assert input_ids["connector_private_env_metadata"]["gate_kind"] == "private_metadata"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["env_file_metadata_inspected"] is True
    assert payload["next_actions"] == [payload["data"]["operator_next_command"]]
    assert payload["next_actions"][0].startswith("runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py")
    assert "--enable-live" in payload["next_actions"][0]
    assert "--evidence-signing-key" in payload["next_actions"][0]
    assert "--evidence-public-key" in payload["next_actions"][0]
    assert not any("--enable-live" in action for action in payload["data"]["deferred_next_actions"])
    assert not any(action.startswith("python3 scripts/hermes_discord_agent_members.py sidecar-readiness") for action in payload["next_actions"])
    assert not any("operator_marketing_connector_live_preflight.py" in action and "--enable-live" in action for action in payload["next_actions"])
    diagnostic = payload["data"]["diagnostic_subcommands"]
    assert any("discord_codex_single_gateway_smoke.py" in action for action in diagnostic)
    assert not any("sidecar-readiness" in action for action in diagnostic)
    assert any("operator_marketing_connector_live_preflight.py" in action and "--enable-live" in action for action in diagnostic)
    assert not any(str(discord_env) in action for action in diagnostic)
    assert any(str(connector_env) in action for action in diagnostic)
    assert any(str(live_plan) in action for action in diagnostic)


def test_input_doctor_revises_world_readable_private_env(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    connector_config, performance_snapshot, live_plan = _write_connector_inputs(tmp_path)
    discord_env = _write_private_env(tmp_path / "discord-agent-members.env")
    connector_env = _write_private_env(tmp_path / "marketing-connectors.env")
    os.chmod(connector_env, 0o644)
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = doctor.build_input_doctor(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=discord_env,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        connector_env_file=connector_env,
        live_preflight_plan=live_plan,
        date="2026-06-27",
    )

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    input_ids = {item["id"]: item for item in payload["data"]["target_inputs"]}
    assert input_ids["connector_private_env_metadata"]["status"] == "REVISE"
    assert payload["secret_policy"]["env_files_read"] is False


def test_input_doctor_revises_private_env_symlinked_parent_without_live_actions(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot, live_plan = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    external_discord = tmp_path / "external-discord-env"
    external_connector = tmp_path / "external-connector-env"
    external_discord.mkdir()
    external_connector.mkdir()
    discord_parent = tmp_path / "runtime" / "discord-env"
    connector_parent = tmp_path / "runtime" / "connector-env"
    discord_parent.parent.mkdir()
    discord_parent.symlink_to(external_discord, target_is_directory=True)
    connector_parent.symlink_to(external_connector, target_is_directory=True)
    discord_env = discord_parent / "discord-agent-members.env"
    connector_env = connector_parent / "marketing-connectors.env"
    _write_private_env(external_discord / discord_env.name)
    _write_private_env(external_connector / connector_env.name)

    payload = doctor.build_input_doctor(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=discord_env,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        connector_env_file=connector_env,
        live_preflight_plan=live_plan,
        date="2026-06-27",
    )

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    input_ids = {item["id"]: item for item in payload["data"]["target_inputs"]}
    assert input_ids["discord_private_env_metadata"]["status"] == "REVISE"
    assert input_ids["connector_private_env_metadata"]["status"] == "REVISE"
    assert "symlink" in input_ids["discord_private_env_metadata"]["message"]
    assert str(discord_parent) in input_ids["discord_private_env_metadata"]["message"]
    assert "symlink" in input_ids["connector_private_env_metadata"]["message"]
    assert str(connector_parent) in input_ids["connector_private_env_metadata"]["message"]
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["discord_client_started"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False
    all_actions = [*payload["next_actions"], *payload["data"]["deferred_next_actions"]]
    assert not any("--enable-live" in action for action in all_actions)
    assert not any(action.startswith("python3 scripts/hermes_discord_agent_members.py sidecar-readiness") for action in all_actions)
    assert not any("operator_marketing_connector_live_preflight.py" in action and "--enable-live" in action for action in all_actions)
    assert payload["data"]["diagnostic_subcommands"] == []


def test_input_doctor_private_env_metadata_ignores_darwin_var_alias(tmp_path: Path) -> None:
    env_file = _write_private_env(tmp_path / "marketing-connectors.env")
    alias_path = _darwin_var_alias(env_file)

    metadata = doctor._private_env_metadata(alias_path)

    assert metadata["status"] == "PASS"
    assert metadata["content_read"] is False


def test_input_doctor_writes_valid_ops_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    connector_config, performance_snapshot, live_plan = _write_connector_inputs(tmp_path)
    discord_env = _write_private_env(tmp_path / "discord-agent-members.env")
    connector_env = _write_private_env(tmp_path / "marketing-connectors.env")
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = doctor.build_input_doctor(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=discord_env,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        connector_env_file=connector_env,
        live_preflight_plan=live_plan,
        write_report=True,
        date="2026-06-27",
    )

    assert payload["status"] == "PASS"
    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert "Input doctor status: `PASS`" in text
    assert "Complete agentic marketing team: `BLOCKED`" in text
    assert "Private env files were checked by metadata only" in text
    assert "private_metadata" in text
    assert "Deferred follow-up commands" in text
    assert validator.validate_markdown_file(report, workbench, template=False) == []


def test_input_doctor_rewrites_written_report_after_late_validation_revise(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    connector_config, performance_snapshot, live_plan = _write_connector_inputs(tmp_path)
    discord_env = _write_private_env(tmp_path / "discord-agent-members.env")
    connector_env = _write_private_env(tmp_path / "marketing-connectors.env")
    manifest = _write_manifest(tmp_path, client_ids=True)
    monkeypatch.setattr(
        doctor.validator,
        "validate_markdown_file",
        lambda *_args, **_kwargs: ["forced validation error"],
    )

    payload = doctor.build_input_doctor(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=discord_env,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        connector_env_file=connector_env,
        live_preflight_plan=live_plan,
        write_report=True,
        date="2026-06-27",
    )

    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["next_actions"] == [payload["data"]["operator_next_command"]]
    assert payload["data"]["operator_next_command"].startswith("python3 scripts/operator_marketing_live_input_doctor.py")
    assert "--write-report" in payload["data"]["operator_next_command"]
    assert "--overwrite" in payload["data"]["operator_next_command"]
    assert "--json" in payload["data"]["operator_next_command"]
    assert "operator_marketing_live_target_runner.py" not in payload["data"]["operator_next_command"]
    assert "Input doctor status: `REVISE`" in text
    assert payload["data"]["operator_next_command"] in text
    assert "- No follow-up commands were produced." not in text


def test_input_doctor_cli_json(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    connector_config, performance_snapshot, live_plan = _write_connector_inputs(tmp_path)
    discord_env = _write_private_env(tmp_path / "discord-agent-members.env")
    connector_env = _write_private_env(tmp_path / "marketing-connectors.env")
    manifest = _write_manifest(tmp_path, client_ids=True)

    returncode = doctor.main(
        [
            "--workbench",
            str(workbench),
            "--manifest",
            str(manifest),
            "--profiles-root",
            str(_write_profiles(tmp_path, manifest)),
            "--runtime-config",
            str(_write_runtime_config(tmp_path, workbench)),
            "--no-launch-agent-check",
            "--discord-env-file",
            str(discord_env),
            "--connector-config",
            str(connector_config),
            "--performance-snapshot",
            str(performance_snapshot),
            "--connector-env-file",
            str(connector_env),
            "--live-preflight-plan",
            str(live_plan),
            "--json",
        ]
    )

    assert returncode == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["data"]["gate_kind_counts"]["private_metadata"] == 2
    assert payload["next_actions"] == [payload["data"]["operator_next_command"]]
    assert payload["secret_policy"]["env_files_read"] is False


def test_input_doctor_cli_prints_claim_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=False)

    returncode = doctor.main(
        [
            "--workbench",
            str(workbench),
            "--manifest",
            str(manifest),
            "--profiles-root",
            str(_write_profiles(tmp_path, manifest)),
            "--runtime-config",
            str(_write_runtime_config(tmp_path, workbench)),
            "--no-launch-agent-check",
            "--discord-env-file",
            str(tmp_path / "missing-discord.env"),
        ]
    )

    assert returncode == 2
    out = capsys.readouterr().out
    assert "status=BLOCKED" in out
    assert "complete_agentic_marketing_team=BLOCKED" in out
    assert "safe_claim=No safe target-input readiness claim yet." in out
