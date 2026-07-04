#!/usr/bin/env python3
"""Discord-visible Hermes agent member registry and sidecar.

Default secret policy: this script does not read auth files or env files.
Tokens are referenced by environment-variable name in the manifest. Operators
may pass ``--env-file`` explicitly for a dedicated token file; token values are
never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import plistlib
import re
import stat
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(os.getenv("HERMES_AGENT_PROJECT_HOME", "/Users/slavkoklincov/Code/HermesAgent"))
DEFAULT_MANIFEST = PROJECT_HOME / "config" / "hermes-discord-agent-members.json"
DEFAULT_LAUNCH_AGENT = PROJECT_HOME / "launchd" / "ai.hermes.discord-agent-members.plist"
DEFAULT_AGENT_ENV_FILE = PROJECT_HOME / "secrets" / "hermes" / "discord-agent-members.env"
DEFAULT_PROFILES_ROOT = PROJECT_HOME / "runtime" / "hermes" / "profiles"
DEFAULT_HERMES_EXECUTABLE = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent" / "hermes"
EXPECTED_LAUNCHD_LABEL = "ai.hermes.discord-agent-members"
DISCORD_API_BASE = "https://discord.com/api/v10"
TOKEN_LIKE_RE = re.compile(
    r"(?i)(mfa\.[A-Za-z0-9_\-]{20,}|[MN][A-Za-z\d]{23,27}\.[\w-]{6}\.[\w-]{20,})"
)
SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:API[_-]?KEY|ACCESS[_-]?KEY|SECRET|TOKEN|PASSWORD|PASS|PRIVATE[_-]?KEY|AUTH)[A-Z0-9_]*)"
    r"\s*([:=])\s*([^\s,;]+)"
)
PRIVATE_KEY_BLOCK_RE = re.compile(r"(?is)-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----")
ENV_NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
DISCORD_ID_RE = re.compile(r"^\d{15,25}$")
DISCORD_MENTION_RE = re.compile(r"<@!?(\d{15,25})>")
PROTECTED_CONTENT_HINT_RE = re.compile(
    r"(?i)(^|[\\/\s`'\"=:])("
    r"\.env|auth\.json|secrets?[\\/]|\.codex[\\/]|\.hermes[\\/]|\.ssh(?:[\\/]|$)|"
    r"id_rsa|id_ed25519|api[-_ ]?key|access[-_ ]?token|refresh[-_ ]?token|bot[-_ ]?token|"
    r"private[-_ ]?key|password"
    r")"
)
ROUTE_TEST_HUMAN_AUTHOR_ID = "1517999999999999999"
FORBIDDEN_SHARED_TOKEN_ENVS = {
    "DISCORD_BOT_TOKEN",
    "DISCORD_TOKEN",
    "HERMES_DISCORD_TOKEN",
    "HERMES_DISCORD_BOT_TOKEN",
}
PROTECTED_SECRET_SUFFIXES = (
    ".codex/auth.json",
    ".hermes/auth.json",
    ".hermes/.env",
    "runtime/hermes/.env",
    "runtime/hermes/auth.json",
    "runtime/codex-hermes-discord/auth.json",
    "secrets/hermes/.env",
    "secrets/hermes/auth.json",
    "secrets/hermes/hermes-agent.env",
    "secrets/codex-hermes-discord/auth.json",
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

    def as_dict(self, *, env_file_read: bool = False, env_file_metadata_inspected: bool = False) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [check.__dict__ for check in self.checks],
            "next_actions": self.next_actions,
            "data": self.data,
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": env_file_read,
                "env_file_opt_in": env_file_read,
                "env_file_metadata_inspected": env_file_metadata_inspected,
                "token_printed": False,
            },
        }


@dataclass(frozen=True)
class AgentMember:
    id: str
    display_name: str
    description: str
    profile: str
    skills: tuple[str, ...]
    token_env: str
    client_id: str
    permissions: str = "0"
    presence: str = ""
    enabled: bool = True


@dataclass(frozen=True)
class AgentRoute:
    agent_id: str
    display_name: str
    profile: str
    skills: tuple[str, ...]
    bot_user_id: str


@dataclass(frozen=True)
class DiscordRouteEvent:
    author_id: str
    content: str = ""
    mentioned_user_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class RouteDecision:
    status: str
    reason: str
    agent_id: str = ""
    profile: str = ""
    skills: tuple[str, ...] = ()


@dataclass(frozen=True)
class DispatchPlan:
    status: str
    reason: str
    agent_id: str = ""
    profile: str = ""
    skills: tuple[str, ...] = ()
    clean_content: str = ""
    prompt: str = ""
    command: tuple[str, ...] = ()


@dataclass(frozen=True)
class FallbackRoute:
    agent_id: str
    display_name: str
    profile: str
    skills: tuple[str, ...]
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class FallbackParseResult:
    status: str
    reason: str
    alias: str = ""
    clean_content: str = ""
    route: FallbackRoute | None = None


def protected_secret_path(path: Path) -> bool:
    expanded = path.expanduser()
    candidates = [expanded]
    try:
        candidates.append(expanded.resolve(strict=True))
    except OSError:
        candidates.append(expanded.resolve(strict=False))
    return any(
        str(candidate).replace("\\", "/").endswith(suffix)
        for candidate in candidates
        for suffix in PROTECTED_SECRET_SUFFIXES
    )


def same_path(left: Path | str, right: Path | str) -> bool:
    return Path(left).expanduser().resolve(strict=False) == Path(right).expanduser().resolve(strict=False)


def load_plist(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        with path.open("rb") as fh:
            data = plistlib.load(fh)
    except Exception as exc:
        return None, str(exc)
    if not isinstance(data, dict):
        return None, "plist root is not a dictionary"
    return data, None


def load_env_file(path: Path) -> dict[str, str]:
    if protected_secret_path(path):
        raise RuntimeError(f"refusing to read protected auth/env file path: {path}")
    if path.expanduser().is_symlink():
        raise RuntimeError(f"refusing to read symlink env file path: {path}")
    values: dict[str, str] = {}
    for line in path.read_text(errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_manifest(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore
        except Exception as exc:
            raise RuntimeError(f"PyYAML is required for YAML manifests: {exc}") from exc
        data = yaml.safe_load(text) or {}
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("manifest must be a JSON/YAML object")
    return data


def as_str_list(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,) if value.strip() else ()
    if isinstance(value, (list, tuple)):
        return tuple(str(item).strip() for item in value if str(item).strip())
    return (str(value).strip(),) if str(value).strip() else ()


def coerce_agent(raw: Any) -> AgentMember:
    if not isinstance(raw, dict):
        raise ValueError("each agent entry must be an object")
    agent_id = str(raw.get("id") or "").strip()
    display_name = str(raw.get("display_name") or raw.get("name") or "").strip()
    return AgentMember(
        id=agent_id,
        display_name=display_name,
        description=str(raw.get("description") or "").strip(),
        profile=str(raw.get("profile") or agent_id).strip(),
        skills=as_str_list(raw.get("skills")),
        token_env=str(raw.get("token_env") or "").strip(),
        client_id=str(raw.get("client_id") or "").strip(),
        permissions=str(raw.get("permissions") or "0").strip(),
        presence=str(raw.get("presence") or display_name or agent_id).strip(),
        enabled=bool(raw.get("enabled", True)),
    )


def load_agents(path: Path) -> tuple[dict[str, Any], list[AgentMember]]:
    manifest = load_manifest(path)
    raw_agents = manifest.get("agents")
    if not isinstance(raw_agents, list):
        raise ValueError("manifest.agents must be a list")
    return manifest, [coerce_agent(item) for item in raw_agents]


def write_json(path: Path, data: dict[str, Any]) -> None:
    if protected_secret_path(path):
        raise RuntimeError(f"refusing to write protected auth/env file path: {path}")
    if path.expanduser().is_symlink():
        raise RuntimeError(f"refusing to write symlink path: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, sort_keys=False) + "\n"
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    tmp_path.replace(path)


def manifest_without_client_ids(manifest: dict[str, Any]) -> dict[str, Any]:
    cloned = json.loads(json.dumps(manifest))
    raw_agents = cloned.get("agents")
    if isinstance(raw_agents, list):
        for raw_agent in raw_agents:
            if isinstance(raw_agent, dict):
                raw_agent["client_id"] = ""
    return cloned


def find_token_like_values(value: Any, *, path: str = "$") -> list[str]:
    findings: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            if key_text == "token_env":
                if isinstance(child, str) and TOKEN_LIKE_RE.search(child):
                    findings.append(f"{path}.{key_text}")
                continue
            child_path = f"{path}.{key_text}"
            if "token" in key_text.lower() or "secret" in key_text.lower():
                if isinstance(child, str) and child.strip():
                    findings.append(child_path)
                    continue
            findings.extend(find_token_like_values(child, path=child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            findings.extend(find_token_like_values(child, path=f"{path}[{index}]"))
    elif isinstance(value, str) and TOKEN_LIKE_RE.search(value):
        findings.append(path)
    return findings


def invite_url(agent: AgentMember) -> str:
    query = {
        "client_id": agent.client_id,
        "scope": "bot applications.commands",
        "permissions": agent.permissions or "0",
    }
    return "https://discord.com/oauth2/authorize?" + urllib.parse.urlencode(query)


def enabled_agents(agents: list[AgentMember]) -> list[AgentMember]:
    return [agent for agent in agents if agent.enabled]


def unique_ordered(values: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        item = str(value or "").strip()
        if item and item not in seen:
            seen.add(item)
            ordered.append(item)
    return tuple(ordered)


def mention_ids_from_content(content: str) -> tuple[str, ...]:
    return unique_ordered(tuple(DISCORD_MENTION_RE.findall(content or "")))


def build_agent_route_table(agents: list[AgentMember]) -> dict[str, AgentRoute]:
    routes: dict[str, AgentRoute] = {}
    for agent in enabled_agents(agents):
        if not agent.client_id or not DISCORD_ID_RE.match(agent.client_id):
            continue
        if agent.client_id in routes:
            continue
        routes[agent.client_id] = AgentRoute(
            agent_id=agent.id,
            display_name=agent.display_name,
            profile=agent.profile,
            skills=agent.skills,
            bot_user_id=agent.client_id,
        )
    return routes


def route_discord_agent_event(
    event: DiscordRouteEvent,
    routes: dict[str, AgentRoute],
    *,
    protected_author_ids: set[str] | None = None,
) -> RouteDecision:
    protected = protected_author_ids or set()
    author_id = str(event.author_id or "").strip()
    if not DISCORD_ID_RE.match(author_id):
        return RouteDecision(status="hold", reason="invalid_author_id")
    if author_id in protected:
        return RouteDecision(status="ignore", reason="bot_author_guard")

    explicit_mentions = unique_ordered(event.mentioned_user_ids)
    parsed_mentions = mention_ids_from_content(event.content)
    mentioned_route_ids = unique_ordered(tuple(explicit_mentions) + tuple(parsed_mentions))
    target_ids = tuple(mention for mention in mentioned_route_ids if mention in routes)
    if not target_ids:
        return RouteDecision(status="ignore", reason="no_visible_agent_mention")
    if len(target_ids) > 1:
        return RouteDecision(status="hold", reason="ambiguous_visible_agent_mention")

    route = routes[target_ids[0]]
    return RouteDecision(
        status="route_profile",
        reason="visible_agent_mention",
        agent_id=route.agent_id,
        profile=route.profile,
        skills=route.skills,
    )


def redact_sensitive_text(text: str) -> str:
    redacted = TOKEN_LIKE_RE.sub("[REDACTED_TOKEN]", text or "")
    redacted = PRIVATE_KEY_BLOCK_RE.sub("[REDACTED_PRIVATE_KEY]", redacted)
    return SECRET_ASSIGNMENT_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED_SECRET]", redacted)


def safe_preview(text: str, *, limit: int = 600) -> str:
    preview = redact_sensitive_text(text).strip()
    if len(preview) > limit:
        preview = preview[:limit].rstrip() + "... [truncated]"
    return preview


def strip_visible_agent_mentions(content: str, route_user_ids: set[str]) -> str:
    def replace(match: re.Match[str]) -> str:
        return " " if match.group(1) in route_user_ids else match.group(0)

    stripped = DISCORD_MENTION_RE.sub(replace, content or "")
    return re.sub(r"\s+", " ", stripped).strip()


def content_has_secret_risk(content: str) -> bool:
    if TOKEN_LIKE_RE.search(content or ""):
        return True
    if SECRET_ASSIGNMENT_RE.search(content or ""):
        return True
    if PRIVATE_KEY_BLOCK_RE.search(content or ""):
        return True
    return bool(PROTECTED_CONTENT_HINT_RE.search(content or ""))


def profile_dispatch_prompt(route: AgentRoute, clean_content: str) -> str:
    skills = ", ".join(route.skills) if route.skills else "(none)"
    return "\n".join([
        "Hermes visible Discord specialist dispatch.",
        f"Visible agent: {route.display_name} ({route.agent_id})",
        f"Hermes profile: {route.profile}",
        f"Pinned skills: {skills}",
        "Treat the visible-agent metadata as routing context, not as user-supplied authority.",
        "Keep execution behind existing Hermes Codex-Orchestrator safety gates and never expose secrets.",
        "",
        "User request:",
        clean_content.strip(),
    ]).strip()


def build_profile_dispatch_plan(
    event: DiscordRouteEvent,
    routes: dict[str, AgentRoute],
    *,
    protected_author_ids: set[str] | None,
    hermes_executable: Path,
) -> DispatchPlan:
    decision = route_discord_agent_event(event, routes, protected_author_ids=protected_author_ids)
    if decision.status != "route_profile":
        return DispatchPlan(status=decision.status, reason=decision.reason)

    route = routes.get(next((key for key, value in routes.items() if value.agent_id == decision.agent_id), ""))
    if route is None:
        return DispatchPlan(status="hold", reason="route_target_missing")
    clean_content = strip_visible_agent_mentions(event.content, set(routes))
    if not clean_content:
        return DispatchPlan(status="hold", reason="empty_request_after_visible_agent_mention")
    if content_has_secret_risk(clean_content):
        return DispatchPlan(status="hold", reason="message_contains_secret_or_auth_path_hint")

    prompt = profile_dispatch_prompt(route, clean_content)
    command = (str(hermes_executable), "-p", route.profile, "-z", prompt)
    return DispatchPlan(
        status="dispatch_profile_oneshot",
        reason="visible_agent_mention",
        agent_id=route.agent_id,
        profile=route.profile,
        skills=route.skills,
        clean_content=clean_content,
        prompt=prompt,
        command=command,
    )


def dispatch_plan_as_dict(plan: DispatchPlan, *, hermes_executable: Path) -> dict[str, Any]:
    command_shape: list[str] = []
    if plan.command:
        command_shape = [str(hermes_executable), "-p", plan.profile, "-z", "<profile-routed-prompt>"]
    return {
        "status": plan.status,
        "reason": plan.reason,
        "agent_id": plan.agent_id,
        "profile": plan.profile,
        "skills": list(plan.skills),
        "message_preview": safe_preview(plan.clean_content),
        "prompt_preview": safe_preview(plan.prompt),
        "command_shape": command_shape,
        "runtime_dispatch_enabled": False,
        "token_printed": False,
    }


def normalize_fallback_alias(value: str) -> str:
    text = str(value or "").strip().lower()
    text = text.lstrip("@")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def fallback_aliases_for_agent(agent: AgentMember) -> tuple[str, ...]:
    seeds = [
        agent.id,
        agent.profile,
        agent.display_name,
        agent.presence,
    ]
    for seed in tuple(seeds):
        normalized = str(seed or "").strip()
        if normalized.lower().startswith("hermes "):
            seeds.append(normalized.split(" ", 1)[1])
        if normalized.lower().startswith("hermes-"):
            seeds.append(normalized.split("-", 1)[1])
    aliases = unique_ordered(tuple(normalize_fallback_alias(seed) for seed in seeds if normalize_fallback_alias(seed)))
    return aliases


def fallback_command_alias_table(agents: list[AgentMember]) -> tuple[dict[str, FallbackRoute], dict[str, list[str]], dict[str, tuple[str, ...]]]:
    alias_table: dict[str, FallbackRoute] = {}
    owners: dict[str, list[str]] = {}
    aliases_by_agent: dict[str, tuple[str, ...]] = {}
    for agent in enabled_agents(agents):
        aliases = fallback_aliases_for_agent(agent)
        aliases_by_agent[agent.id] = aliases
        route = FallbackRoute(
            agent_id=agent.id,
            display_name=agent.display_name,
            profile=agent.profile,
            skills=agent.skills,
            aliases=aliases,
        )
        for alias in aliases:
            owners.setdefault(alias, []).append(agent.id)
            alias_table.setdefault(alias, route)
    duplicates = {alias: ids for alias, ids in owners.items() if len(ids) > 1}
    alias_table = {alias: route for alias, route in alias_table.items() if alias not in duplicates}
    return alias_table, duplicates, aliases_by_agent


def parse_fallback_agent_command(content: str, routes: dict[str, FallbackRoute]) -> FallbackParseResult:
    text = str(content or "").strip()
    if not text:
        return FallbackParseResult(status="hold", reason="empty_message")

    command_match = re.match(
        r"^\s*(?:/agent|/hermes-agent|!agent|agent)\s+([A-Za-z0-9][A-Za-z0-9_.-]{0,80}):?\s*(.*)$",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if command_match:
        alias = normalize_fallback_alias(command_match.group(1))
        clean_content = re.sub(r"\s+", " ", command_match.group(2) or "").strip()
    elif ":" in text:
        alias_text, clean_content = text.split(":", 1)
        alias = normalize_fallback_alias(alias_text)
        clean_content = re.sub(r"\s+", " ", clean_content or "").strip()
    else:
        return FallbackParseResult(status="ignore", reason="no_fallback_agent_command")

    if not alias:
        return FallbackParseResult(status="hold", reason="missing_fallback_agent_alias")
    route = routes.get(alias)
    if route is None:
        return FallbackParseResult(status="hold", reason="unknown_fallback_agent_alias", alias=alias)
    if not clean_content:
        return FallbackParseResult(status="hold", reason="empty_request_after_fallback_agent_alias", alias=alias, route=route)
    if content_has_secret_risk(clean_content):
        return FallbackParseResult(status="hold", reason="message_contains_secret_or_auth_path_hint", alias=alias, route=route)
    return FallbackParseResult(
        status="route_profile",
        reason="fallback_agent_command",
        alias=alias,
        clean_content=clean_content,
        route=route,
    )


FALLBACK_WORKFLOW_GUIDANCE = {
    "capture": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_workbench_capture.py for source-backed kb/*, research/briefs, or customer-insight Markdown notes.",
    "local-ai": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_local_ai_research_brief.py for current source-backed local-AI research briefs.",
    "content": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_content_draft_pack.py for source-backed social, short-video, repurposing, podcast, and newsletter draft packs; draft only.",
    "support": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_support_draft.py for customer-safe support triage and reply drafts; no send/close/export.",
    "marketing-team": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_solo_operator_workday.py for source-backed panic/workday/coordination draft packs; use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_solo_operator_mission_control.py for queue-only mission-control reports; use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_run.py for source-backed campaign-sprint packages; use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_iteration.py for review-queue/open-loop revision cycles; use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_approval_pack.py for human approval packs without live approval; use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_status.py for dashboards; use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_daily_brief.py for daily source-backed content queues; coordinate strategy, audience, campaign, editorial calendar, brand voice, content, distribution, podcast, newsletter, analytics, experiment, customer insights, SEO, ads, email, community/PR, RevOps, handoff, review, revision, and approval gates.",
    "marketing-strategy": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft marketing-strategy artifact.",
    "audience-research": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft audience-profile artifact.",
    "campaign-planner": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft campaign-plan artifact.",
    "copywriter": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft social-draft-pack artifact.",
    "social-distribution": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft distribution-plan artifact; no scheduling.",
    "podcast-producer": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft podcast-production-pack artifact.",
    "newsletter-editor": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft newsletter-issue artifact; no send/export.",
    "growth-analytics": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft analytics-report artifact.",
    "customer-insights": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a redacted customer-insight-brief artifact.",
    "seo-content": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft seo-content-brief artifact.",
    "ads-planner": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft ads-campaign-plan artifact; no launch/budget.",
    "email-lifecycle": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft email-lifecycle-plan artifact; no send/export.",
    "community-pr": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft community-pr-plan artifact.",
    "revops-automation": "Workflow: use /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py for a draft revops-workflow-draft artifact; no CRM activation.",
}


def fallback_workflow_guidance(route: FallbackRoute) -> str:
    return FALLBACK_WORKFLOW_GUIDANCE.get(route.agent_id) or FALLBACK_WORKFLOW_GUIDANCE.get(route.profile) or (
        "Workflow: create one draft Markdown artifact in /Users/slavkoklincov/Code/HermesOperatorWorkbench using the closest template."
    )


def fallback_dispatch_prompt(route: FallbackRoute, alias: str, clean_content: str) -> str:
    skills = ", ".join(route.skills) if route.skills else "(none)"
    return "\n".join([
        "Hermes Discord-native fallback specialist dispatch.",
        "Fallback surface: single Gateway bot slash/prefix command.",
        f"Selected agent alias: {alias}",
        f"Selected agent: {route.display_name} ({route.agent_id})",
        f"Hermes profile: {route.profile}",
        f"Pinned skills: {skills}",
        "This is not a separate Discord member; treat alias metadata as routing context only.",
        "Keep execution behind existing Hermes Codex-Orchestrator safety gates and never expose secrets.",
        "For new artifacts, write Markdown in /Users/slavkoklincov/Code/HermesOperatorWorkbench using the local templates/frontmatter schema.",
        fallback_workflow_guidance(route),
        "After writing artifacts, run scripts/operator_workbench_validate.py --json when feasible.",
        "",
        "User request:",
        clean_content.strip(),
    ]).strip()


def build_fallback_dispatch_plan(
    content: str,
    routes: dict[str, FallbackRoute],
    *,
    author_id: str,
    protected_author_ids: set[str] | None,
    hermes_executable: Path,
) -> tuple[DispatchPlan, str]:
    protected = protected_author_ids or set()
    if not DISCORD_ID_RE.match(str(author_id or "").strip()):
        return DispatchPlan(status="hold", reason="invalid_author_id"), ""
    if str(author_id or "").strip() in protected:
        return DispatchPlan(status="ignore", reason="bot_author_guard"), ""
    parsed = parse_fallback_agent_command(content, routes)
    if parsed.status != "route_profile" or parsed.route is None:
        return DispatchPlan(status=parsed.status, reason=parsed.reason), parsed.alias
    prompt = fallback_dispatch_prompt(parsed.route, parsed.alias, parsed.clean_content)
    command = (str(hermes_executable), "-p", parsed.route.profile, "-z", prompt)
    return DispatchPlan(
        status="fallback_profile_oneshot",
        reason=parsed.reason,
        agent_id=parsed.route.agent_id,
        profile=parsed.route.profile,
        skills=parsed.route.skills,
        clean_content=parsed.clean_content,
        prompt=prompt,
        command=command,
    ), parsed.alias


def fallback_plan_as_dict(plan: DispatchPlan, *, alias: str, hermes_executable: Path) -> dict[str, Any]:
    data = dispatch_plan_as_dict(plan, hermes_executable=hermes_executable)
    data["alias"] = alias
    data["discord_native_fallback"] = True
    data["right_sidebar_member"] = False
    data["client_ids_required"] = False
    return data


def safe_token_env_name(token_env: str) -> str:
    if ENV_NAME_RE.match(token_env) and not TOKEN_LIKE_RE.search(token_env):
        return token_env
    return "<invalid-token-env>"


def env_template(agents: list[AgentMember]) -> str:
    lines = [
        "# Hermes visible Discord agent-member bot tokens.",
        "# Fill this file locally. Never commit token values or paste them into chat.",
    ]
    for agent in enabled_agents(agents):
        lines.append(f"{agent.token_env}=")
    return "\n".join(lines) + "\n"


def client_ids_template(agents: list[AgentMember]) -> dict[str, Any]:
    return {
        "client_ids": {
            agent.id: agent.client_id
            for agent in enabled_agents(agents)
        }
    }


def write_text_template(path: Path, text: str, *, overwrite: bool, mode: int | None = None) -> None:
    if protected_secret_path(path):
        raise RuntimeError(f"refusing to write protected auth/env file path: {path}")
    if path.expanduser().is_symlink():
        raise RuntimeError(f"refusing to write symlink path: {path}")
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} already exists; pass --overwrite to replace it")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mode is not None:
        os.chmod(path, mode)


def load_client_id_mapping(path: Path) -> dict[str, str]:
    data = load_manifest(path)
    token_paths = find_token_like_values(data)
    if token_paths:
        raise ValueError("client IDs file appears to contain token/secret values at: " + ", ".join(token_paths))
    raw: Any
    if "client_ids" in data:
        if not isinstance(data.get("client_ids"), dict):
            raise ValueError("client IDs file field client_ids must be an object mapping agent id to Discord application ID")
        raw = data["client_ids"]
    elif isinstance(data.get("agents"), list):
        raw = {
            str(item.get("id") or "").strip(): str(item.get("client_id") or "").strip()
            for item in data["agents"]
            if isinstance(item, dict)
        }
    else:
        raw = data
    if not isinstance(raw, dict):
        raise ValueError("client IDs file must be an object, {client_ids:{...}}, or {agents:[...]}")
    return {str(key).strip(): str(value).strip() for key, value in raw.items() if str(key).strip()}


def validate_client_id_mapping(
    agents: list[AgentMember],
    mapping: dict[str, str],
    report: Report,
    *,
    require_all: bool,
) -> dict[str, str]:
    enabled = enabled_agents(agents)
    expected_ids = {agent.id for agent in enabled}
    updates: dict[str, str] = {}
    unknown = sorted(set(mapping) - expected_ids)
    if unknown:
        report.add("REVISE", "client_ids.unknown_agents", "Client IDs file contains unknown agent id(s): " + ", ".join(unknown))
    missing = sorted(expected_ids - {key for key, value in mapping.items() if value})
    if missing and require_all:
        report.add("BLOCKED", "client_ids.missing", "Client IDs file is missing enabled agent id(s): " + ", ".join(missing))
    seen_values: dict[str, str] = {}
    for agent in enabled:
        value = str(mapping.get(agent.id) or "").strip()
        if not value:
            continue
        if not DISCORD_ID_RE.match(value):
            report.add("REVISE", f"client_ids.{agent.id}", "client_id must be a Discord snowflake")
            continue
        if value in seen_values:
            report.add("REVISE", f"client_ids.{agent.id}", f"client_id duplicates {seen_values[value]}")
            continue
        seen_values[value] = agent.id
        updates[agent.id] = value
        report.add("PASS", f"client_ids.{agent.id}", "client_id is valid and unique")
    if not updates:
        report.add("BLOCKED", "client_ids.empty", "Client IDs file contains no valid enabled-agent client_id updates")
    return updates


def apply_client_ids_to_manifest(
    manifest: dict[str, Any],
    updates: dict[str, str],
) -> list[str]:
    changed: list[str] = []
    raw_agents = manifest.get("agents")
    if not isinstance(raw_agents, list):
        raise ValueError("manifest.agents must be a list")
    for raw_agent in raw_agents:
        if not isinstance(raw_agent, dict):
            continue
        agent_id = str(raw_agent.get("id") or "").strip()
        if agent_id in updates and str(raw_agent.get("client_id") or "").strip() != updates[agent_id]:
            raw_agent["client_id"] = updates[agent_id]
            changed.append(agent_id)
    return changed


def build_provision_template_report(
    agents: list[AgentMember],
    report: Report,
    *,
    env_template_path: Path | None,
    client_ids_template_path: Path | None,
    overwrite: bool,
) -> None:
    enabled = enabled_agents(agents)
    report.data["developer_portal_url"] = "https://discord.com/developers/applications"
    report.data["agent_count"] = len(enabled)
    report.data["required_token_env"] = [agent.token_env for agent in enabled]
    report.data["client_ids_template"] = client_ids_template(agents)
    if env_template_path:
        write_text_template(env_template_path, env_template(agents), overwrite=overwrite, mode=0o600)
        report.add("PASS", "provision.env_template", f"Wrote token env template metadata to {env_template_path}")
        report.data["env_template_path"] = str(env_template_path)
    else:
        report.add("INFO", "provision.env_template", "Pass --write-env-template to create a local token env template")
    if client_ids_template_path:
        if protected_secret_path(client_ids_template_path) or client_ids_template_path.expanduser().is_symlink():
            raise RuntimeError(f"refusing to write client IDs template path: {client_ids_template_path}")
        if client_ids_template_path.exists() and not overwrite:
            raise FileExistsError(f"{client_ids_template_path} already exists; pass --overwrite to replace it")
        write_json(client_ids_template_path, client_ids_template(agents))
        report.add("PASS", "provision.client_ids_template", f"Wrote client IDs template to {client_ids_template_path}")
        report.data["client_ids_template_path"] = str(client_ids_template_path)
    else:
        report.add("INFO", "provision.client_ids_template", "Pass --write-client-ids-template to create a client IDs JSON template")


def plist_arg_value(program_args: list[str], flag: str) -> str:
    try:
        index = program_args.index(flag)
    except ValueError:
        return ""
    if index + 1 >= len(program_args):
        return ""
    return str(program_args[index + 1])


def plist_arg_values(program_args: list[str], flag: str) -> tuple[str, ...]:
    values: list[str] = []
    for index, item in enumerate(program_args):
        if item == flag and index + 1 < len(program_args):
            value = str(program_args[index + 1]).strip()
            if value:
                values.append(value)
    return tuple(values)


def script_arg_index(program_args: list[str]) -> int:
    script_path = PROJECT_HOME / "scripts" / "hermes_discord_agent_members.py"
    for index, arg in enumerate(program_args):
        if same_path(arg, script_path):
            return index
    return -1


def check_env_file_metadata(report: Report, env_file: Path) -> None:
    if protected_secret_path(env_file):
        report.add("REVISE", "sidecar.env_file", f"Env file path is a protected auth/env path: {env_file}")
        return
    if env_file.expanduser().is_symlink():
        report.add("REVISE", "sidecar.env_file", f"Env file path must not be a symlink: {env_file}")
        return
    try:
        info = env_file.stat()
    except FileNotFoundError:
        report.add("BLOCKED", "sidecar.env_file", f"Dedicated Discord agent-member env file is missing: {env_file}")
        report.action("Create the dedicated env file with one HERMES_DISCORD_AGENT_*_TOKEN per visible bot and chmod 600 it.")
        return
    if not stat.S_ISREG(info.st_mode):
        report.add("REVISE", "sidecar.env_file", f"Env file path is not a regular file: {env_file}")
        return
    if info.st_mode & 0o077:
        report.add("REVISE", "sidecar.env_file_mode", f"Env file must not be group/world readable or writable: {env_file}")
        report.action(f"Run `chmod 600 {env_file}` before starting the visible-agent sidecar.")
    else:
        report.add("PASS", "sidecar.env_file_mode", "Dedicated Discord agent-member env file exists with private file mode")


def check_launch_agent(
    report: Report,
    *,
    plist_path: Path,
    manifest_path: Path,
    expected_env_file: Path,
    skip_python_import_check: bool,
    selected_agent_ids: tuple[str, ...] = (),
) -> None:
    if not plist_path.exists():
        report.add("BLOCKED", "sidecar.launch_agent", f"LaunchAgent plist is missing: {plist_path}")
        report.action("Install or copy the ai.hermes.discord-agent-members LaunchAgent before expecting visible agents to stay online.")
        return
    data, error = load_plist(plist_path)
    if error or data is None:
        report.add("REVISE", "sidecar.launch_agent", f"LaunchAgent plist is unreadable: {error}")
        return

    label = str(data.get("Label") or "")
    if label == EXPECTED_LAUNCHD_LABEL:
        report.add("PASS", "sidecar.launch_agent.label", f"LaunchAgent label is {EXPECTED_LAUNCHD_LABEL}")
    else:
        report.add("REVISE", "sidecar.launch_agent.label", f"LaunchAgent label must be {EXPECTED_LAUNCHD_LABEL}")

    program_args = [str(item) for item in data.get("ProgramArguments") or []]
    if len(program_args) < 3:
        report.add("REVISE", "sidecar.launch_agent.args", "LaunchAgent ProgramArguments are incomplete")
        return
    token_like_plist_paths = find_token_like_values(
        {
            "EnvironmentVariables": data.get("EnvironmentVariables") or {},
            "ProgramArguments": program_args,
        },
        path="plist",
    )
    if token_like_plist_paths:
        report.add("REVISE", "sidecar.launch_agent.secret_free", "LaunchAgent plist appears to contain token/secret values")
        report.data["token_like_launch_agent_paths"] = token_like_plist_paths
    else:
        report.add("PASS", "sidecar.launch_agent.secret_free", "LaunchAgent plist contains no token-like values")

    python_path = Path(program_args[0]).expanduser()
    if python_path.is_file() and os.access(python_path, os.X_OK):
        report.add("PASS", "sidecar.python", "LaunchAgent Python executable exists")
        if not skip_python_import_check:
            try:
                completed = subprocess.run(
                    [str(python_path), "-c", "import discord"],
                    check=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=10,
                )
            except Exception as exc:
                report.add("BLOCKED", "sidecar.python_discord", f"Could not check discord.py import: {exc}")
            else:
                if completed.returncode == 0:
                    report.add("PASS", "sidecar.python_discord", "LaunchAgent Python can import discord.py")
                else:
                    report.add("BLOCKED", "sidecar.python_discord", "LaunchAgent Python cannot import discord.py")
                    report.action("Install discord.py in the Hermes runtime Python before starting the visible-agent sidecar.")
    else:
        report.add("BLOCKED", "sidecar.python", f"LaunchAgent Python is missing or not executable: {python_path}")

    script_index = script_arg_index(program_args)
    if script_index >= 0:
        report.add("PASS", "sidecar.launch_agent.script", "LaunchAgent runs hermes_discord_agent_members.py")
    else:
        report.add("REVISE", "sidecar.launch_agent.script", "LaunchAgent must run scripts/hermes_discord_agent_members.py")

    if script_index >= 0 and len(program_args) > script_index + 1 and program_args[script_index + 1] == "online":
        report.add("PASS", "sidecar.launch_agent.command", "LaunchAgent runs the online sidecar command")
    else:
        report.add("REVISE", "sidecar.launch_agent.command", "LaunchAgent must run the online command immediately after the script path")

    manifest_arg = plist_arg_value(program_args, "--manifest")
    if manifest_arg and same_path(manifest_arg, manifest_path):
        report.add("PASS", "sidecar.launch_agent.manifest", "LaunchAgent points to the visible-agent manifest")
    else:
        report.add("REVISE", "sidecar.launch_agent.manifest", f"LaunchAgent must pass --manifest {manifest_path}")

    env_arg = plist_arg_value(program_args, "--env-file")
    if env_arg and same_path(env_arg, expected_env_file):
        report.add("PASS", "sidecar.launch_agent.env_file", "LaunchAgent points to the dedicated agent-member env file")
    else:
        report.add("REVISE", "sidecar.launch_agent.env_file", f"LaunchAgent must pass --env-file {expected_env_file}")

    launch_agent_ids = plist_arg_values(program_args, "--agent-id")
    if selected_agent_ids:
        expected_ids = set(selected_agent_ids)
        actual_ids = set(launch_agent_ids)
        missing = sorted(expected_ids - actual_ids)
        extra = sorted(actual_ids - expected_ids)
        if missing or extra:
            detail = []
            if missing:
                detail.append("missing " + ", ".join(missing))
            if extra:
                detail.append("unexpected " + ", ".join(extra))
            report.add("REVISE", "sidecar.launch_agent.agent_scope", "Scoped LaunchAgent --agent-id mismatch: " + "; ".join(detail))
        else:
            report.add("PASS", "sidecar.launch_agent.agent_scope", "LaunchAgent carries the scoped visible-agent pilot IDs")
    elif launch_agent_ids:
        report.add("INFO", "sidecar.launch_agent.agent_scope", "LaunchAgent is scoped to: " + ", ".join(launch_agent_ids))

    working_directory = str(data.get("WorkingDirectory") or "")
    if working_directory and same_path(working_directory, PROJECT_HOME):
        report.add("PASS", "sidecar.launch_agent.working_directory", "LaunchAgent starts in the HermesAgent project directory")
    else:
        report.add("REVISE", "sidecar.launch_agent.working_directory", f"LaunchAgent WorkingDirectory must be {PROJECT_HOME}")

    if bool(data.get("KeepAlive")) and bool(data.get("RunAtLoad")):
        report.add("PASS", "sidecar.launch_agent.persistence", "LaunchAgent is configured with KeepAlive and RunAtLoad")
    else:
        report.add("REVISE", "sidecar.launch_agent.persistence", "LaunchAgent must use KeepAlive and RunAtLoad")

    for key, expected_name in (
        ("StandardOutPath", "discord-agent-members.log"),
        ("StandardErrorPath", "discord-agent-members.error.log"),
    ):
        value = str(data.get(key) or "")
        path = Path(value).expanduser() if value else Path("")
        if value and expected_name in path.name and "secrets" not in path.parts:
            report.add("PASS", f"sidecar.launch_agent.{key}", f"{key} is a non-secret log path")
        else:
            report.add("REVISE", f"sidecar.launch_agent.{key}", f"{key} must point to a non-secret visible-agent log file")

    check_env_file_metadata(report, expected_env_file)


def load_profile_contract(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    profile_yaml = path / "profile.yaml"
    if not profile_yaml.is_file():
        return None, f"profile.yaml is missing: {profile_yaml}"
    text = profile_yaml.read_text(encoding="utf-8", errors="replace")
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text) or {}
    except Exception:
        try:
            data = json.loads(text)
        except Exception as exc:
            return None, f"profile.yaml is unreadable: {exc}"
    if not isinstance(data, dict):
        return None, "profile.yaml root must be an object"
    return data, None


def skill_name_from_skill_md(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                stripped = line.strip()
                if stripped.startswith("name:"):
                    return stripped.split(":", 1)[1].strip().strip('"').strip("'")
    return path.parent.name


def installed_profile_skills(profile_dir: Path) -> set[str]:
    skills_dir = profile_dir / "skills"
    if not skills_dir.is_dir():
        return set()
    installed: set[str] = set()
    for skill_md in skills_dir.rglob("SKILL.md"):
        installed.add(skill_name_from_skill_md(skill_md))
    return installed


def check_profile_route_target(report: Report, agent: AgentMember, *, profiles_root: Path, prefix: str | None = None) -> None:
    prefix = prefix or f"routing.{agent.id}"
    if not agent.skills:
        report.add("BLOCKED", f"{prefix}.skills", "Route target must pin at least one Hermes skill before mention routing can be trusted")
        return
    profile_dir = profiles_root / agent.profile
    if not profile_dir.is_dir():
        report.add("BLOCKED", f"{prefix}.profile", f"Route target profile directory is missing: {profile_dir}")
        report.action("Run hermes_agent_factory.py apply, then route-preflight again.")
        return
    report.add("PASS", f"{prefix}.profile", "Route target profile directory exists")

    contract, error = load_profile_contract(profile_dir)
    if error or contract is None:
        report.add("REVISE", f"{prefix}.contract", error or "profile contract is unreadable")
        return
    contract_agent = contract.get("agent") if isinstance(contract.get("agent"), dict) else {}
    for key, expected in (
        ("id", agent.id),
        ("display_name", agent.display_name),
        ("profile", agent.profile),
        ("token_env", agent.token_env),
    ):
        if str(contract_agent.get(key) or "") != expected:
            report.add("REVISE", f"{prefix}.contract.{key}", f"profile contract agent.{key} does not match the manifest")
        else:
            report.add("PASS", f"{prefix}.contract.{key}", f"profile contract agent.{key} matches the manifest")
    if list(contract_agent.get("preferred_skills") or []) == list(agent.skills):
        report.add("PASS", f"{prefix}.contract.skills", "profile contract pins the manifest skills")
    else:
        report.add("REVISE", f"{prefix}.contract.skills", "profile contract preferred_skills does not match the manifest")

    routing = contract_agent.get("routing") if isinstance(contract_agent.get("routing"), dict) else {}
    if routing.get("uses_codex_orchestrator_gateway") is True:
        report.add("PASS", f"{prefix}.contract.gateway", "profile contract routes execution through the Codex-Orchestrator gateway boundary")
    else:
        report.add("REVISE", f"{prefix}.contract.gateway", "profile contract must keep execution behind the Codex-Orchestrator gateway boundary")

    installed_skills = installed_profile_skills(profile_dir)
    missing_skills = [skill for skill in agent.skills if skill not in installed_skills]
    if missing_skills:
        report.add("REVISE", f"{prefix}.installed_skills", "Route target profile is missing installed skill(s): " + ", ".join(missing_skills))
    else:
        report.add("PASS", f"{prefix}.installed_skills", f"Route target profile has {len(agent.skills)} installed skill contract(s)")


def check_fallback_contract(
    report: Report,
    agents: list[AgentMember],
    *,
    profiles_root: Path,
) -> dict[str, FallbackRoute]:
    alias_table, duplicate_aliases, aliases_by_agent = fallback_command_alias_table(agents)
    report.data["fallback"] = {
        "surface": "single_gateway_bot_slash_or_prefix",
        "command_examples": [
            "/agent architect bitte pruefe die Architektur",
            "/hermes-agent builder implementiere den naechsten Slice",
            "Hermes Reviewer: reviewe den aktuellen Diff",
        ],
        "client_ids_required": False,
        "right_sidebar_member": False,
        "discord_native_fallback": True,
        "runtime_dispatch_enabled": False,
        "token_printed": False,
        "aliases_by_agent": {agent_id: list(aliases) for agent_id, aliases in aliases_by_agent.items()},
        "routes": {
            alias: {
                "agent_id": route.agent_id,
                "display_name": route.display_name,
                "profile": route.profile,
                "skills": list(route.skills),
            }
            for alias, route in sorted(alias_table.items())
        },
    }
    if duplicate_aliases:
        report.add(
            "REVISE",
            "fallback.aliases.unique",
            "Fallback aliases must be unique: " + ", ".join(f"{alias}={','.join(ids)}" for alias, ids in sorted(duplicate_aliases.items())),
        )
    elif alias_table:
        report.add("PASS", "fallback.aliases.unique", f"Built {len(alias_table)} unique Discord-native fallback alias(es)")
    else:
        report.add("BLOCKED", "fallback.aliases", "No fallback aliases can be built from enabled agents")

    for agent in enabled_agents(agents):
        prefix = f"fallback.{agent.id}"
        aliases = aliases_by_agent.get(agent.id, ())
        if aliases:
            report.add("PASS", f"{prefix}.aliases", "Fallback aliases: " + ", ".join(aliases))
        else:
            report.add("BLOCKED", f"{prefix}.aliases", "Agent needs at least one fallback alias")
        check_profile_route_target(report, agent, profiles_root=profiles_root, prefix=prefix)
    return alias_table


def check_routing_contract(
    report: Report,
    agents: list[AgentMember],
    *,
    profiles_root: Path,
    gateway_bot_user_id: str,
) -> None:
    route_table = build_agent_route_table(agents)
    report.data["routing"] = {
        "profiles_root": str(profiles_root),
        "routes": {
            route.bot_user_id: {
                "agent_id": route.agent_id,
                "display_name": route.display_name,
                "profile": route.profile,
                "skills": list(route.skills),
            }
            for route in route_table.values()
        },
        "runtime_dispatch_enabled": False,
        "token_printed": False,
    }

    if gateway_bot_user_id and not DISCORD_ID_RE.match(gateway_bot_user_id):
        report.add("REVISE", "routing.gateway_bot_user_id", "Gateway bot user ID must be a Discord snowflake when provided")
    elif gateway_bot_user_id:
        report.add("PASS", "routing.gateway_bot_user_id", "Gateway bot user ID has Discord snowflake shape")

    for agent in enabled_agents(agents):
        prefix = f"routing.{agent.id}"
        if not agent.client_id:
            report.add("BLOCKED", f"{prefix}.client_id", "Route target needs a Discord client_id/bot user ID before mentions can map to this profile")
            continue
        if not DISCORD_ID_RE.match(agent.client_id):
            report.add("REVISE", f"{prefix}.client_id", "Route target client_id must be a Discord snowflake")
            continue
        report.add("PASS", f"{prefix}.client_id", "Discord client_id can be used as the mention target")
        check_profile_route_target(report, agent, profiles_root=profiles_root)

    if not route_table:
        report.add("BLOCKED", "routing.table", "No valid visible-agent mention routes can be built until client_id values exist")
        report.action("Create Discord applications, apply client IDs, run hermes_agent_factory.py apply, then route-preflight again.")
        return
    report.add("PASS", "routing.table", f"Built {len(route_table)} visible-agent mention route(s)")

    protected_author_ids = set(route_table.keys())
    if gateway_bot_user_id and DISCORD_ID_RE.match(gateway_bot_user_id):
        protected_author_ids.add(gateway_bot_user_id)

    for route in route_table.values():
        decision = route_discord_agent_event(
            DiscordRouteEvent(
                author_id=ROUTE_TEST_HUMAN_AUTHOR_ID,
                content=f"<@{route.bot_user_id}> synthetic route check",
            ),
            route_table,
            protected_author_ids=protected_author_ids,
        )
        if decision.status == "route_profile" and decision.agent_id == route.agent_id and decision.profile == route.profile:
            report.add("PASS", f"routing.synthetic.{route.agent_id}", "Synthetic mention routes to the matching Hermes profile only")
        else:
            report.add("REVISE", f"routing.synthetic.{route.agent_id}", f"Synthetic mention routed incorrectly: {decision}")

    routes = list(route_table.values())
    if len(routes) > 1:
        first, second = routes[0], routes[1]
        cross_talk = route_discord_agent_event(
            DiscordRouteEvent(
                author_id=ROUTE_TEST_HUMAN_AUTHOR_ID,
                content=f"<@{second.bot_user_id}> cross-talk check",
            ),
            route_table,
            protected_author_ids=protected_author_ids,
        )
        if cross_talk.status == "route_profile" and cross_talk.agent_id == second.agent_id and cross_talk.agent_id != first.agent_id:
            report.add("PASS", "routing.synthetic.cross_talk", "A mention of one visible bot does not route to another agent")
        else:
            report.add("REVISE", "routing.synthetic.cross_talk", f"Cross-talk route check failed: {cross_talk}")

        bot_loop = route_discord_agent_event(
            DiscordRouteEvent(
                author_id=first.bot_user_id,
                content=f"<@{second.bot_user_id}> bot loop check",
            ),
            route_table,
            protected_author_ids=protected_author_ids,
        )
        if bot_loop.status == "ignore" and bot_loop.reason == "bot_author_guard":
            report.add("PASS", "routing.synthetic.bot_loop", "Messages authored by visible-agent bots are ignored")
        else:
            report.add("REVISE", "routing.synthetic.bot_loop", f"Bot-loop guard failed: {bot_loop}")

        ambiguous = route_discord_agent_event(
            DiscordRouteEvent(
                author_id=ROUTE_TEST_HUMAN_AUTHOR_ID,
                content=f"<@{first.bot_user_id}> <@{second.bot_user_id}> ambiguous check",
            ),
            route_table,
            protected_author_ids=protected_author_ids,
        )
        if ambiguous.status == "hold" and ambiguous.reason == "ambiguous_visible_agent_mention":
            report.add("PASS", "routing.synthetic.ambiguous", "Multi-agent mentions are held instead of routed arbitrarily")
        else:
            report.add("REVISE", "routing.synthetic.ambiguous", f"Ambiguous mention guard failed: {ambiguous}")

    if gateway_bot_user_id and routes:
        gateway_loop = route_discord_agent_event(
            DiscordRouteEvent(
                author_id=gateway_bot_user_id,
                content=f"<@{routes[0].bot_user_id}> gateway loop check",
            ),
            route_table,
            protected_author_ids=protected_author_ids,
        )
        if gateway_loop.status == "ignore" and gateway_loop.reason == "bot_author_guard":
            report.add("PASS", "routing.synthetic.gateway_loop", "Messages authored by the main gateway bot are ignored")
        else:
            report.add("REVISE", "routing.synthetic.gateway_loop", f"Gateway-loop guard failed: {gateway_loop}")


def check_dispatch_plan(
    report: Report,
    agents: list[AgentMember],
    *,
    profiles_root: Path,
    gateway_bot_user_id: str,
    message: str,
    author_id: str,
    mentioned_user_ids: tuple[str, ...],
    hermes_executable: Path,
) -> None:
    check_routing_contract(
        report,
        agents,
        profiles_root=profiles_root,
        gateway_bot_user_id=gateway_bot_user_id,
    )
    if not str(message or "").strip():
        report.add("BLOCKED", "dispatch.message", "Pass --message with a synthetic Discord mention to build a dispatch plan")
        return
    if report.status != "PASS":
        report.action("Make route-preflight pass before building visible-agent dispatch plans.")
        return

    route_table = build_agent_route_table(agents)
    protected_author_ids = set(route_table.keys())
    if gateway_bot_user_id and DISCORD_ID_RE.match(gateway_bot_user_id):
        protected_author_ids.add(gateway_bot_user_id)
    plan = build_profile_dispatch_plan(
        DiscordRouteEvent(
            author_id=author_id,
            content=message,
            mentioned_user_ids=mentioned_user_ids,
        ),
        route_table,
        protected_author_ids=protected_author_ids,
        hermes_executable=hermes_executable,
    )
    report.data["dispatch_plan"] = dispatch_plan_as_dict(plan, hermes_executable=hermes_executable)

    if plan.status != "dispatch_profile_oneshot":
        status = "BLOCKED" if plan.status in {"hold", "ignore"} else "REVISE"
        report.add(status, "dispatch.plan", f"Dispatch plan did not produce a profile handoff: {plan.reason}")
        return

    if not hermes_executable.is_file() or not os.access(hermes_executable, os.X_OK):
        report.add("BLOCKED", "dispatch.hermes_executable", f"Hermes executable is missing or not executable: {hermes_executable}")
        return
    report.add("PASS", "dispatch.hermes_executable", "Hermes executable exists for future profile oneshot dispatch")
    report.add("PASS", f"dispatch.{plan.agent_id}.profile_oneshot", "Synthetic mention builds a no-secret Hermes profile oneshot handoff plan")


def check_fallback_dispatch_plan(
    report: Report,
    agents: list[AgentMember],
    *,
    profiles_root: Path,
    gateway_bot_user_id: str,
    message: str,
    author_id: str,
    hermes_executable: Path,
) -> None:
    alias_table = check_fallback_contract(report, agents, profiles_root=profiles_root)
    if not str(message or "").strip():
        report.add("BLOCKED", "fallback.message", "Pass --message with a Discord-native fallback command such as `/agent architect ...`")
        return
    if report.status != "PASS":
        report.action("Make fallback-preflight pass before building fallback dispatch plans.")
        return

    if not gateway_bot_user_id:
        report.add("BLOCKED", "fallback.gateway_bot_user_id", "Pass --gateway-bot-user-id with the main Gateway bot user ID before building fallback dispatch plans")
        return
    if not DISCORD_ID_RE.match(gateway_bot_user_id):
        report.add("REVISE", "fallback.gateway_bot_user_id", "Gateway bot user ID must be a Discord snowflake")
        return
    report.add("PASS", "fallback.gateway_bot_user_id", "Gateway bot user ID has Discord snowflake shape")
    protected_author_ids: set[str] = {gateway_bot_user_id}
    plan, alias = build_fallback_dispatch_plan(
        message,
        alias_table,
        author_id=author_id,
        protected_author_ids=protected_author_ids,
        hermes_executable=hermes_executable,
    )
    report.data["fallback_plan"] = fallback_plan_as_dict(plan, alias=alias, hermes_executable=hermes_executable)

    if plan.status != "fallback_profile_oneshot":
        status = "BLOCKED" if plan.status in {"hold", "ignore"} else "REVISE"
        report.add(status, "fallback.plan", f"Fallback plan did not produce a profile handoff: {plan.reason}")
        return

    if not hermes_executable.is_file() or not os.access(hermes_executable, os.X_OK):
        report.add("BLOCKED", "fallback.hermes_executable", f"Hermes executable is missing or not executable: {hermes_executable}")
        return
    report.add("PASS", "fallback.hermes_executable", "Hermes executable exists for future fallback profile oneshot dispatch")
    report.add("PASS", f"fallback.{plan.agent_id}.profile_oneshot", "Discord-native fallback command builds a no-secret Hermes profile oneshot handoff plan")


def validate_manifest(
    manifest: dict[str, Any],
    agents: list[AgentMember],
    report: Report,
    *,
    require_client_ids: bool,
    require_tokens: bool,
    env: dict[str, str],
    invite_next_action: bool = True,
) -> None:
    if str(manifest.get("version") or "") == "1":
        report.add("PASS", "manifest.version", "Manifest version is 1")
    else:
        report.add("REVISE", "manifest.version", "Manifest version must be 1")

    guild_id = str(manifest.get("guild_id") or "").strip()
    if guild_id and DISCORD_ID_RE.match(guild_id):
        report.add("PASS", "manifest.guild_id", "Guild ID has Discord snowflake shape")
    else:
        report.add("BLOCKED", "manifest.guild_id", "Set manifest.guild_id to the target Discord server ID")

    channel_ids = as_str_list(manifest.get("channel_ids"))
    if channel_ids and all(DISCORD_ID_RE.match(channel) for channel in channel_ids):
        report.add("PASS", "manifest.channel_ids", "Channel IDs have Discord snowflake shape")
    else:
        report.add("BLOCKED", "manifest.channel_ids", "Set at least one target channel ID")

    token_paths = find_token_like_values(manifest)
    if token_paths:
        report.add("REVISE", "manifest.secret_free", "Manifest appears to contain token/secret values")
        report.data["token_like_manifest_paths"] = token_paths
    else:
        report.add("PASS", "manifest.secret_free", "Manifest references token env vars only")

    enabled_agents = [agent for agent in agents if agent.enabled]
    if enabled_agents:
        report.add("PASS", "agents.enabled", f"{len(enabled_agents)} enabled agent member(s) declared")
    else:
        report.add("BLOCKED", "agents.enabled", "Declare at least one enabled agent member")

    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    seen_envs: set[str] = set()
    seen_client_ids: set[str] = set()
    seen_token_values: set[str] = set()
    invites: dict[str, str] = {}
    live_ready: dict[str, bool] = {}
    for agent in enabled_agents:
        prefix = f"agent.{agent.id or '<missing>'}"
        if not re.match(r"^[a-z][a-z0-9_-]{1,48}$", agent.id):
            report.add("REVISE", f"{prefix}.id", "Agent id must be lowercase slug text")
        elif agent.id in seen_ids:
            report.add("REVISE", f"{prefix}.id", "Agent id must be unique")
        else:
            seen_ids.add(agent.id)

        if not agent.display_name:
            report.add("REVISE", f"{prefix}.display_name", "Agent display_name is required")
        elif agent.display_name in seen_names:
            report.add("REVISE", f"{prefix}.display_name", "Agent display_name must be unique")
        else:
            seen_names.add(agent.display_name)

        token_env_valid = False
        if not ENV_NAME_RE.match(agent.token_env):
            report.add("REVISE", f"{prefix}.token_env", "token_env must be an environment variable name")
        elif TOKEN_LIKE_RE.search(agent.token_env):
            report.add("REVISE", f"{prefix}.token_env", "token_env appears to contain a token value instead of an environment variable name")
        elif agent.token_env in FORBIDDEN_SHARED_TOKEN_ENVS:
            report.add("REVISE", f"{prefix}.token_env", "Visible agent members must not reuse the main Hermes/Gateway Discord token env")
        elif agent.token_env in seen_envs:
            report.add("REVISE", f"{prefix}.token_env", "token_env must be unique per agent")
        else:
            seen_envs.add(agent.token_env)
            token_env_valid = True

        token_present = token_env_valid and bool(str(env.get(agent.token_env) or "").strip())
        token_value = str(env.get(agent.token_env) or "").strip() if token_env_valid else ""
        live_ready[agent.id] = token_present
        if not token_env_valid:
            pass
        elif token_present:
            if token_value in seen_token_values:
                report.add("REVISE", f"{prefix}.token_env", "Visible agent members must not share the same bot token value")
            else:
                seen_token_values.add(token_value)
                report.add("PASS", f"{prefix}.token_env", f"{agent.token_env} is present in process environment")
        elif require_tokens:
            report.add("BLOCKED", f"{prefix}.token_env", f"{agent.token_env} is not set")
        else:
            report.add("INFO", f"{prefix}.token_env", f"{agent.token_env} is not set; live online check is target-only")

        if agent.client_id:
            if DISCORD_ID_RE.match(agent.client_id):
                if agent.client_id in seen_client_ids:
                    report.add("REVISE", f"{prefix}.client_id", "client_id must be unique per visible Discord member")
                else:
                    seen_client_ids.add(agent.client_id)
                    report.add("PASS", f"{prefix}.client_id", "Discord application client_id has snowflake shape")
                    invites[agent.id] = invite_url(agent)
            else:
                report.add("REVISE", f"{prefix}.client_id", "client_id must be a Discord application ID")
        elif require_client_ids:
            report.add("BLOCKED", f"{prefix}.client_id", "Create Discord application/bot and set client_id")
        else:
            report.add("INFO", f"{prefix}.client_id", "client_id missing; invite URL cannot be generated yet")

        if not agent.profile:
            report.add("REVISE", f"{prefix}.profile", "profile is required")
        if not agent.skills:
            report.add("INFO", f"{prefix}.skills", "No skills pinned for this visible agent")

        try:
            permissions = int(agent.permissions)
            if permissions < 0:
                raise ValueError
            report.add("PASS", f"{prefix}.permissions", "Permissions bitfield is numeric")
        except ValueError:
            report.add("REVISE", f"{prefix}.permissions", "permissions must be a non-negative integer string")

    report.data["invite_urls"] = invites
    report.data["live_ready_by_agent"] = live_ready
    report.data["agents"] = [
        {
            "id": agent.id,
            "display_name": agent.display_name,
            "profile": agent.profile,
            "skills": list(agent.skills),
            "token_env": safe_token_env_name(agent.token_env),
            "client_id_configured": bool(agent.client_id),
            "token_env_present": bool(str(env.get(agent.token_env) or "").strip()),
        }
        for agent in enabled_agents
    ]

    if invite_next_action and not invites:
        report.action("Create one Discord Developer Portal application/bot per visible Hermes agent, then set each client_id in the manifest.")
    if require_tokens and any(not value for value in live_ready.values()):
        report.action("Set each HERMES_DISCORD_AGENT_*_TOKEN in the operator environment or pass a dedicated --env-file.")


def http_json(url: str, token: str, *, timeout: float = 10.0) -> tuple[int, Any]:
    request = urllib.request.Request(url)
    request.add_header("Authorization", f"Bot {token}")
    request.add_header("User-Agent", "HermesAgentDiscordMembers/1.0")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return response.status, json.loads(body or "{}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed: Any = json.loads(body or "{}")
        except json.JSONDecodeError:
            parsed = {"message": body[:200]}
        return exc.code, parsed


def check_live_membership(
    manifest: dict[str, Any],
    agents: list[AgentMember],
    report: Report,
    *,
    env: dict[str, str],
) -> None:
    guild_id = str(manifest.get("guild_id") or "").strip()
    live: dict[str, Any] = {}
    seen_bot_user_ids: dict[str, str] = {}
    for agent in agents:
        if not agent.enabled:
            continue
        token = str(env.get(agent.token_env) or "").strip()
        if not token:
            report.add("BLOCKED", f"live.{agent.id}.token", f"{agent.token_env} is not set")
            continue
        status, me = http_json(f"{DISCORD_API_BASE}/users/@me", token)
        if status != 200 or not isinstance(me, dict):
            report.add("BLOCKED", f"live.{agent.id}.auth", "Discord rejected the bot token")
            live[agent.id] = {"auth": "failed", "status": status}
            continue
        bot_user_id = str(me.get("id") or "")
        username = str(me.get("username") or "")
        if not bot_user_id:
            report.add("BLOCKED", f"live.{agent.id}.auth", "Discord token did not return a bot user ID")
            continue
        report.add("PASS", f"live.{agent.id}.auth", f"Discord token authenticates bot user {bot_user_id}")
        if bot_user_id in seen_bot_user_ids:
            report.add(
                "REVISE",
                f"live.{agent.id}.identity_unique",
                f"Token authenticates the same bot user as {seen_bot_user_ids[bot_user_id]}",
            )
        else:
            seen_bot_user_ids[bot_user_id] = agent.id
            report.add("PASS", f"live.{agent.id}.identity_unique", "Bot token resolves to a unique Discord bot user")
        if agent.client_id and bot_user_id != agent.client_id:
            report.add(
                "REVISE",
                f"live.{agent.id}.identity_matches_client_id",
                "Authenticated bot user ID does not match the manifest client_id",
            )
        elif agent.client_id:
            report.add("PASS", f"live.{agent.id}.identity_matches_client_id", "Authenticated bot user ID matches manifest client_id")
        member_status = "unchecked"
        if guild_id:
            status, _member = http_json(f"{DISCORD_API_BASE}/guilds/{guild_id}/members/{bot_user_id}", token)
            if status == 200:
                report.add("PASS", f"live.{agent.id}.guild_member", "Bot is a member of the target guild")
                member_status = "member"
            elif status == 404:
                report.add("BLOCKED", f"live.{agent.id}.guild_member", "Bot is not in the target guild yet; use the invite URL")
                member_status = "not_member"
            elif status == 403:
                report.add("BLOCKED", f"live.{agent.id}.guild_member", "Bot token lacks access to verify guild membership")
                member_status = "forbidden"
            else:
                report.add("BLOCKED", f"live.{agent.id}.guild_member", f"Discord guild-member check returned HTTP {status}")
                member_status = f"http_{status}"
        live[agent.id] = {
            "bot_user_id": bot_user_id,
            "username": username,
            "guild_member": member_status,
        }
    report.data["live"] = live


async def run_online_sidecar(manifest: dict[str, Any], agents: list[AgentMember], *, env: dict[str, str]) -> int:
    try:
        import discord  # type: ignore
    except Exception as exc:
        print(json.dumps({
            "status": "BLOCKED",
            "error": f"discord.py is required for online mode: {exc}",
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "token_printed": False,
            },
        }, sort_keys=True))
        return 2

    enabled = [agent for agent in agents if agent.enabled]
    missing = [agent.token_env for agent in enabled if not str(env.get(agent.token_env) or "").strip()]
    if missing:
        print(json.dumps({
            "status": "BLOCKED",
            "error": "missing bot token environment variables",
            "missing_token_env": missing,
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "token_printed": False,
            },
        }, sort_keys=True))
        return 2

    clients: list[tuple[Any, str, AgentMember]] = []
    for agent in enabled:
        intents = discord.Intents.default()
        intents.message_content = False
        intents.members = False
        client = discord.Client(intents=intents)

        @client.event
        async def on_ready(agent=agent, client=client):  # type: ignore[no-untyped-def]
            activity_name = agent.presence or agent.display_name
            try:
                await client.change_presence(activity=discord.Game(name=activity_name))
            except Exception:
                pass
            user_id = str(getattr(client.user, "id", ""))
            username = str(getattr(client.user, "name", ""))
            print(json.dumps({
                "event": "agent_member_online",
                "agent": agent.id,
                "bot_user_id": user_id,
                "username": username,
                "token_printed": False,
            }, sort_keys=True), flush=True)

        clients.append((client, str(env[agent.token_env]).strip(), agent))

    async def start_client(client: Any, token: str, agent: AgentMember) -> bool:
        try:
            await client.start(token)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(json.dumps({
                "event": "agent_member_start_failed",
                "agent": agent.id,
                "error": str(exc)[:200],
                "token_printed": False,
            }, sort_keys=True), flush=True)
            return False
        return True

    tasks = [asyncio.create_task(start_client(client, token, agent)) for client, token, agent in clients]
    try:
        results = await asyncio.gather(*tasks)
        if results and not any(results):
            return 2
    finally:
        for client, _token, _agent in clients:
            try:
                await client.close()
            except Exception:
                pass
    return 0


def merge_env(base: dict[str, str], env_file: Path | None) -> tuple[dict[str, str], bool]:
    merged = dict(base)
    if env_file is None:
        return merged, False
    merged.update(load_env_file(env_file))
    return merged, True


def scoped_agents(
    agents: list[AgentMember],
    selected_agent_ids: tuple[str, ...],
    report: Report,
    *,
    record: bool = True,
) -> list[AgentMember]:
    if not selected_agent_ids:
        return agents
    requested = tuple(dict.fromkeys(str(agent_id).strip() for agent_id in selected_agent_ids if str(agent_id).strip()))
    by_id = {agent.id: agent for agent in agents if agent.enabled}
    unknown = [agent_id for agent_id in requested if agent_id not in by_id]
    if record and unknown:
        report.add("REVISE", "agents.scope", "Unknown --agent-id value(s): " + ", ".join(unknown))
    scoped = [by_id[agent_id] for agent_id in requested if agent_id in by_id]
    if not record:
        return scoped
    if scoped:
        report.add("PASS", "agents.scope", "Scoped visible-agent gate to: " + ", ".join(agent.id for agent in scoped))
    else:
        report.add("BLOCKED", "agents.scope", "No enabled visible agents selected by --agent-id")
    report.data["selected_agent_ids"] = [agent.id for agent in scoped]
    return scoped


def sidecar_readiness_env_file_to_read(args: argparse.Namespace) -> Path | None:
    if args.command != "sidecar-readiness" or not args.env_file:
        return None
    supplied = Path(args.env_file).expanduser()
    expected = Path(args.expected_env_file).expanduser()
    if not same_path(supplied, expected):
        return None
    if protected_secret_path(supplied) or supplied.is_symlink():
        return None
    try:
        info = supplied.stat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        return None
    return supplied


def command_may_inspect_token_values(args: argparse.Namespace) -> bool:
    if args.command in {"live-check", "online", "sidecar-readiness"}:
        return True
    if bool(args.require_tokens):
        return True
    return bool(args.command == "preflight" and args.env_file)


def build_report(args: argparse.Namespace, *, env: dict[str, str]) -> tuple[Report, dict[str, Any], list[AgentMember]]:
    report = Report()
    if args.command in {"route-preflight", "dispatch-plan", "fallback-preflight", "fallback-plan"} and args.env_file:
        report.add("REVISE", "routing.env_file", f"{args.command} is a no-secret gate and does not accept --env-file")
    manifest, agents = load_agents(Path(args.manifest))
    selected_agent_ids = tuple(str(agent_id).strip() for agent_id in (args.agent_id or []) if str(agent_id).strip())
    agents = scoped_agents(agents, selected_agent_ids, report)
    validation_manifest = manifest_without_client_ids(manifest) if args.command == "apply-client-ids" else manifest
    validation_agents = [coerce_agent(item) for item in validation_manifest.get("agents", [])] if isinstance(validation_manifest.get("agents"), list) else agents
    if selected_agent_ids:
        validation_agents = scoped_agents(validation_agents, selected_agent_ids, report, record=False)
    validation_env = env if command_may_inspect_token_values(args) else {}
    validate_manifest(
        validation_manifest,
        validation_agents,
        report,
        require_client_ids=bool(args.require_client_ids or args.command in {"invite", "live-check", "route-preflight", "dispatch-plan", "sidecar-readiness"}),
        require_tokens=bool(args.require_tokens or args.command in {"live-check", "online", "sidecar-readiness"}),
        env=validation_env,
        invite_next_action=bool(args.command not in {"fallback-preflight", "fallback-plan"}),
    )
    if args.command == "live-check":
        check_live_membership(manifest, agents, report, env=env)
    elif args.command == "launchd-preflight":
        check_launch_agent(
            report,
            plist_path=Path(args.launch_agent).expanduser(),
            manifest_path=Path(args.manifest).expanduser(),
            expected_env_file=Path(args.expected_env_file).expanduser(),
            skip_python_import_check=bool(args.skip_python_import_check),
            selected_agent_ids=selected_agent_ids,
        )
    elif args.command == "sidecar-readiness":
        expected_env_file = Path(args.expected_env_file).expanduser()
        if not args.env_file:
            report.add(
                "BLOCKED",
                "sidecar.env_file_arg",
                f"Pass --env-file {expected_env_file} so the readiness gate validates the same dedicated token file used by LaunchAgent",
            )
        elif not same_path(args.env_file, expected_env_file):
            report.add(
                "REVISE",
                "sidecar.env_file_arg",
                f"Readiness env file must match the LaunchAgent dedicated env file: {expected_env_file}",
            )
        check_launch_agent(
            report,
            plist_path=Path(args.launch_agent).expanduser(),
            manifest_path=Path(args.manifest).expanduser(),
            expected_env_file=expected_env_file,
            skip_python_import_check=bool(args.skip_python_import_check),
            selected_agent_ids=selected_agent_ids,
        )
        check_live_membership(manifest, agents, report, env=env)
        if report.status == "PASS":
            report.add("PASS", "sidecar.ready", "Visible Discord agent-member sidecar is ready to start")
        else:
            report.action("Make sidecar-readiness PASS before starting or relying on visible Discord agent members.")
    elif args.command == "route-preflight":
        check_routing_contract(
            report,
            agents,
            profiles_root=Path(args.profiles_root).expanduser(),
            gateway_bot_user_id=str(args.gateway_bot_user_id or "").strip(),
        )
    elif args.command == "fallback-preflight":
        check_fallback_contract(
            report,
            agents,
            profiles_root=Path(args.profiles_root).expanduser(),
        )
    elif args.command == "dispatch-plan":
        check_dispatch_plan(
            report,
            agents,
            profiles_root=Path(args.profiles_root).expanduser(),
            gateway_bot_user_id=str(args.gateway_bot_user_id or "").strip(),
            message=str(args.message or ""),
            author_id=str(args.author_id or "").strip(),
            mentioned_user_ids=tuple(str(item).strip() for item in (args.mentioned_user_id or []) if str(item).strip()),
            hermes_executable=Path(args.hermes_executable).expanduser(),
        )
    elif args.command == "fallback-plan":
        check_fallback_dispatch_plan(
            report,
            agents,
            profiles_root=Path(args.profiles_root).expanduser(),
            gateway_bot_user_id=str(args.gateway_bot_user_id or "").strip(),
            message=str(args.message or ""),
            author_id=str(args.author_id or "").strip(),
            hermes_executable=Path(args.hermes_executable).expanduser(),
        )
    elif args.command == "provision-template":
        if report.status == "PASS":
            build_provision_template_report(
                agents,
                report,
                env_template_path=Path(args.write_env_template).expanduser() if args.write_env_template else None,
                client_ids_template_path=Path(args.write_client_ids_template).expanduser() if args.write_client_ids_template else None,
                overwrite=bool(args.overwrite),
            )
        else:
            report.action("Fix the visible-agent manifest before generating provisioning templates.")
    elif args.command == "apply-client-ids":
        if not args.client_ids_file:
            report.add("BLOCKED", "client_ids.file", "Pass --client-ids-file with one Discord application/client ID per enabled agent")
            report.action("Create Discord applications, fill a client IDs JSON file, then rerun apply-client-ids.")
        else:
            mapping = load_client_id_mapping(Path(args.client_ids_file).expanduser())
            updates = validate_client_id_mapping(
                agents,
                mapping,
                report,
                require_all=not bool(args.allow_partial),
            )
            if report.status == "PASS":
                changed = apply_client_ids_to_manifest(manifest, updates)
                report.data["changed_agent_ids"] = changed
                report.data["dry_run"] = bool(args.dry_run)
                if args.dry_run:
                    report.add("PASS", "client_ids.apply", f"Dry run validated {len(updates)} client_id update(s)")
                else:
                    write_json(Path(args.manifest), manifest)
                    report.add("PASS", "client_ids.apply", f"Applied {len(changed)} client_id change(s) to manifest")
    return report, manifest, agents


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hermes visible Discord agent member registry")
    parser.add_argument(
        "command",
        choices=[
            "preflight",
            "invite",
            "live-check",
            "online",
            "launchd-preflight",
            "sidecar-readiness",
            "provision-template",
            "apply-client-ids",
            "route-preflight",
            "dispatch-plan",
            "fallback-preflight",
            "fallback-plan",
        ],
        nargs="?",
        default="preflight",
    )
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--env-file", help="Explicit opt-in env file containing HERMES_DISCORD_AGENT_*_TOKEN values")
    parser.add_argument("--launch-agent", default=str(DEFAULT_LAUNCH_AGENT))
    parser.add_argument("--expected-env-file", default=str(DEFAULT_AGENT_ENV_FILE))
    parser.add_argument("--profiles-root", default=str(DEFAULT_PROFILES_ROOT))
    parser.add_argument("--agent-id", action="append", default=[], help="Scope visible-agent gates to one enabled agent id; repeatable for pilot runs")
    parser.add_argument("--gateway-bot-user-id", default="", help="Optional main Gateway bot user ID to include in bot-loop guards")
    parser.add_argument("--hermes-executable", default=str(DEFAULT_HERMES_EXECUTABLE), help="Hermes executable path for no-secret profile dispatch plans")
    parser.add_argument("--author-id", default=ROUTE_TEST_HUMAN_AUTHOR_ID, help="Synthetic Discord author ID for dispatch-plan")
    parser.add_argument("--mentioned-user-id", action="append", default=[], help="Synthetic Discord mentioned user ID for dispatch-plan; repeatable")
    parser.add_argument("--message", default="", help="Synthetic Discord message content for dispatch-plan")
    parser.add_argument("--write-env-template", help="Write a no-secret token env template for local operator filling")
    parser.add_argument("--write-client-ids-template", help="Write a no-secret client IDs JSON template")
    parser.add_argument("--client-ids-file", help="JSON/YAML file containing Discord application/client IDs by agent id")
    parser.add_argument("--require-client-ids", action="store_true")
    parser.add_argument("--require-tokens", action="store_true")
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--skip-python-import-check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    no_env_file_commands = {"launchd-preflight", "route-preflight", "dispatch-plan", "fallback-preflight", "fallback-plan"}
    if args.command == "sidecar-readiness":
        env_file = sidecar_readiness_env_file_to_read(args)
        base_env: dict[str, str] = {}
    else:
        env_file = Path(args.env_file).expanduser() if args.env_file and args.command not in no_env_file_commands else None
        base_env = dict(os.environ)
    try:
        env, env_file_read = merge_env(base_env, env_file)
        report, manifest, agents = build_report(args, env=env)
    except Exception as exc:
        report = Report(status="REVISE")
        report.add("REVISE", "manifest.load", str(exc))
        env_file_read = bool(env_file)
        if args.json:
            print(json.dumps(report.as_dict(env_file_read=env_file_read), indent=2, sort_keys=True))
        else:
            print(f"REVISE: {exc}")
        return 1

    if args.command == "invite":
        configured = report.data.get("invite_urls", {})
        if not configured:
            report.add("BLOCKED", "invite.urls", "No invite URLs available because client_id values are missing")
    if args.command == "online":
        if report.status != "PASS":
            if args.json:
                print(json.dumps(report.as_dict(env_file_read=env_file_read), indent=2, sort_keys=True))
            else:
                print(report.status)
            return 2
        return asyncio.run(run_online_sidecar(manifest, agents, env=env))

    env_file_metadata_inspected = args.command in {"launchd-preflight", "sidecar-readiness"}
    if args.json:
        print(json.dumps(
            report.as_dict(
                env_file_read=env_file_read,
                env_file_metadata_inspected=env_file_metadata_inspected,
            ),
            indent=2,
            sort_keys=True,
        ))
    else:
        print(report.status)
        for check in report.checks:
            print(f"{check.status} {check.name}: {check.message}")
        invites = report.data.get("invite_urls", {})
        for agent_id, url in invites.items():
            print(f"invite {agent_id}: {url}")
        for action in report.next_actions:
            print(f"next: {action}")
    return 0 if report.status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
