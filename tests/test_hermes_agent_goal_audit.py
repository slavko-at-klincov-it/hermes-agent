import json
import plistlib
import subprocess
from pathlib import Path

from scripts import hermes_agent_goal_audit as audit


def test_required_source_files_cover_goal_audit_itself() -> None:
    assert "scripts/hermes_agent_goal_audit.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_workbench_validate.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_workbench_capture.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_local_ai_research_brief.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_content_draft_pack.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_support_draft.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_specialist_draft.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_agentic_cycle.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_solo_operator_mission_control.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_solo_operator_workday.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_approval_pack.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_team_iteration.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_team_run.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_live_acceptance_pack.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_team_status.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_daily_brief.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_team_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_team_loop_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_team_live_codex_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_team_visible_agents.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_visible_dispatch_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_visible_pilot_drill.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_connector_readiness.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_connector_pilot_drill.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_connector_live_preflight.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_path_safety.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_feedback_loop_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_live_activation_runbook.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_live_activation_runner.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_live_handoff_pack.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_live_input_doctor.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_live_target_bootstrap.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_live_evidence_bundle.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_live_evidence_signature.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_live_target_runner.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_solo_operator_workday_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/operator_marketing_daily_brief_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/hermes_discord_setup_audit.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/discord_codex_live_preflight.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/discord_codex_single_gateway_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/discord_codex_discord_action_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "scripts/codex_orchestrator_eval.py" in audit.REQUIRED_SOURCE_FILES
    assert "overlays/hermes-agent/gateway/codex_orchestrator.py" in audit.REQUIRED_SOURCE_FILES
    assert "launchd/ai.hermes.discord-agent-members.plist" in audit.REQUIRED_SOURCE_FILES
    assert "docs/TEST_PROTOCOL.md" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_hermes_agent_goal_audit.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_workbench_validate.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_workbench_capture.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_local_ai_research_brief.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_content_draft_pack.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_support_draft.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_specialist_draft.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_agentic_cycle.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_solo_operator_mission_control.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_solo_operator_workday.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_approval_pack.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_team_iteration.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_team_run.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_live_acceptance_pack.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_team_status.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_daily_brief.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_team_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_team_loop_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_team_live_codex_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_team_visible_agents.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_visible_dispatch_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_visible_pilot_drill.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_connector_readiness.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_connector_pilot_drill.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_connector_live_preflight.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_feedback_loop_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_live_activation_runbook.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_live_activation_runner.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_live_handoff_pack.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_live_input_doctor.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_live_target_bootstrap.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_live_evidence_bundle.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_live_target_runner.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_solo_operator_workday_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_operator_marketing_daily_brief_smoke.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_hermes_discord_setup_audit.py" in audit.REQUIRED_SOURCE_FILES
    assert "tests/test_codex_orchestrator_cleanstart.py" in audit.REQUIRED_SOURCE_FILES


def test_source_files_pass_when_present_and_not_ignored(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(audit, "PROJECT_HOME", tmp_path)
    monkeypatch.setattr(audit, "_git_check_ignored", lambda _path: False)
    monkeypatch.setattr(audit, "_git_is_tracked", lambda _path: True)
    (tmp_path / "a").write_text("ok\n", encoding="utf-8")
    (tmp_path / "b").write_text("ok\n", encoding="utf-8")
    report = audit.Report()

    audit.check_source_files(report, required_files=("a", "b"))

    assert report.status == "PASS"
    assert any(check.name == "source.files" and check.status == "PASS" for check in report.checks)


def test_source_files_reports_untracked_as_info_by_default(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(audit, "PROJECT_HOME", tmp_path)
    monkeypatch.setattr(audit, "_git_check_ignored", lambda _path: False)
    monkeypatch.setattr(audit, "_git_is_tracked", lambda _path: False)
    (tmp_path / "a").write_text("ok\n", encoding="utf-8")
    report = audit.Report()

    audit.check_source_files(report, required_files=("a",))

    assert report.status == "PASS"
    assert any(check.name == "source.git_tracked" and check.status == "INFO" for check in report.checks)


def test_source_files_can_require_git_tracked(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(audit, "PROJECT_HOME", tmp_path)
    monkeypatch.setattr(audit, "_git_check_ignored", lambda _path: False)
    monkeypatch.setattr(audit, "_git_is_tracked", lambda _path: False)
    (tmp_path / "a").write_text("ok\n", encoding="utf-8")
    report = audit.Report()

    audit.check_source_files(report, required_files=("a",), require_git_tracked=True)

    assert report.status == "REVISE"
    assert report.next_actions


def test_manifest_audit_accepts_gateway_fallback_mode(tmp_path: Path) -> None:
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": f"agent{i}",
                        "display_name": f"Agent {i}",
                        "profile": f"agent{i}",
                        "skills": ["plan"],
                        "client_id": "",
                    }
                    for i in range(5)
                ],
            }
        ),
        encoding="utf-8",
    )
    report = audit.Report()

    audit.check_manifest(report, manifest)

    assert report.status == "PASS"
    assert report.data["manifest"]["real_client_ids_configured"] == 0
    assert any(check.name == "manifest.visible_members" and check.status == "INFO" for check in report.checks)


