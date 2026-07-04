import json
import os
from pathlib import Path

from scripts import operator_marketing_discord_token_env_readiness as token_ready


def _write_manifest(tmp_path: Path, *, two_agents: bool = True) -> Path:
    agents = [
        {
            "id": "architect",
            "display_name": "Hermes Architect",
            "description": "Architecture agent",
            "profile": "architect",
            "skills": ["plan"],
            "token_env": "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN",
            "client_id": "1517000000000000000",
            "permissions": "0",
        }
    ]
    if two_agents:
        agents.append(
            {
                "id": "builder",
                "display_name": "Hermes Builder",
                "description": "Builder agent",
                "profile": "builder",
                "skills": ["plan"],
                "token_env": "HERMES_DISCORD_AGENT_BUILDER_TOKEN",
                "client_id": "1517000000000000001",
                "permissions": "0",
            }
        )
    path = tmp_path / "members.json"
    path.write_text(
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
    return path


def _write_env(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def test_token_env_readiness_blocks_without_enable_live_and_does_not_read(tmp_path: Path, monkeypatch) -> None:
    manifest = _write_manifest(tmp_path)
    env_file = _write_env(
        tmp_path / "discord-agent-members.env",
        "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=secret-one\nHERMES_DISCORD_AGENT_BUILDER_TOKEN=secret-two\n",
    )

    def fail_if_read(path: Path) -> dict[str, str]:
        raise AssertionError(f"env file must not be read without --enable-live: {path}")

    monkeypatch.setattr(token_ready.members, "load_env_file", fail_if_read)

    payload = token_ready.build_token_env_readiness(
        manifest=manifest,
        env_file=env_file,
        expected_env_file=env_file,
        agent_ids=("architect", "builder"),
    )

    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["data"]["env_file_read"] is False
    assert any(check["name"] == "token_env.live_enabled" for check in payload["checks"])
    assert "secret-one" not in json.dumps(payload)


def test_token_env_readiness_revises_wrong_env_file_without_reading_it(tmp_path: Path, monkeypatch) -> None:
    manifest = _write_manifest(tmp_path)
    expected = _write_env(tmp_path / "discord-agent-members.env", "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=expected-secret\n")
    wrong = _write_env(tmp_path / "wrong.env", "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=wrong-secret\n")

    def fail_if_read(path: Path) -> dict[str, str]:
        raise AssertionError(f"wrong env file must not be read: {path}")

    monkeypatch.setattr(token_ready.members, "load_env_file", fail_if_read)

    payload = token_ready.build_token_env_readiness(
        manifest=manifest,
        env_file=wrong,
        expected_env_file=expected,
        agent_ids=("architect",),
        enable_live=True,
    )

    output = json.dumps(payload)
    assert payload["status"] == "REVISE"
    assert payload["secret_policy"]["env_files_read"] is False
    assert "wrong-secret" not in output
    assert any(check["name"] == "token_env.env_file" and check["status"] == "REVISE" for check in payload["checks"])


def test_token_env_readiness_passes_with_redacted_unique_tokens(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    env_file = _write_env(
        tmp_path / "discord-agent-members.env",
        "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=secret-one\nHERMES_DISCORD_AGENT_BUILDER_TOKEN=secret-two\n",
    )

    payload = token_ready.build_token_env_readiness(
        manifest=manifest,
        env_file=env_file,
        expected_env_file=env_file,
        agent_ids=("architect", "builder"),
        enable_live=True,
    )

    output = json.dumps(payload)
    assert payload["status"] == "PASS"
    assert payload["secret_policy"]["env_files_read"] is True
    assert payload["secret_policy"]["token_printed"] is False
    assert payload["data"]["present_token_env"] == [
        "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN",
        "HERMES_DISCORD_AGENT_BUILDER_TOKEN",
    ]
    assert payload["data"]["missing_token_env"] == []
    assert "secret-one" not in output
    assert "secret-two" not in output
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"


def test_token_env_readiness_blocks_missing_token_without_printing_values(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    env_file = _write_env(
        tmp_path / "discord-agent-members.env",
        "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=secret-one\n",
    )

    payload = token_ready.build_token_env_readiness(
        manifest=manifest,
        env_file=env_file,
        expected_env_file=env_file,
        agent_ids=("architect", "builder"),
        enable_live=True,
    )

    assert payload["status"] == "BLOCKED"
    assert payload["data"]["missing_token_env"] == ["HERMES_DISCORD_AGENT_BUILDER_TOKEN"]
    assert "secret-one" not in json.dumps(payload)
    assert any(check["name"] == "token_env.required_values" and check["status"] == "BLOCKED" for check in payload["checks"])


def test_token_env_readiness_revises_duplicate_token_values_redacted(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    env_file = _write_env(
        tmp_path / "discord-agent-members.env",
        "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=same-secret\nHERMES_DISCORD_AGENT_BUILDER_TOKEN=same-secret\n",
    )

    payload = token_ready.build_token_env_readiness(
        manifest=manifest,
        env_file=env_file,
        expected_env_file=env_file,
        agent_ids=("architect", "builder"),
        enable_live=True,
    )

    output = json.dumps(payload)
    assert payload["status"] == "REVISE"
    assert payload["data"]["duplicate_token_agent_ids"] == ["builder duplicates architect"]
    assert "same-secret" not in output
    assert any(check["name"] == "token_env.unique_values" for check in payload["checks"])


def test_token_env_readiness_writes_valid_redacted_report(tmp_path: Path) -> None:
    workbench = tmp_path / "HermesOperatorWorkbench"
    (workbench / "ops" / "reports").mkdir(parents=True)
    manifest = _write_manifest(tmp_path)
    env_file = _write_env(
        tmp_path / "discord-agent-members.env",
        "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=secret-one\nHERMES_DISCORD_AGENT_BUILDER_TOKEN=secret-two\n",
    )

    payload = token_ready.build_token_env_readiness(
        workbench=workbench,
        manifest=manifest,
        env_file=env_file,
        expected_env_file=env_file,
        agent_ids=("architect", "builder"),
        enable_live=True,
        write_report=True,
        date="2026-06-29",
    )

    assert payload["status"] == "PASS"
    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert "secret-one" not in text
    assert "secret-two" not in text
    assert "Token values were not printed" in text
    assert not payload.get("errors")
