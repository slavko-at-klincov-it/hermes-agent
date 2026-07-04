import json
from pathlib import Path

from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_connector_live_preflight as live_preflight
from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_live_activation_runner as runner
from scripts import operator_marketing_team_iteration as team_iteration
from scripts import operator_marketing_team_readiness as readiness
from scripts import operator_marketing_team_run as team_run
from scripts import operator_workbench_validate as validator


ROLE_DESCRIPTIONS = {
    "marketing-team": "Agentic solo-operator marketing team orchestrator for coordinated campaign packages.",
    "marketing-strategy": "Positioning, offer, content pillar and GTM strategy draft agent.",
    "audience-research": "Audience, persona, objection and language-pattern research agent.",
    "campaign-planner": "Campaign plan, editorial calendar and production queue agent.",
    "copywriter": "Hooks, posts, rewrite variants and brand-voice draft agent.",
    "social-distribution": "LinkedIn, Instagram, TikTok and shorts distribution draft agent.",
    "podcast-producer": "Toilet Talk episode, show-note, clip and repurposing draft agent.",
    "newsletter-editor": "Newsletter issue, subject line, link and reuse draft agent.",
    "growth-analytics": "Channel performance, experiment and analytics interpretation agent.",
    "customer-insights": "Repeated customer questions, support signals and content-opportunity agent.",
    "seo-content": "SEO intent, content brief, outline and internal-link draft agent.",
    "ads-planner": "Paid campaign plan, audience, ad group and copy variant draft agent.",
    "email-lifecycle": "Newsletter, deliverability, nurture and lifecycle sequence draft agent.",
    "community-pr": "Community, PR narrative, reply and reputation draft agent.",
    "revops-automation": "CRM, HubSpot, funnel and workflow concept draft agent.",
}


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


