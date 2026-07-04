import json
import os
from pathlib import Path

from scripts import operator_marketing_visible_dispatch_smoke as dispatch_smoke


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
    agents = [_agent("architect", client_id="1510000000000000999")]
    for idx, agent_id in enumerate(dispatch_smoke.REQUIRED_MARKETING_AGENT_IDS, start=1):
        client_id = str(1510000000000000000 + idx) if client_ids else ""
        agents.append(_agent(agent_id, client_id=client_id))
    path = tmp_path / "members.json"
    path.write_text(json.dumps({"version": 1, "agents": agents}), encoding="utf-8")
    return path


def _write_profiles(tmp_path: Path) -> Path:
    root = tmp_path / "profiles"
    for agent_id in ("architect", *dispatch_smoke.REQUIRED_MARKETING_AGENT_IDS):
        profile = root / agent_id
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "profile.yaml").write_text(f"name: {agent_id}\n", encoding="utf-8")
    return root


def _write_hermes(tmp_path: Path) -> Path:
    path = tmp_path / "hermes"
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(path, 0o755)
    return path


def test_visible_dispatch_blocks_without_real_or_simulated_client_ids(tmp_path: Path) -> None:
    payload = dispatch_smoke.build_visible_dispatch_smoke(
        manifest_path=_write_manifest(tmp_path, client_ids=False),
        profiles_root=_write_profiles(tmp_path),
        hermes_executable=_write_hermes(tmp_path),
    )

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["discord_client_started"] is False
    assert payload["secret_policy"]["codex_called"] is False
    assert any(check["name"] == "visible_dispatch.client_ids" and check["status"] == "BLOCKED" for check in payload["checks"])
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "visible_agent_client_ids" in payload["claim_boundary"]["blocked_gates"]


def test_visible_dispatch_simulated_ids_prove_all_marketing_profile_handoffs(tmp_path: Path) -> None:
    payload = dispatch_smoke.build_visible_dispatch_smoke(
        manifest_path=_write_manifest(tmp_path, client_ids=False),
        profiles_root=_write_profiles(tmp_path),
        hermes_executable=_write_hermes(tmp_path),
        simulate_client_ids=True,
    )

    assert payload["status"] == "PASS"
    assert payload["data"]["simulated_client_ids"] is True
    assert len(payload["data"]["routes"]) == len(dispatch_smoke.REQUIRED_MARKETING_AGENT_IDS)
    assert set(payload["data"]["routes"]) == set(dispatch_smoke.REQUIRED_MARKETING_AGENT_IDS)
    assert all(shape[1:3] == ["-p", agent_id] for agent_id, shape in payload["data"]["dispatch_command_shapes"].items())
    assert any(check["name"] == "visible_dispatch.profile_handoffs" and check["status"] == "PASS" for check in payload["checks"])
    assert any(check["name"] == "visible_dispatch.runtime_disabled" and check["status"] == "PASS" for check in payload["checks"])
    assert payload["secret_policy"]["token_printed"] is False
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Visible-dispatch local smoke passed with synthetic/no-secret IDs; no real Discord clients, live agents, "
        "Codex worker, or external action is proven."
    )
    assert "sidecar_readiness" in payload["claim_boundary"]["blocked_gates"]
    assert "non_simulated_codex_gateway_smoke" in payload["claim_boundary"]["blocked_gates"]


def test_visible_dispatch_cli_prints_claim_boundary(tmp_path: Path, capsys) -> None:
    rc = dispatch_smoke.main(
        [
            "--manifest",
            str(_write_manifest(tmp_path, client_ids=False)),
            "--profiles-root",
            str(_write_profiles(tmp_path)),
            "--hermes-executable",
            str(_write_hermes(tmp_path)),
            "--simulate-client-ids",
        ]
    )

    output = capsys.readouterr().out
    assert rc == 0
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert (
        "safe_claim=Visible-dispatch local smoke passed with synthetic/no-secret IDs; no real Discord clients, "
        "live agents, Codex worker, or external action is proven."
    ) in output


def test_visible_dispatch_guards_fail_closed(tmp_path: Path) -> None:
    payload = dispatch_smoke.build_visible_dispatch_smoke(
        manifest_path=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        hermes_executable=_write_hermes(tmp_path),
    )

    assert payload["status"] == "PASS"
    guards = payload["data"]["guard_results"]
    assert guards["bot_author_guard"]["reason"] == "bot_author_guard"
    assert guards["gateway_author_guard"]["reason"] == "bot_author_guard"
    assert guards["ambiguous_mentions"]["reason"] == "ambiguous_visible_agent_mention"
    assert guards["empty_after_mention"]["reason"] == "empty_request_after_visible_agent_mention"
    assert guards["secret_hint"]["reason"] == "message_contains_secret_or_auth_path_hint"


def test_visible_dispatch_revises_missing_profile(tmp_path: Path) -> None:
    profiles = _write_profiles(tmp_path)
    (profiles / "copywriter" / "profile.yaml").unlink()

    payload = dispatch_smoke.build_visible_dispatch_smoke(
        manifest_path=_write_manifest(tmp_path, client_ids=True),
        profiles_root=profiles,
        hermes_executable=_write_hermes(tmp_path),
    )

    assert payload["status"] == "REVISE"
    assert any(check["name"] == "visible_dispatch.profiles" and check["status"] == "REVISE" for check in payload["checks"])
