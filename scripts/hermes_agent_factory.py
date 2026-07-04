#!/usr/bin/env python3
"""Create and verify durable Hermes profiles for visible Discord agents."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import hermes_discord_agent_members as member_registry
except ModuleNotFoundError:  # imported as scripts.hermes_agent_factory in tests
    from scripts import hermes_discord_agent_members as member_registry  # type: ignore


PROJECT_HOME = Path(os.getenv("HERMES_AGENT_PROJECT_HOME", "/Users/slavkoklincov/Code/HermesAgent"))
DEFAULT_MANIFEST = PROJECT_HOME / "config" / "hermes-discord-agent-members.json"
DEFAULT_HERMES_HOME = PROJECT_HOME / "runtime" / "hermes"
DEFAULT_PROFILES_ROOT = DEFAULT_HERMES_HOME / "profiles"
DEFAULT_BUNDLED_SKILLS_ROOT = DEFAULT_HERMES_HOME / "hermes-agent" / "skills"
PROFILE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
PROFILE_DIRS = (
    "memories",
    "sessions",
    "skills",
    "skins",
    "logs",
    "plans",
    "workspace",
    "cron",
    "home",
)


@dataclass
class Check:
    status: str
    name: str
    message: str


@dataclass
class Report:
    status: str = "PASS"
    checks: list[Check] = field(default_factory=list)
    next_actions: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)

    def add(self, status: str, name: str, message: str) -> None:
        order = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
        if order[status] > order[self.status]:
            self.status = status
        self.checks.append(Check(status, name, message))

    def action(self, message: str) -> None:
        if message not in self.next_actions:
            self.next_actions.append(message)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [check.__dict__ for check in self.checks],
            "next_actions": self.next_actions,
            "data": self.data,
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "profile_env_contents_read": False,
                "token_printed": False,
            },
        }


@dataclass(frozen=True)
class SkillInfo:
    name: str
    description: str
    path: Path
    relative_dir: Path


def parse_skill_frontmatter(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return path.parent.name, ""
    parts = text.split("---", 2)
    if len(parts) < 3:
        return path.parent.name, ""
    name = ""
    description = ""
    for line in parts[1].splitlines():
        stripped = line.strip()
        if stripped.startswith("name:") and not name:
            name = stripped.split(":", 1)[1].strip().strip('"').strip("'")
        elif stripped.startswith("description:") and not description:
            description = stripped.split(":", 1)[1].strip().strip('"').strip("'")
    return name or path.parent.name, description


def scan_skills(skills_root: Path) -> dict[str, SkillInfo]:
    skills: dict[str, SkillInfo] = {}
    if not skills_root.is_dir():
        return skills
    for skill_md in sorted(skills_root.rglob("SKILL.md")):
        if any(part in {".git", ".github", ".hub", ".archive"} for part in skill_md.parts):
            continue
        name, description = parse_skill_frontmatter(skill_md)
        if name in skills:
            continue
        try:
            relative_dir = skill_md.parent.relative_to(skills_root)
        except ValueError:
            relative_dir = Path(name)
        skills[name] = SkillInfo(
            name=name,
            description=description,
            path=skill_md,
            relative_dir=relative_dir,
        )
    return skills


def load_profile_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return data if isinstance(data, dict) else {}


def dump_profile_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import yaml  # type: ignore

        text = yaml.safe_dump(data, sort_keys=False, default_flow_style=False, allow_unicode=False)
    except Exception:
        text = json.dumps(data, indent=2, sort_keys=False) + "\n"
    path.write_text(text, encoding="utf-8")


def profile_contract(agent: member_registry.AgentMember, skill_infos: dict[str, SkillInfo]) -> dict[str, Any]:
    return {
        "description": agent.description,
        "description_auto": False,
        "agent": {
            "id": agent.id,
            "display_name": agent.display_name,
            "discord_member": True,
            "token_env": agent.token_env,
            "client_id_configured": bool(agent.client_id),
            "profile": agent.profile,
            "preferred_skills": list(agent.skills),
            "skill_paths": {
                skill: str(skill_infos[skill].relative_dir)
                for skill in agent.skills
                if skill in skill_infos
            },
            "routing": {
                "status": "presence_only_until_routing_slice",
                "accepts_mentions": False,
                "uses_codex_orchestrator_gateway": True,
            },
        },
    }


def profile_needs_apply(profile_dir: Path, contract: dict[str, Any], agent: member_registry.AgentMember, skill_infos: dict[str, SkillInfo]) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if not profile_dir.is_dir():
        reasons.append("profile directory missing")
        return True, reasons
    profile_yaml = profile_dir / "profile.yaml"
    if not profile_yaml.is_file():
        reasons.append("profile.yaml missing")
    else:
        existing = load_profile_yaml(profile_yaml)
        if existing.get("description") != contract.get("description"):
            reasons.append("description mismatch")
        existing_agent = existing.get("agent") if isinstance(existing.get("agent"), dict) else {}
        expected_agent = contract.get("agent") if isinstance(contract.get("agent"), dict) else {}
        for key in ("id", "display_name", "profile", "token_env"):
            if existing_agent.get(key) != expected_agent.get(key):
                reasons.append(f"agent.{key} mismatch")
        if list(existing_agent.get("preferred_skills") or []) != list(agent.skills):
            reasons.append("preferred_skills mismatch")
        existing_routing = existing_agent.get("routing") if isinstance(existing_agent.get("routing"), dict) else {}
        expected_routing = expected_agent.get("routing") if isinstance(expected_agent.get("routing"), dict) else {}
        if existing_routing.get("status") != expected_routing.get("status"):
            reasons.append("routing.status mismatch")
        if existing_routing.get("accepts_mentions") != expected_routing.get("accepts_mentions"):
            reasons.append("routing.accepts_mentions mismatch")
    for skill_name in agent.skills:
        info = skill_infos[skill_name]
        if not (profile_dir / "skills" / info.relative_dir / "SKILL.md").is_file():
            reasons.append(f"skill {skill_name} missing")
    return bool(reasons), reasons


def ensure_profile(
    agent: member_registry.AgentMember,
    *,
    profiles_root: Path,
    skill_infos: dict[str, SkillInfo],
    apply: bool,
    overwrite_skills: bool,
) -> dict[str, Any]:
    profile_dir = profiles_root / agent.profile
    changed: list[str] = []
    if apply:
        profile_dir.mkdir(parents=True, exist_ok=True)
        for dirname in PROFILE_DIRS:
            target = profile_dir / dirname
            if not target.exists():
                changed.append(str(target))
            target.mkdir(parents=True, exist_ok=True)
        env_path = profile_dir / ".env"
        if not env_path.exists():
            env_path.write_text(
                "# Per-profile secrets for this Hermes agent profile.\n"
                "# Do not store Discord agent-member bot tokens here; use the dedicated operator env file.\n",
                encoding="utf-8",
            )
            os.chmod(env_path, 0o600)
            changed.append(str(env_path))
        soul_path = profile_dir / "SOUL.md"
        if not soul_path.exists():
            soul_path.write_text(
                f"# {agent.display_name}\n\n"
                f"{agent.description}\n\n"
                "This profile is managed by Hermes Agent Members V2. It is a durable specialist profile, not a Discord secret store.\n",
                encoding="utf-8",
            )
            changed.append(str(soul_path))
        profile_yaml = profile_dir / "profile.yaml"
        existing = load_profile_yaml(profile_yaml)
        merged = dict(existing)
        contract = profile_contract(agent, skill_infos)
        merged.update(contract)
        if existing != merged:
            dump_profile_yaml(profile_yaml, merged)
            changed.append(str(profile_yaml))
        for skill_name in agent.skills:
            info = skill_infos[skill_name]
            destination = profile_dir / "skills" / info.relative_dir
            if destination.exists() and not overwrite_skills:
                continue
            shutil.copytree(info.path.parent, destination, dirs_exist_ok=True)
            changed.append(str(destination))
    return {
        "profile": agent.profile,
        "path": str(profile_dir),
        "exists": profile_dir.is_dir(),
        "changed": changed,
    }


def evaluate(
    *,
    manifest_path: Path,
    profiles_root: Path,
    skills_root: Path,
    apply: bool,
    overwrite_skills: bool,
    require_profiles: bool,
) -> Report:
    report = Report()
    manifest, agents = member_registry.load_agents(manifest_path)
    enabled_agents = [agent for agent in agents if agent.enabled]
    skills = scan_skills(skills_root)
    report.data["skills_root"] = str(skills_root)
    report.data["profiles_root"] = str(profiles_root)
    report.data["agent_count"] = len(enabled_agents)

    if not skills_root.is_dir():
        report.add("BLOCKED", "skills.root", f"Bundled skills root is missing: {skills_root}")
        return report
    report.add("PASS", "skills.root", f"Found {len(skills)} bundled Hermes skill(s)")

    if not enabled_agents:
        report.add("BLOCKED", "agents.enabled", "No enabled agents in manifest")
        return report
    report.add("PASS", "agents.enabled", f"{len(enabled_agents)} enabled agent member(s) declared")

    seen_profiles: set[str] = set()
    profile_results: list[dict[str, Any]] = []
    needs_apply = False
    for agent in enabled_agents:
        prefix = f"agent.{agent.id}"
        if not PROFILE_ID_RE.match(agent.profile):
            report.add("REVISE", f"{prefix}.profile", "Profile name must be a Hermes profile slug")
            continue
        if agent.profile in seen_profiles:
            report.add("REVISE", f"{prefix}.profile", "Profile name must be unique")
            continue
        seen_profiles.add(agent.profile)

        missing_skills = [skill for skill in agent.skills if skill not in skills]
        if missing_skills:
            report.add("REVISE", f"{prefix}.skills", f"Missing Hermes skill(s): {', '.join(missing_skills)}")
            continue
        report.add("PASS", f"{prefix}.skills", f"{len(agent.skills)} Hermes skill contract(s) available")

        profile_dir = profiles_root / agent.profile
        contract = profile_contract(agent, skills)
        profile_outdated, profile_reasons = profile_needs_apply(profile_dir, contract, agent, skills)
        if profile_outdated:
            needs_apply = True
        if profile_dir.is_dir():
            report.add("PASS", f"{prefix}.profile", "Profile directory exists")
        elif require_profiles and not apply:
            report.add("BLOCKED", f"{prefix}.profile", f"Profile directory is missing: {profile_dir}")
        else:
            report.add("INFO", f"{prefix}.profile", f"Profile directory will be created: {profile_dir}")
        if profile_dir.is_dir() and not profile_outdated:
            report.add("PASS", f"{prefix}.contract", "Profile contract and selected skills are installed")
        elif profile_dir.is_dir() and apply:
            report.add("INFO", f"{prefix}.contract", f"Profile contract will be updated: {', '.join(profile_reasons)}")
        elif profile_dir.is_dir():
            report.add("REVISE", f"{prefix}.contract", f"Profile contract needs apply: {', '.join(profile_reasons)}")

        result = ensure_profile(
            agent,
            profiles_root=profiles_root,
            skill_infos=skills,
            apply=apply,
            overwrite_skills=overwrite_skills,
        )
        profile_results.append(result)
        if apply and result["changed"]:
            report.add("PASS", f"{prefix}.apply", f"Applied profile contract with {len(result['changed'])} change(s)")
        elif apply:
            report.add("PASS", f"{prefix}.apply", "Profile contract already up to date")

    report.data["profiles"] = profile_results
    if not apply and needs_apply:
        report.action("Run with --apply to create/update Hermes agent profiles from the visible-agent manifest.")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create durable Hermes profiles for visible Discord agents")
    parser.add_argument("command", choices=["preflight", "apply"], nargs="?", default="preflight")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--profiles-root", default=str(DEFAULT_PROFILES_ROOT))
    parser.add_argument("--skills-root", default=str(DEFAULT_BUNDLED_SKILLS_ROOT))
    parser.add_argument("--require-profiles", action="store_true")
    parser.add_argument("--overwrite-skills", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        report = evaluate(
            manifest_path=Path(args.manifest),
            profiles_root=Path(args.profiles_root),
            skills_root=Path(args.skills_root),
            apply=args.command == "apply",
            overwrite_skills=bool(args.overwrite_skills),
            require_profiles=bool(args.require_profiles),
        )
    except Exception as exc:
        report = Report(status="REVISE")
        report.add("REVISE", "factory", str(exc))
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, sort_keys=True))
    else:
        print(report.status)
        for check in report.checks:
            print(f"{check.status} {check.name}: {check.message}")
        for action in report.next_actions:
            print(f"next: {action}")
    return 0 if report.status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
