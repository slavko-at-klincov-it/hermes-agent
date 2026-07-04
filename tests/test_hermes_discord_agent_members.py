import asyncio
import json
import os
import plistlib
import sys
import types
from pathlib import Path

from scripts import hermes_discord_agent_members as members


def _write_manifest(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "members.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _base_manifest() -> dict:
    return {
        "version": 1,
        "guild_id": "1516381327212019722",
        "channel_ids": ["1516381329984327763"],
        "agents": [
            {
                "id": "architect",
                "display_name": "Hermes Architect",
                "description": "Architecture agent",
                "profile": "architect",
                "skills": ["use-multi-agents"],
                "token_env": "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN",
                "client_id": "1517000000000000000",
                "permissions": "0",
            }
        ],
    }


def _add_builder_agent(data: dict, *, client_id: str = "1517000000000000001") -> None:
    builder = dict(data["agents"][0])
    builder["id"] = "builder"
    builder["display_name"] = "Hermes Builder"
    builder["profile"] = "builder"
    builder["skills"] = ["test-driven-development"]
    builder["token_env"] = "HERMES_DISCORD_AGENT_BUILDER_TOKEN"
    builder["client_id"] = client_id
    data["agents"].append(builder)


def _write_profile_contract(profiles_root: Path, agent: dict) -> None:
    profile_dir = profiles_root / agent["profile"]
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "profile.yaml").write_text(
        json.dumps({
            "description": agent.get("description", ""),
            "agent": {
                "id": agent["id"],
                "display_name": agent["display_name"],
                "profile": agent["profile"],
                "token_env": agent["token_env"],
                "preferred_skills": agent["skills"],
                "routing": {
                    "status": "presence_only_until_routing_slice",
                    "accepts_mentions": False,
                    "uses_codex_orchestrator_gateway": True,
                },
            },
        }),
        encoding="utf-8",
    )
    for skill in agent["skills"]:
        skill_dir = profile_dir / "skills" / skill
        skill_dir.mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {skill}\ndescription: Test skill\n---\n\n# {skill}\n",
            encoding="utf-8",
        )


def test_preflight_passes_with_client_id_and_token_env(tmp_path, capsys, monkeypatch):
    manifest = _write_manifest(tmp_path, _base_manifest())
    monkeypatch.setenv("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN", "fake-token-value")

    rc = members.main([
        "preflight",
        "--manifest",
        str(manifest),
        "--require-client-ids",
        "--require-tokens",
        "--json",
    ])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["secret_policy"]["token_printed"] is False
    assert "fake-token-value" not in json.dumps(payload)
    assert payload["data"]["invite_urls"]["architect"].startswith("https://discord.com/oauth2/authorize?")


def test_preflight_revises_duplicate_token_values(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    duplicate = dict(data["agents"][0])
    duplicate["id"] = "builder"
    duplicate["display_name"] = "Hermes Builder"
    duplicate["profile"] = "builder"
    duplicate["token_env"] = "HERMES_DISCORD_AGENT_BUILDER_TOKEN"
    duplicate["client_id"] = "1517000000000000001"
    data["agents"].append(duplicate)
    manifest = _write_manifest(tmp_path, data)
    monkeypatch.setenv("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN", "same-token-value")
    monkeypatch.setenv("HERMES_DISCORD_AGENT_BUILDER_TOKEN", "same-token-value")

    rc = members.main([
        "preflight",
        "--manifest",
        str(manifest),
        "--require-client-ids",
        "--require-tokens",
        "--json",
    ])

    assert rc == 2
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload["status"] == "REVISE"
    assert "same-token-value" not in output
    assert any(check["message"] == "Visible agent members must not share the same bot token value" for check in payload["checks"])


def test_preflight_blocks_missing_client_ids_when_required(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)

    rc = members.main(["preflight", "--manifest", str(manifest), "--require-client-ids", "--json"])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "agent.architect.client_id" for check in payload["checks"])


