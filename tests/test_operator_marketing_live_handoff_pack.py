import json
from pathlib import Path

from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_connector_live_preflight as live_preflight
from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_live_handoff_pack as handoff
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


def _write_profiles(tmp_path: Path) -> Path:
    profiles = tmp_path / "profiles"
    for agent_id in readiness.REQUIRED_MARKETING_AGENT_IDS:
        profile = profiles / agent_id
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "profile.yaml").write_text(f"name: {agent_id}\n", encoding="utf-8")
    return profiles


def _write_route_profiles(tmp_path: Path, manifest: Path) -> Path:
    profiles = tmp_path / "profiles"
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


def _write_connector_inputs(tmp_path: Path) -> tuple[Path, Path]:
    connector_config = tmp_path / "marketing-connectors.json"
    performance_snapshot = tmp_path / "marketing-performance-snapshot.json"
    connector_config.write_text(json.dumps(_configured_contract()), encoding="utf-8")
    performance_snapshot.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")
    return connector_config, performance_snapshot


def _write_live_preflight_plan(tmp_path: Path) -> Path:
    path = tmp_path / "marketing-live-preflight.json"
    payload = live_preflight.connector_live_preflight_template_payload()
    for connector_id, item in payload["connectors"].items():
        item["status"] = "configured"
        item["mode"] = "read_only"
        item["human_approval_required"] = True
        item["token_env"] = f"HERMES_MARKETING_{connector_id.upper().replace('-', '_')}_READ_TOKEN"
        item["read_checks"] = [
            {
                "name": "identity",
                "method": "GET",
                "url": f"https://example.com/{connector_id}/identity",
                "expected_status": [200],
            }
        ]
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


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


def _patch_handoff_dependencies_pass(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        handoff.activation_runner,
        "build_activation_run",
        lambda **_kwargs: {
            "status": "PASS",
            "current_phase": {"id": "final_acceptance"},
            "current_phase_index": 7,
            "operator_next_command": "",
            "next_command_executable": False,
            "next_actions": [],
            "phase_status": {},
        },
    )
    monkeypatch.setattr(handoff.visible_agents, "build_visible_marketing_report", lambda **_kwargs: {"status": "PASS", "checks": []})
    monkeypatch.setattr(handoff.connector_readiness, "build_connector_readiness", lambda **_kwargs: {"status": "PASS", "checks": []})
    monkeypatch.setattr(handoff.connector_live, "build_connector_live_preflight", lambda **_kwargs: {"status": "PASS", "checks": []})
    monkeypatch.setattr(
        handoff,
        "_required_inputs",
        lambda **_kwargs: [
            {
                "id": "target_inputs_complete",
                "status": "PASS",
                "file": "",
                "sensitive": False,
                "evidence": "All target input gates are represented as PASS.",
                "next_command": "",
                "gate_kind": "local_contract",
                "operator_supplied": False,
                "local_only": True,
                "target_only": False,
                "approval_required": False,
                "diagnostic_command": "",
            }
        ],
    )


