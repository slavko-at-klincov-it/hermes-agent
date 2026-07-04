#!/usr/bin/env python3
"""Redacted local token-env readiness gate for marketing Discord bots.

This is the safe bridge between no-secret input metadata and the live
``sidecar-readiness`` gate. It reads the dedicated Discord agent-member env file
only with explicit ``--enable-live`` and only after path/type/mode checks. It
never starts Discord clients, performs HTTP, prints token values, reads browser
session data, or mutates external systems.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import stat
from pathlib import Path
from typing import Any

try:
    import hermes_discord_agent_members as members
    import operator_marketing_path_safety as path_safety
    import operator_marketing_team_readiness as team_readiness
    import operator_marketing_team_visible_agents as visible_agents
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_discord_token_env_readiness in tests
    from scripts import hermes_discord_agent_members as members  # type: ignore
    from scripts import operator_marketing_path_safety as path_safety  # type: ignore
    from scripts import operator_marketing_team_readiness as team_readiness  # type: ignore
    from scripts import operator_marketing_team_visible_agents as visible_agents  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
STATUS_ORDER = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
COMPLETE_TEAM_BLOCKED_GATES = [
    "discord_token_env_readiness",
    "sidecar_readiness",
    "visible_dispatch_bridge",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]


def _secret_policy(*, env_file_read: bool = False, live_enabled: bool = False) -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": env_file_read,
        "env_file_opt_in": env_file_read,
        "env_file_metadata_inspected": True,
        "raw_customer_files_read": False,
        "token_printed": False,
        "cookies_read": False,
        "keychain_read": False,
        "browser_session_data_read": False,
        "discord_client_started": False,
        "codex_called": False,
        "connector_auth_attempted": False,
        "read_only_http_attempted": False,
        "live_mutation_attempted": False,
        "live_enabled": live_enabled,
    }


def _worst(statuses: list[str]) -> str:
    result = "PASS"
    for status in statuses:
        normalized = str(status or "REVISE").upper()
        if STATUS_ORDER.get(normalized, 2) > STATUS_ORDER.get(result, 0):
            result = normalized
    return result


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _check_dict(status: str, name: str, message: str) -> dict[str, str]:
    return {"status": status, "name": name, "message": message}


def _claim_boundary(status: str) -> dict[str, Any]:
    blocked_gates = list(COMPLETE_TEAM_BLOCKED_GATES)
    if status == "PASS":
        blocked_gates.remove("discord_token_env_readiness")
    safe_claim = (
        "Dedicated Discord token env file has redacted local readiness PASS; no Discord authentication, guild membership, Codex/Gateway smoke, connector preflight, signed evidence, final acceptance, or operator approval is proven."
        if status == "PASS"
        else "No safe Discord token-env readiness claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim live visible Discord bots or a complete marketing team from token-env presence alone.",
        "execution_scope": "redacted_discord_token_env_readiness",
        "status_pass_meaning": (
            "PASS means the explicit dedicated env file was readable, private, contained every required token env, "
            "and had no duplicated token values. It does not authenticate tokens or contact Discord."
        ),
        "blocked_gates": blocked_gates,
    }


def _safe_agent_ids(agent_ids: tuple[str, ...] | list[str] | None) -> tuple[str, ...]:
    cleaned = tuple(str(agent_id).strip() for agent_id in (agent_ids or ()) if str(agent_id).strip())
    return cleaned or tuple(team_readiness.REQUIRED_MARKETING_AGENT_IDS)


def _env_file_path_errors(env_file: Path, expected_env_file: Path) -> list[str]:
    expanded = env_file.expanduser()
    expected = expected_env_file.expanduser()
    errors: list[str] = []
    if not members.same_path(expanded, expected):
        errors.append(f"env file must match expected dedicated path: {expected}")
    if members.protected_secret_path(expanded):
        errors.append(f"refusing protected auth/env path: {expanded}")
    symlink = path_safety.symlink_component(expanded)
    if symlink is not None:
        errors.append(f"env file path must not contain symlink components: {symlink}")
    try:
        info = expanded.stat()
    except FileNotFoundError:
        errors.append(f"env file is missing: {expanded}")
        return errors
    if not stat.S_ISREG(info.st_mode):
        errors.append(f"env file path is not a regular file: {expanded}")
    if info.st_mode & 0o077:
        errors.append(f"env file must be chmod 600: {expanded}")
    return errors


def _token_presence(agents: list[members.AgentMember], env: dict[str, str]) -> dict[str, Any]:
    required = [agent.token_env for agent in agents]
    present: list[str] = []
    missing: list[str] = []
    duplicate_agent_ids: list[str] = []
    seen_values: dict[str, str] = {}
    for agent in agents:
        value = str(env.get(agent.token_env) or "").strip()
        if not value:
            missing.append(agent.token_env)
            continue
        present.append(agent.token_env)
        if value in seen_values:
            duplicate_agent_ids.append(f"{agent.id} duplicates {seen_values[value]}")
        else:
            seen_values[value] = agent.id
    return {
        "required_token_env": required,
        "present_token_env": present,
        "missing_token_env": missing,
        "duplicate_token_agent_ids": duplicate_agent_ids,
        "covered_agent_ids": [agent.id for agent in agents],
    }


def _frontmatter(date: str) -> str:
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            "sources: []",
            "tags: [marketing-team, discord-token-env, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _report_markdown(payload: dict[str, Any], *, date: str) -> str:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    next_actions = payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else []
    claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
    check_lines = [
        f"- `{check.get('status')}` `{check.get('name')}`: {check.get('message')}"
        for check in checks
        if isinstance(check, dict)
    ]
    return (
        _frontmatter(date)
        + "# Marketing Discord Token Env Readiness\n\n"
        + "## Summary\n\n"
        + f"Token env readiness status: `{payload.get('status')}`. "
        + f"Complete agentic marketing team: `{claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}`. "
        + f"Covered agents: `{len(data.get('covered_agent_ids', []))}`.\n\n"
        + "## Checks\n\n"
        + ("\n".join(check_lines) if check_lines else "- No checks were evaluated.")
        + "\n\n"
        + "## Findings\n\n"
        + f"- Required token env names: `{len(data.get('required_token_env', []))}`.\n"
        + f"- Present token env names: `{len(data.get('present_token_env', []))}`.\n"
        + f"- Missing token env names: `{len(data.get('missing_token_env', []))}`.\n"
        + f"- Duplicate token agent pairs: `{len(data.get('duplicate_token_agent_ids', []))}`.\n"
        + "- Token values were not printed or written to the report.\n"
        + "- Discord clients, Discord HTTP, Codex, connector auth, browser/session reads, and live mutations were not executed.\n\n"
        + "## Decisions\n\n"
        + "- Treat PASS here only as a redacted local prerequisite for sidecar-readiness.\n"
        + "- Keep sidecar-readiness as the authority for Discord token auth, bot identity, and guild membership.\n"
        + "- Keep the complete marketing-team claim blocked until the full signed live evidence and final acceptance gates pass.\n\n"
        + "## Open Questions\n\n"
        + "- Are the remaining Discord applications/client IDs and bot tokens ready for the operator-controlled sidecar-readiness run?\n\n"
        + "## Follow-ups\n\n"
        + ("\n".join(f"- `{item}`" for item in next_actions[:10]) if next_actions else "- No follow-up command was produced.")
        + "\n"
    )


def build_token_env_readiness(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    manifest: Path = visible_agents.DEFAULT_MANIFEST,
    env_file: Path = visible_agents.DEFAULT_ENV_FILE,
    expected_env_file: Path = visible_agents.DEFAULT_ENV_FILE,
    agent_ids: tuple[str, ...] | list[str] | None = None,
    enable_live: bool = False,
    write_report: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    checks: list[dict[str, str]] = []
    errors: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")

    selected_agent_ids = _safe_agent_ids(agent_ids)
    env_read = False
    env: dict[str, str] = {}
    manifest_payload: dict[str, Any] = {}
    scoped_agents: list[members.AgentMember] = []
    if errors:
        checks.append(_check_dict("REVISE", "input.date", "date must be YYYY-MM-DD"))
    else:
        try:
            manifest_payload, all_agents = members.load_agents(manifest.expanduser())
            report = members.Report()
            scoped_agents = members.scoped_agents(all_agents, selected_agent_ids, report)
            checks.extend(check.__dict__ for check in report.checks)
        except Exception as exc:
            checks.append(_check_dict("REVISE", "manifest.load", f"Could not load agent-member manifest: {exc}"))
            scoped_agents = []

    if not scoped_agents and not any(check["status"] == "REVISE" for check in checks):
        checks.append(_check_dict("REVISE", "agents.scope", "No selected agents were found in manifest"))

    path_errors = _env_file_path_errors(env_file, expected_env_file)
    if path_errors:
        status = "BLOCKED" if any("missing" in item for item in path_errors) else "REVISE"
        checks.append(_check_dict(status, "token_env.env_file", "; ".join(path_errors)))
    else:
        checks.append(_check_dict("PASS", "token_env.env_file", "Dedicated env file path, type, and chmod 600 metadata are valid"))

    if not enable_live:
        checks.append(_check_dict("BLOCKED", "token_env.live_enabled", "Pass --enable-live to read the dedicated env file and validate token presence"))
    elif path_errors:
        checks.append(_check_dict("BLOCKED", "token_env.read", "Env file was not read because path/type/mode checks did not pass"))
    else:
        try:
            env = members.load_env_file(env_file.expanduser())
            env_read = True
            checks.append(_check_dict("PASS", "token_env.read", "Dedicated env file was read under explicit --enable-live; values are redacted"))
        except Exception as exc:
            checks.append(_check_dict("REVISE", "token_env.read", f"Dedicated env file could not be read safely: {exc}"))

    if scoped_agents:
        validation_report = members.Report()
        members.validate_manifest(
            manifest_payload,
            scoped_agents,
            validation_report,
            require_client_ids=True,
            require_tokens=bool(enable_live and env_read),
            env=env if env_read else {},
            invite_next_action=False,
        )
        checks.extend(check.__dict__ for check in validation_report.checks)

    token_data = _token_presence(scoped_agents, env) if env_read else {
        "required_token_env": [agent.token_env for agent in scoped_agents],
        "present_token_env": [],
        "missing_token_env": [agent.token_env for agent in scoped_agents],
        "duplicate_token_agent_ids": [],
        "covered_agent_ids": [agent.id for agent in scoped_agents],
    }
    if env_read:
        if token_data["missing_token_env"]:
            checks.append(_check_dict("BLOCKED", "token_env.required_values", "Missing required token env(s): " + ", ".join(token_data["missing_token_env"])))
        elif token_data["duplicate_token_agent_ids"]:
            checks.append(_check_dict("REVISE", "token_env.unique_values", "Duplicate bot token values detected for: " + "; ".join(token_data["duplicate_token_agent_ids"])))
        else:
            checks.append(_check_dict("PASS", "token_env.required_values", "All selected agent token env names are present and unique by value"))

    status = _worst([check["status"] for check in checks] or ["REVISE"])
    if status == "PASS":
        checks.append(_check_dict("PASS", "token_env.ready", "Redacted token env readiness passed without Discord HTTP"))
    payload: dict[str, Any] = {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "checks": checks,
        "data": {
            **token_data,
            "manifest": str(manifest.expanduser()),
            "env_file": str(env_file.expanduser()),
            "expected_env_file": str(expected_env_file.expanduser()),
            "selected_agent_ids": list(selected_agent_ids),
            "env_file_read": env_read,
            "discord_http_attempted": False,
        },
        "next_actions": [],
        "secret_policy": _secret_policy(env_file_read=env_read, live_enabled=enable_live),
    }
    if errors:
        payload["errors"] = errors
    payload["claim_boundary"] = _claim_boundary(status)
    if status != "PASS":
        payload["next_actions"] = [
            "python3 scripts/operator_marketing_discord_token_env_readiness.py --enable-live --json"
        ]
    else:
        scope_args = " ".join(f"--agent-id {agent_id}" for agent_id in selected_agent_ids)
        payload["next_actions"] = [
            f"python3 scripts/hermes_discord_agent_members.py sidecar-readiness --env-file {env_file.expanduser()} {scope_args} --json"
        ]

    written_report_path: Path | None = None
    if write_report:
        report_path = workbench / "ops" / "reports" / f"{date}-marketing-discord-token-env-readiness-{status.lower()}.md"
        if report_path.exists() and not overwrite:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).append(f"report already exists: {_rel(report_path, workbench)}")
            payload["claim_boundary"] = _claim_boundary("REVISE")
        else:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
            payload["report"] = {"relative_path": _rel(report_path, workbench), "path": str(report_path)}
            written_report_path = report_path
            report_errors = validator.validate_markdown_file(report_path, workbench, template=False)
            if report_errors:
                payload["status"] = "REVISE"
                payload.setdefault("errors", []).extend(report_errors)
                payload["claim_boundary"] = _claim_boundary("REVISE")
    if written_report_path is not None:
        written_report_path.write_text(_report_markdown(payload, date=date), encoding="utf-8")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--manifest", type=Path, default=visible_agents.DEFAULT_MANIFEST)
    parser.add_argument("--env-file", type=Path, default=visible_agents.DEFAULT_ENV_FILE)
    parser.add_argument("--expected-env-file", type=Path, default=visible_agents.DEFAULT_ENV_FILE)
    parser.add_argument("--agent-id", action="append", default=[])
    parser.add_argument("--enable-live", action="store_true")
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_token_env_readiness(
        workbench=Path(args.workbench),
        manifest=args.manifest,
        env_file=args.env_file,
        expected_env_file=args.expected_env_file,
        agent_ids=tuple(args.agent_id or ()),
        enable_live=bool(args.enable_live),
        write_report=bool(args.write_report),
        date=str(args.date),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe Discord token-env readiness claim yet.')}")
        for check in payload.get("checks", []):
            print(f"{check['status']} {check['name']}: {check['message']}")
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