def test_preflight_agent_id_scope_does_not_require_unselected_agent(tmp_path, capsys):
    data = _base_manifest()
    _add_builder_agent(data, client_id="")
    manifest = _write_manifest(tmp_path, data)

    rc = members.main([
        "preflight",
        "--manifest",
        str(manifest),
        "--agent-id",
        "architect",
        "--require-client-ids",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["status"] == "PASS"
    assert payload["data"]["selected_agent_ids"] == ["architect"]
    assert not any(check["name"].startswith("agent.builder.") for check in payload["checks"])


def test_manifest_rejects_inline_token_values(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["token"] = "mfa.AAAAAAAAAAAAAAAAAAAAAAAA"
    manifest = _write_manifest(tmp_path, data)

    rc = members.main(["preflight", "--manifest", str(manifest), "--json"])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert payload["data"]["token_like_manifest_paths"] == ["$.agents[0].token"]


def test_manifest_rejects_shared_gateway_token_env(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["token_env"] = "DISCORD_BOT_TOKEN"
    manifest = _write_manifest(tmp_path, data)

    rc = members.main(["preflight", "--manifest", str(manifest), "--json"])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert any(check["name"] == "agent.architect.token_env" for check in payload["checks"])


def test_manifest_rejects_token_value_in_token_env_without_printing_it(tmp_path, capsys):
    token_value = "mfa.AAAAAAAAAAAAAAAAAAAAAAAA"
    data = _base_manifest()
    data["agents"][0]["token_env"] = token_value
    manifest = _write_manifest(tmp_path, data)

    rc = members.main(["provision-template", "--manifest", str(manifest), "--json"])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "REVISE"
    assert token_value not in output
    assert payload["data"]["agents"][0]["token_env"] == "<invalid-token-env>"
    assert any(check["name"] == "agent.architect.token_env" for check in payload["checks"])


def test_manifest_rejects_duplicate_client_ids(tmp_path, capsys):
    data = _base_manifest()
    duplicate = dict(data["agents"][0])
    duplicate["id"] = "builder"
    duplicate["display_name"] = "Hermes Builder"
    duplicate["profile"] = "builder"
    duplicate["token_env"] = "HERMES_DISCORD_AGENT_BUILDER_TOKEN"
    data["agents"].append(duplicate)
    manifest = _write_manifest(tmp_path, data)

    rc = members.main(["preflight", "--manifest", str(manifest), "--require-client-ids", "--json"])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert any(check["name"] == "agent.builder.client_id" for check in payload["checks"])


def test_live_check_revises_duplicate_authenticated_bot_user(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    duplicate = dict(data["agents"][0])
    duplicate["id"] = "builder"
    duplicate["display_name"] = "Hermes Builder"
    duplicate["profile"] = "builder"
    duplicate["token_env"] = "HERMES_DISCORD_AGENT_BUILDER_TOKEN"
    duplicate["client_id"] = "1517000000000000001"
    data["agents"].append(duplicate)
    manifest = _write_manifest(tmp_path, data)
    monkeypatch.setenv("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN", "token-a")
    monkeypatch.setenv("HERMES_DISCORD_AGENT_BUILDER_TOKEN", "token-b")

    def fake_http_json(url: str, token: str, *, timeout: float = 10.0):
        if url.endswith("/users/@me"):
            return 200, {"id": "1517000000000000000", "username": f"bot-{token}"}
        return 200, {}

    monkeypatch.setattr(members, "http_json", fake_http_json)

    rc = members.main(["live-check", "--manifest", str(manifest), "--json"])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert any(check["name"] == "live.builder.identity_unique" for check in payload["checks"])
    assert any(check["name"] == "live.builder.identity_matches_client_id" for check in payload["checks"])


def test_invite_url_uses_bot_and_app_command_scopes():
    agent = members.AgentMember(
        id="reviewer",
        display_name="Hermes Reviewer",
        description="",
        profile="reviewer",
        skills=(),
        token_env="HERMES_DISCORD_AGENT_REVIEWER_TOKEN",
        client_id="1517000000000000001",
        permissions="0",
    )

    url = members.invite_url(agent)

    assert "client_id=1517000000000000001" in url
    assert "scope=bot+applications.commands" in url
    assert "permissions=0" in url


def test_provision_template_writes_no_secret_templates(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_template = tmp_path / "discord-agent-members.env.template"
    client_ids_template = tmp_path / "client-ids.json"

    rc = members.main([
        "provision-template",
        "--manifest",
        str(manifest),
        "--write-env-template",
        str(env_template),
        "--write-client-ids-template",
        str(client_ids_template),
        "--json",
    ])

    assert rc == 0
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload["status"] == "PASS"
    assert payload["secret_policy"]["token_printed"] is False
    assert "fake-token-value" not in output
    assert env_template.exists()
    assert client_ids_template.exists()
    assert (env_template.stat().st_mode & 0o777) == 0o600
    assert "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=" in env_template.read_text(encoding="utf-8")
    assert json.loads(client_ids_template.read_text(encoding="utf-8"))["client_ids"]["architect"] == "1517000000000000000"


def test_provision_template_refuses_overwrite_without_flag(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_template = tmp_path / "discord-agent-members.env.template"
    env_template.write_text("existing\n", encoding="utf-8")

    rc = members.main([
        "provision-template",
        "--manifest",
        str(manifest),
        "--write-env-template",
        str(env_template),
        "--json",
    ])

    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert "already exists" in payload["checks"][0]["message"]


def test_provision_template_refuses_real_secret_target_write(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    secret_target = tmp_path / "secrets" / "hermes" / ".env"

    rc = members.main([
        "provision-template",
        "--manifest",
        str(manifest),
        "--write-env-template",
        str(secret_target),
        "--overwrite",
        "--json",
    ])

    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert "refusing to write protected" in payload["checks"][0]["message"]
    assert not secret_target.exists()


def test_apply_client_ids_dry_run_does_not_change_manifest(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    client_ids = tmp_path / "client-ids.json"
    client_ids.write_text(json.dumps({"client_ids": {"architect": "1517000000000000000"}}), encoding="utf-8")

    rc = members.main([
        "apply-client-ids",
        "--manifest",
        str(manifest),
        "--client-ids-file",
        str(client_ids),
        "--dry-run",
        "--json",
    ])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["data"]["changed_agent_ids"] == ["architect"]
    assert json.loads(manifest.read_text(encoding="utf-8"))["agents"][0]["client_id"] == ""


def test_apply_client_ids_updates_manifest(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    client_ids = tmp_path / "client-ids.json"
    client_ids.write_text(json.dumps({"architect": "1517000000000000000"}), encoding="utf-8")

    rc = members.main([
        "apply-client-ids",
        "--manifest",
        str(manifest),
        "--client-ids-file",
        str(client_ids),
        "--json",
    ])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["data"]["changed_agent_ids"] == ["architect"]
    assert json.loads(manifest.read_text(encoding="utf-8"))["agents"][0]["client_id"] == "1517000000000000000"


def test_apply_client_ids_refuses_symlink_manifest_write(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    target = _write_manifest(tmp_path, data)
    manifest_link = tmp_path / "manifest-link.json"
    manifest_link.symlink_to(target)
    client_ids = tmp_path / "client-ids.json"
    client_ids.write_text(json.dumps({"architect": "1517000000000000000"}), encoding="utf-8")

    rc = members.main([
        "apply-client-ids",
        "--manifest",
        str(manifest_link),
        "--client-ids-file",
        str(client_ids),
        "--json",
    ])

    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert "refusing to write symlink" in payload["checks"][0]["message"]
    assert json.loads(target.read_text(encoding="utf-8"))["agents"][0]["client_id"] == ""


def test_apply_client_ids_revises_duplicate_ids(tmp_path, capsys):
    data = _base_manifest()
    duplicate = dict(data["agents"][0])
    duplicate["id"] = "builder"
    duplicate["display_name"] = "Hermes Builder"
    duplicate["profile"] = "builder"
    duplicate["token_env"] = "HERMES_DISCORD_AGENT_BUILDER_TOKEN"
    data["agents"].append(duplicate)
    manifest = _write_manifest(tmp_path, data)
    client_ids = tmp_path / "client-ids.json"
    client_ids.write_text(
        json.dumps({"client_ids": {"architect": "1517000000000000000", "builder": "1517000000000000000"}}),
        encoding="utf-8",
    )

    rc = members.main([
        "apply-client-ids",
        "--manifest",
        str(manifest),
        "--client-ids-file",
        str(client_ids),
        "--json",
    ])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert any(check["name"] == "client_ids.builder" for check in payload["checks"])


def test_apply_client_ids_can_repair_existing_duplicate_manifest_ids(tmp_path, capsys):
    data = _base_manifest()
    duplicate = dict(data["agents"][0])
    duplicate["id"] = "builder"
    duplicate["display_name"] = "Hermes Builder"
    duplicate["profile"] = "builder"
    duplicate["token_env"] = "HERMES_DISCORD_AGENT_BUILDER_TOKEN"
    data["agents"].append(duplicate)
    manifest = _write_manifest(tmp_path, data)
    client_ids = tmp_path / "client-ids.json"
    client_ids.write_text(
        json.dumps({"client_ids": {"architect": "1517000000000000000", "builder": "1517000000000000001"}}),
        encoding="utf-8",
    )

    rc = members.main([
        "apply-client-ids",
        "--manifest",
        str(manifest),
        "--client-ids-file",
        str(client_ids),
        "--json",
    ])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    updated = {agent["id"]: agent["client_id"] for agent in json.loads(manifest.read_text(encoding="utf-8"))["agents"]}
    assert updated == {"architect": "1517000000000000000", "builder": "1517000000000000001"}


def test_apply_client_ids_rejects_token_values(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    client_ids = tmp_path / "client-ids.json"
    client_ids.write_text(
        json.dumps({"client_ids": {"architect": "1517000000000000000"}, "token": "mfa.AAAAAAAAAAAAAAAAAAAAAAAA"}),
        encoding="utf-8",
    )

    rc = members.main([
        "apply-client-ids",
        "--manifest",
        str(manifest),
        "--client-ids-file",
        str(client_ids),
        "--json",
    ])

    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert "appears to contain token" in payload["checks"][0]["message"]


def test_apply_client_ids_rejects_token_env_token_value(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    token_value = "mfa.AAAAAAAAAAAAAAAAAAAAAAAA"
    client_ids = tmp_path / "client-ids.json"
    client_ids.write_text(
        json.dumps({"client_ids": {"architect": "1517000000000000000"}, "token_env": token_value}),
        encoding="utf-8",
    )

    rc = members.main([
        "apply-client-ids",
        "--manifest",
        str(manifest),
        "--client-ids-file",
        str(client_ids),
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 1
    assert payload["status"] == "REVISE"
    assert token_value not in output
    assert "$.token_env" in payload["checks"][0]["message"]


def test_apply_client_ids_rejects_malformed_client_ids_shape(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    client_ids = tmp_path / "client-ids.json"
    client_ids.write_text(json.dumps({"client_ids": []}), encoding="utf-8")

    rc = members.main([
        "apply-client-ids",
        "--manifest",
        str(manifest),
        "--client-ids-file",
        str(client_ids),
        "--json",
    ])

    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert "client_ids must be an object" in payload["checks"][0]["message"]


def test_apply_client_ids_blocks_empty_partial_updates(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    client_ids = tmp_path / "client-ids.json"
    client_ids.write_text(json.dumps({"client_ids": {"architect": ""}}), encoding="utf-8")

    rc = members.main([
        "apply-client-ids",
        "--manifest",
        str(manifest),
        "--client-ids-file",
        str(client_ids),
        "--allow-partial",
        "--json",
    ])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "client_ids.empty" for check in payload["checks"])


def test_apply_client_ids_blocks_missing_file_argument(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())

    rc = members.main(["apply-client-ids", "--manifest", str(manifest), "--json"])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "client_ids.file" for check in payload["checks"])


def test_route_decision_routes_visible_agent_mention_only():
    routes = {
        "1517000000000000000": members.AgentRoute(
            agent_id="architect",
            display_name="Hermes Architect",
            profile="architect",
            skills=("use-multi-agents",),
            bot_user_id="1517000000000000000",
        )
    }

    decision = members.route_discord_agent_event(
        members.DiscordRouteEvent(
            author_id="1517999999999999999",
            content="<@1517000000000000000> mach Architektur",
        ),
        routes,
        protected_author_ids=set(routes),
    )

    assert decision.status == "route_profile"
    assert decision.agent_id == "architect"
    assert decision.profile == "architect"
    assert decision.skills == ("use-multi-agents",)


def test_route_decision_ignores_visible_agent_bot_authors():
    routes = {
        "1517000000000000000": members.AgentRoute(
            agent_id="architect",
            display_name="Hermes Architect",
            profile="architect",
            skills=("use-multi-agents",),
            bot_user_id="1517000000000000000",
        ),
        "1517000000000000001": members.AgentRoute(
            agent_id="builder",
            display_name="Hermes Builder",
            profile="builder",
            skills=("test-driven-development",),
            bot_user_id="1517000000000000001",
        ),
    }

    decision = members.route_discord_agent_event(
        members.DiscordRouteEvent(
            author_id="1517000000000000000",
            content="<@1517000000000000001> loop",
        ),
        routes,
        protected_author_ids=set(routes),
    )

    assert decision.status == "ignore"
    assert decision.reason == "bot_author_guard"


def test_route_decision_holds_multi_agent_mentions():
    routes = {
        "1517000000000000000": members.AgentRoute(
            agent_id="architect",
            display_name="Hermes Architect",
            profile="architect",
            skills=("use-multi-agents",),
            bot_user_id="1517000000000000000",
        ),
        "1517000000000000001": members.AgentRoute(
            agent_id="builder",
            display_name="Hermes Builder",
            profile="builder",
            skills=("test-driven-development",),
            bot_user_id="1517000000000000001",
        ),
    }

    decision = members.route_discord_agent_event(
        members.DiscordRouteEvent(
            author_id="1517999999999999999",
            content="<@1517000000000000000> <@!1517000000000000001> wer soll arbeiten?",
        ),
        routes,
        protected_author_ids=set(routes),
    )

    assert decision.status == "hold"
    assert decision.reason == "ambiguous_visible_agent_mention"


def test_route_preflight_passes_profile_contract_and_synthetic_guards(tmp_path, capsys):
    data = _base_manifest()
    _add_builder_agent(data)
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    for agent in data["agents"]:
        _write_profile_contract(profiles_root, agent)

    rc = members.main([
        "route-preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--gateway-bot-user-id",
        "1517999999999999998",
        "--json",
    ])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["secret_policy"]["token_printed"] is False
    assert payload["data"]["routing"]["runtime_dispatch_enabled"] is False
    assert payload["data"]["routing"]["routes"]["1517000000000000000"]["profile"] == "architect"
    check_names = {check["name"] for check in payload["checks"]}
    assert "routing.synthetic.cross_talk" in check_names
    assert "routing.synthetic.bot_loop" in check_names
    assert "routing.synthetic.ambiguous" in check_names
    assert "routing.synthetic.gateway_loop" in check_names


def test_route_preflight_agent_id_scope_builds_only_selected_route(tmp_path, capsys):
    data = _base_manifest()
    _add_builder_agent(data, client_id="")
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])

    rc = members.main([
        "route-preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--agent-id",
        "architect",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["status"] == "PASS"
    assert payload["data"]["selected_agent_ids"] == ["architect"]
    assert list(payload["data"]["routing"]["routes"]) == ["1517000000000000000"]
    assert not any(check["name"].startswith("routing.builder.") for check in payload["checks"])


def test_route_preflight_ignores_process_token_values(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    token_value = "mfa.AAAAAAAAAAAAAAAAAAAAAAAA"
    monkeypatch.setenv("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN", token_value)

    rc = members.main([
        "route-preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 0
    assert payload["status"] == "PASS"
    assert token_value not in output
    assert payload["data"]["agents"][0]["token_env_present"] is False
    assert not any("present in process environment" in check["message"] for check in payload["checks"])


def test_route_preflight_blocks_missing_client_ids(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)

    rc = members.main(["route-preflight", "--manifest", str(manifest), "--profiles-root", str(tmp_path / "profiles"), "--json"])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "routing.architect.client_id" for check in payload["checks"])
    assert any(check["name"] == "routing.table" for check in payload["checks"])


def test_route_preflight_blocks_agents_without_skills(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["skills"] = []
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])

    rc = members.main([
        "route-preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "routing.architect.skills" for check in payload["checks"])


def test_route_preflight_revises_env_file_without_reading_it(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")

    def fail_if_read(path):
        raise AssertionError(f"route-preflight must not read env files: {path}")

    monkeypatch.setattr(members, "load_env_file", fail_if_read)

    rc = members.main([
        "route-preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--env-file",
        str(env_file),
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "REVISE"
    assert payload["secret_policy"]["env_files_read"] is False
    assert "fake-token-value" not in output
    assert any(check["name"] == "routing.env_file" for check in payload["checks"])


def test_route_preflight_revises_stale_profile_contract(tmp_path, capsys):
    data = _base_manifest()
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    stale = dict(data["agents"][0])
    stale["skills"] = ["wrong-skill"]
    _write_profile_contract(profiles_root, stale)

    rc = members.main([
        "route-preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--json",
    ])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert any(check["name"] == "routing.architect.contract.skills" for check in payload["checks"])
    assert any(check["name"] == "routing.architect.installed_skills" for check in payload["checks"])


def test_fallback_preflight_passes_without_client_ids(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])

    rc = members.main([
        "fallback-preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["status"] == "PASS"
    assert payload["data"]["fallback"]["client_ids_required"] is False
    assert payload["data"]["fallback"]["right_sidebar_member"] is False
    assert "architect" in payload["data"]["fallback"]["aliases_by_agent"]["architect"]
    assert not payload["next_actions"]


def test_fallback_preflight_revises_duplicate_aliases(tmp_path, capsys):
    data = _base_manifest()
    _add_builder_agent(data)
    data["agents"][0]["client_id"] = ""
    data["agents"][1]["client_id"] = ""
    data["agents"][1]["presence"] = "architect"
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    for agent in data["agents"]:
        _write_profile_contract(profiles_root, agent)

    rc = members.main([
        "fallback-preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "REVISE"
    assert any(check["name"] == "fallback.aliases.unique" for check in payload["checks"])


def test_fallback_plan_builds_profile_oneshot_without_client_ids_or_execution(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    hermes_executable = tmp_path / "hermes"
    hermes_executable.write_text("#!/bin/sh\n", encoding="utf-8")
    os.chmod(hermes_executable, 0o755)

    def fail_subprocess_run(*_args, **_kwargs):
        raise AssertionError("fallback-plan must not execute subprocesses")

    async def fail_online_sidecar(*_args, **_kwargs):
        raise AssertionError("fallback-plan must not start the online sidecar")

    def fail_asyncio_run(*_args, **_kwargs):
        raise AssertionError("fallback-plan must not start an event loop")

    monkeypatch.setattr(members.subprocess, "run", fail_subprocess_run)
    monkeypatch.setattr(members, "run_online_sidecar", fail_online_sidecar)
    monkeypatch.setattr(members.asyncio, "run", fail_asyncio_run)

    rc = members.main([
        "fallback-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--gateway-bot-user-id",
        "1517999999999999998",
        "--hermes-executable",
        str(hermes_executable),
        "--message",
        "/agent architect bitte pruefe die Architektur",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 0
    assert payload["status"] == "PASS"
    plan = payload["data"]["fallback_plan"]
    assert plan["status"] == "fallback_profile_oneshot"
    assert plan["profile"] == "architect"
    assert plan["alias"] == "architect"
    assert plan["command_shape"] == [str(hermes_executable), "-p", "architect", "-z", "<profile-routed-prompt>"]
    assert plan["discord_native_fallback"] is True
    assert plan["right_sidebar_member"] is False
    assert plan["client_ids_required"] is False
    assert plan["runtime_dispatch_enabled"] is False
    assert "Hermes Discord-native fallback specialist dispatch" in plan["prompt_preview"]
    assert "/Users/slavkoklincov/Code/HermesOperatorWorkbench" in plan["prompt_preview"]
    assert payload["secret_policy"]["env_files_read"] is False
    assert "fake-token-value" not in output


def test_fallback_plan_accepts_display_name_colon_alias(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    hermes_executable = tmp_path / "hermes"
    hermes_executable.write_text("#!/bin/sh\n", encoding="utf-8")
    os.chmod(hermes_executable, 0o755)

    rc = members.main([
        "fallback-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--gateway-bot-user-id",
        "1517999999999999998",
        "--hermes-executable",
        str(hermes_executable),
        "--message",
        "Hermes Architect: bitte pruefe die Architektur",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["status"] == "PASS"
    assert payload["data"]["fallback_plan"]["alias"] == "hermes-architect"
    assert payload["data"]["fallback_plan"]["profile"] == "architect"


def test_fallback_plan_holds_unknown_alias(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])

    rc = members.main([
        "fallback-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--gateway-bot-user-id",
        "1517999999999999998",
        "--message",
        "/agent unknown bitte pruefen",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert payload["data"]["fallback_plan"]["reason"] == "unknown_fallback_agent_alias"


def test_fallback_plan_revises_env_file_without_reading_it(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")

    def fail_if_read(path):
        raise AssertionError(f"fallback-plan must not read env files: {path}")

    monkeypatch.setattr(members, "load_env_file", fail_if_read)

    rc = members.main([
        "fallback-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--gateway-bot-user-id",
        "1517999999999999998",
        "--env-file",
        str(env_file),
        "--message",
        "/agent architect bitte pruefen",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "REVISE"
    assert payload["secret_policy"]["env_files_read"] is False
    assert "fake-token-value" not in output
    assert any(check["name"] == "routing.env_file" for check in payload["checks"])


def test_fallback_preflight_revises_env_file_without_reading_it(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")

    def fail_if_read(path):
        raise AssertionError(f"fallback-preflight must not read env files: {path}")

    monkeypatch.setattr(members, "load_env_file", fail_if_read)

    rc = members.main([
        "fallback-preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--env-file",
        str(env_file),
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "REVISE"
    assert payload["secret_policy"]["env_files_read"] is False
    assert "fake-token-value" not in output
    assert any(check["name"] == "routing.env_file" for check in payload["checks"])


def test_fallback_plan_holds_secret_like_message_without_printing_it(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    token_value = "mfa.AAAAAAAAAAAAAAAAAAAAAAAA"

    rc = members.main([
        "fallback-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--gateway-bot-user-id",
        "1517999999999999998",
        "--message",
        f"/agent architect nutze token {token_value}",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert token_value not in output
    assert payload["data"]["fallback_plan"]["reason"] == "message_contains_secret_or_auth_path_hint"


def test_fallback_plan_holds_common_secret_assignments_and_ssh_paths(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    secret_value = "plain-text-secret-value"

    rc = members.main([
        "fallback-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--gateway-bot-user-id",
        "1517999999999999998",
        "--message",
        f"/agent architect nutze OPENAI_API_KEY={secret_value} und ~/.ssh/id_rsa",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert secret_value not in output
    assert "id_rsa" not in payload["data"]["fallback_plan"]["message_preview"]
    assert payload["data"]["fallback_plan"]["reason"] == "message_contains_secret_or_auth_path_hint"


def test_fallback_plan_requires_gateway_bot_user_id(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])

    rc = members.main([
        "fallback-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--message",
        "/agent architect bitte pruefen",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "fallback.gateway_bot_user_id" for check in payload["checks"])


def test_fallback_plan_ignores_gateway_bot_authors(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])

    rc = members.main([
        "fallback-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--gateway-bot-user-id",
        "1517999999999999998",
        "--author-id",
        "1517999999999999998",
        "--message",
        "/agent architect loop",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert payload["data"]["fallback_plan"]["reason"] == "bot_author_guard"


def test_dispatch_plan_builds_profile_oneshot_handoff_without_printing_prompt_secret(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    _add_builder_agent(data)
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    for agent in data["agents"]:
        _write_profile_contract(profiles_root, agent)
    hermes_executable = tmp_path / "hermes"
    hermes_executable.write_text("#!/bin/sh\n", encoding="utf-8")
    os.chmod(hermes_executable, 0o755)

    def fail_subprocess_run(*_args, **_kwargs):
        raise AssertionError("dispatch-plan must not execute subprocesses")

    async def fail_online_sidecar(*_args, **_kwargs):
        raise AssertionError("dispatch-plan must not start the online sidecar")

    def fail_asyncio_run(*_args, **_kwargs):
        raise AssertionError("dispatch-plan must not start an event loop")

    monkeypatch.setattr(members.subprocess, "run", fail_subprocess_run)
    monkeypatch.setattr(members, "run_online_sidecar", fail_online_sidecar)
    monkeypatch.setattr(members.asyncio, "run", fail_asyncio_run)

    rc = members.main([
        "dispatch-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--hermes-executable",
        str(hermes_executable),
        "--message",
        "<@1517000000000000000> bitte pruefe die Architektur",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 0
    assert payload["status"] == "PASS"
    plan = payload["data"]["dispatch_plan"]
    assert plan["status"] == "dispatch_profile_oneshot"
    assert plan["profile"] == "architect"
    assert plan["command_shape"] == [str(hermes_executable), "-p", "architect", "-z", "<profile-routed-prompt>"]
    assert "<@1517000000000000000>" not in plan["message_preview"]
    assert "Hermes visible Discord specialist dispatch" in plan["prompt_preview"]
    assert payload["secret_policy"]["env_files_read"] is False
    assert plan["runtime_dispatch_enabled"] is False


def test_dispatch_plan_holds_ambiguous_visible_agent_mentions(tmp_path, capsys):
    data = _base_manifest()
    _add_builder_agent(data)
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    for agent in data["agents"]:
        _write_profile_contract(profiles_root, agent)
    hermes_executable = tmp_path / "hermes"
    hermes_executable.write_text("#!/bin/sh\n", encoding="utf-8")
    os.chmod(hermes_executable, 0o755)

    rc = members.main([
        "dispatch-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--hermes-executable",
        str(hermes_executable),
        "--message",
        "<@1517000000000000000> <@1517000000000000001> bitte arbeiten",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert payload["data"]["dispatch_plan"]["reason"] == "ambiguous_visible_agent_mention"


def test_dispatch_plan_ignores_visible_agent_bot_authors(tmp_path, capsys):
    data = _base_manifest()
    _add_builder_agent(data)
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    for agent in data["agents"]:
        _write_profile_contract(profiles_root, agent)
    hermes_executable = tmp_path / "hermes"
    hermes_executable.write_text("#!/bin/sh\n", encoding="utf-8")
    os.chmod(hermes_executable, 0o755)

    rc = members.main([
        "dispatch-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--hermes-executable",
        str(hermes_executable),
        "--author-id",
        "1517000000000000001",
        "--message",
        "<@1517000000000000000> loop",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert payload["data"]["dispatch_plan"]["reason"] == "bot_author_guard"


def test_dispatch_plan_holds_secret_like_message_without_printing_it(tmp_path, capsys):
    data = _base_manifest()
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    hermes_executable = tmp_path / "hermes"
    hermes_executable.write_text("#!/bin/sh\n", encoding="utf-8")
    os.chmod(hermes_executable, 0o755)
    token_value = "mfa.AAAAAAAAAAAAAAAAAAAAAAAA"

    rc = members.main([
        "dispatch-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--hermes-executable",
        str(hermes_executable),
        "--message",
        f"<@1517000000000000000> nutze token {token_value}",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert token_value not in output
    assert payload["data"]["dispatch_plan"]["reason"] == "message_contains_secret_or_auth_path_hint"


def test_dispatch_plan_revises_env_file_without_reading_it(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    manifest = _write_manifest(tmp_path, data)
    profiles_root = tmp_path / "profiles"
    _write_profile_contract(profiles_root, data["agents"][0])
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")

    def fail_if_read(path):
        raise AssertionError(f"dispatch-plan must not read env files: {path}")

    monkeypatch.setattr(members, "load_env_file", fail_if_read)

    rc = members.main([
        "dispatch-plan",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--env-file",
        str(env_file),
        "--message",
        "<@1517000000000000000> bitte pruefen",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "REVISE"
    assert payload["secret_policy"]["env_files_read"] is False
    assert "fake-token-value" not in output
    assert any(check["name"] == "routing.env_file" for check in payload["checks"])


def test_refuses_protected_env_file(tmp_path, capsys):
    env_file = tmp_path / ".hermes" / ".env"
    env_file.parent.mkdir()
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake\n", encoding="utf-8")
    manifest = _write_manifest(tmp_path, _base_manifest())

    rc = members.main(["preflight", "--manifest", str(manifest), "--env-file", str(env_file), "--json"])

    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert "refusing to read protected" in payload["checks"][0]["message"]


def test_refuses_real_secret_target_env_file(tmp_path, capsys):
    env_file = tmp_path / "secrets" / "hermes" / ".env"
    env_file.parent.mkdir(parents=True)
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake\n", encoding="utf-8")
    manifest = _write_manifest(tmp_path, _base_manifest())

    rc = members.main(["preflight", "--manifest", str(manifest), "--env-file", str(env_file), "--json"])

    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert "refusing to read protected" in payload["checks"][0]["message"]


def test_refuses_symlink_env_file_to_protected_path(tmp_path, capsys):
    protected = tmp_path / ".hermes" / ".env"
    protected.parent.mkdir()
    protected.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake\n", encoding="utf-8")
    env_file = tmp_path / "discord-agent-members.env"
    env_file.symlink_to(protected)
    manifest = _write_manifest(tmp_path, _base_manifest())

    rc = members.main(["preflight", "--manifest", str(manifest), "--env-file", str(env_file), "--json"])

    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert "refusing to read protected" in payload["checks"][0]["message"]


def _write_launch_agent(
    tmp_path: Path,
    *,
    manifest: Path,
    env_file: Path,
    command: str = "online",
    extra_args: list[str] | None = None,
    extra_env: dict[str, str] | None = None,
) -> Path:
    plist = {
        "Label": "ai.hermes.discord-agent-members",
        "EnvironmentVariables": extra_env or {},
        "ProgramArguments": [
            sys.executable,
            str(Path(members.__file__).resolve()),
            command,
            "--manifest",
            str(manifest),
            "--env-file",
            str(env_file),
        ] + (extra_args or []),
        "WorkingDirectory": str(members.PROJECT_HOME),
        "KeepAlive": True,
        "RunAtLoad": True,
        "StandardOutPath": str(tmp_path / "discord-agent-members.log"),
        "StandardErrorPath": str(tmp_path / "discord-agent-members.error.log"),
    }
    path = tmp_path / "ai.hermes.discord-agent-members.plist"
    with path.open("wb") as fh:
        plistlib.dump(plist, fh)
    return path


def test_launchd_preflight_passes_without_reading_env_file(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)

    rc = members.main([
        "launchd-preflight",
        "--manifest",
        str(manifest),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    assert rc == 0
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload["status"] == "PASS"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["env_file_metadata_inspected"] is True
    assert payload["secret_policy"]["token_printed"] is False
    assert "fake-token-value" not in output
    assert any(check["name"] == "sidecar.launch_agent.command" for check in payload["checks"])


def test_launchd_preflight_revises_scoped_gate_when_plist_lacks_agent_id(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)

    rc = members.main([
        "launchd-preflight",
        "--manifest",
        str(manifest),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--agent-id",
        "architect",
        "--skip-python-import-check",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "REVISE"
    assert any(check["name"] == "sidecar.launch_agent.agent_scope" for check in payload["checks"])


def test_launchd_preflight_blocks_missing_env_file(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "missing-discord-agent-members.env"
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)

    rc = members.main([
        "launchd-preflight",
        "--manifest",
        str(manifest),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "sidecar.env_file" for check in payload["checks"])


def test_launchd_preflight_revises_wrong_command(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file, command="preflight")

    rc = members.main([
        "launchd-preflight",
        "--manifest",
        str(manifest),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert any(check["name"] == "sidecar.launch_agent.command" for check in payload["checks"])


def test_launchd_preflight_revises_wrong_command_even_if_online_appears_later(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(
        tmp_path,
        manifest=manifest,
        env_file=env_file,
        command="preflight",
        extra_args=["online"],
    )

    rc = members.main([
        "launchd-preflight",
        "--manifest",
        str(manifest),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert any(check["name"] == "sidecar.launch_agent.command" for check in payload["checks"])


def test_launchd_preflight_revises_inline_secret_env(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(
        tmp_path,
        manifest=manifest,
        env_file=env_file,
        extra_env={"HERMES_DISCORD_AGENT_ARCHITECT_TOKEN": "fake-token-value"},
    )

    rc = members.main([
        "launchd-preflight",
        "--manifest",
        str(manifest),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert payload["data"]["token_like_launch_agent_paths"] == ["plist.EnvironmentVariables.HERMES_DISCORD_AGENT_ARCHITECT_TOKEN"]


def test_sidecar_readiness_blocks_without_env_file_argument(tmp_path, capsys):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)

    rc = members.main([
        "sidecar-readiness",
        "--manifest",
        str(manifest),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert any(check["name"] == "sidecar.env_file_arg" for check in payload["checks"])


def test_sidecar_readiness_blocks_blank_operator_file_and_missing_client_id(tmp_path, capsys):
    data = _base_manifest()
    data["agents"][0]["client_id"] = ""
    manifest = _write_manifest(tmp_path, data)
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)

    rc = members.main([
        "sidecar-readiness",
        "--manifest",
        str(manifest),
        "--env-file",
        str(env_file),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is True
    assert any(check["name"] == "agent.architect.token_env" for check in payload["checks"])
    assert any(check["name"] == "agent.architect.client_id" for check in payload["checks"])
    assert any(check["name"] == "live.architect.token" for check in payload["checks"])
    assert any("Make sidecar-readiness PASS" in action for action in payload["next_actions"])


def test_sidecar_readiness_revises_wrong_env_file_without_reading_it(tmp_path, capsys, monkeypatch):
    manifest = _write_manifest(tmp_path, _base_manifest())
    expected_env_file = tmp_path / "discord-agent-members.env"
    expected_env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=\n", encoding="utf-8")
    os.chmod(expected_env_file, 0o600)
    wrong_env_file = tmp_path / "wrong.env"
    wrong_env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(wrong_env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=expected_env_file)

    def fail_if_read(path):
        raise AssertionError(f"sidecar-readiness must not read wrong env file: {path}")

    def fail_http_json(*_args, **_kwargs):
        raise AssertionError("sidecar-readiness must not call Discord when env path is wrong")

    monkeypatch.setattr(members, "load_env_file", fail_if_read)
    monkeypatch.setattr(members, "http_json", fail_http_json)

    rc = members.main([
        "sidecar-readiness",
        "--manifest",
        str(manifest),
        "--env-file",
        str(wrong_env_file),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(expected_env_file),
        "--skip-python-import-check",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "REVISE"
    assert payload["secret_policy"]["env_files_read"] is False
    assert "fake-token-value" not in output
    assert any(check["name"] == "sidecar.env_file_arg" for check in payload["checks"])


def test_sidecar_readiness_does_not_use_process_env_tokens(tmp_path, capsys, monkeypatch):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)
    monkeypatch.setenv("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN", "process-token-value")

    def fail_http_json(*_args, **_kwargs):
        raise AssertionError("sidecar-readiness must use only the dedicated env file, not process env")

    monkeypatch.setattr(members, "http_json", fail_http_json)

    rc = members.main([
        "sidecar-readiness",
        "--manifest",
        str(manifest),
        "--env-file",
        str(env_file),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert "process-token-value" not in output
    assert any(check["name"] == "agent.architect.token_env" for check in payload["checks"])
    assert any(check["name"] == "live.architect.token" for check in payload["checks"])


def test_sidecar_readiness_revises_world_readable_env_file_without_reading_it(tmp_path, capsys, monkeypatch):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o644)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)

    def fail_if_read(path):
        raise AssertionError(f"sidecar-readiness must not read unsafe env file: {path}")

    def fail_http_json(*_args, **_kwargs):
        raise AssertionError("sidecar-readiness must not call Discord with unsafe env file")

    monkeypatch.setattr(members, "load_env_file", fail_if_read)
    monkeypatch.setattr(members, "http_json", fail_http_json)

    rc = members.main([
        "sidecar-readiness",
        "--manifest",
        str(manifest),
        "--env-file",
        str(env_file),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 2
    assert payload["status"] == "REVISE"
    assert payload["secret_policy"]["env_files_read"] is False
    assert "fake-token-value" not in output
    assert any(check["name"] == "sidecar.env_file_mode" for check in payload["checks"])


def test_sidecar_readiness_blocks_missing_env_file_without_reading_it(tmp_path, capsys, monkeypatch):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "missing-discord-agent-members.env"
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)

    def fail_if_read(path):
        raise AssertionError(f"sidecar-readiness must not read missing env file: {path}")

    monkeypatch.setattr(members, "load_env_file", fail_if_read)

    rc = members.main([
        "sidecar-readiness",
        "--manifest",
        str(manifest),
        "--env-file",
        str(env_file),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert payload["secret_policy"]["env_files_read"] is False
    assert any(check["name"] == "sidecar.env_file" for check in payload["checks"])


def test_sidecar_readiness_blocks_guild_membership_missing(tmp_path, capsys, monkeypatch):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)

    def fake_http_json(url: str, token: str, *, timeout: float = 10.0):
        assert token == "fake-token-value"
        if url.endswith("/users/@me"):
            return 200, {"id": "1517000000000000000", "username": "architect-bot"}
        if "/guilds/1516381327212019722/members/1517000000000000000" in url:
            return 404, {"message": "Unknown Member"}
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(members, "http_json", fake_http_json)

    rc = members.main([
        "sidecar-readiness",
        "--manifest",
        str(manifest),
        "--env-file",
        str(env_file),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "live.architect.guild_member" for check in payload["checks"])


def test_sidecar_readiness_passes_with_launchd_and_live_membership(tmp_path, capsys, monkeypatch):
    manifest = _write_manifest(tmp_path, _base_manifest())
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(tmp_path, manifest=manifest, env_file=env_file)

    def fake_http_json(url: str, token: str, *, timeout: float = 10.0):
        assert token == "fake-token-value"
        if url.endswith("/users/@me"):
            return 200, {"id": "1517000000000000000", "username": "architect-bot"}
        if "/guilds/1516381327212019722/members/1517000000000000000" in url:
            return 200, {"user": {"id": "1517000000000000000"}}
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(members, "http_json", fake_http_json)

    rc = members.main([
        "sidecar-readiness",
        "--manifest",
        str(manifest),
        "--env-file",
        str(env_file),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--skip-python-import-check",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 0
    assert payload["status"] == "PASS"
    assert payload["secret_policy"]["env_files_read"] is True
    assert payload["secret_policy"]["env_file_metadata_inspected"] is True
    assert payload["secret_policy"]["token_printed"] is False
    assert "fake-token-value" not in output
    assert any(check["name"] == "sidecar.ready" for check in payload["checks"])


def test_sidecar_readiness_agent_id_scope_passes_selected_pilot_only(tmp_path, capsys, monkeypatch):
    data = _base_manifest()
    _add_builder_agent(data, client_id="")
    manifest = _write_manifest(tmp_path, data)
    env_file = tmp_path / "discord-agent-members.env"
    env_file.write_text("HERMES_DISCORD_AGENT_ARCHITECT_TOKEN=fake-token-value\n", encoding="utf-8")
    os.chmod(env_file, 0o600)
    launch_agent = _write_launch_agent(
        tmp_path,
        manifest=manifest,
        env_file=env_file,
        extra_args=["--agent-id", "architect"],
    )

    def fake_http_json(url: str, token: str, *, timeout: float = 10.0):
        assert token == "fake-token-value"
        assert "1517000000000000001" not in url
        if url.endswith("/users/@me"):
            return 200, {"id": "1517000000000000000", "username": "architect-bot"}
        if "/guilds/1516381327212019722/members/1517000000000000000" in url:
            return 200, {"user": {"id": "1517000000000000000"}}
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(members, "http_json", fake_http_json)

    rc = members.main([
        "sidecar-readiness",
        "--manifest",
        str(manifest),
        "--env-file",
        str(env_file),
        "--launch-agent",
        str(launch_agent),
        "--expected-env-file",
        str(env_file),
        "--agent-id",
        "architect",
        "--skip-python-import-check",
        "--json",
    ])

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 0
    assert payload["status"] == "PASS"
    assert payload["data"]["selected_agent_ids"] == ["architect"]
    assert "fake-token-value" not in output
    assert any(check["name"] == "sidecar.launch_agent.agent_scope" and check["status"] == "PASS" for check in payload["checks"])
    assert not any(check["name"].startswith("agent.builder.") for check in payload["checks"])


def test_online_sidecar_keeps_running_when_one_agent_start_fails(monkeypatch, capsys):
    class FakeIntents:
        @classmethod
        def default(cls):
            return cls()

    class FakeGame:
        def __init__(self, name: str):
            self.name = name

    class FakeClient:
        def __init__(self, intents):
            self.user = types.SimpleNamespace(id="1517000000000000000", name="fake-bot")
            self._on_ready = None

        def event(self, callback):
            self._on_ready = callback
            return callback

        async def change_presence(self, activity):
            return None

        async def start(self, token):
            if token == "bad-token":
                raise RuntimeError("bad token")
            if self._on_ready:
                await self._on_ready()
            await asyncio.Event().wait()

        async def close(self):
            return None

    monkeypatch.setitem(sys.modules, "discord", types.SimpleNamespace(Intents=FakeIntents, Game=FakeGame, Client=FakeClient))
    agents = [
        members.AgentMember(
            id="architect",
            display_name="Hermes Architect",
            description="",
            profile="architect",
            skills=(),
            token_env="ARCHITECT_TOKEN",
            client_id="1517000000000000000",
        ),
        members.AgentMember(
            id="builder",
            display_name="Hermes Builder",
            description="",
            profile="builder",
            skills=(),
            token_env="BUILDER_TOKEN",
            client_id="1517000000000000001",
        ),
    ]

    async def scenario():
        await asyncio.wait_for(
            members.run_online_sidecar({}, agents, env={"ARCHITECT_TOKEN": "bad-token", "BUILDER_TOKEN": "good-token"}),
            timeout=0.05,
        )

    try:
        asyncio.run(scenario())
    except asyncio.TimeoutError:
        pass
    else:
        raise AssertionError("sidecar exited even though one valid client was still running")

    output = capsys.readouterr().out
    assert "agent_member_start_failed" in output
    assert "bad-token" not in output