def test_handoff_pack_pass_still_blocks_complete_team_claim(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _patch_handoff_dependencies_pass(tmp_path, monkeypatch)

    payload = handoff.build_handoff_pack(
        workbench=workbench,
        manifest=tmp_path / "members.json",
        profiles_root=tmp_path / "profiles",
        runtime_config=tmp_path / "config.yaml",
        launch_agent=None,
        date="2026-06-27",
    )

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "live_handoff_pack" not in payload["claim_boundary"]["blocked_gates"]
    assert "target_input_readiness" in payload["claim_boundary"]["blocked_gates"]
    assert "explicit_operator_approval" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"].startswith("Handoff pack passed")


def test_handoff_pack_collects_target_inputs_without_secrets(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = handoff.build_handoff_pack(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_route_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        date="2026-06-27",
    )

    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "live_handoff_pack" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"] == "No safe live-handoff claim yet."
    assert payload["activation"]["current_phase"]["id"] == "sidecar_token_readiness"
    assert payload["activation"]["operator_next_command"].startswith("runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py")
    assert "--evidence-signing-key" in payload["activation"]["operator_next_command"]
    assert "--evidence-public-key" in payload["activation"]["operator_next_command"]
    input_ids = {item["id"]: item for item in payload["data"]["required_inputs"]}
    assert input_ids["discord_bot_tokens"]["status"] == "BLOCKED"
    assert input_ids["discord_bot_tokens"]["gate_kind"] == "target_live_private"
    assert input_ids["discord_bot_tokens"]["target_only"] is True
    assert "operator_marketing_live_target_runner.py" in input_ids["discord_bot_tokens"]["next_command"]
    assert "sidecar-readiness" in input_ids["discord_bot_tokens"]["diagnostic_command"]
    assert "operator_marketing_live_target_runner.py" in input_ids["non_simulated_codex_gateway_smoke"]["next_command"]
    assert "--require-loop" in input_ids["non_simulated_codex_gateway_smoke"]["diagnostic_command"]
    assert input_ids["connector_metadata"]["status"] == "PASS"
    assert input_ids["connector_metadata"]["gate_kind"] == "no_secret_input"
    assert input_ids["connector_metadata"]["local_only"] is True
    assert input_ids["redacted_performance_snapshot"]["status"] == "PASS"
    assert input_ids["connector_private_env_and_enable_live"]["sensitive"] is True
    assert input_ids["connector_private_env_and_enable_live"]["gate_kind"] == "target_live_private"
    assert "operator_marketing_live_target_runner.py" in input_ids["connector_private_env_and_enable_live"]["next_command"]
    assert "operator_marketing_connector_live_preflight.py" in input_ids["connector_private_env_and_enable_live"]["diagnostic_command"]
    assert payload["data"]["gate_kind_counts"]["target_live_private"] == 2
    assert "discord_bot_tokens" in payload["data"]["target_only_input_ids"]
    assert "connector_metadata" in payload["data"]["local_only_input_ids"]
    assert "connector_private_env_and_enable_live" in payload["data"]["sensitive_input_ids"]
    assert payload["next_actions"] == [payload["activation"]["operator_next_command"]]
    assert payload["data"]["deferred_next_action_count"] >= 1
    assert "connector_metadata" in payload["data"]["deferred_next_action_sources"]
    assert payload["data"]["suppressed_non_command_followups"] == []
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["discord_client_started"] is False
    assert payload["secret_policy"]["codex_called"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False
    assert not any(action.startswith("Fill ") for action in payload["next_actions"])
    assert not any(action.startswith("python3 scripts/hermes_discord_agent_members.py sidecar-readiness") for action in payload["next_actions"])
    assert not any("operator_marketing_team_live_codex_smoke.py" in action for action in payload["next_actions"])
    assert not any("operator_marketing_connector_live_preflight.py" in action and "--enable-live" in action for action in payload["next_actions"])


def test_handoff_pack_exposes_only_current_activation_step_when_inputs_missing(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    manifest = _write_manifest(tmp_path, client_ids=False)

    payload = handoff.build_handoff_pack(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_route_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=tmp_path / "missing-connectors.json",
        performance_snapshot=tmp_path / "missing-performance.json",
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        date="2026-06-27",
    )

    assert payload["status"] == "BLOCKED"
    assert payload["activation"]["current_phase"]["id"] == "visible_discord_identity"
    assert payload["next_actions"] == ["python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json"]
    assert payload["data"]["deferred_next_action_count"] >= 1
    input_ids = {item["id"]: item for item in payload["data"]["required_inputs"]}
    assert input_ids["discord_client_ids"]["next_command"] == "python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json"
    assert input_ids["discord_client_ids"]["next_command"] in payload["next_actions"]
    assert "discord_client_ids" not in payload["data"]["deferred_next_action_sources"]
    assert not any("--enable-live" in action for action in payload["next_actions"])
    assert not any("--write-default-templates --overwrite" in item["next_command"] for item in payload["data"]["required_inputs"])
    assert not any(action.startswith("Fill ") or action.startswith("After ") for action in payload["next_actions"])


def test_handoff_pack_splits_valid_preflight_plan_from_live_enablement(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_preflight_plan = _write_live_preflight_plan(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = handoff.build_handoff_pack(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_route_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=live_preflight_plan,
        date="2026-06-27",
    )

    input_ids = {item["id"]: item for item in payload["data"]["required_inputs"]}
    assert input_ids["read_only_connector_preflight_plan"]["status"] == "PASS"
    assert input_ids["read_only_connector_preflight_plan"]["gate_kind"] == "no_secret_input"
    assert input_ids["read_only_connector_preflight_plan"]["target_only"] is False
    assert input_ids["connector_private_env_and_enable_live"]["status"] == "BLOCKED"
    assert input_ids["connector_private_env_and_enable_live"]["target_only"] is True
    assert payload["activation"]["phase_status"]["connector_preflight_plan"] == "PASS"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False


def test_handoff_pack_writes_valid_ops_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = handoff.build_handoff_pack(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_route_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        write_report=True,
        date="2026-06-27",
    )

    assert payload["status"] == "BLOCKED"
    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert "Handoff status: `BLOCKED`" in text
    assert "Complete agentic marketing team: `BLOCKED`" in text
    assert "discord_bot_tokens" in text
    assert "target_live_private" in text
    assert "Deferred input-level commands" in text
    assert "Suppressed Non-Command Follow-ups" in text
    assert validator.validate_markdown_file(report, workbench, template=False) == []


def test_handoff_pack_revises_invalid_date_without_writing(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = handoff.build_handoff_pack(workbench=workbench, date="today", write_report=True)

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "live_handoff_pack" in payload["claim_boundary"]["blocked_gates"]
    assert "date must be YYYY-MM-DD" in payload["errors"]
    assert "report" not in payload


def test_handoff_pack_rewrites_written_report_after_late_validation_revise(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _patch_handoff_dependencies_pass(tmp_path, monkeypatch)
    monkeypatch.setattr(
        handoff.validator,
        "validate_markdown_file",
        lambda *_args, **_kwargs: ["forced validation error"],
    )

    payload = handoff.build_handoff_pack(
        workbench=workbench,
        manifest=tmp_path / "members.json",
        profiles_root=tmp_path / "profiles",
        runtime_config=tmp_path / "config.yaml",
        launch_agent=None,
        write_report=True,
        date="2026-06-27",
    )

    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert len(payload["next_actions"]) == 1
    assert payload["next_actions"][0].startswith("python3 scripts/operator_marketing_live_handoff_pack.py")
    assert "--write-report" in payload["next_actions"][0]
    assert "--overwrite" in payload["next_actions"][0]
    assert "--json" in payload["next_actions"][0]
    assert "operator_marketing_live_target_runner.py" not in payload["next_actions"][0]
    assert "Handoff status: `REVISE`" in text
    assert payload["next_actions"][0] in text
    assert "- No follow-up commands were produced." not in text


def test_handoff_pack_cli_json(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    returncode = handoff.main(
        [
            "--workbench",
            str(workbench),
            "--manifest",
            str(manifest),
            "--profiles-root",
            str(_write_route_profiles(tmp_path, manifest)),
            "--runtime-config",
            str(_write_runtime_config(tmp_path, workbench)),
            "--no-launch-agent-check",
            "--connector-config",
            str(connector_config),
            "--performance-snapshot",
            str(performance_snapshot),
            "--live-preflight-plan",
            str(tmp_path / "missing-live-preflight.json"),
            "--json",
        ]
    )

    assert returncode == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["activation"]["current_phase"]["id"] == "sidecar_token_readiness"


def test_handoff_pack_cli_text_exposes_complete_team_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    returncode = handoff.main(
        [
            "--workbench",
            str(workbench),
            "--manifest",
            str(manifest),
            "--profiles-root",
            str(_write_route_profiles(tmp_path, manifest)),
            "--runtime-config",
            str(_write_runtime_config(tmp_path, workbench)),
            "--no-launch-agent-check",
            "--connector-config",
            str(connector_config),
            "--performance-snapshot",
            str(performance_snapshot),
            "--live-preflight-plan",
            str(tmp_path / "missing-live-preflight.json"),
        ]
    )

    assert returncode == 2
    output = capsys.readouterr().out
    assert "status=BLOCKED" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=No safe live-handoff claim yet." in output
