import json
import os
from pathlib import Path

from scripts import operator_marketing_visible_pilot_drill as drill


def _agent(agent_id: str) -> dict:
    return {
        "id": agent_id,
        "display_name": f"Hermes {agent_id}",
        "description": f"{agent_id} pilot agent",
        "profile": agent_id,
        "skills": ["plan"],
        "token_env": f"HERMES_DISCORD_AGENT_{agent_id.upper().replace('-', '_')}_TOKEN",
        "client_id": "",
        "permissions": "0",
        "presence": agent_id,
        "enabled": True,
    }


def _write_manifest(tmp_path: Path) -> Path:
    agents = [_agent(agent_id) for agent_id in drill.REQUIRED_MARKETING_AGENT_IDS]
    path = tmp_path / "members.json"
    path.write_text(
        json.dumps({
            "version": 1,
            "guild_id": "1516381327212019722",
            "channel_ids": ["1516381329984327763"],
            "agents": agents,
        }),
        encoding="utf-8",
    )
    return path


def _write_profiles(tmp_path: Path) -> Path:
    root = tmp_path / "profiles"
    for agent_id in drill.REQUIRED_MARKETING_AGENT_IDS:
        profile = root / agent_id
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "profile.yaml").write_text(
            json.dumps({
                "agent": {
                    "id": agent_id,
                    "display_name": f"Hermes {agent_id}",
                    "profile": agent_id,
                    "token_env": f"HERMES_DISCORD_AGENT_{agent_id.upper().replace('-', '_')}_TOKEN",
                    "preferred_skills": ["plan"],
                    "routing": {"uses_codex_orchestrator_gateway": True},
                }
            }),
            encoding="utf-8",
        )
        skill = profile / "skills" / "plan"
        skill.mkdir(parents=True, exist_ok=True)
        (skill / "SKILL.md").write_text("---\nname: plan\n---\n\n# plan\n", encoding="utf-8")
    return root


def _write_hermes(tmp_path: Path) -> Path:
    path = tmp_path / "hermes"
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(path, 0o755)
    return path


def test_visible_pilot_drill_passes_with_synthetic_fixture(tmp_path: Path) -> None:
    payload = drill.build_visible_pilot_drill(
        manifest_path=_write_manifest(tmp_path),
        profiles_root=_write_profiles(tmp_path),
        hermes_executable=_write_hermes(tmp_path),
    )

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Synthetic visible-agent pilot drill passed with generated client IDs and no live Discord clients; "
        "no complete visible/live marketing team is proven."
    )
    assert payload["data"]["marketing_agent_count"] == 15
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["discord_client_started"] is False
    assert payload["secret_policy"]["discord_http_called"] is False
    assert payload["secret_policy"]["codex_called"] is False
    assert payload["data"]["dummy_token_leaked"] is False
    assert any(check["name"] == "pilot_drill.route_preflight" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "pilot_drill.visible_dispatch_smoke" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "pilot_drill.sidecar_fail_closed" and check["status"] == "PASS" for check in payload["checks"])
    assert payload["data"]["child_results"]["sidecar_readiness_without_env_file"]["status"] == "BLOCKED"
    assert payload["data"]["child_results"]["sidecar_readiness_without_env_file"]["secret_policy"]["env_files_read"] is False


def test_visible_pilot_drill_revises_missing_profile(tmp_path: Path) -> None:
    profiles = _write_profiles(tmp_path)
    (profiles / "copywriter" / "profile.yaml").unlink()

    payload = drill.build_visible_pilot_drill(
        manifest_path=_write_manifest(tmp_path),
        profiles_root=profiles,
        hermes_executable=_write_hermes(tmp_path),
    )

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert any(check["name"] == "pilot_drill.route_preflight" and check["status"] == "REVISE" for check in payload["checks"])


def test_visible_pilot_drill_scope_is_marketing_only(tmp_path: Path) -> None:
    payload = drill.build_visible_pilot_drill(
        manifest_path=_write_manifest(tmp_path),
        profiles_root=_write_profiles(tmp_path),
        hermes_executable=_write_hermes(tmp_path),
    )

    scope = payload["data"]["scope_agent_ids"]
    assert scope == list(drill.REQUIRED_MARKETING_AGENT_IDS)
    command_text = " ".join(payload["data"]["commands"]["launchd_preflight"])
    assert "--agent-id marketing-team" in command_text
    assert "architect" not in command_text


def test_visible_pilot_drill_cli_json(tmp_path: Path, capsys) -> None:
    rc = drill.main([
        "--manifest",
        str(_write_manifest(tmp_path)),
        "--profiles-root",
        str(_write_profiles(tmp_path)),
        "--hermes-executable",
        str(_write_hermes(tmp_path)),
        "--json",
    ])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"


def test_visible_pilot_drill_cli_prints_claim_boundary(tmp_path: Path, capsys) -> None:
    rc = drill.main([
        "--manifest",
        str(_write_manifest(tmp_path)),
        "--profiles-root",
        str(_write_profiles(tmp_path)),
        "--hermes-executable",
        str(_write_hermes(tmp_path)),
    ])

    assert rc == 0
    out = capsys.readouterr().out
    assert "status=PASS" in out
    assert "complete_agentic_marketing_team=BLOCKED" in out
    assert (
        "safe_claim=Synthetic visible-agent pilot drill passed with generated client IDs and no live Discord clients; "
        "no complete visible/live marketing team is proven."
    ) in out