def test_manifest_audit_blocks_missing_client_ids_in_visible_member_mode(tmp_path: Path) -> None:
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": f"agent{i}",
                        "display_name": f"Agent {i}",
                        "profile": f"agent{i}",
                        "skills": ["plan"],
                        "client_id": "",
                    }
                    for i in range(5)
                ],
            }
        ),
        encoding="utf-8",
    )
    report = audit.Report()

    audit.check_manifest(report, manifest, require_visible_members=True)

    assert report.status == "BLOCKED"
    assert report.data["manifest"]["real_client_ids_configured"] == 0
    assert any(check.name == "manifest.visible_members" and check.status == "BLOCKED" for check in report.checks)
    assert report.next_actions


def test_manifest_audit_passes_visible_member_mode_with_client_ids(tmp_path: Path) -> None:
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": f"agent{i}",
                        "display_name": f"Agent {i}",
                        "profile": f"agent{i}",
                        "skills": ["plan"],
                        "client_id": f"151700000000000000{i}",
                    }
                    for i in range(5)
                ],
            }
        ),
        encoding="utf-8",
    )
    report = audit.Report()

    audit.check_manifest(report, manifest, require_visible_members=True)

    assert report.status == "PASS"
    assert report.data["manifest"]["real_client_ids_configured"] == 5
    assert any(check.name == "manifest.visible_members" and check.status == "PASS" for check in report.checks)


def test_manifest_audit_revises_missing_required_operator_agents(tmp_path: Path) -> None:
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "capture",
                        "display_name": "Hermes Capture",
                        "profile": "capture",
                        "skills": ["plan"],
                        "client_id": "",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    report = audit.Report()

    audit.check_manifest(report, manifest, required_agent_ids=("capture", "seo-content"))

    assert report.status == "REVISE"
    assert report.data["manifest"]["missing_required_agents"] == ["seo-content"]
    assert any(check.name == "manifest.operator_agents" and check.status == "REVISE" for check in report.checks)


