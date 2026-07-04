import json
from pathlib import Path

from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_connector_live_preflight as live_preflight
from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_discord_token_env_readiness as token_ready
from scripts import operator_marketing_live_activation_runbook as activation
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


def _write_discord_token_env(tmp_path: Path) -> Path:
    path = tmp_path / "discord-agent-members.env"
    lines = []
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        token_env = f"HERMES_MARKETING_{agent_id.upper().replace('-', '_')}_TOKEN"
        lines.append(f"{token_env}=token-{idx}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)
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


def _patch_activation_dependencies_pass(tmp_path: Path, monkeypatch) -> None:
    required_live_checks = [
        "live_preflight.plan",
        "live_preflight.required_connectors",
        "live_preflight.live_mutations",
        "live_preflight.configured",
        "live_preflight.modes",
        "live_preflight.owner_agents",
        "live_preflight.token_env",
        "live_preflight.human_approval",
        "live_preflight.read_checks",
    ]
    monkeypatch.setattr(
        activation.visible_agents,
        "build_visible_marketing_report",
        lambda **_: {
            "status": "PASS",
            "data": {
                "next_commands": [
                    "python3 scripts/operator_marketing_team_visible_agents.py --json",
                    "python3 scripts/hermes_discord_agent_members.py route-preflight --agent-id marketing-team --json",
                ]
            },
        },
    )
    monkeypatch.setattr(
        activation,
        "_route_preflight_payload",
        lambda **_: {"status": "PASS", "checks": [], "data": {}},
    )
    monkeypatch.setattr(
        activation.connector_readiness,
        "build_connector_readiness",
        lambda **_: {
            "status": "PASS",
            "checks": [{"name": "local_feedback.contract", "status": "PASS", "message": "ok"}],
            "data": {},
        },
    )
    monkeypatch.setattr(
        activation.connector_live,
        "build_connector_live_preflight",
        lambda **_: {
            "status": "PASS",
            "checks": [{"name": name, "status": "PASS", "message": "ok"} for name in required_live_checks],
            "data": {"preflight_plan": str(tmp_path / "marketing-live-preflight.json")},
            "next_actions": [],
        },
    )
    monkeypatch.setattr(
        activation.acceptance,
        "build_acceptance_pack",
        lambda **_: {
            "status": "PASS",
            "hard_gates": [
                {"name": "draft_scaffold", "status": "PASS", "evidence": "ok"},
                {"name": "local_agentic_loop", "status": "PASS", "evidence": "ok"},
                {"name": "visible_discord_client_ids", "status": "PASS", "evidence": "ok"},
                {"name": "visible_sidecar_readiness", "status": "PASS", "evidence": "ok"},
                {"name": "non_simulated_codex_gateway_smoke", "status": "PASS", "evidence": "ok"},
                {"name": "connector_feedback_contract", "status": "PASS", "evidence": "ok"},
                {"name": "connector_read_only_live_preflight", "status": "PASS", "evidence": "ok"},
            ],
            "component_status": {"live_evidence_bundle": "PASS"},
            "next_actions": [],
            "claim_boundary": {},
        },
    )


def test_activation_runbook_revises_visible_route_preflight_without_route_profiles(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = activation.build_activation_runbook(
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
    assert [phase["id"] for phase in payload["activation_phases"]] == [
        "baseline_local_readiness",
        "visible_discord_identity",
        "visible_route_preflight",
        "discord_token_env_readiness",
        "sidecar_token_readiness",
        "non_simulated_worker_smoke",
        "connector_feedback_contract",
        "connector_preflight_plan",
        "read_only_connector_preflight",
        "live_evidence_bundle_import",
        "final_acceptance_claim",
    ]
    phases = {phase["id"]: phase for phase in payload["activation_phases"]}
    assert phases["baseline_local_readiness"]["status"] == "PASS"
    assert phases["visible_discord_identity"]["status"] == "PASS"
    assert phases["visible_route_preflight"]["status"] == "REVISE"
    assert payload["component_status"]["route_preflight"] == "REVISE"
    assert "visible_route_preflight" in payload["data"]["revise_phase_ids"]
    assert phases["connector_feedback_contract"]["status"] == "BLOCKED"
    assert phases["connector_preflight_plan"]["status"] == "BLOCKED"
    assert "operator_marketing_connector_live_preflight.py" in phases["connector_preflight_plan"]["command"]
    assert phases["discord_token_env_readiness"]["status"] == "BLOCKED"
    assert "operator_marketing_discord_token_env_readiness.py" in phases["discord_token_env_readiness"]["command"]
    assert "--enable-live" in phases["discord_token_env_readiness"]["command"]
    assert phases["sidecar_token_readiness"]["status"] == "BLOCKED"
    assert "operator_marketing_live_target_runner.py" in phases["sidecar_token_readiness"]["command"]
    assert phases["non_simulated_worker_smoke"]["status"] == "BLOCKED"
    assert "operator_marketing_live_target_runner.py" in phases["non_simulated_worker_smoke"]["command"]
    assert phases["read_only_connector_preflight"]["status"] == "BLOCKED"
    assert "operator_marketing_live_target_runner.py" in phases["read_only_connector_preflight"]["command"]
    assert phases["live_evidence_bundle_import"]["status"] == "BLOCKED"
    assert phases["live_evidence_bundle_import"]["command"].startswith("runtime/hermes/hermes-agent/.venv/bin/python")
    assert "--require-signature" in phases["live_evidence_bundle_import"]["command"]
    assert "--evidence-public-key" in phases["live_evidence_bundle_import"]["command"]
    assert phases["final_acceptance_claim"]["command"].startswith("runtime/hermes/hermes-agent/.venv/bin/python")
    assert "--evidence-public-key" in phases["final_acceptance_claim"]["command"]
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["discord_client_started"] is False
    assert payload["secret_policy"]["codex_called"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False


def test_activation_runbook_marks_valid_preflight_plan_pass_but_live_preflight_blocked(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_preflight_plan = _write_live_preflight_plan(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = activation.build_activation_runbook(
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

    phases = {phase["id"]: phase for phase in payload["activation_phases"]}
    assert payload["status"] == "BLOCKED"
    assert phases["visible_route_preflight"]["status"] == "PASS"
    assert phases["discord_token_env_readiness"]["status"] == "BLOCKED"
    assert phases["connector_preflight_plan"]["status"] == "PASS"
    assert phases["read_only_connector_preflight"]["status"] == "BLOCKED"
    assert phases["connector_preflight_plan"]["command"] == f"python3 scripts/operator_marketing_connector_live_preflight.py --preflight-plan {live_preflight_plan} --json"
    assert "connector_preflight_plan" not in payload["data"]["blocked_phase_ids"]
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False


def test_activation_runbook_advances_after_redacted_token_env_readiness_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_preflight_plan = _write_live_preflight_plan(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)
    env_file = _write_discord_token_env(tmp_path)
    token_report = token_ready.build_token_env_readiness(
        workbench=workbench,
        manifest=manifest,
        env_file=env_file,
        expected_env_file=env_file,
        agent_ids=tuple(readiness.REQUIRED_MARKETING_AGENT_IDS),
        enable_live=True,
        write_report=True,
        date="2026-06-27",
    )
    assert token_report["status"] == "PASS"

    payload = activation.build_activation_runbook(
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

    phases = {phase["id"]: phase for phase in payload["activation_phases"]}
    assert payload["status"] == "BLOCKED"
    assert phases["discord_token_env_readiness"]["status"] == "PASS"
    assert "marketing-discord-token-env-readiness-pass.md" in phases["discord_token_env_readiness"]["evidence"]
    assert phases["sidecar_token_readiness"]["status"] == "BLOCKED"
    assert "discord_token_env_readiness" not in payload["data"]["blocked_phase_ids"]
    assert "sidecar_token_readiness" in payload["data"]["blocked_phase_ids"]


def test_activation_runbook_writes_valid_workflow_artifact(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    payload = activation.build_activation_runbook(
        workbench=workbench,
        manifest=manifest,
        profiles_root=_write_route_profiles(tmp_path, manifest),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        write_runbook=True,
        date="2026-06-27",
    )

    assert payload["status"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "activation_runbook" in payload["claim_boundary"]["blocked_gates"]
    runbook = workbench / payload["runbook"]["relative_path"]
    text = runbook.read_text(encoding="utf-8")
    assert "Activation status: `BLOCKED`" in text
    assert "Complete agentic marketing team: `BLOCKED`" in text
    assert "`discord_token_env_readiness`" in text
    assert "`sidecar_token_readiness`" in text
    assert validator.validate_markdown_file(runbook, workbench, template=False) == []


def test_activation_runbook_revise_after_existing_file_exposes_safe_self_rerun(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    existing = workbench / "ops" / "workflows" / "2026-06-27-marketing-live-activation-runbook.md"
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_text("existing runbook\n", encoding="utf-8")
    _patch_activation_dependencies_pass(tmp_path, monkeypatch)

    payload = activation.build_activation_runbook(
        workbench=workbench,
        manifest=tmp_path / "members.json",
        profiles_root=tmp_path / "profiles",
        runtime_config=tmp_path / "config.yaml",
        launch_agent=None,
        write_runbook=True,
        date="2026-06-27",
    )

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "activation_runbook" in payload["claim_boundary"]["blocked_gates"]
    assert payload["data"]["blocked_phase_ids"] == []
    assert payload["data"]["revise_phase_ids"] == []
    assert "runbook already exists" in payload["errors"][0]
    assert len(payload["next_actions"]) == 1
    assert payload["next_actions"][0].startswith("python3 scripts/operator_marketing_live_activation_runbook.py")
    assert "--write-runbook --overwrite --json" in payload["next_actions"][0]
    assert "operator_marketing_live_target_runner.py" not in payload["next_actions"][0]
    assert "operator_marketing_live_acceptance_pack.py" not in payload["next_actions"][0]


def test_activation_runbook_rewrites_written_report_after_late_validation_revise(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _patch_activation_dependencies_pass(tmp_path, monkeypatch)
    monkeypatch.setattr(
        activation.validator,
        "validate_markdown_file",
        lambda *_args, **_kwargs: ["forced validation error"],
    )

    payload = activation.build_activation_runbook(
        workbench=workbench,
        manifest=tmp_path / "members.json",
        profiles_root=tmp_path / "profiles",
        runtime_config=tmp_path / "config.yaml",
        launch_agent=None,
        write_runbook=True,
        date="2026-06-27",
    )

    runbook = workbench / payload["runbook"]["relative_path"]
    text = runbook.read_text(encoding="utf-8")
    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "activation_runbook" in payload["claim_boundary"]["blocked_gates"]
    assert payload["next_actions"][0].startswith("python3 scripts/operator_marketing_live_activation_runbook.py")
    assert "Activation status: `REVISE`" in text
    assert "Complete agentic marketing team: `BLOCKED`" in text
    assert payload["next_actions"][0] in text
    assert "- No follow-up commands were produced." not in text


def test_activation_runbook_revises_invalid_date_without_writing(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = activation.build_activation_runbook(workbench=workbench, date="today", write_runbook=True)

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "activation_runbook" in payload["claim_boundary"]["blocked_gates"]
    assert "date must be YYYY-MM-DD" in payload["errors"]
    assert "runbook" not in payload


def test_activation_runbook_cli_json(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    manifest = _write_manifest(tmp_path, client_ids=True)

    returncode = activation.main(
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
    assert "activation_runbook" in payload["claim_boundary"]["blocked_gates"]
    assert payload["data"]["phase_count"] == 11
    assert "discord_token_env_readiness" in payload["data"]["blocked_phase_ids"]
    assert "sidecar_token_readiness" in payload["data"]["blocked_phase_ids"]


def test_activation_runbook_pass_still_blocks_complete_team_claim(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _patch_activation_dependencies_pass(tmp_path, monkeypatch)

    payload = activation.build_activation_runbook(
        workbench=workbench,
        manifest=tmp_path / "members.json",
        profiles_root=tmp_path / "profiles",
        runtime_config=tmp_path / "config.yaml",
        launch_agent=None,
        write_runbook=True,
        date="2026-06-27",
    )

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "activation_runbook" not in payload["claim_boundary"]["blocked_gates"]
    assert "final_live_acceptance_pack" in payload["claim_boundary"]["blocked_gates"]
    assert "explicit_operator_approval" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"].startswith("Legacy activation runbook sequence is internally consistent")
    assert payload["data"]["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    runbook = workbench / payload["runbook"]["relative_path"]
    assert "Activation status: `PASS`" in runbook.read_text(encoding="utf-8")
    assert "Complete agentic marketing team: `BLOCKED`" in runbook.read_text(encoding="utf-8")


def test_activation_runbook_cli_text_exposes_complete_team_boundary(tmp_path: Path, monkeypatch, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _patch_activation_dependencies_pass(tmp_path, monkeypatch)

    returncode = activation.main(
        [
            "--workbench",
            str(workbench),
            "--manifest",
            str(tmp_path / "members.json"),
            "--profiles-root",
            str(tmp_path / "profiles"),
            "--runtime-config",
            str(tmp_path / "config.yaml"),
            "--no-launch-agent-check",
            "--date",
            "2026-06-27",
        ]
    )

    assert returncode == 0
    output = capsys.readouterr().out
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=Legacy activation runbook sequence is internally consistent" in output
