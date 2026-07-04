#!/usr/bin/env python3
"""Fail-closed setup bridge for visible marketing-team Discord agents.

This helper narrows the broad `hermes_discord_agent_members.py` sidecar flow to
the 15 marketing-team agents. By default it reads no env/auth files and prints
no token values. It can write no-secret operator templates for the required
client IDs and token env names, then reports the exact live gates that must pass
before a visible right-sidebar marketing team can be claimed.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import hermes_discord_agent_members as members
    import operator_marketing_team_readiness as readiness
except ModuleNotFoundError:  # imported as scripts.operator_marketing_team_visible_agents in tests
    from scripts import hermes_discord_agent_members as members  # type: ignore
    from scripts import operator_marketing_team_readiness as readiness  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = PROJECT_HOME / "config" / "hermes-discord-agent-members.json"
DEFAULT_PROFILES_ROOT = PROJECT_HOME / "runtime" / "hermes" / "profiles"
DEFAULT_ENV_FILE = PROJECT_HOME / "secrets" / "hermes" / "discord-agent-members.env"
DEFAULT_CLIENT_IDS_TEMPLATE = PROJECT_HOME / "runtime" / "state" / "hermes-discord-agent-members" / "marketing-client-ids.json"
DEFAULT_ENV_TEMPLATE = PROJECT_HOME / "secrets" / "hermes" / "discord-marketing-agent-members.env.template"
DEFAULT_LAUNCH_AGENT = PROJECT_HOME / "launchd" / "ai.hermes.discord-agent-members.plist"
REQUIRED_MARKETING_AGENT_IDS = readiness.REQUIRED_MARKETING_AGENT_IDS
COMPLETE_TEAM_BLOCKED_GATES = [
    "discord_developer_policy_guard",
    "visible_agent_client_ids",
    "visible_route_preflight",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]
PROHIBITED_POLICY_TERMS = {
    "api data training",
    "llm training",
    "model training",
    "train models",
    "profiling",
    "scraping",
    "scrape",
    "unsolicited dm",
    "cold dm",
    "send dm",
    "direct message users",
    "target users",
    "targeting users",
}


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

    def as_dict(self, *, env_file_metadata_inspected: bool = False) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [check.__dict__ for check in self.checks],
            "next_actions": self.next_actions,
            "data": self.data,
            "claim_boundary": _claim_boundary(self.status, self.checks),
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "env_file_metadata_inspected": env_file_metadata_inspected,
                "raw_customer_files_read": False,
                "token_printed": False,
            },
        }


def _check_status(checks: list[Check], name: str) -> str:
    for check in checks:
        if check.name == name:
            return check.status
    return ""


def _claim_boundary(status: str, checks: list[Check]) -> dict[str, Any]:
    blocked_gates = list(COMPLETE_TEAM_BLOCKED_GATES)
    if _check_status(checks, "discord_policy.guard") == "PASS":
        blocked_gates = [gate for gate in blocked_gates if gate != "discord_developer_policy_guard"]
    if _check_status(checks, "marketing_agents.client_ids") == "PASS":
        blocked_gates = [gate for gate in blocked_gates if gate != "visible_agent_client_ids"]
    safe_claim = (
        "Visible-agent setup bridge prepared marketing client/token metadata; no live Discord clients, "
        "non-simulated Codex worker, connector preflight, or external action is proven."
        if status in {"PASS", "BLOCKED"}
        else "No safe visible-agent setup claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete visible/live marketing team from setup templates or metadata checks.",
        "execution_scope": "no_secret_visible_marketing_agent_setup_bridge",
        "status_pass_meaning": (
            "PASS or BLOCKED here is scoped to setup metadata, templates, LaunchAgent shape, and next commands. "
            "It does not start Discord clients, authenticate bots, run route-preflight, call Codex, validate "
            "connectors, sign target evidence, or approve external actions."
        ),
        "blocked_gates": blocked_gates,
    }


def _marketing_agents(all_agents: list[members.AgentMember], report: Report) -> list[members.AgentMember]:
    by_id = {agent.id: agent for agent in all_agents if agent.enabled}
    missing = [agent_id for agent_id in REQUIRED_MARKETING_AGENT_IDS if agent_id not in by_id]
    if missing:
        report.add("REVISE", "marketing_agents.roster", "Marketing visible-agent roster is missing: " + ", ".join(missing))
        return []
    agents = [by_id[agent_id] for agent_id in REQUIRED_MARKETING_AGENT_IDS]
    report.add("PASS", "marketing_agents.roster", f"{len(agents)} enabled marketing visible-agent(s) are declared")
    return agents


def _check_profiles(agents: list[members.AgentMember], profiles_root: Path, report: Report) -> None:
    missing: list[str] = []
    for agent in agents:
        profile = profiles_root / agent.profile / "profile.yaml"
        if not profile.is_file():
            missing.append(agent.id)
    report.data["profiles"] = {
        "root": str(profiles_root),
        "missing": missing,
    }
    if missing:
        report.add("REVISE", "marketing_agents.profiles", "Profile file(s) are missing for: " + ", ".join(missing))
    else:
        report.add("PASS", "marketing_agents.profiles", "Marketing agent profile files exist")


def _check_token_env_contract(agents: list[members.AgentMember], report: Report) -> None:
    seen: dict[str, str] = {}
    invalid: list[str] = []
    duplicate: list[str] = []
    forbidden: list[str] = []
    for agent in agents:
        token_env = agent.token_env
        if not members.ENV_NAME_RE.match(token_env) or members.TOKEN_LIKE_RE.search(token_env):
            invalid.append(agent.id)
            continue
        if token_env in members.FORBIDDEN_SHARED_TOKEN_ENVS:
            forbidden.append(agent.id)
            continue
        if token_env in seen:
            duplicate.append(f"{agent.id} duplicates {seen[token_env]}")
            continue
        seen[token_env] = agent.id
    report.data["required_token_env"] = [agent.token_env for agent in agents]
    if invalid:
        report.add("REVISE", "marketing_agents.token_env", "Invalid token_env value(s): " + ", ".join(invalid))
    elif forbidden:
        report.add("REVISE", "marketing_agents.token_env", "Marketing agents must not reuse Gateway token env(s): " + ", ".join(forbidden))
    elif duplicate:
        report.add("REVISE", "marketing_agents.token_env", "Duplicate token_env value(s): " + ", ".join(duplicate))
    else:
        report.add("PASS", "marketing_agents.token_env", "Marketing agent token env names are unique, secret-free, and dedicated")


def _check_discord_policy_guard(agents: list[members.AgentMember], report: Report) -> None:
    missing_function: list[str] = []
    non_minimal_permissions: list[str] = []
    prohibited_terms: list[str] = []
    functions: dict[str, str] = {}
    for agent in agents:
        description = agent.description.strip()
        presence = agent.presence.strip()
        functions[agent.id] = description
        if len(description) < 16 or not presence:
            missing_function.append(agent.id)
        if str(agent.permissions).strip() != "0":
            non_minimal_permissions.append(agent.id)
        policy_text = f"{description} {presence}".lower()
        matched_terms = sorted(term for term in PROHIBITED_POLICY_TERMS if term in policy_text)
        if matched_terms:
            prohibited_terms.append(f"{agent.id}: {', '.join(matched_terms)}")

    report.data["discord_policy_guard"] = {
        "policy_reference": "Discord Developer Policy and Developer Terms",
        "safari_ui_only": True,
        "cookies_keychain_tokens_session_data_read": False,
        "server_operator_approval_required_before_use": True,
        "minimal_permissions_required": "0",
        "api_data_for_llm_training": "blocked",
        "api_data_for_profiling_or_ad_targeting": "blocked",
        "scraping_or_unsolicited_dms": "blocked",
        "redacted_evidence_required": True,
        "functions": functions,
    }
    if missing_function:
        report.add("REVISE", "discord_policy.guard", "Marketing bot(s) need a clear function description and presence: " + ", ".join(missing_function))
    elif non_minimal_permissions:
        report.add("REVISE", "discord_policy.guard", "Marketing bots must keep minimal invite permissions `0`: " + ", ".join(non_minimal_permissions))
    elif prohibited_terms:
        report.add("REVISE", "discord_policy.guard", "Marketing bot metadata contains prohibited Discord API-data use language: " + "; ".join(prohibited_terms))
    else:
        report.add("PASS", "discord_policy.guard", "Marketing bot metadata has clear functions, minimal permissions, no prohibited API-data use language, and redacted-evidence guardrails")


def _check_client_ids(agents: list[members.AgentMember], report: Report) -> None:
    missing: list[str] = []
    malformed: list[str] = []
    duplicates: list[str] = []
    seen: dict[str, str] = {}
    invite_urls: dict[str, str] = {}
    for agent in agents:
        client_id = agent.client_id.strip()
        if not client_id:
            missing.append(agent.id)
            continue
        if not members.DISCORD_ID_RE.match(client_id):
            malformed.append(agent.id)
            continue
        if client_id in seen:
            duplicates.append(f"{agent.id} duplicates {seen[client_id]}")
            continue
        seen[client_id] = agent.id
        invite_urls[agent.id] = members.invite_url(agent)
    report.data["client_ids"] = {
        "configured": sorted(seen.values()),
        "missing": missing,
        "malformed": malformed,
        "duplicates": duplicates,
    }
    report.data["invite_urls"] = invite_urls
    if malformed:
        report.add("REVISE", "marketing_agents.client_ids", "Malformed Discord client_id value(s): " + ", ".join(malformed))
    elif duplicates:
        report.add("REVISE", "marketing_agents.client_ids", "Duplicate Discord client_id value(s): " + ", ".join(duplicates))
    elif missing:
        report.add("BLOCKED", "marketing_agents.client_ids", "Create Discord application/client IDs for: " + ", ".join(missing))
        report.action("Fill the marketing client IDs JSON template, then run hermes_discord_agent_members.py apply-client-ids --allow-partial only for this setup slice or fill all enabled agents for full sidecar readiness.")
    else:
        report.add("PASS", "marketing_agents.client_ids", "All marketing agents have unique Discord snowflake client IDs")


def _check_env_file_metadata(env_file: Path | None, report: Report) -> bool:
    if env_file is None:
        report.add("BLOCKED", "marketing_agents.env_file", f"Dedicated token env file was not supplied; expected {DEFAULT_ENV_FILE}")
        report.action(f"Create {DEFAULT_ENV_FILE} from the template, chmod 600 it, and run sidecar-readiness.")
        return False
    if members.protected_secret_path(env_file):
        report.add("REVISE", "marketing_agents.env_file", f"Refusing protected auth/env path: {env_file}")
        return True
    if env_file.expanduser().is_symlink():
        report.add("REVISE", "marketing_agents.env_file", f"Env file path must not be a symlink: {env_file}")
        return True
    try:
        info = env_file.stat()
    except FileNotFoundError:
        report.add("BLOCKED", "marketing_agents.env_file", f"Dedicated token env file is missing: {env_file}")
        report.action(f"Create {env_file}, add one token per marketing bot, then chmod 600 it.")
        return True
    if not stat.S_ISREG(info.st_mode):
        report.add("REVISE", "marketing_agents.env_file", f"Env file path is not a regular file: {env_file}")
    elif info.st_mode & 0o077:
        report.add("REVISE", "marketing_agents.env_file_mode", f"Env file must be chmod 600: {env_file}")
        report.action(f"Run `chmod 600 {env_file}` before sidecar-readiness.")
    else:
        report.add("PASS", "marketing_agents.env_file_mode", "Dedicated token env file exists with private mode")
    return True


def _accept_existing_env_template(path: Path, report: Report) -> None:
    if members.protected_secret_path(path):
        raise RuntimeError(f"refusing to write protected auth/env file path: {path}")
    if path.expanduser().is_symlink():
        raise RuntimeError(f"refusing to write symlink path: {path}")
    try:
        info = path.stat()
    except FileNotFoundError:
        return
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"env template path is not a regular file: {path}")
    # Existing templates may accidentally receive default shell umask modes.
    # Normalize to the same private mode used when writing fresh templates
    # without reading potential token-like content from a secrets directory.
    if info.st_mode & 0o077:
        os.chmod(path, 0o600)
    report.add("PASS", "templates.env", f"No-secret marketing token env template already exists at {path}; not overwritten")
    report.data["env_template_path"] = str(path)


def _client_ids_template_status(data: dict[str, Any], agents: list[members.AgentMember]) -> tuple[list[str], dict[str, Any]]:
    raw_client_ids = data.get("client_ids")
    if not isinstance(raw_client_ids, dict):
        return ["client_ids must be an object"], {}
    required = {agent.id for agent in agents}
    actual = {str(key) for key in raw_client_ids}
    errors: list[str] = []
    missing = sorted(required - actual)
    extra = sorted(actual - required)
    if missing:
        errors.append("missing marketing agent(s): " + ", ".join(missing))
    if extra:
        errors.append("unexpected non-marketing agent(s): " + ", ".join(extra))
    malformed = sorted(
        key
        for key, value in raw_client_ids.items()
        if str(value or "").strip() and not members.DISCORD_ID_RE.match(str(value).strip())
    )
    if malformed:
        errors.append("malformed Discord client_id value(s): " + ", ".join(malformed))
    token_like_paths = members.find_token_like_values(data)
    if token_like_paths:
        errors.append("template appears to contain token-like value(s): " + ", ".join(token_like_paths))
    filled = sorted(key for key, value in raw_client_ids.items() if str(value or "").strip())
    empty = sorted(key for key, value in raw_client_ids.items() if not str(value or "").strip())
    return errors, {"filled": filled, "empty": empty}


def _write_or_accept_client_ids_template(
    path: Path,
    agents: list[members.AgentMember],
    report: Report,
    *,
    overwrite: bool,
) -> None:
    if members.protected_secret_path(path) or path.expanduser().is_symlink():
        raise RuntimeError(f"refusing to write client IDs template path: {path}")
    expected = members.client_ids_template(agents)
    if path.exists() and not overwrite:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            report.add("REVISE", "templates.client_ids", f"Existing marketing client IDs template is malformed JSON: {exc}")
            report.data["client_ids_template_path"] = str(path)
            return
        if not isinstance(data, dict):
            report.add("REVISE", "templates.client_ids", "Existing marketing client IDs template root must be an object")
            report.data["client_ids_template_path"] = str(path)
            return
        errors, status = _client_ids_template_status(data, agents)
        report.data["client_ids_template_path"] = str(path)
        report.data["client_ids_template"] = {"path": str(path), **status}
        if errors:
            report.add("REVISE", "templates.client_ids", "Existing marketing client IDs template is invalid: " + "; ".join(errors))
        else:
            report.add("PASS", "templates.client_ids", f"Marketing client IDs template already exists at {path}; not overwritten")
        return
    members.write_json(path, expected)
    _errors, status = _client_ids_template_status(expected, agents)
    report.add("PASS", "templates.client_ids", f"Wrote no-secret marketing client IDs template to {path}")
    report.data["client_ids_template_path"] = str(path)
    report.data["client_ids_template"] = {"path": str(path), **status}


def _write_templates(
    agents: list[members.AgentMember],
    report: Report,
    *,
    env_template: Path | None,
    client_ids_template: Path | None,
    overwrite: bool,
) -> None:
    if env_template is not None:
        if env_template.exists() and not overwrite:
            _accept_existing_env_template(env_template, report)
        else:
            members.write_text_template(env_template, members.env_template(agents), overwrite=overwrite, mode=0o600)
            report.add("PASS", "templates.env", f"Wrote no-secret marketing token env template to {env_template}")
            report.data["env_template_path"] = str(env_template)
    else:
        report.add("INFO", "templates.env", "Pass --write-env-template to create a marketing-only token env template")
    if client_ids_template is not None:
        _write_or_accept_client_ids_template(client_ids_template, agents, report, overwrite=overwrite)
    else:
        report.add("INFO", "templates.client_ids", "Pass --write-client-ids-template to create a marketing-only client IDs template")


def build_visible_marketing_report(
    *,
    manifest_path: Path = DEFAULT_MANIFEST,
    profiles_root: Path = DEFAULT_PROFILES_ROOT,
    env_file: Path | None = None,
    expected_env_file: Path = DEFAULT_ENV_FILE,
    launch_agent: Path | None = None,
    env_template: Path | None = None,
    client_ids_template: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    report = Report()
    try:
        _manifest, all_agents = members.load_agents(manifest_path)
    except Exception as exc:
        report.add("REVISE", "manifest.load", f"Could not load visible-agent manifest: {exc}")
        return report.as_dict(env_file_metadata_inspected=env_file is not None)

    agents = _marketing_agents(all_agents, report)
    report.data["manifest"] = str(manifest_path)
    report.data["required_marketing_agents"] = list(REQUIRED_MARKETING_AGENT_IDS)
    if not agents:
        return report.as_dict(env_file_metadata_inspected=env_file is not None)

    _check_profiles(agents, profiles_root.expanduser(), report)
    _check_token_env_contract(agents, report)
    _check_discord_policy_guard(agents, report)
    _check_client_ids(agents, report)
    env_metadata_inspected = _check_env_file_metadata(env_file.expanduser() if env_file else None, report)
    if launch_agent is not None:
        members.check_launch_agent(
            report,
            plist_path=launch_agent.expanduser(),
            manifest_path=manifest_path.expanduser(),
            expected_env_file=expected_env_file.expanduser(),
            skip_python_import_check=True,
            selected_agent_ids=tuple(REQUIRED_MARKETING_AGENT_IDS),
        )
        env_metadata_inspected = True
    else:
        report.add("INFO", "marketing_agents.launch_agent_scope", "Pass --launch-agent to verify the checked-in sidecar is scoped to the marketing pilot IDs")
    _write_templates(
        agents,
        report,
        env_template=env_template.expanduser() if env_template else None,
        client_ids_template=client_ids_template.expanduser() if client_ids_template else None,
        overwrite=overwrite,
    )

    report.add(
        "BLOCKED",
        "marketing_agents.sidecar_readiness",
        "Token authentication, guild membership, and online presence are proven only by hermes_discord_agent_members.py sidecar-readiness with explicit operator credentials",
    )
    report.add(
        "BLOCKED",
        "marketing_agents.live_codex_dispatch",
        "Visible marketing agents are not a complete team until a non-simulated Codex/Gateway smoke is explicitly enabled and passes",
    )
    scope_args = " ".join(f"--agent-id {agent_id}" for agent_id in REQUIRED_MARKETING_AGENT_IDS)
    report.data["next_commands"] = [
        f"python3 scripts/hermes_discord_agent_members.py apply-client-ids --client-ids-file runtime/state/hermes-discord-agent-members/marketing-client-ids.json --allow-partial {scope_args} --json",
        f"python3 scripts/hermes_discord_agent_members.py route-preflight {scope_args} --json",
        "python3 scripts/operator_marketing_visible_dispatch_smoke.py --simulate-client-ids --json",
        "python3 scripts/operator_marketing_visible_pilot_drill.py --json",
        f"python3 scripts/hermes_discord_agent_members.py sidecar-readiness --env-file secrets/hermes/discord-agent-members.env {scope_args} --json",
        "python3 scripts/operator_marketing_team_live_codex_smoke.py --enable-live --require-loop --json",
        "python3 scripts/operator_marketing_team_readiness.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --json",
    ]
    report.action("Run the commands in data.next_commands after creating Discord applications and the dedicated private token env file.")
    return report.as_dict(env_file_metadata_inspected=env_metadata_inspected)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--profiles-root", type=Path, default=DEFAULT_PROFILES_ROOT)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--expected-env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--launch-agent", type=Path, default=DEFAULT_LAUNCH_AGENT)
    parser.add_argument("--no-launch-agent-check", action="store_true")
    parser.add_argument("--write-env-template", type=Path)
    parser.add_argument("--write-client-ids-template", type=Path)
    parser.add_argument("--write-default-templates", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    env_template = args.write_env_template
    client_ids_template = args.write_client_ids_template
    if args.write_default_templates:
        env_template = env_template or DEFAULT_ENV_TEMPLATE
        client_ids_template = client_ids_template or DEFAULT_CLIENT_IDS_TEMPLATE
    try:
        payload = build_visible_marketing_report(
            manifest_path=args.manifest,
            profiles_root=args.profiles_root,
            env_file=args.env_file,
            expected_env_file=args.expected_env_file,
            launch_agent=None if args.no_launch_agent_check else args.launch_agent,
            env_template=env_template,
            client_ids_template=client_ids_template,
            overwrite=bool(args.overwrite),
        )
    except Exception as exc:
        report = Report(status="REVISE")
        report.add("REVISE", "visible_marketing_agents.error", str(exc))
        payload = report.as_dict(env_file_metadata_inspected=bool(args.env_file))
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe visible-agent setup claim yet.')}")
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