def _create_operator_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "HermesOperatorWorkbench"
    for rel_path in audit.OPERATOR_WORKBENCH_DIRS:
        (workbench / rel_path).mkdir(parents=True, exist_ok=True)
    for rel_path in audit.OPERATOR_WORKBENCH_TEMPLATES:
        (workbench / rel_path).write_text(
            "---\ntype: test\ndate: YYYY-MM-DD\nsources: []\ntags: []\nstatus: draft\n---\n",
            encoding="utf-8",
        )
    subprocess.run(["git", "init"], cwd=workbench, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return workbench


def _write_operator_config(
    path: Path,
    workbench: Path,
    *,
    include_aliases: bool = True,
    include_validation: bool = True,
) -> None:
    aliases = "\n".join(
        f"    {alias}:\n      workdir: {workbench}\n      allow_dirty: true"
        for alias in audit.OPERATOR_WORKBENCH_ALIASES
    ) if include_aliases else ""
    validation = (
        "  operator_workbench_validation:\n"
        "    enabled: true\n"
        f"    workbench: {workbench}\n"
        "    require_artifacts: true\n"
        "    require_changed_artifacts: true\n"
    ) if include_validation else ""
    path.write_text(
        "codex_orchestrator:\n"
        "  enabled: true\n"
        f"{validation}"
        "  project_workdirs:\n"
        f"{aliases}\n",
        encoding="utf-8",
    )


def test_operator_workbench_audit_passes_with_layout_git_and_aliases(tmp_path: Path) -> None:
    workbench = _create_operator_workbench(tmp_path)
    config = tmp_path / "config.yaml"
    _write_operator_config(config, workbench)
    report = audit.Report()

    audit.check_operator_workbench(report, workbench_path=workbench, runtime_config_path=config)

    assert report.status == "PASS"
    assert any(check.name == "operator_workbench.git" and check.status == "PASS" for check in report.checks)
    assert any(check.name == "operator_workbench.layout" and check.status == "PASS" for check in report.checks)
    assert any(check.name == "operator_workbench.aliases" and check.status == "PASS" for check in report.checks)
    assert any(check.name == "operator_workbench.validation" and check.status == "PASS" for check in report.checks)


def test_operator_workbench_audit_revises_missing_aliases(tmp_path: Path) -> None:
    workbench = _create_operator_workbench(tmp_path)
    config = tmp_path / "config.yaml"
    _write_operator_config(config, workbench, include_aliases=False)
    report = audit.Report()

    audit.check_operator_workbench(report, workbench_path=workbench, runtime_config_path=config)

    assert report.status == "REVISE"
    assert report.data["operator_workbench"]["missing_aliases"] == list(audit.OPERATOR_WORKBENCH_ALIASES)
    assert report.next_actions


def test_operator_workbench_audit_revises_missing_validation_gate(tmp_path: Path) -> None:
    workbench = _create_operator_workbench(tmp_path)
    config = tmp_path / "config.yaml"
    _write_operator_config(config, workbench, include_validation=False)
    report = audit.Report()

    audit.check_operator_workbench(report, workbench_path=workbench, runtime_config_path=config)

    assert report.status == "REVISE"
    assert any(check.name == "operator_workbench.validation" and check.status == "REVISE" for check in report.checks)
    assert report.next_actions


def test_evaluate_visible_member_mode_runs_route_and_launchd_gates(monkeypatch, tmp_path: Path) -> None:
    gate_names: list[str] = []

    def pass_source_files(report, **_kwargs):
        report.add("PASS", "source.files", "ok")

    def pass_manifest(report, *_args, **_kwargs):
        report.data["manifest"] = {"real_client_ids_configured": 5}
        report.add("PASS", "manifest.visible_members", "ok")

    def pass_gateway_timeout(report, **_kwargs):
        report.add("PASS", "launchd.gateway_bridge_timeout", "ok")

    def pass_gate(report, *, name, command, timeout=120.0, **_kwargs):
        gate_names.append(name)
        report.data[name] = {"returncode": 0, "status": "PASS", "next_actions": []}
        report.add("PASS", name, "Gate returned PASS")

    monkeypatch.setattr(audit, "PROJECT_HOME", tmp_path)
    monkeypatch.setattr(audit, "check_source_files", pass_source_files)
    monkeypatch.setattr(audit, "check_manifest", pass_manifest)
    monkeypatch.setattr(audit, "check_gateway_launchd_timeout", pass_gateway_timeout)
    monkeypatch.setattr(audit, "_run_json_gate", pass_gate)

    report = audit.evaluate(require_visible_members=True)

    assert report.status == "PASS"
    assert "route.preflight" in gate_names
    assert "launchd.preflight" in gate_names


def test_evaluate_live_preflight_defaults_to_social_media_channel(monkeypatch, tmp_path: Path) -> None:
    gates: list[tuple[str, list[str], float]] = []

    def pass_source_files(report, **_kwargs):
        report.add("PASS", "source.files", "ok")

    def pass_manifest(report, *_args, **_kwargs):
        report.data["manifest"] = {"real_client_ids_configured": 0}
        report.add("PASS", "manifest.visible_members", "ok")

    def pass_gateway_timeout(report, **_kwargs):
        report.add("PASS", "launchd.gateway_bridge_timeout", "ok")

    def pass_gate(report, *, name, command, timeout=120.0, **_kwargs):
        gates.append((name, command, timeout))
        report.data[name] = {"returncode": 0, "status": "PASS", "next_actions": []}
        report.add("PASS", name, "Gate returned PASS")

    monkeypatch.setattr(audit, "PROJECT_HOME", tmp_path)
    monkeypatch.setattr(audit, "check_source_files", pass_source_files)
    monkeypatch.setattr(audit, "check_manifest", pass_manifest)
    monkeypatch.setattr(audit, "check_gateway_launchd_timeout", pass_gateway_timeout)
    monkeypatch.setattr(audit, "_run_json_gate", pass_gate)

    report = audit.evaluate(live_preflight=True)

    live_gate = next(item for item in gates if item[0] == "live.preflight")
    channel_arg = live_gate[1].index("--channel-id")
    assert live_gate[1][channel_arg + 1] == "1519265058272575649"
    assert report.data["live_preflight_channel_ids"] == ["1519265058272575649"]


def test_evaluate_live_preflight_accepts_repeated_channel_ids(monkeypatch, tmp_path: Path) -> None:
    gates: list[tuple[str, list[str]]] = []

    def pass_source_files(report, **_kwargs):
        report.add("PASS", "source.files", "ok")

    def pass_manifest(report, *_args, **_kwargs):
        report.data["manifest"] = {"real_client_ids_configured": 0}
        report.add("PASS", "manifest.visible_members", "ok")

    def pass_gateway_timeout(report, **_kwargs):
        report.add("PASS", "launchd.gateway_bridge_timeout", "ok")

    def pass_gate(report, *, name, command, timeout=120.0, **_kwargs):
        gates.append((name, command))
        report.data[name] = {"returncode": 0, "status": "PASS", "next_actions": []}
        report.add("PASS", name, "Gate returned PASS")

    monkeypatch.setattr(audit, "PROJECT_HOME", tmp_path)
    monkeypatch.setattr(audit, "check_source_files", pass_source_files)
    monkeypatch.setattr(audit, "check_manifest", pass_manifest)
    monkeypatch.setattr(audit, "check_gateway_launchd_timeout", pass_gateway_timeout)
    monkeypatch.setattr(audit, "_run_json_gate", pass_gate)

    report = audit.evaluate(
        live_preflight=True,
        live_channel_ids=("1519000000000000001", "1519000000000000002", "1519000000000000001"),
    )

    live_gates = [item for item in gates if item[0].startswith("live.preflight")]
    assert [item[0] for item in live_gates] == [
        "live.preflight.1519000000000000001",
        "live.preflight.1519000000000000002",
    ]
    assert report.data["live_preflight_channel_ids"] == ["1519000000000000001", "1519000000000000002"]


def test_live_preflight_revises_malformed_channel_id(monkeypatch) -> None:
    def fail_gate(*_args, **_kwargs):
        raise AssertionError("malformed channel IDs must not run live gates")

    monkeypatch.setattr(audit, "_run_json_gate", fail_gate)
    report = audit.Report()

    audit.check_live_preflight_gates(report, channel_ids=("not-a-channel",))

    assert report.status == "REVISE"
    assert report.data["live_preflight_channel_ids"] == ["not-a-channel"]


def test_run_json_gate_requires_child_secret_policy(monkeypatch) -> None:
    def fake_run(command, *, timeout=120.0, cwd=audit.PROJECT_HOME):
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps({"status": "PASS", "next_actions": []}),
            stderr="",
        )

    monkeypatch.setattr(audit, "_run", fake_run)
    report = audit.Report()

    audit._run_json_gate(
        report,
        name="live.preflight",
        command=["fake"],
        require_no_secret_policy=True,
    )

    assert report.status == "REVISE"
    assert any(check.name == "live.preflight.secret_policy" and check.status == "REVISE" for check in report.checks)


