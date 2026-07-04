import json
import os
import plistlib
from pathlib import Path

from scripts import operator_marketing_team_visible_agents as visible


def _agent(agent_id: str, *, client_id: str = "") -> dict:
    return {
        "id": agent_id,
        "display_name": f"Hermes {agent_id}",
        "description": f"{agent_id} test agent",
        "profile": agent_id,
        "skills": ["plan"],
        "token_env": f"HERMES_DISCORD_AGENT_{agent_id.upper().replace('-', '_')}_TOKEN",
        "client_id": client_id,
        "permissions": "0",
        "presence": agent_id,
    }


def _write_manifest(tmp_path: Path, *, client_ids: bool = False) -> Path:
    agents = [_agent("architect")]
    for idx, agent_id in enumerate(visible.REQUIRED_MARKETING_AGENT_IDS, start=1):
        client_id = str(1510000000000000000 + idx) if client_ids else ""
        agents.append(_agent(agent_id, client_id=client_id))
    manifest = tmp_path / "members.json"
    manifest.write_text(json.dumps({"version": 1, "agents": agents}), encoding="utf-8")
    return manifest


def _write_profiles(tmp_path: Path) -> Path:
    root = tmp_path / "profiles"
    for agent_id in ("architect", *visible.REQUIRED_MARKETING_AGENT_IDS):
        profile = root / agent_id
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "profile.yaml").write_text(f"name: {agent_id}\n", encoding="utf-8")
    return root


def _write_launch_agent(
    tmp_path: Path,
    *,
    manifest: Path,
    env_file: Path,
    scoped: bool = True,
) -> Path:
    args = [
        "/usr/bin/python3",
        str(Path.cwd() / "scripts" / "hermes_discord_agent_members.py"),
        "online",
        "--manifest",
        str(manifest),
        "--env-file",
        str(env_file),
    ]
    if scoped:
        for agent_id in visible.REQUIRED_MARKETING_AGENT_IDS:
            args.extend(["--agent-id", agent_id])
    payload = {
        "Label": "ai.hermes.discord-agent-members",
        "ProgramArguments": args,
        "WorkingDirectory": str(Path.cwd()),
        "KeepAlive": True,
        "RunAtLoad": True,
        "StandardOutPath": str(tmp_path / "discord-agent-members.log"),
        "StandardErrorPath": str(tmp_path / "discord-agent-members.error.log"),
    }
    path = tmp_path / "ai.hermes.discord-agent-members.plist"
    with path.open("wb") as fh:
        plistlib.dump(payload, fh)
    return path


def test_visible_marketing_agents_blocks_missing_client_ids_and_writes_filtered_templates(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    profiles = _write_profiles(tmp_path)
    env_template = tmp_path / "marketing.env.template"
    client_ids = tmp_path / "marketing-client-ids.json"

    payload = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
        env_template=env_template,
        client_ids_template=client_ids,
    )

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["token_printed"] is False
    assert any(check["name"] == "marketing_agents.client_ids" and check["status"] == "BLOCKED" for check in payload["checks"])
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "visible_agent_client_ids" in payload["claim_boundary"]["blocked_gates"]
    env_text = env_template.read_text(encoding="utf-8")
    assert "HERMES_DISCORD_AGENT_MARKETING_TEAM_TOKEN=" in env_text
    assert "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN" not in env_text
    template_payload = json.loads(client_ids.read_text(encoding="utf-8"))
    assert sorted(template_payload["client_ids"]) == sorted(visible.REQUIRED_MARKETING_AGENT_IDS)
    assert "architect" not in template_payload["client_ids"]


def test_visible_marketing_agents_default_templates_are_idempotent_when_current(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    profiles = _write_profiles(tmp_path)
    env_template = tmp_path / "marketing.env.template"
    client_ids = tmp_path / "marketing-client-ids.json"

    first = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
        env_template=env_template,
        client_ids_template=client_ids,
    )
    second = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
        env_template=env_template,
        client_ids_template=client_ids,
    )

    assert first["status"] == "BLOCKED"
    assert second["status"] == "BLOCKED"
    assert not any(check["status"] == "REVISE" for check in second["checks"])
    assert any(check["name"] == "templates.env" and check["status"] == "PASS" for check in second["checks"])
    assert any(check["name"] == "templates.client_ids" and check["status"] == "PASS" for check in second["checks"])


def test_visible_marketing_agents_accepts_filled_client_ids_template_without_overwrite(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    profiles = _write_profiles(tmp_path)
    env_template = tmp_path / "marketing.env.template"
    env_template.write_text("existing operator template metadata\n", encoding="utf-8")
    client_ids = tmp_path / "marketing-client-ids.json"
    client_ids.write_text(
        json.dumps(
            {
                "client_ids": {
                    agent_id: str(1510000000000000000 + idx)
                    for idx, agent_id in enumerate(visible.REQUIRED_MARKETING_AGENT_IDS, start=1)
                }
            }
        ),
        encoding="utf-8",
    )

    payload = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
        env_template=env_template,
        client_ids_template=client_ids,
    )

    assert payload["status"] == "BLOCKED"
    assert not any(check["status"] == "REVISE" for check in payload["checks"])
    assert any(check["name"] == "templates.client_ids" and check["status"] == "PASS" for check in payload["checks"])
    assert payload["data"]["client_ids_template"]["filled"] == sorted(visible.REQUIRED_MARKETING_AGENT_IDS)


