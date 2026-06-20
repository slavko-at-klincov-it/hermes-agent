#!/usr/bin/env python3
"""No-secret live-smoke preflight for the Qwen-router/Codex-CLI target.

The script does not read ``~/.codex/auth.json``, ``~/.hermes/auth.json``,
``~/.hermes/.env``, or ``runtime/hermes/.env``. It checks only configuration
shape and file metadata needed before a real Discord -> Gateway -> Router ->
Codex CLI smoke is safe to run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_HERMES_HOME = PROJECT_HOME / "runtime" / "hermes"
DEFAULT_LAUNCH_AGENT = PROJECT_HOME / "launchd" / "ai.hermes.gateway.plist"
EXPECTED_MODEL = "qwen3.5:4b-mlx"
EXPECTED_BASE_URL = "http://127.0.0.1:11434/v1"
FORBIDDEN_DISCORD_TOOLSETS = {"file", "terminal", "skills", "memory", "session_search", "todo", "codex", "cronjob"}
FORBIDDEN_API_SERVER_TOOLSETS = FORBIDDEN_DISCORD_TOOLSETS | {"web", "browser", "safe", "coding", "debugging", "hermes-api-server"}
SAFE_REGULAR_SLASH = {"status"}
API_SERVER_LOOPBACK_HOSTS = {"", "127.0.0.1", "localhost", "::1"}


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
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "inspected": ["runtime/hermes/config.yaml", "runtime/hermes/shell-hooks-allowlist.json metadata/JSON", "launchd plist when present"],
            },
        }


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml
    except Exception as exc:  # pragma: no cover - environment issue
        raise RuntimeError(f"PyYAML is required: {exc}") from exc
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise RuntimeError(f"{path} must contain a YAML mapping")
    return data


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return [value]


def _configured(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set)):
        return any(str(item).strip() for item in value)
    return value not in (None, "", [], (), set())


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _falsey(value: Any) -> bool:
    if isinstance(value, bool):
        return value is False
    if value is None:
        return False
    return str(value).strip().lower() in {"0", "false", "no", "n", "off"}


def _git_worktree(path: Path) -> bool:
    try:
        completed = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0 and completed.stdout.strip().lower() == "true"


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_model(report: Report, config: dict[str, Any]) -> None:
    model = _mapping(config.get("model"))
    provider = str(model.get("provider") or "").strip()
    default = str(model.get("default") or model.get("model") or "").strip()
    base_url = str(model.get("base_url") or "").strip().rstrip("/")
    runtime = str(model.get("openai_runtime") or "auto").strip().lower() or "auto"
    ok = provider == "custom" and default == EXPECTED_MODEL and base_url == EXPECTED_BASE_URL and runtime == "auto"
    if ok:
        report.add("PASS", "model", "Hermes main model is local custom Qwen with openai_runtime=auto")
    else:
        report.add(
            "REVISE",
            "model",
            f"Expected provider=custom default={EXPECTED_MODEL} base_url={EXPECTED_BASE_URL} openai_runtime=auto; found provider={provider!r} default={default!r} base_url={base_url!r} runtime={runtime!r}",
        )
        report.action("Repair model config with the Qwen profile helper; do not switch Hermes to openai-codex or codex_app_server.")


def _check_router(report: Report, config: dict[str, Any], *, channel_id: str | None) -> None:
    router = _mapping(config.get("qwen_codex_router"))
    if _truthy(router.get("enabled")):
        report.add("PASS", "router.enabled", "qwen_codex_router is enabled")
    else:
        report.add("REVISE", "router.enabled", "qwen_codex_router.enabled must be true before live Discord worker smokes")
        report.action("Enable qwen_codex_router before testing Discord coding/automation tasks.")
        return

    workdirs = _mapping(router.get("channel_workdirs"))
    if not workdirs:
        report.add("BLOCKED", "router.channel_workdirs", "No channel_workdirs configured; live worker tasks will ask one workdir question instead of starting Codex")
        report.action("Configure qwen_codex_router.channel_workdirs with the test Discord channel ID mapped to a clean disposable absolute Git worktree.")
        return

    ids = [channel_id] if channel_id else sorted(str(key) for key in workdirs)
    invalid: list[str] = []
    missing: list[str] = []
    for cid in ids:
        if cid is None:
            continue
        raw = workdirs.get(str(cid))
        if not raw:
            missing.append(str(cid))
            continue
        path = Path(str(raw)).expanduser()
        if not path.is_absolute() or not path.is_dir() or not _git_worktree(path):
            invalid.append(str(cid))
    if missing:
        report.add("BLOCKED", "router.channel_workdirs", "Requested Discord channel has no workdir mapping")
        report.action("Add a channel_workdirs entry for the exact live-smoke Discord channel.")
    elif invalid:
        report.add("REVISE", "router.channel_workdirs", "One or more channel_workdirs entries are not absolute existing Git worktrees")
        report.action("Map live-smoke channels only to clean disposable Git worktrees.")
    else:
        report.add("PASS", "router.channel_workdirs", "Configured channel_workdirs resolve to absolute Git worktrees")


def _check_discord_toolsets(report: Report, config: dict[str, Any]) -> None:
    platform_toolsets = _mapping(config.get("platform_toolsets"))
    discord = platform_toolsets.get("discord")
    if not isinstance(discord, list):
        report.add("REVISE", "discord.toolsets", "platform_toolsets.discord must be an explicit empty list")
        return
    configured = {str(item).strip() for item in discord if str(item).strip()}
    if configured:
        forbidden = sorted(configured & FORBIDDEN_DISCORD_TOOLSETS)
        detail = ", ".join(sorted(configured))
        if forbidden:
            detail += " (direct agentic: " + ", ".join(forbidden) + ")"
        report.add("REVISE", "discord.toolsets", "Discord Qwen exposes toolset(s): " + detail)
        report.action("Keep Discord Qwen toolsets empty; worker tasks go through qwen_codex_router and codex_delegate.")
    else:
        report.add("PASS", "discord.toolsets", "Discord Qwen platform toolsets are explicitly empty")

    channel_toolsets: set[str] = set()
    for label, section in _discord_sections(config):
        for entry in _as_list(section.get("channel_toolsets")):
            if not isinstance(entry, dict):
                continue
            raw = entry.get("toolsets") if "toolsets" in entry else entry.get("toolset")
            for item in _as_list(raw):
                text = str(item).strip()
                if text:
                    channel_toolsets.add(text)
    if channel_toolsets:
        report.add(
            "REVISE",
            "discord.channel_toolsets",
            "Discord Qwen exposes scoped toolset(s): " + ", ".join(sorted(channel_toolsets)),
        )
        report.action("Remove Discord channel_toolsets for the delegation-first gate; use qwen_codex_router.channel_workdirs instead.")
    else:
        report.add("PASS", "discord.channel_toolsets", "Discord Qwen has no scoped channel toolsets")


def _platform_config_sources(config: dict[str, Any], platform: str) -> Iterable[tuple[str, dict[str, Any]]]:
    gateway = _mapping(config.get("gateway"))
    gateway_platforms = _mapping(gateway.get("platforms"))
    gateway_cfg = gateway_platforms.get(platform)
    if isinstance(gateway_cfg, dict):
        yield f"gateway.platforms.{platform}", gateway_cfg

    platforms = _mapping(config.get("platforms"))
    platform_cfg = platforms.get(platform)
    if isinstance(platform_cfg, dict):
        yield f"platforms.{platform}", platform_cfg

    top_level = config.get(platform)
    if isinstance(top_level, dict):
        yield platform, top_level


def _api_server_enabled_sources(config: dict[str, Any]) -> list[str]:
    sources: list[str] = []
    if _truthy(os.environ.get("API_SERVER_ENABLED")):
        sources.append("API_SERVER_ENABLED")
    if str(os.environ.get("API_SERVER_KEY") or "").strip():
        sources.append("API_SERVER_KEY")

    for label, platform_cfg in _platform_config_sources(config, "api_server"):
        extra = platform_cfg.get("extra")
        if _truthy(platform_cfg.get("enabled")):
            sources.append(f"{label}.enabled")
        if isinstance(extra, dict) and _configured(extra.get("key")):
            sources.append(f"{label}.extra.key")
    return sources


def _api_server_key_configured(config: dict[str, Any]) -> bool:
    if str(os.environ.get("API_SERVER_KEY") or "").strip():
        return True
    for _label, platform_cfg in _platform_config_sources(config, "api_server"):
        extra = platform_cfg.get("extra")
        if isinstance(extra, dict) and _configured(extra.get("key")):
            return True
    return False


def _api_server_host(config: dict[str, Any]) -> tuple[str, str]:
    env_host = str(os.environ.get("API_SERVER_HOST") or "").strip()
    if env_host:
        return env_host, "API_SERVER_HOST"
    for label, platform_cfg in _platform_config_sources(config, "api_server"):
        extra = platform_cfg.get("extra")
        host = ""
        if isinstance(extra, dict):
            host = str(extra.get("host") or "").strip()
        if not host:
            host = str(platform_cfg.get("host") or "").strip()
        if host:
            return host, f"{label}.host"
    return "127.0.0.1", "default"


def _check_api_server_surface(report: Report, config: dict[str, Any]) -> None:
    sources = _api_server_enabled_sources(config)
    if not sources:
        report.add("INFO", "api_server.enabled", "API server is not enabled for the Discord Qwen-router/Codex-worker gate")
        return

    report.add("PASS", "api_server.enabled", "API server is enabled via " + ", ".join(sources))
    if _api_server_key_configured(config):
        report.add("PASS", "api_server.auth", "API server bearer key is configured")
    else:
        report.add("REVISE", "api_server.auth", "API server is enabled without API_SERVER_KEY or platforms.api_server.extra.key")
        report.action("Set a bearer key or disable the API server before live Qwen/Codex testing.")

    host, host_source = _api_server_host(config)
    if host.strip().lower() in API_SERVER_LOOPBACK_HOSTS:
        report.add("PASS", "api_server.host", "API server host is loopback-only")
    else:
        report.add("REVISE", "api_server.host", f"API server host from {host_source} is non-loopback")
        report.action("Keep API_SERVER_HOST on 127.0.0.1 for the Discord Qwen-router/Codex-worker gate or run a separate API-server auth/firewall smoke.")

    api_toolsets = _mapping(config.get("platform_toolsets")).get("api_server")
    if not isinstance(api_toolsets, list):
        report.add("REVISE", "api_server.toolsets", "platform_toolsets.api_server must be an explicit empty list for the Discord Qwen-router/Codex-worker gate")
        report.action("Set platform_toolsets.api_server: [] before enabling the API server beside the Qwen Discord profile.")
        return

    configured = {str(item).strip() for item in api_toolsets if str(item).strip()}
    forbidden = sorted(configured & FORBIDDEN_API_SERVER_TOOLSETS)
    if configured:
        detail = ", ".join(sorted(configured))
        if forbidden:
            detail += " (direct agentic: " + ", ".join(forbidden) + ")"
        report.add("REVISE", "api_server.toolsets", "API server exposes Qwen-unfriendly toolset(s): " + detail)
        report.action("Keep API-server Qwen toolsets empty until a separate API-server smoke proves each added tool path.")
    else:
        report.add("PASS", "api_server.toolsets", "API server Qwen surface is explicitly tool-free")


def _discord_sections(config: dict[str, Any]) -> Iterable[tuple[str, dict[str, Any]]]:
    discord = config.get("discord")
    if isinstance(discord, dict):
        yield "discord", discord
        extra = discord.get("extra")
        if isinstance(extra, dict):
            yield "discord.extra", extra
    platforms = _mapping(config.get("platforms"))
    plat = platforms.get("discord")
    if isinstance(plat, dict):
        yield "platforms.discord", plat
        extra = plat.get("extra")
        if isinstance(extra, dict):
            yield "platforms.discord.extra", extra
    gateway = _mapping(config.get("gateway"))
    gateway_platforms = _mapping(gateway.get("platforms"))
    gplat = gateway_platforms.get("discord")
    if isinstance(gplat, dict):
        yield "gateway.platforms.discord", gplat
        extra = gplat.get("extra")
        if isinstance(extra, dict):
            yield "gateway.platforms.discord.extra", extra


def _first_configured(config: dict[str, Any], keys: set[str]) -> tuple[str, str] | None:
    for label, section in _discord_sections(config):
        for key in keys:
            if key in section and _configured(section.get(key)):
                return label, key
    return None


def _check_discord_access(report: Report, config: dict[str, Any]) -> None:
    message_gate = _first_configured(config, {"allow_from", "allowed_users", "allowed_roles"})
    if message_gate:
        report.add("PASS", "discord.message_access", f"Discord message allowlist is configured via {message_gate[0]}.{message_gate[1]}")
    else:
        report.add("REVISE", "discord.message_access", "Discord message allowlist is not visible in YAML")
        report.action("Set explicit Discord message/admin allowlists before live Qwen/Codex testing.")

    dm_admin = _first_configured(config, {"allow_admin_from"})
    group_admin = _first_configured(config, {"group_allow_admin_from"})
    if group_admin:
        report.add("PASS", "discord.group_admin", f"Discord server slash admin gate is configured via {group_admin[0]}.{group_admin[1]}")
    else:
        report.add("REVISE", "discord.group_admin", "Discord server slash-command admin gate is not configured")
        report.action("Configure group_allow_admin_from so regular Discord users cannot run provider/runtime-changing slash commands.")
    if dm_admin:
        report.add("PASS", "discord.dm_admin", f"Discord DM slash admin gate is configured via {dm_admin[0]}.{dm_admin[1]}")
    else:
        report.add("INFO", "discord.dm_admin", "Discord DM slash admin gate is not configured; acceptable only if DMs are not used")

    regular: set[str] = set()
    for _label, section in _discord_sections(config):
        for key in ("user_allowed_commands", "group_user_allowed_commands"):
            regular.update(str(item).strip().lstrip("/").lower() for item in _as_list(section.get(key)) if str(item).strip())
    unexpected = sorted(regular - SAFE_REGULAR_SLASH)
    if unexpected:
        report.add("REVISE", "discord.regular_slash", "Regular Discord users can run unsafe slash command(s): " + ", ".join(unexpected))
    else:
        report.add("PASS", "discord.regular_slash", "Regular Discord slash commands are limited to /status or built-in floor")

    mention = _first_configured(config, {"require_mention"})
    if mention and _falsey(_config_get(config, mention[0].split(".") + [mention[1]])):
        report.add("REVISE", "discord.require_mention", "Discord require_mention is explicitly disabled")
    else:
        report.add("PASS", "discord.require_mention", "Discord require_mention is enabled or on Hermes default")
    auto_thread = _first_configured(config, {"auto_thread"})
    if auto_thread and _falsey(_config_get(config, auto_thread[0].split(".") + [auto_thread[1]])):
        report.add("REVISE", "discord.auto_thread", "Discord auto_thread is explicitly disabled")
    else:
        report.add("PASS", "discord.auto_thread", "Discord auto_thread is enabled or on Hermes default")


def _config_get(config: dict[str, Any], path: list[str]) -> Any:
    current: Any = config
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _check_hooks(report: Report, hermes_home: Path, config: dict[str, Any]) -> None:
    if _truthy(config.get("hooks_auto_accept")):
        report.add("REVISE", "hooks.auto_accept", "hooks_auto_accept is enabled")
    else:
        report.add("PASS", "hooks.auto_accept", "hooks_auto_accept is disabled")

    hooks = _mapping(config.get("hooks"))
    pre_llm = hooks.get("pre_llm_call")
    if not isinstance(pre_llm, list) or not pre_llm:
        report.add("PASS", "hooks.pre_llm_call", "No pre_llm_call hook configured")
        return

    allowlist_path = hermes_home / "shell-hooks-allowlist.json"
    try:
        allowlist = json.loads(allowlist_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        report.add("REVISE", "hooks.allowlist", "shell-hooks-allowlist.json is missing")
        return
    except Exception as exc:
        report.add("REVISE", "hooks.allowlist", f"shell-hooks-allowlist.json is unreadable JSON: {exc}")
        return

    approvals = allowlist.get("approvals") if isinstance(allowlist, dict) else None
    approvals = approvals if isinstance(approvals, list) else []
    for index, entry in enumerate(pre_llm, start=1):
        if not isinstance(entry, dict):
            report.add("REVISE", "hooks.pre_llm_call", f"pre_llm_call hook #{index} is not a mapping")
            continue
        command = str(entry.get("command") or "")
        command_lower = command.lower()
        if any(marker in command_lower for marker in ("openai-codex", "codex_app_server", "codex_responses", "backend-api/codex")):
            report.add("REVISE", "hooks.pre_llm_call", f"pre_llm_call hook #{index} contains forbidden Codex-provider routing marker")
        cmd_path = Path(command.split()[0]).expanduser() if command.strip() else Path("")
        if not cmd_path.is_absolute() or not cmd_path.exists() or not os.access(cmd_path, os.X_OK):
            report.add("REVISE", "hooks.pre_llm_call", f"pre_llm_call hook #{index} script is missing or not executable")
            continue
        approved = next(
            (
                approval
                for approval in approvals
                if isinstance(approval, dict)
                and approval.get("event") == "pre_llm_call"
                and approval.get("command") == command
            ),
            None,
        )
        if not approved:
            report.add("REVISE", "hooks.pre_llm_call", f"pre_llm_call hook #{index} is not allowlisted")
            report.action("Review configured pre_llm_call hooks, revoke unapproved hooks by index, then re-approve deliberately before live testing.")
            continue
        approved_hash = str(approved.get("script_sha256_at_approval") or "")
        if approved_hash:
            current_hash = _hash_file(cmd_path)
            if current_hash != approved_hash:
                report.add("REVISE", "hooks.pre_llm_call", f"pre_llm_call hook #{index} changed since approval")
                report.action("Review the changed pre_llm_call hook, revoke the old approval, restart/approve once, and rerun this preflight.")
                continue
        else:
            approved_mtime = str(approved.get("script_mtime_at_approval") or "")
            current_mtime = ""
            try:
                import datetime as _dt

                current_mtime = _dt.datetime.fromtimestamp(cmd_path.stat().st_mtime, tz=_dt.timezone.utc).isoformat().replace("+00:00", "Z")
            except OSError:
                pass
            if approved_mtime and current_mtime and current_mtime > approved_mtime:
                report.add("REVISE", "hooks.pre_llm_call", f"pre_llm_call hook #{index} changed since approval")
                report.action("Review the changed pre_llm_call hook, revoke the old approval, restart/approve once, and rerun this preflight.")
                continue
        report.add("PASS", "hooks.pre_llm_call", f"pre_llm_call hook #{index} is allowlisted and unchanged")


def _check_launch_agent(report: Report, plist_path: Path) -> None:
    if not plist_path.exists():
        report.add("INFO", "launch_agent", "LaunchAgent plist not found at expected project path")
        return
    try:
        with plist_path.open("rb") as fh:
            data = plistlib.load(fh)
    except Exception as exc:
        report.add("REVISE", "launch_agent", f"LaunchAgent plist is unreadable: {exc}")
        return
    env = data.get("EnvironmentVariables") if isinstance(data, dict) else None
    env = env if isinstance(env, dict) else {}
    missing = [key for key in ("HERMES_HOME", "CODEX_HOME", "PATH") if not str(env.get(key) or "").strip()]
    if missing:
        report.add("REVISE", "launch_agent", "LaunchAgent missing environment variable(s): " + ", ".join(missing))
    else:
        report.add("PASS", "launch_agent", "LaunchAgent exposes HERMES_HOME, CODEX_HOME, and PATH shape")
    path_value = str(env.get("PATH") or "")
    if "codex" in path_value or shutil.which("codex"):
        report.add("PASS", "launch_agent.codex_path", "Codex CLI is reachable from current PATH or LaunchAgent PATH shape")
    else:
        report.add("BLOCKED", "launch_agent.codex_path", "Codex CLI is not visible on PATH")


def evaluate(*, hermes_home: Path, launch_agent: Path, channel_id: str | None = None) -> Report:
    report = Report()
    config_path = hermes_home / "config.yaml"
    if not config_path.exists():
        report.add("REVISE", "config", f"Missing config.yaml at {config_path}")
        return report
    try:
        config = _load_yaml(config_path)
    except Exception as exc:
        report.add("REVISE", "config", str(exc))
        return report
    _check_model(report, config)
    _check_router(report, config, channel_id=channel_id)
    _check_discord_toolsets(report, config)
    _check_discord_access(report, config)
    _check_api_server_surface(report, config)
    _check_hooks(report, hermes_home, config)
    _check_launch_agent(report, launch_agent)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes-home", type=Path, default=DEFAULT_HERMES_HOME)
    parser.add_argument("--launch-agent", type=Path, default=DEFAULT_LAUNCH_AGENT)
    parser.add_argument("--channel-id", help="Optional Discord channel ID expected to be mapped in qwen_codex_router.channel_workdirs")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = evaluate(
        hermes_home=args.hermes_home,
        launch_agent=args.launch_agent,
        channel_id=args.channel_id,
    )
    payload = report.as_dict()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"status={payload['status']}")
        for check in payload["checks"]:
            print(f"{check['status']} {check['name']}: {check['message']}")
        if payload["next_actions"]:
            print("next_actions:")
            for action in payload["next_actions"]:
                print(f"- {action}")
    return 0 if report.status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