def test_run_json_gate_revises_child_secret_policy_violation(monkeypatch) -> None:
    def fake_run(command, *, timeout=120.0, cwd=audit.PROJECT_HOME):
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps(
                {
                    "status": "PASS",
                    "next_actions": [],
                    "secret_policy": {
                        "auth_files_read": False,
                        "env_files_read": True,
                        "token_printed": False,
                    },
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(audit, "_run", fake_run)
    report = audit.Report()

    audit._run_json_gate(
        report,
        name="live.preflight",
        command=["fake"],
        require_no_secret_policy=True,
    )

    assert report.status == "REVISE"
    assert report.data["live.preflight"]["secret_policy"]["env_files_read"] is True
    assert any("env_files_read=true" in check.message for check in report.checks)


def test_run_json_gate_accepts_clean_child_secret_policy(monkeypatch) -> None:
    def fake_run(command, *, timeout=120.0, cwd=audit.PROJECT_HOME):
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps(
                {
                    "status": "PASS",
                    "next_actions": [],
                    "secret_policy": {
                        "auth_files_read": False,
                        "env_files_read": False,
                        "token_printed": False,
                    },
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(audit, "_run", fake_run)
    report = audit.Report()

    audit._run_json_gate(
        report,
        name="live.preflight",
        command=["fake"],
        require_no_secret_policy=True,
    )

    assert report.status == "PASS"
    assert report.data["live.preflight"]["secret_policy"]["auth_files_read"] is False
    assert any(check.name == "live.preflight" and check.status == "PASS" for check in report.checks)


def _write_gateway_plist(path: Path, timeout: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        plistlib.dump(
            {
                "Label": "ai.hermes.gateway",
                "EnvironmentVariables": {
                    "HERMES_CODEX_BRIDGE_TIMEOUT": timeout,
                },
            },
            fh,
        )


def test_gateway_launchd_timeout_passes_for_repo_and_loaded(tmp_path: Path) -> None:
    repo = tmp_path / "repo.plist"
    loaded = tmp_path / "loaded.plist"
    _write_gateway_plist(repo, "180")
    _write_gateway_plist(loaded, "180")
    report = audit.Report()

    audit.check_gateway_launchd_timeout(report, repo_plist=repo, loaded_plist=loaded)

    assert report.status == "PASS"
    assert report.data["gateway_launchd_timeout"] == {"repo": 180.0, "loaded": 180.0}


def test_gateway_launchd_timeout_revises_short_timeout(tmp_path: Path) -> None:
    repo = tmp_path / "repo.plist"
    loaded = tmp_path / "loaded.plist"
    _write_gateway_plist(repo, "5")
    _write_gateway_plist(loaded, "60")
    report = audit.Report()

    audit.check_gateway_launchd_timeout(report, repo_plist=repo, loaded_plist=loaded)

    assert report.status == "REVISE"
    assert report.next_actions


def _write_sidecar_plist(path: Path, *, disabled: bool, keepalive: bool, run_at_load: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        plistlib.dump(
            {
                "Label": "ai.hermes.discord-agent-members",
                "Disabled": disabled,
                "KeepAlive": keepalive,
                "RunAtLoad": run_at_load,
            },
            fh,
        )


def test_v1_visible_sidecar_archived_passes_when_launch_agent_disabled(tmp_path: Path) -> None:
    launch_agent = tmp_path / "ai.hermes.discord-agent-members.plist"
    _write_sidecar_plist(launch_agent, disabled=True, keepalive=False, run_at_load=False)
    report = audit.Report()

    audit.check_v1_visible_sidecar_archived(report, launch_agent=launch_agent)

    assert report.status == "PASS"
    assert report.data["single_gateway_bot_v1"]["visible_sidecar_required"] is False
    assert any(check.name == "sidecar.v1_archived" and check.status == "PASS" for check in report.checks)


def test_v1_visible_sidecar_archived_revises_when_launch_agent_starts(tmp_path: Path) -> None:
    launch_agent = tmp_path / "ai.hermes.discord-agent-members.plist"
    _write_sidecar_plist(launch_agent, disabled=False, keepalive=True, run_at_load=True)
    report = audit.Report()

    audit.check_v1_visible_sidecar_archived(report, launch_agent=launch_agent)

    assert report.status == "REVISE"
    assert report.next_actions
