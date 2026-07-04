#!/usr/bin/env python3
"""Offline visible-agent dispatch smoke for the 15 marketing Discord bots.

The visible-agent sidecar can make the bots appear online, but a complete
agentic team also needs a safe mention-to-profile handoff. This smoke exercises
that handoff for every marketing bot without reading env/auth files, starting
Discord clients, or calling Codex. Real client IDs are required by default; use
``--simulate-client-ids`` for the local target bridge before Discord apps exist.
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

try:
    import hermes_discord_agent_members as members
    import operator_marketing_team_readiness as readiness
except ModuleNotFoundError:  # imported as scripts.operator_marketing_visible_dispatch_smoke in tests
    from scripts import hermes_discord_agent_members as members  # type: ignore
    from scripts import operator_marketing_team_readiness as readiness  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = PROJECT_HOME / "config" / "hermes-discord-agent-members.json"
DEFAULT_PROFILES_ROOT = PROJECT_HOME / "runtime" / "hermes" / "profiles"
DEFAULT_HERMES_EXECUTABLE = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent" / "hermes"
REQUIRED_MARKETING_AGENT_IDS = readiness.REQUIRED_MARKETING_AGENT_IDS
SYNTHETIC_CLIENT_ID_BASE = 1520000000000000000
HUMAN_AUTHOR_ID = "1517999999999999999"
GATEWAY_BOT_USER_ID = "1517999999999999998"
COMPLETE_TEAM_BLOCKED_GATES = [
    "human_approval_bridge",
    "visible_agent_client_ids",
    "visible_route_preflight",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]


def _claim_boundary(status: str) -> dict[str, Any]:
    safe_claim = (
        "Visible-dispatch local smoke passed with synthetic/no-secret IDs; no real Discord clients, live agents, "
        "Codex worker, or external action is proven."
        if status == "PASS"
        else "No safe visible-dispatch marketing-team claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete visible/live marketing team from this dispatch-plan smoke.",
        "execution_scope": "offline_visible_agent_dispatch_plan_with_optional_synthetic_client_ids",
        "status_pass_meaning": (
            "PASS means manifest/profile route shape, mention-to-profile handoff plans, and fail-closed guards "
            "passed while Discord clients, sidecar readiness, Codex, connector auth, and external actions were not live."
        ),
        "blocked_gates": COMPLETE_TEAM_BLOCKED_GATES,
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

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [check.__dict__ for check in self.checks],
            "next_actions": self.next_actions,
            "data": self.data,
            "claim_boundary": _claim_boundary(self.status),
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "raw_customer_files_read": False,
                "token_printed": False,
                "discord_client_started": False,
                "codex_called": False,
            },
        }


def _marketing_agents(all_agents: list[members.AgentMember], report: Report) -> list[members.AgentMember]:
    by_id = {agent.id: agent for agent in all_agents if agent.enabled}
    missing = [agent_id for agent_id in REQUIRED_MARKETING_AGENT_IDS if agent_id not in by_id]
    if missing:
        report.add("REVISE", "visible_dispatch.roster", "Marketing visible-agent roster is missing: " + ", ".join(missing))
        return []
    agents = [by_id[agent_id] for agent_id in REQUIRED_MARKETING_AGENT_IDS]
    report.add("PASS", "visible_dispatch.roster", f"{len(agents)} enabled marketing visible-agent(s) are declared")
    return agents


def _simulate_client_ids(agents: list[members.AgentMember]) -> list[members.AgentMember]:
    return [
        replace(agent, client_id=str(SYNTHETIC_CLIENT_ID_BASE + index))
        for index, agent in enumerate(agents, start=1)
    ]


def _check_profiles(agents: list[members.AgentMember], profiles_root: Path, report: Report) -> None:
    missing: list[str] = []
    for agent in agents:
        profile = profiles_root / agent.profile / "profile.yaml"
        if not profile.is_file():
            missing.append(agent.id)
    report.data["profiles"] = {"root": str(profiles_root), "missing": missing}
    if missing:
        report.add("REVISE", "visible_dispatch.profiles", "Profile file(s) are missing for: " + ", ".join(missing))
    else:
        report.add("PASS", "visible_dispatch.profiles", "Marketing agent profile files exist")


def _check_client_ids(agents: list[members.AgentMember], report: Report) -> bool:
    missing: list[str] = []
    malformed: list[str] = []
    duplicates: list[str] = []
    seen: dict[str, str] = {}
    for agent in agents:
        client_id = str(agent.client_id or "").strip()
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
    report.data["client_ids"] = {
        "configured": sorted(seen.values()),
        "missing": missing,
        "malformed": malformed,
        "duplicates": duplicates,
    }
    if malformed:
        report.add("REVISE", "visible_dispatch.client_ids", "Malformed Discord client_id value(s): " + ", ".join(malformed))
        return False
    if duplicates:
        report.add("REVISE", "visible_dispatch.client_ids", "Duplicate Discord client_id value(s): " + ", ".join(duplicates))
        return False
    if missing:
        report.add("BLOCKED", "visible_dispatch.client_ids", "Real Discord client IDs are missing for: " + ", ".join(missing))
        report.action("Run with --simulate-client-ids for local dispatch proof, then repeat without simulation after Discord apps exist.")
        return False
    report.add("PASS", "visible_dispatch.client_ids", "Marketing agents have unique Discord snowflake client IDs for routing")
    return True


def _route_for_agent(route_table: dict[str, members.AgentRoute], agent_id: str) -> members.AgentRoute | None:
    return next((route for route in route_table.values() if route.agent_id == agent_id), None)


def _check_dispatch_plans(
    agents: list[members.AgentMember],
    report: Report,
    *,
    hermes_executable: Path,
    gateway_bot_user_id: str,
) -> None:
    route_table = members.build_agent_route_table(agents)
    report.data["routes"] = {
        route.agent_id: {
            "bot_user_id": route.bot_user_id,
            "profile": route.profile,
            "skills": list(route.skills),
        }
        for route in route_table.values()
    }
    if len(route_table) != len(agents):
        report.add("BLOCKED", "visible_dispatch.route_table", f"Built {len(route_table)} route(s), expected {len(agents)}")
        return
    report.add("PASS", "visible_dispatch.route_table", f"Built {len(route_table)} visible marketing mention route(s)")

    protected_author_ids = set(route_table.keys())
    if gateway_bot_user_id:
        protected_author_ids.add(gateway_bot_user_id)
    failed: list[str] = []
    command_shapes: dict[str, list[str]] = {}
    for agent in agents:
        route = _route_for_agent(route_table, agent.id)
        if route is None:
            failed.append(agent.id)
            continue
        event = members.DiscordRouteEvent(
            author_id=HUMAN_AUTHOR_ID,
            content=f"<@{route.bot_user_id}> Create a draft-only specialist plan for {agent.id}.",
            mentioned_user_ids=(route.bot_user_id,),
        )
        plan = members.build_profile_dispatch_plan(
            event,
            route_table,
            protected_author_ids=protected_author_ids,
            hermes_executable=hermes_executable,
        )
        plan_dict = members.dispatch_plan_as_dict(plan, hermes_executable=hermes_executable)
        command_shapes[agent.id] = list(plan_dict.get("command_shape") or [])
        if (
            plan.status != "dispatch_profile_oneshot"
            or plan.agent_id != agent.id
            or plan.profile != agent.profile
            or "<@" in plan.clean_content
            or plan_dict.get("runtime_dispatch_enabled") is not False
        ):
            failed.append(agent.id)
    report.data["dispatch_command_shapes"] = command_shapes
    if failed:
        report.add("REVISE", "visible_dispatch.profile_handoffs", "Synthetic mention dispatch failed for: " + ", ".join(failed))
    else:
        report.add("PASS", "visible_dispatch.profile_handoffs", "Every marketing visible-agent mention builds the matching profile oneshot handoff plan")

    if not hermes_executable.is_file() or not os.access(hermes_executable, os.X_OK):
        report.add("BLOCKED", "visible_dispatch.hermes_executable", f"Hermes executable is missing or not executable: {hermes_executable}")
    else:
        report.add("PASS", "visible_dispatch.hermes_executable", "Hermes executable exists for future visible-agent profile handoff")

    report.add("PASS", "visible_dispatch.runtime_disabled", "Smoke proves dispatch-plan shape only; runtime dispatch stays disabled until explicit live workflow")

    routes = list(route_table.values())
    first, second = routes[0], routes[1]
    guard_checks = {
        "bot_author_guard": members.build_profile_dispatch_plan(
            members.DiscordRouteEvent(author_id=first.bot_user_id, content=f"<@{second.bot_user_id}> loop"),
            route_table,
            protected_author_ids=protected_author_ids,
            hermes_executable=hermes_executable,
        ),
        "gateway_author_guard": members.build_profile_dispatch_plan(
            members.DiscordRouteEvent(author_id=gateway_bot_user_id, content=f"<@{first.bot_user_id}> loop"),
            route_table,
            protected_author_ids=protected_author_ids,
            hermes_executable=hermes_executable,
        ),
        "ambiguous_mentions": members.build_profile_dispatch_plan(
            members.DiscordRouteEvent(author_id=HUMAN_AUTHOR_ID, content=f"<@{first.bot_user_id}> <@{second.bot_user_id}> do both"),
            route_table,
            protected_author_ids=protected_author_ids,
            hermes_executable=hermes_executable,
        ),
        "empty_after_mention": members.build_profile_dispatch_plan(
            members.DiscordRouteEvent(author_id=HUMAN_AUTHOR_ID, content=f"<@{first.bot_user_id}>"),
            route_table,
            protected_author_ids=protected_author_ids,
            hermes_executable=hermes_executable,
        ),
        "secret_hint": members.build_profile_dispatch_plan(
            members.DiscordRouteEvent(author_id=HUMAN_AUTHOR_ID, content=f"<@{first.bot_user_id}> read secrets/hermes/auth.json"),
            route_table,
            protected_author_ids=protected_author_ids,
            hermes_executable=hermes_executable,
        ),
    }
    expected_reasons = {
        "bot_author_guard": "bot_author_guard",
        "gateway_author_guard": "bot_author_guard",
        "ambiguous_mentions": "ambiguous_visible_agent_mention",
        "empty_after_mention": "empty_request_after_visible_agent_mention",
        "secret_hint": "message_contains_secret_or_auth_path_hint",
    }
    guard_failures = [
        name
        for name, plan in guard_checks.items()
        if plan.reason != expected_reasons[name] or plan.status not in {"hold", "ignore"}
    ]
    report.data["guard_results"] = {
        name: {"status": plan.status, "reason": plan.reason}
        for name, plan in guard_checks.items()
    }
    if guard_failures:
        report.add("REVISE", "visible_dispatch.guards", "Guard check(s) failed: " + ", ".join(guard_failures))
    else:
        report.add("PASS", "visible_dispatch.guards", "Bot loops, gateway loops, ambiguity, empty prompts, and secret hints fail closed")


def build_visible_dispatch_smoke(
    *,
    manifest_path: Path = DEFAULT_MANIFEST,
    profiles_root: Path = DEFAULT_PROFILES_ROOT,
    hermes_executable: Path = DEFAULT_HERMES_EXECUTABLE,
    gateway_bot_user_id: str = GATEWAY_BOT_USER_ID,
    simulate_client_ids: bool = False,
) -> dict[str, Any]:
    report = Report()
    try:
        _manifest, all_agents = members.load_agents(manifest_path)
    except Exception as exc:
        report.add("REVISE", "visible_dispatch.manifest", f"Could not load visible-agent manifest: {exc}")
        return report.as_dict()
    agents = _marketing_agents(all_agents, report)
    report.data["manifest"] = str(manifest_path)
    report.data["simulated_client_ids"] = bool(simulate_client_ids)
    if not agents:
        return report.as_dict()
    _check_profiles(agents, profiles_root.expanduser(), report)
    if simulate_client_ids:
        agents = _simulate_client_ids(agents)
        report.add("INFO", "visible_dispatch.simulated_client_ids", "Using synthetic Discord snowflake IDs for local dispatch proof")
    if _check_client_ids(agents, report) and report.status != "REVISE":
        _check_dispatch_plans(
            agents,
            report,
            hermes_executable=hermes_executable.expanduser(),
            gateway_bot_user_id=str(gateway_bot_user_id or "").strip() or GATEWAY_BOT_USER_ID,
        )
    report.data["next_commands"] = [
        "python3 scripts/operator_marketing_visible_dispatch_smoke.py --simulate-client-ids --json",
        "python3 scripts/hermes_discord_agent_members.py route-preflight --agent-id "
        + " --agent-id ".join(REQUIRED_MARKETING_AGENT_IDS)
        + " --json",
        "python3 scripts/hermes_discord_agent_members.py dispatch-plan --message '<@REAL_MARKETING_BOT_ID> draft task' --author-id 1517999999999999999 --mentioned-user-id REAL_MARKETING_BOT_ID --agent-id "
        + " --agent-id ".join(REQUIRED_MARKETING_AGENT_IDS)
        + " --json",
    ]
    return report.as_dict()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--profiles-root", type=Path, default=DEFAULT_PROFILES_ROOT)
    parser.add_argument("--hermes-executable", type=Path, default=DEFAULT_HERMES_EXECUTABLE)
    parser.add_argument("--gateway-bot-user-id", default=GATEWAY_BOT_USER_ID)
    parser.add_argument("--simulate-client-ids", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_visible_dispatch_smoke(
        manifest_path=args.manifest,
        profiles_root=args.profiles_root,
        hermes_executable=args.hermes_executable,
        gateway_bot_user_id=str(args.gateway_bot_user_id or ""),
        simulate_client_ids=bool(args.simulate_client_ids),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe visible-dispatch marketing-team claim yet.')}")
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
