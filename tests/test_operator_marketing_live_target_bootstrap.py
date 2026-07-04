import json
import os
from pathlib import Path

from scripts import operator_marketing_connector_live_preflight as live_preflight
from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_live_target_bootstrap as bootstrap
from scripts import operator_marketing_team_iteration as team_iteration
from scripts import operator_marketing_team_readiness as readiness
from scripts import operator_marketing_team_run as team_run
from scripts import operator_workbench_validate as validator


def _artifact_text(artifact_type: str, *, date: str = "YYYY-MM-DD") -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body = "\n\n".join(f"## {section}\n\nTemplate {section}." for section in sections)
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


def _write_manifest(tmp_path: Path, *, client_ids: bool = False) -> Path:
    agents = []
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        agents.append(
            {
                "id": agent_id,
                "display_name": f"Hermes {agent_id}",
                "description": f"{agent_id} marketing specialist for draft-only operator workflows.",
                "profile": agent_id,
                "skills": ["plan"],
                "token_env": f"HERMES_MARKETING_{agent_id.upper().replace('-', '_')}_TOKEN",
                "client_id": str(1510000000000000000 + idx) if client_ids else "",
                "permissions": "0",
                "presence": f"{agent_id} draft support",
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


def _write_private_env(path: Path) -> Path:
    path.write_text("THIS_CONTENT_MUST_NOT_BE_READ=mfa.fake-token-like-value\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def _patch_bootstrap_dependencies_pass(monkeypatch) -> None:
    monkeypatch.setattr(
        bootstrap.visible_agents,
        "build_visible_marketing_report",
        lambda **_kwargs: {"status": "PASS", "checks": []},
    )
    monkeypatch.setattr(
        bootstrap.connector_readiness,
        "build_connector_readiness",
        lambda **_kwargs: {"status": "PASS", "checks": []},
    )
    monkeypatch.setattr(
        bootstrap.connector_live,
        "build_connector_live_preflight",
        lambda **_kwargs: {"status": "PASS", "checks": []},
    )
    monkeypatch.setattr(
        bootstrap.handoff_pack,
        "build_handoff_pack",
        lambda **_kwargs: {"status": "PASS", "next_actions": []},
    )
    monkeypatch.setattr(
        bootstrap.input_doctor,
        "build_input_doctor",
        lambda **_kwargs: {
            "status": "PASS",
            "data": {
                "target_inputs": [],
                "pass_input_ids": ["target_inputs_complete"],
                "blocked_input_ids": [],
                "revise_input_ids": [],
                "gate_kind_counts": {},
                "local_only_input_ids": [],
                "target_only_input_ids": [],
                "sensitive_input_ids": [],
                "discord_input_readiness": "PASS",
                "connector_input_readiness": "PASS",
            },
            "next_actions": [],
        },
    )


def test_target_bootstrap_pass_still_blocks_complete_team_claim(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _patch_bootstrap_dependencies_pass(monkeypatch)

    payload = bootstrap.build_target_bootstrap(
        workbench=workbench,
        manifest=tmp_path / "members.json",
        profiles_root=tmp_path / "profiles",
        runtime_config=tmp_path / "config.yaml",
        launch_agent=None,
        discord_env_file=tmp_path / "discord.env",
        discord_env_template=tmp_path / "discord.env.template",
        client_ids_template=tmp_path / "client-ids.json",
        connector_config=tmp_path / "marketing-connectors.json",
        performance_snapshot=tmp_path / "marketing-performance-snapshot.json",
        connector_env_file=tmp_path / "marketing-connectors.env",
        connector_env_template=tmp_path / "marketing-connectors.env.template",
        live_preflight_plan=tmp_path / "marketing-live-preflight.json",
        date="2026-06-27",
    )

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "target_bootstrap" not in payload["claim_boundary"]["blocked_gates"]
    assert "target_input_readiness" not in payload["claim_boundary"]["blocked_gates"]
    assert "guarded_target_runner_sequence" in payload["claim_boundary"]["blocked_gates"]
    assert "explicit_operator_approval" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"].startswith("Target bootstrap passed")


def test_target_bootstrap_writes_missing_no_secret_templates(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config = tmp_path / "marketing-connectors.json"
    performance_snapshot = tmp_path / "marketing-performance-snapshot.json"
    live_plan = tmp_path / "marketing-live-preflight.json"
    connector_env_template = tmp_path / "marketing-connectors.env.template"
    client_ids_template = tmp_path / "marketing-client-ids.json"
    discord_env_template = tmp_path / "discord-marketing-agent-members.env.template"
    manifest = _write_manifest(tmp_path, client_ids=False)

    payload = bootstrap.build_target_bootstrap(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=tmp_path / "missing-discord.env",
        discord_env_template=discord_env_template,
        client_ids_template=client_ids_template,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        connector_env_file=tmp_path / "missing-connectors.env",
        connector_env_template=connector_env_template,
        live_preflight_plan=live_plan,
        write_missing_templates=True,
        date="2026-06-27",
    )

    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "target_bootstrap" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"] == "No safe target-bootstrap claim yet."
    assert client_ids_template.is_file()
    assert discord_env_template.is_file()
    assert connector_config.is_file()
    assert performance_snapshot.is_file()
    assert live_plan.is_file()
    assert connector_env_template.is_file()
    env_text = connector_env_template.read_text(encoding="utf-8")
    assert "HERMES_MARKETING_LINKEDIN_READ_TOKEN=" in env_text
    assert "mfa.fake" not in env_text
    assert payload["data"]["gate_kind_counts"]["private_metadata"] == 2
    assert payload["data"]["target_only_input_ids"] == []
    assert "discord_private_env_metadata" in payload["data"]["sensitive_input_ids"]
    assert payload["data"]["operator_next_command"].startswith("python3 scripts/operator_marketing_live_input_doctor.py")
    assert payload["next_actions"] == [payload["data"]["operator_next_command"]]
    assert payload["data"]["deferred_next_action_count"] >= 1
    assert (
        "Fill the generated no-secret templates and create private env files from the .template files only after approval."
        in payload["data"]["suppressed_non_command_followups"]
    )
    assert not any(action.startswith("Fill ") for action in payload["next_actions"])
    assert not any("--enable-live" in action for action in payload["next_actions"])
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["discord_client_started"] is False


def test_target_bootstrap_points_to_template_writer_before_templates_are_requested(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    manifest = _write_manifest(tmp_path, client_ids=False)

    payload = bootstrap.build_target_bootstrap(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=tmp_path / "missing-discord.env",
        discord_env_template=tmp_path / "discord-marketing-agent-members.env.template",
        client_ids_template=tmp_path / "marketing-client-ids.json",
        connector_config=tmp_path / "marketing-connectors.json",
        performance_snapshot=tmp_path / "marketing-performance-snapshot.json",
        connector_env_file=tmp_path / "missing-connectors.env",
        connector_env_template=tmp_path / "marketing-connectors.env.template",
        live_preflight_plan=tmp_path / "marketing-live-preflight.json",
        write_missing_templates=False,
        date="2026-06-27",
    )

    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["data"]["operator_next_command"].startswith("python3 scripts/operator_marketing_live_target_bootstrap.py")
    assert "--write-missing-templates" in payload["data"]["operator_next_command"]
    assert payload["next_actions"] == [payload["data"]["operator_next_command"]]
    assert payload["data"]["deferred_next_action_count"] >= 1
    assert not any(action.startswith("Fill ") for action in payload["next_actions"])


def test_target_bootstrap_separates_input_pass_from_live_completion(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot, live_plan = _write_connector_inputs(tmp_path)
    discord_env = _write_private_env(tmp_path / "discord-agent-members.env")
    connector_env = _write_private_env(tmp_path / "marketing-connectors.env")
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = bootstrap.build_target_bootstrap(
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

    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "target_input_readiness" not in payload["claim_boundary"]["blocked_gates"]
    assert "guarded_target_runner_sequence" in payload["claim_boundary"]["blocked_gates"]
    assert payload["data"]["target_input_status"] == "PASS"
    assert payload["data"]["blocked_input_ids"] == []
    assert payload["component_status"]["input_doctor"] == "PASS"
    assert payload["component_status"]["handoff_pack"] == "BLOCKED"
    assert payload["data"]["target_only_input_ids"] == []
    assert payload["data"]["gate_kind_counts"]["no_secret_input"] == 4
    assert set(payload["data"]["sensitive_input_ids"]) == {
        "discord_private_env_metadata",
        "connector_private_env_metadata",
    }
    assert payload["next_actions"] == [payload["data"]["operator_next_command"]]
    assert payload["next_actions"][0].startswith("runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py")
    assert "--evidence-signing-key" in payload["next_actions"][0]
    assert "--evidence-public-key" in payload["next_actions"][0]
    assert payload["data"]["deferred_next_action_count"] >= 1
    assert not any(action.startswith("python3 scripts/hermes_discord_agent_members.py sidecar-readiness") for action in payload["next_actions"])
    assert not any("operator_marketing_team_live_codex_smoke.py" in action for action in payload["next_actions"])
    assert not any("operator_marketing_connector_live_preflight.py" in action and "--enable-live" in action for action in payload["next_actions"])


def test_target_bootstrap_writes_valid_ops_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    manifest = _write_manifest(tmp_path, client_ids=False)

    payload = bootstrap.build_target_bootstrap(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        discord_env_file=tmp_path / "missing-discord.env",
        discord_env_template=tmp_path / "discord.env.template",
        client_ids_template=tmp_path / "client-ids.json",
        connector_config=tmp_path / "marketing-connectors.json",
        performance_snapshot=tmp_path / "marketing-performance-snapshot.json",
        connector_env_file=tmp_path / "missing-connectors.env",
        connector_env_template=tmp_path / "marketing-connectors.env.template",
        live_preflight_plan=tmp_path / "marketing-live-preflight.json",
        write_missing_templates=True,
        write_report=True,
        date="2026-06-27",
    )

    assert payload["status"] == "BLOCKED"
    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert "Bootstrap status: `BLOCKED`" in text
    assert "Complete agentic marketing team: `BLOCKED`" in text
    assert "Target input status: `BLOCKED`" in text
    assert "private_metadata" in text
    assert "Deferred follow-up commands" in text
    assert "Suppressed Non-Command Follow-ups" in text
    assert validator.validate_markdown_file(report, workbench, template=False) == []


def test_target_bootstrap_rewrites_written_report_after_late_validation_revise(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot, live_plan = _write_connector_inputs(tmp_path)
    discord_env = _write_private_env(tmp_path / "discord-agent-members.env")
    connector_env = _write_private_env(tmp_path / "marketing-connectors.env")
    manifest = _write_manifest(tmp_path, client_ids=True)
    monkeypatch.setattr(
        bootstrap.validator,
        "validate_markdown_file",
        lambda *_args, **_kwargs: ["forced validation error"],
    )

    payload = bootstrap.build_target_bootstrap(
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
    assert payload["data"]["operator_next_command"].startswith("python3 scripts/operator_marketing_live_target_bootstrap.py")
    assert "--write-report" in payload["data"]["operator_next_command"]
    assert "--overwrite" in payload["data"]["operator_next_command"]
    assert "--json" in payload["data"]["operator_next_command"]
    assert "operator_marketing_live_target_runner.py" not in payload["data"]["operator_next_command"]
    assert "Bootstrap status: `REVISE`" in text
    assert payload["data"]["operator_next_command"] in text
    assert "- No follow-up commands were produced." not in text


def test_target_bootstrap_cli_json(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    manifest = _write_manifest(tmp_path, client_ids=False)

    returncode = bootstrap.main(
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
            "--discord-env-template",
            str(tmp_path / "discord.env.template"),
            "--client-ids-template",
            str(tmp_path / "client-ids.json"),
            "--connector-config",
            str(tmp_path / "marketing-connectors.json"),
            "--performance-snapshot",
            str(tmp_path / "marketing-performance-snapshot.json"),
            "--connector-env-file",
            str(tmp_path / "missing-connectors.env"),
            "--connector-env-template",
            str(tmp_path / "marketing-connectors.env.template"),
            "--live-preflight-plan",
            str(tmp_path / "marketing-live-preflight.json"),
            "--write-missing-templates",
            "--json",
        ]
    )

    assert returncode == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["data"]["target_input_status"] == "BLOCKED"
    assert payload["data"]["gate_kind_counts"]["private_metadata"] == 2
    assert payload["next_actions"] == [payload["data"]["operator_next_command"]]
    assert payload["data"]["operator_next_command"].startswith("python3 scripts/operator_marketing_live_input_doctor.py")
    assert payload["secret_policy"]["env_files_read"] is False


def test_target_bootstrap_revises_invalid_date_without_writing(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = bootstrap.build_target_bootstrap(workbench=workbench, date="today", write_report=True)

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "target_bootstrap" in payload["claim_boundary"]["blocked_gates"]
    assert "date must be YYYY-MM-DD" in payload["errors"]
    assert "report" not in payload


def test_target_bootstrap_cli_text_exposes_complete_team_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    manifest = _write_manifest(tmp_path, client_ids=False)

    returncode = bootstrap.main(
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
            "--discord-env-template",
            str(tmp_path / "discord.env.template"),
            "--client-ids-template",
            str(tmp_path / "client-ids.json"),
            "--connector-config",
            str(tmp_path / "marketing-connectors.json"),
            "--performance-snapshot",
            str(tmp_path / "marketing-performance-snapshot.json"),
            "--connector-env-file",
            str(tmp_path / "missing-connectors.env"),
            "--connector-env-template",
            str(tmp_path / "marketing-connectors.env.template"),
            "--live-preflight-plan",
            str(tmp_path / "marketing-live-preflight.json"),
            "--write-missing-templates",
        ]
    )

    assert returncode == 2
    output = capsys.readouterr().out
    assert "status=BLOCKED" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=No safe target-bootstrap claim yet." in output
