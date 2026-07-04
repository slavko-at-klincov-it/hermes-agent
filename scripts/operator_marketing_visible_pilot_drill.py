#!/usr/bin/env python3
"""Offline pilot drill for the 15 visible Hermes marketing agents.

This drill rehearses the visible-agent target path with synthetic Discord
client IDs, a temporary scoped LaunchAgent, and a private dummy env file. It
executes the existing no-secret gates as subprocesses, proves route/dispatch
shape for the full marketing pilot, and verifies that the live sidecar gate
fails closed before any real env file is supplied.
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

try:
    import hermes_discord_agent_members as members
    import operator_marketing_team_readiness as readiness
except ModuleNotFoundError:  # imported as scripts.operator_marketing_visible_pilot_drill in tests
    from scripts import hermes_discord_agent_members as members  # type: ignore
    from scripts import operator_marketing_team_readiness as readiness  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = PROJECT_HOME / "config" / "hermes-discord-agent-members.json"
DEFAULT_PROFILES_ROOT = PROJECT_HOME / "runtime" / "hermes" / "profiles"
DEFAULT_HERMES_EXECUTABLE = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent" / "hermes"
REQUIRED_MARKETING_AGENT_IDS = readiness.REQUIRED_MARKETING_AGENT_IDS
SYNTHETIC_CLIENT_ID_BASE = 1530000000000000000
SYNTHETIC_GUILD_ID = "1539999999999999999"
SYNTHETIC_CHANNEL_ID = "1539999999999999998"
SYNTHETIC_GATEWAY_BOT_ID = "1539999999999999997"
SYNTHETIC_AUTHOR_ID = "1539999999999999996"
DUMMY_TOKEN_VALUE = "mfa.AAAAAAAAAAAAAAAAAAAAAAAA"
COMPLETE_TEAM_BLOCKED_GATES = [
    "real_visible_agent_client_ids",
    "dedicated_private_bot_tokens",
    "guild_presence",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]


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
                "env_file_metadata_inspected": True,
                "discord_client_started": False,
                "discord_http_called": False,
                "codex_called": False,
                "token_printed": False,
            },
        }


def _claim_boundary(status: str) -> dict[str, Any]:
    safe_claim = (
        "Synthetic visible-agent pilot drill passed with generated client IDs and no live Discord clients; "
        "no complete visible/live marketing team is proven."
        if status == "PASS"
        else "No safe synthetic visible-agent pilot claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete visible/live marketing team from generated client IDs, synthetic route checks, or a dummy env file.",
        "execution_scope": "synthetic_visible_agent_pilot_drill",
        "status_pass_meaning": (
            "PASS means the no-secret synthetic route/dispatch/LaunchAgent drill worked with generated client IDs. "
            "It does not prove real Discord client IDs, private bot auth, guild presence, sidecar readiness, "
            "non-simulated Codex/Gateway execution, connector feedback, signed evidence, final acceptance, or operator approval."
        ),
        "blocked_gates": COMPLETE_TEAM_BLOCKED_GATES,
    }


def _marketing_agents(all_agents: list[members.AgentMember], report: Report) -> list[members.AgentMember]:
    by_id = {agent.id: agent for agent in all_agents if agent.enabled}
    missing = [agent_id for agent_id in REQUIRED_MARKETING_AGENT_IDS if agent_id not in by_id]
    if missing:
        report.add("REVISE", "pilot_drill.roster", "Marketing visible-agent roster is missing: " + ", ".join(missing))
        return []
    agents = [by_id[agent_id] for agent_id in REQUIRED_MARKETING_AGENT_IDS]
    report.add("PASS", "pilot_drill.roster", f"{len(agents)} marketing visible-agent(s) selected for the pilot drill")
    return agents


def _synthetic_agents(agents: list[members.AgentMember]) -> list[members.AgentMember]:
    return [
        replace(agent, client_id=str(SYNTHETIC_CLIENT_ID_BASE + index))
        for index, agent in enumerate(agents, start=1)
    ]


def _write_pilot_manifest(temp_root: Path, manifest: dict[str, Any], agents: list[members.AgentMember]) -> Path:
    payload = {
        "version": 1,
        "guild_id": str(manifest.get("guild_id") or SYNTHETIC_GUILD_ID),
        "channel_ids": list(members.as_str_list(manifest.get("channel_ids"))) or [SYNTHETIC_CHANNEL_ID],
        "agents": [
            {
                "id": agent.id,
                "display_name": agent.display_name,
                "description": agent.description,
                "profile": agent.profile,
                "skills": list(agent.skills),
                "token_env": agent.token_env,
                "client_id": agent.client_id,
                "permissions": agent.permissions,
                "presence": agent.presence,
                "enabled": agent.enabled,
            }
            for agent in agents
        ],
    }
    path = temp_root / "marketing-visible-pilot-members.json"
    path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return path


def _write_dummy_env(temp_root: Path, agents: list[members.AgentMember]) -> Path:
    path = temp_root / "discord-agent-members.env"
    lines = [
        "# Dummy values for metadata-only checks. This file must not be parsed by the offline drill.",
        *(f"{agent.token_env}={DUMMY_TOKEN_VALUE}-{index}" for index, agent in enumerate(agents, start=1)),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def _write_launch_agent(temp_root: Path, *, manifest: Path, env_file: Path) -> Path:
    args = [
        sys.executable,
        str(PROJECT_HOME / "scripts" / "hermes_discord_agent_members.py"),
        "online",
        "--manifest",
        str(manifest),
        "--env-file",
        str(env_file),
    ]
    for agent_id in REQUIRED_MARKETING_AGENT_IDS:
        args.extend(["--agent-id", agent_id])
    payload = {
        "Label": "ai.hermes.discord-agent-members",
        "ProgramArguments": args,
        "WorkingDirectory": str(PROJECT_HOME),
        "KeepAlive": True,
        "RunAtLoad": True,
        "StandardOutPath": str(temp_root / "discord-agent-members.log"),
        "StandardErrorPath": str(temp_root / "discord-agent-members.error.log"),
    }
    path = temp_root / "ai.hermes.discord-agent-members.plist"
    with path.open("wb") as fh:
        plistlib.dump(payload, fh)
    return path


def _scope_args() -> list[str]:
    args: list[str] = []
    for agent_id in REQUIRED_MARKETING_AGENT_IDS:
        args.extend(["--agent-id", agent_id])
    return args


def _run_json(cmd: list[str], *, timeout: float = 120.0) -> dict[str, Any]:
    completed = subprocess.run(
        cmd,
        cwd=PROJECT_HOME,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    try:
        payload: Any = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        payload = {}
    return {
        "cmd": cmd,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "payload": payload if isinstance(payload, dict) else {},
    }


def _command_shape(cmd: list[str]) -> list[str]:
    return [Path(cmd[0]).name, *cmd[1:]]


def _child_summary(result: dict[str, Any]) -> dict[str, Any]:
    payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    return {
        "returncode": result.get("returncode"),
        "status": payload.get("status"),
        "check_count": len(checks),
        "failed_checks": [
            {
                "name": check.get("name"),
                "status": check.get("status"),
                "message": check.get("message"),
            }
            for check in checks
            if isinstance(check, dict) and check.get("status") not in {"PASS", "INFO"}
        ][:8],
        "secret_policy": payload.get("secret_policy") if isinstance(payload.get("secret_policy"), dict) else {},
    }


def _assert_pass(report: Report, name: str, result: dict[str, Any], message: str) -> None:
    payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
    if result.get("returncode") == 0 and payload.get("status") == "PASS":
        report.add("PASS", name, message)
    else:
        report.add("REVISE", name, f"{message} failed: rc={result.get('returncode')} status={payload.get('status')}")


def _assert_expected_blocked(report: Report, name: str, result: dict[str, Any], message: str) -> None:
    payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
    policy = payload.get("secret_policy") if isinstance(payload.get("secret_policy"), dict) else {}
    env_read = policy.get("env_files_read") is True
    if result.get("returncode") == 2 and payload.get("status") == "BLOCKED" and not env_read:
        report.add("PASS", name, message)
    else:
        report.add("REVISE", name, f"{message} did not fail closed: rc={result.get('returncode')} status={payload.get('status')}")


def build_visible_pilot_drill(
    *,
    manifest_path: Path = DEFAULT_MANIFEST,
    profiles_root: Path = DEFAULT_PROFILES_ROOT,
    hermes_executable: Path = DEFAULT_HERMES_EXECUTABLE,
    keep_temp: bool = False,
) -> dict[str, Any]:
    report = Report()
    temp_root = Path(tempfile.mkdtemp(prefix="hermes-marketing-visible-pilot-"))
    cleanup = not keep_temp
    try:
        manifest, all_agents = members.load_agents(manifest_path)
        agents = _marketing_agents(all_agents, report)
        if not agents:
            return report.as_dict()
        agents = _synthetic_agents(agents)
        pilot_manifest = _write_pilot_manifest(temp_root, manifest, agents)
        dummy_env = _write_dummy_env(temp_root, agents)
        launch_agent = _write_launch_agent(temp_root, manifest=pilot_manifest, env_file=dummy_env)
        scope = _scope_args()

        launchd = _run_json([
            sys.executable,
            "scripts/hermes_discord_agent_members.py",
            "launchd-preflight",
            "--manifest",
            str(pilot_manifest),
            "--launch-agent",
            str(launch_agent),
            "--expected-env-file",
            str(dummy_env),
            "--skip-python-import-check",
            *scope,
            "--json",
        ])
        route = _run_json([
            sys.executable,
            "scripts/hermes_discord_agent_members.py",
            "route-preflight",
            "--manifest",
            str(pilot_manifest),
            "--profiles-root",
            str(profiles_root.expanduser()),
            "--gateway-bot-user-id",
            SYNTHETIC_GATEWAY_BOT_ID,
            *scope,
            "--json",
        ])
        dispatch_smoke = _run_json([
            sys.executable,
            "scripts/operator_marketing_visible_dispatch_smoke.py",
            "--manifest",
            str(pilot_manifest),
            "--profiles-root",
            str(profiles_root.expanduser()),
            "--hermes-executable",
            str(hermes_executable.expanduser()),
            "--gateway-bot-user-id",
            SYNTHETIC_GATEWAY_BOT_ID,
            "--json",
        ])
        first_agent = agents[0]
        dispatch_plan = _run_json([
            sys.executable,
            "scripts/hermes_discord_agent_members.py",
            "dispatch-plan",
            "--manifest",
            str(pilot_manifest),
            "--profiles-root",
            str(profiles_root.expanduser()),
            "--gateway-bot-user-id",
            SYNTHETIC_GATEWAY_BOT_ID,
            "--hermes-executable",
            str(hermes_executable.expanduser()),
            "--author-id",
            SYNTHETIC_AUTHOR_ID,
            "--mentioned-user-id",
            first_agent.client_id,
            "--message",
            f"<@{first_agent.client_id}> Draft a no-live-action marketing pilot handoff.",
            *scope,
            "--json",
        ])
        sidecar_fail_closed = _run_json([
            sys.executable,
            "scripts/hermes_discord_agent_members.py",
            "sidecar-readiness",
            "--manifest",
            str(pilot_manifest),
            "--launch-agent",
            str(launch_agent),
            "--expected-env-file",
            str(dummy_env),
            "--skip-python-import-check",
            *scope,
            "--json",
        ])

        child_results = {
            "launchd_preflight": launchd,
            "route_preflight": route,
            "visible_dispatch_smoke": dispatch_smoke,
            "sample_dispatch_plan": dispatch_plan,
            "sidecar_readiness_without_env_file": sidecar_fail_closed,
        }
        combined_output = "\n".join(
            str(result.get("stdout") or "") + "\n" + str(result.get("stderr") or "")
            for result in child_results.values()
        )
        token_leaked = DUMMY_TOKEN_VALUE in combined_output

        _assert_pass(report, "pilot_drill.launchd_preflight", launchd, "Scoped LaunchAgent shape passes on the synthetic marketing pilot")
        _assert_pass(report, "pilot_drill.route_preflight", route, "Route preflight passes for all 15 synthetic marketing agents")
        _assert_pass(report, "pilot_drill.visible_dispatch_smoke", dispatch_smoke, "Visible dispatch smoke passes for all 15 synthetic marketing agents")
        _assert_pass(report, "pilot_drill.sample_dispatch_plan", dispatch_plan, "The public dispatch-plan command builds a profile handoff")
        _assert_expected_blocked(
            report,
            "pilot_drill.sidecar_fail_closed",
            sidecar_fail_closed,
            "sidecar-readiness blocks before an explicit env-file/live credential run and reads no env file",
        )
        if token_leaked:
            report.add("REVISE", "pilot_drill.secret_leak", "Dummy token-like values leaked into child command output")
        else:
            report.add("PASS", "pilot_drill.secret_leak", "Dummy token-like values stayed out of all child command output")

        report.data.update({
            "temp_root": str(temp_root) if keep_temp else "",
            "pilot_manifest": str(pilot_manifest) if keep_temp else "",
            "marketing_agent_count": len(agents),
            "synthetic_client_ids": {agent.id: agent.client_id for agent in agents},
            "scope_agent_ids": list(REQUIRED_MARKETING_AGENT_IDS),
            "commands": {name: _command_shape(result["cmd"]) for name, result in child_results.items()},
            "child_results": {name: _child_summary(result) for name, result in child_results.items()},
            "dummy_token_leaked": token_leaked,
        })
        report.action("Repeat this drill with real client IDs by running route-preflight, dispatch-plan, sidecar-readiness, and the live Codex smoke after credentials exist.")
        return report.as_dict()
    except Exception as exc:
        report.add("REVISE", "pilot_drill.error", f"{type(exc).__name__}: {exc}")
        report.data["temp_root"] = str(temp_root) if keep_temp else ""
        return report.as_dict()
    finally:
        if cleanup:
            shutil.rmtree(temp_root, ignore_errors=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--profiles-root", type=Path, default=DEFAULT_PROFILES_ROOT)
    parser.add_argument("--hermes-executable", type=Path, default=DEFAULT_HERMES_EXECUTABLE)
    parser.add_argument("--keep-temp", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_visible_pilot_drill(
        manifest_path=args.manifest,
        profiles_root=args.profiles_root,
        hermes_executable=args.hermes_executable,
        keep_temp=bool(args.keep_temp),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"status={payload['status']}")
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe synthetic visible-agent pilot claim yet.')}")
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
