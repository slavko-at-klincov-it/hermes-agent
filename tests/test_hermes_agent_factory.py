import json
from pathlib import Path

from scripts import hermes_agent_factory as factory


def _write_manifest(tmp_path: Path, skills: list[str] | None = None) -> Path:
    data = {
        "version": 1,
        "guild_id": "1516381327212019722",
        "channel_ids": ["1516381329984327763"],
        "agents": [
            {
                "id": "architect",
                "display_name": "Hermes Architect",
                "description": "Architecture agent",
                "profile": "architect",
                "skills": skills or ["hermes-agent", "plan"],
                "token_env": "HERMES_DISCORD_AGENT_ARCHITECT_TOKEN",
                "client_id": "",
                "permissions": "0",
            }
        ],
    }
    path = tmp_path / "members.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _write_skill(root: Path, rel: str, name: str, description: str = "Test skill") -> None:
    directory = root / rel
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: \"{description}\"\n---\n\n# {name}\n",
        encoding="utf-8",
    )


def test_preflight_blocks_missing_profiles_when_required(tmp_path, capsys):
    skills_root = tmp_path / "skills"
    _write_skill(skills_root, "autonomous-ai-agents/hermes-agent", "hermes-agent")
    _write_skill(skills_root, "software-development/plan", "plan")
    manifest = _write_manifest(tmp_path)

    rc = factory.main([
        "preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(tmp_path / "profiles"),
        "--skills-root",
        str(skills_root),
        "--require-profiles",
        "--json",
    ])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert any(check["name"] == "agent.architect.profile" for check in payload["checks"])


def test_preflight_revises_missing_skill(tmp_path, capsys):
    skills_root = tmp_path / "skills"
    _write_skill(skills_root, "autonomous-ai-agents/hermes-agent", "hermes-agent")
    manifest = _write_manifest(tmp_path, skills=["hermes-agent", "missing-skill"])

    rc = factory.main([
        "preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(tmp_path / "profiles"),
        "--skills-root",
        str(skills_root),
        "--json",
    ])

    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "REVISE"
    assert "missing-skill" in json.dumps(payload)


def test_apply_creates_profile_contract_and_copies_skills(tmp_path, capsys):
    skills_root = tmp_path / "skills"
    _write_skill(skills_root, "autonomous-ai-agents/hermes-agent", "hermes-agent")
    _write_skill(skills_root, "software-development/plan", "plan")
    manifest = _write_manifest(tmp_path)
    profiles_root = tmp_path / "profiles"

    rc = factory.main([
        "apply",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--skills-root",
        str(skills_root),
        "--json",
    ])

    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    profile_dir = profiles_root / "architect"
    assert (profile_dir / "profile.yaml").exists()
    assert (profile_dir / ".env").exists()
    assert (profile_dir / "skills" / "autonomous-ai-agents" / "hermes-agent" / "SKILL.md").exists()
    assert (profile_dir / "skills" / "software-development" / "plan" / "SKILL.md").exists()
    text = (profile_dir / "profile.yaml").read_text(encoding="utf-8")
    assert "Hermes Architect" in text
    assert "preferred_skills" in text
    assert "presence_only_until_routing_slice" in text


def test_apply_is_idempotent(tmp_path, capsys):
    skills_root = tmp_path / "skills"
    _write_skill(skills_root, "autonomous-ai-agents/hermes-agent", "hermes-agent")
    _write_skill(skills_root, "software-development/plan", "plan")
    manifest = _write_manifest(tmp_path)
    profiles_root = tmp_path / "profiles"

    first = factory.main([
        "apply",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--skills-root",
        str(skills_root),
        "--json",
    ])
    assert first == 0
    capsys.readouterr()

    second = factory.main([
        "apply",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--skills-root",
        str(skills_root),
        "--json",
    ])

    assert second == 0
    payload = json.loads(capsys.readouterr().out)
    architect = next(item for item in payload["data"]["profiles"] if item["profile"] == "architect")
    assert architect["changed"] == []

    preflight = factory.main([
        "preflight",
        "--manifest",
        str(manifest),
        "--profiles-root",
        str(profiles_root),
        "--skills-root",
        str(skills_root),
        "--require-profiles",
        "--json",
    ])

    assert preflight == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["next_actions"] == []
    assert any(check["name"] == "agent.architect.contract" for check in payload["checks"])