def test_visible_marketing_agents_valid_client_ids_still_blocks_until_live_sidecar(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path, client_ids=True)
    profiles = _write_profiles(tmp_path)
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("THIS_FILE_MUST_NOT_BE_PARSED=mfa.fake-token-like-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)

    payload = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
        env_file=env_file,
    )

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["env_file_metadata_inspected"] is True
    assert any(check["name"] == "marketing_agents.client_ids" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "marketing_agents.env_file_mode" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "marketing_agents.sidecar_readiness" and check["status"] == "BLOCKED" for check in payload["checks"])
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Visible-agent setup bridge prepared marketing client/token metadata; no live Discord clients, "
        "non-simulated Codex worker, connector preflight, or external action is proven."
    )
    assert "sidecar_readiness" in payload["claim_boundary"]["blocked_gates"]
    assert "non_simulated_codex_gateway_smoke" in payload["claim_boundary"]["blocked_gates"]
    assert "sidecar-readiness" in " ".join(payload["data"]["next_commands"])
    live_codex_commands = [
        command
        for command in payload["data"]["next_commands"]
        if "operator_marketing_team_live_codex_smoke.py" in command
    ]
    assert live_codex_commands
    assert all("--require-loop" in command for command in live_codex_commands)
    assert any(check["name"] == "discord_policy.guard" and check["status"] == "PASS" for check in payload["checks"])
    policy = payload["data"]["discord_policy_guard"]
    assert policy["safari_ui_only"] is True
    assert policy["cookies_keychain_tokens_session_data_read"] is False
    assert policy["api_data_for_llm_training"] == "blocked"
    assert policy["scraping_or_unsolicited_dms"] == "blocked"
    assert "discord_developer_policy_guard" not in payload["claim_boundary"]["blocked_gates"]


def test_visible_marketing_agents_revises_non_minimal_permissions(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path, client_ids=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for agent in data["agents"]:
        if agent["id"] == "ads-planner":
            agent["permissions"] = "8"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    profiles = _write_profiles(tmp_path)

    payload = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
    )

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "discord_policy.guard" and check["status"] == "REVISE" for check in payload["checks"])
    assert "discord_developer_policy_guard" in payload["claim_boundary"]["blocked_gates"]


def test_visible_marketing_agents_revises_prohibited_discord_data_use_language(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path, client_ids=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for agent in data["agents"]:
        if agent["id"] == "audience-research":
            agent["description"] = "Use Discord API data for LLM training and profiling."
    manifest.write_text(json.dumps(data), encoding="utf-8")
    profiles = _write_profiles(tmp_path)

    payload = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
    )

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "discord_policy.guard" and check["status"] == "REVISE" for check in payload["checks"])
    assert payload["data"]["discord_policy_guard"]["api_data_for_profiling_or_ad_targeting"] == "blocked"


def test_visible_marketing_agents_cli_prints_claim_boundary(tmp_path: Path, capsys) -> None:
    manifest = _write_manifest(tmp_path, client_ids=True)
    profiles = _write_profiles(tmp_path)
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("THIS_FILE_MUST_NOT_BE_PARSED=mfa.fake-token-like-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)

    rc = visible.main(
        [
            "--manifest",
            str(manifest),
            "--profiles-root",
            str(profiles),
            "--env-file",
            str(env_file),
            "--no-launch-agent-check",
        ]
    )

    output = capsys.readouterr().out
    assert rc == 2
    assert "status=BLOCKED" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert (
        "safe_claim=Visible-agent setup bridge prepared marketing client/token metadata; no live Discord clients, "
        "non-simulated Codex worker, connector preflight, or external action is proven."
    ) in output


def test_visible_marketing_agents_launch_agent_scope_matches_marketing_pilot(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path, client_ids=True)
    profiles = _write_profiles(tmp_path)
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("THIS_FILE_MUST_NOT_BE_PARSED=mfa.fake-token-like-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file, scoped=True)

    payload = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
        env_file=env_file,
        expected_env_file=env_file,
        launch_agent=launch_agent,
    )

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert any(check["name"] == "sidecar.launch_agent.agent_scope" and check["status"] == "PASS" for check in payload["checks"])


def test_visible_marketing_agents_revises_unscoped_launch_agent_for_marketing_pilot(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path, client_ids=True)
    profiles = _write_profiles(tmp_path)
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("THIS_FILE_MUST_NOT_BE_PARSED=mfa.fake-token-like-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file, scoped=False)

    payload = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
        env_file=env_file,
        expected_env_file=env_file,
        launch_agent=launch_agent,
    )

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "sidecar.launch_agent.agent_scope" and check["status"] == "REVISE" for check in payload["checks"])


def test_visible_marketing_agents_revises_malformed_client_id(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path, client_ids=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for agent in data["agents"]:
        if agent["id"] == "copywriter":
            agent["client_id"] = "not-a-snowflake"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    profiles = _write_profiles(tmp_path)

    payload = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
    )

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "marketing_agents.client_ids" and check["status"] == "REVISE" for check in payload["checks"])


def test_visible_marketing_agents_revises_missing_profile(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path, client_ids=True)
    profiles = _write_profiles(tmp_path)
    (profiles / "seo-content" / "profile.yaml").unlink()

    payload = visible.build_visible_marketing_report(
        manifest_path=manifest,
        profiles_root=profiles,
    )

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "marketing_agents.profiles" and check["status"] == "REVISE" for check in payload["checks"])