def _write_manifest(tmp_path: Path, *, client_ids: bool = True) -> Path:
    agents = []
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        agents.append(
            {
                "id": agent_id,
                "display_name": f"Hermes {agent_id}",
                "description": ROLE_DESCRIPTIONS[agent_id],
                "profile": agent_id,
                "skills": ["plan"],
                "token_env": f"HERMES_MARKETING_{agent_id.upper().replace('-', '_')}_TOKEN",
                "client_id": str(1510000000000000000 + idx) if client_ids else "",
                "permissions": "0",
                "presence": agent_id,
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


def _build_runner_payload(tmp_path: Path, workbench: Path, *, write_report: bool = False) -> dict:
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)
    return runner.build_activation_run(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_route_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        write_report=write_report,
        date="2026-06-27",
    )


def _patch_runner_runbook_pass(monkeypatch) -> None:
    def fake_runbook(**_: object) -> dict:
        return {
            "status": "PASS",
            "activation_phases": [
                {
                    "id": "final_acceptance_claim",
                    "title": "Regenerate final complete-team acceptance pack",
                    "status": "PASS",
                    "evidence": "Final acceptance returned PASS.",
                    "command": "python3 scripts/operator_marketing_live_acceptance_pack.py --json",
                    "operator_input": "",
                }
            ],
            "next_actions": ["python3 scripts/operator_marketing_live_acceptance_pack.py --json"],
            "component_status": {"acceptance_pack": "PASS"},
        }

    monkeypatch.setattr(runner.activation_runbook, "build_activation_runbook", fake_runbook)


def test_activation_runner_reports_first_target_blocker(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)

    payload = _build_runner_payload(tmp_path, workbench)

    assert payload["status"] == "BLOCKED"
    assert payload["current_phase"]["id"] == "discord_token_env_readiness"
    assert payload["operator_next_command"].startswith("python3 scripts/operator_marketing_discord_token_env_readiness.py")
    assert "--enable-live" in payload["operator_next_command"]
    assert payload["next_command_executable"] is True
    assert payload["next_actions"][0] == payload["operator_next_command"]
    assert payload["phase_status"]["discord_token_env_readiness"] == "BLOCKED"
    assert payload["current_phase_index"] == 3
    assert payload["data"]["current_phase_index"] == 3
    assert payload["data"]["passed_before_current_count"] == 3
    assert payload["data"]["pass_phase_count"] >= 3
    assert payload["data"]["target_only"] is True
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "activation_runner_sequence" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"] == "No safe activation-runner claim yet."
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["discord_client_started"] is False
    assert payload["secret_policy"]["codex_called"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False


def test_activation_runner_only_exposes_current_phase_action(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=False)

    payload = runner.build_activation_run(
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
    assert payload["current_phase"]["id"] == "visible_discord_identity"
    assert payload["operator_next_command"] == "python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json"
    assert payload["next_actions"] == [payload["operator_next_command"]]
    assert payload["data"]["deferred_next_action_count"] > 0
    assert all("operator_marketing_live_target_runner.py" not in action for action in payload["next_actions"])
    assert all("operator_marketing_live_acceptance_pack.py" not in action for action in payload["next_actions"])


def test_activation_runner_stops_at_visible_route_preflight_when_profile_contracts_are_missing(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = runner.build_activation_run(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        date="2026-06-27",
    )

    assert payload["status"] == "REVISE"
    assert payload["current_phase"]["id"] == "visible_route_preflight"
    assert payload["operator_next_command"].startswith("python3 scripts/hermes_discord_agent_members.py route-preflight")
    assert payload["next_command_executable"] is True
    assert payload["data"]["target_only"] is False
    assert payload["phase_status"]["visible_route_preflight"] == "REVISE"


def test_activation_runner_revises_non_executable_current_command(monkeypatch, tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    unsafe = "bash scripts/operator_marketing_live_target_runner.py --enable-live"

    def fake_runbook(**_kwargs):
        return {
            "activation_phases": [
                {
                    "id": "unsafe_phase",
                    "title": "Unsafe phase",
                    "status": "BLOCKED",
                    "evidence": "test",
                    "command": unsafe,
                    "operator_input": "",
                }
            ],
            "next_actions": [unsafe],
            "component_status": {},
        }

    monkeypatch.setattr(runner.activation_runbook, "build_activation_runbook", fake_runbook)

    payload = runner.build_activation_run(workbench=workbench, date="2026-06-27")

    assert payload["status"] == "REVISE"
    assert payload["current_phase"]["id"] == "unsafe_phase"
    assert payload["next_command_executable"] is False
    assert payload["operator_next_command"] == ""
    assert unsafe not in payload["next_actions"]
    assert payload["next_actions"] == [
        f"python3 scripts/operator_marketing_live_activation_runbook.py --workbench {workbench} --write-runbook --overwrite --json"
    ]
    assert payload["data"]["operator_next_command_rejected_reason"] == "command executable is not approved"
    assert payload["data"]["rejected_next_commands"] == [
        {
            "command": unsafe,
            "reason": "command executable is not approved",
        }
    ]
    assert payload["data"]["suppressed_non_command_followups"] == []
    assert payload["phase_status"] == {"unsafe_phase": "BLOCKED"}


def test_activation_runner_suppresses_prose_followups_without_rejecting_them(monkeypatch, tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    safe = "python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json"
    prose = "Run scripts/operator_marketing_live_target_runner.py only after explicit operator approval."

    def fake_runbook(**_kwargs):
        return {
            "activation_phases": [
                {
                    "id": "visible_discord_identity",
                    "title": "Visible identities",
                    "status": "BLOCKED",
                    "evidence": "test",
                    "command": safe,
                    "operator_input": "",
                }
            ],
            "next_actions": [safe, prose],
            "component_status": {},
        }

    monkeypatch.setattr(runner.activation_runbook, "build_activation_runbook", fake_runbook)

    payload = runner.build_activation_run(workbench=workbench, date="2026-06-27")

    assert payload["status"] == "BLOCKED"
    assert payload["operator_next_command"] == safe
    assert payload["next_actions"] == [safe]
    assert payload["data"]["rejected_next_commands"] == []
    assert payload["data"]["suppressed_non_command_followups"] == [prose]


def test_activation_runner_rejects_direct_target_live_current_commands(monkeypatch, tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    direct_commands = [
        (
            "sidecar",
            "python3 scripts/hermes_discord_agent_members.py sidecar-readiness --env-file secrets/hermes/discord-agent-members.env --json",
            "direct sidecar-readiness must run through operator_marketing_live_target_runner.py",
        ),
        (
            "codex",
            "python3 scripts/operator_marketing_team_live_codex_smoke.py --enable-live --require-loop --json",
            "direct live Codex smoke must run through operator_marketing_live_target_runner.py",
        ),
        (
            "connector",
            "python3 scripts/operator_marketing_connector_live_preflight.py --preflight-plan runtime/state/hermes-marketing-connectors/marketing-live-preflight.json --env-file secrets/hermes/marketing-connectors.env --enable-live --json",
            "direct live connector preflight must run through operator_marketing_live_target_runner.py",
        ),
    ]

    for phase_id, direct_command, reason in direct_commands:
        def fake_runbook(**_kwargs):
            return {
                "activation_phases": [
                    {
                        "id": phase_id,
                        "title": "Direct target-live phase",
                        "status": "BLOCKED",
                        "evidence": "test",
                        "command": direct_command,
                        "operator_input": "",
                    }
                ],
                "next_actions": [direct_command],
                "component_status": {},
            }

        monkeypatch.setattr(runner.activation_runbook, "build_activation_runbook", fake_runbook)

        payload = runner.build_activation_run(workbench=workbench, date="2026-06-27")

        assert payload["status"] == "REVISE"
        assert payload["operator_next_command"] == ""
        assert payload["next_command_executable"] is False
        assert direct_command not in payload["next_actions"]
        assert reason in payload["data"]["operator_next_command_rejected_reason"]
        assert payload["data"]["rejected_next_commands"] == [
            {"command": direct_command, "reason": reason}
        ]
        assert payload["data"]["suppressed_non_command_followups"] == []


def test_activation_runner_exposes_valid_connector_plan_as_pass_phase(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_preflight_plan = _write_live_preflight_plan(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = runner.build_activation_run(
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

    assert payload["status"] == "BLOCKED"
    assert payload["phase_status"]["connector_preflight_plan"] == "PASS"
    assert "connector_preflight_plan" not in payload["data"]["blocked_phase_ids"]
    assert payload["phase_status"]["read_only_connector_preflight"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False


def test_activation_runner_writes_valid_ops_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)

    payload = _build_runner_payload(tmp_path, workbench, write_report=True)

    assert payload["status"] == "BLOCKED"
    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert "Activation runner status: `BLOCKED`" in text
    assert "Complete agentic marketing team: `BLOCKED`" in text
    assert "Current phase: `discord_token_env_readiness`" in text
    assert payload["operator_next_command"] in text
    assert validator.validate_markdown_file(report, workbench, template=False) == []


def test_activation_runner_has_no_next_action_when_all_phases_pass(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _patch_runner_runbook_pass(monkeypatch)

    payload = runner.build_activation_run(workbench=workbench, date="2026-06-27")

    assert payload["status"] == "PASS"
    assert payload["current_phase"] == {}
    assert payload["operator_next_command"] == ""
    assert payload["next_command_executable"] is False
    assert payload["next_actions"] == []
    assert payload["data"]["current_phase_index"] == 1
    assert payload["data"]["first_non_pass_phase_id"] == ""
    assert payload["data"]["deferred_next_action_count"] == 1
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "activation_runner_sequence" not in payload["claim_boundary"]["blocked_gates"]
    assert "explicit_operator_approval" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"].startswith("Legacy activation runner sequence passed")


def test_activation_runner_report_conflict_adds_guarded_runner_rerun(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _patch_runner_runbook_pass(monkeypatch)
    report = workbench / "ops" / "reports" / "2026-06-27-marketing-live-activation-runner.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("existing", encoding="utf-8")

    payload = runner.build_activation_run(workbench=workbench, date="2026-06-27", write_report=True)

    assert payload["status"] == "REVISE"
    assert len(payload["next_actions"]) == 1
    assert payload["next_actions"] == [payload["operator_next_command"]]
    assert payload["operator_next_command"].startswith("python3 scripts/operator_marketing_live_activation_runner.py")
    assert "--write-report" in payload["operator_next_command"]
    assert "--overwrite" in payload["operator_next_command"]
    assert "--json" in payload["operator_next_command"]
    assert "operator_marketing_live_target_runner.py" not in payload["operator_next_command"]
    assert "operator_marketing_live_acceptance_pack.py" not in payload["operator_next_command"]
    assert any("report already exists" in error for error in payload["errors"])


def test_activation_runner_rewrites_written_report_after_late_validation_revise(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _patch_runner_runbook_pass(monkeypatch)
    monkeypatch.setattr(
        runner.validator,
        "validate_markdown_file",
        lambda *_args, **_kwargs: ["forced validation error"],
    )

    payload = runner.build_activation_run(workbench=workbench, date="2026-06-27", write_report=True)

    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert payload["status"] == "REVISE"
    assert payload["operator_next_command"].startswith("python3 scripts/operator_marketing_live_activation_runner.py")
    assert payload["next_actions"] == [payload["operator_next_command"]]
    assert "Activation runner status: `REVISE`" in text
    assert payload["operator_next_command"] in text
    assert "- No next action was produced." not in text


def test_activation_runner_revises_invalid_date_without_writing(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = runner.build_activation_run(workbench=workbench, date="today", write_report=True)

    assert payload["status"] == "REVISE"
    assert "date must be YYYY-MM-DD" in payload["errors"]
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "activation_runner_sequence" in payload["claim_boundary"]["blocked_gates"]
    assert "report" not in payload


def test_activation_runner_cli_json(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    returncode = runner.main(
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
    assert payload["current_phase"]["id"] == "discord_token_env_readiness"
    assert payload["next_actions"][0] == payload["operator_next_command"]
    assert payload["phase_status"]["discord_token_env_readiness"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"


def test_activation_runner_cli_text_exposes_complete_team_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    returncode = runner.main(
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
    assert "safe_claim=No safe activation-runner claim yet." in output
