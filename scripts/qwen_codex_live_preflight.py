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
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_HERMES_HOME = PROJECT_HOME / "runtime" / "hermes"
DEFAULT_LAUNCH_AGENT = PROJECT_HOME / "launchd" / "ai.hermes.gateway.plist"
DEFAULT_CODEX_BRIDGE_LAUNCH_AGENT = PROJECT_HOME / "launchd" / "ai.hermes.codex-bridge.plist"
EXPECTED_CODEX_HOME = PROJECT_HOME / "runtime" / "codex-hermes-discord"
EXPECTED_CODEX_BRIDGE_WORKDIR = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
CODEX_BRIDGE_OVERLAY_FILE = PROJECT_HOME / "overlays" / "hermes-agent" / "tools" / "codex_bridge_gateway.py"
CODEX_BRIDGE_RUNTIME_FILE = EXPECTED_CODEX_BRIDGE_WORKDIR / "tools" / "codex_bridge_gateway.py"
EXPECTED_MODEL = "qwen3.5:4b-mlx"
EXPECTED_BASE_URL = "http://127.0.0.1:11434/v1"
FORBIDDEN_DISCORD_TOOLSETS = {"file", "terminal", "skills", "memory", "session_search", "todo", "codex", "cronjob"}
FORBIDDEN_API_SERVER_TOOLSETS = FORBIDDEN_DISCORD_TOOLSETS | {"web", "browser", "safe", "coding", "debugging", "hermes-api-server"}
SAFE_DISCORD_ACTION_TOOLSETS = {"discord", "discord_admin"}
SAFE_DISCORD_ACTIONS = {"create_thread", "archive_thread", "create_category", "create_text_channel", "delete_channel"}
SAFE_REGULAR_SLASH = {"status"}
API_SERVER_LOOPBACK_HOSTS = {"", "127.0.0.1", "localhost", "::1"}
CODEX_BRIDGE_URL_ENV = "HERMES_CODEX_BRIDGE_URL"
CODEX_BRIDGE_REQUIRED_ENV = "HERMES_CODEX_BRIDGE_REQUIRED"
CODEX_BRIDGE_TIMEOUT_ENV = "HERMES_CODEX_BRIDGE_TIMEOUT"
CODEX_BRIDGE_HOST_ENV = "HERMES_CODEX_BRIDGE_HOST"
CODEX_BRIDGE_PORT_ENV = "HERMES_CODEX_BRIDGE_PORT"
MIN_CODEX_BRIDGE_TIMEOUT_SECONDS = 180.0
CODEX_BRIDGE_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
CODEX_AUTH_PROBE_MARKER = "CODEX_HERMES_PREFLIGHT_OK"
CODEX_WORKER_LOCK_FILE_NAME = ".hermes-codex-worker.lock"
CODEX_AUTH_BLOCKER_RE = re.compile(
    r"refresh_token_reused|token_expired|invalid_grant|invalid_token|"
    r"provider authentication failed|not logged in|login required|reauth|oauth|"
    r"\b(?:401|403)\b",
    re.IGNORECASE,
)
AUTH_REDACTION_PATTERNS = (
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)\S+"),
    re.compile(r"(?i)(refresh[_-]?token\s*[:=]\s*)\S+"),
    re.compile(r"(?i)(access[_-]?token\s*[:=]\s*)\S+"),
    re.compile(r"\bsk-[A-Za-z0-9][A-Za-z0-9_\-]{12,}\b"),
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
                "inspected": [
                    "runtime/hermes/config.yaml",
                    "runtime/hermes/shell-hooks-allowlist.json metadata/JSON",
                    "launchd plist when present",
                    "Codex Bridge LaunchAgent plist when required/configured",
                    "Codex Bridge tracked overlay and live runtime file hashes",
                    "Codex Bridge /health endpoint when requested",
                    "Codex CLI auth probe stdout/stderr metadata when enabled; no auth file contents",
                ],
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


def _git_worktree_dirty(path: Path) -> bool:
    try:
        completed = subprocess.run(
            ["git", "-C", str(path), "status", "--porcelain=v1"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return True
    return completed.returncode != 0 or bool(completed.stdout.strip())


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _channel_allow_dirty(router: dict[str, Any], channel_id: str) -> bool:
    if _truthy(router.get("allow_dirty")):
        return True
    allow_dirty_channels = {str(item).strip() for item in _as_list(router.get("allow_dirty_channels"))}
    if channel_id in allow_dirty_channels:
        return True
    channel_allow_dirty = _mapping(router.get("channel_allow_dirty"))
    return _truthy(channel_allow_dirty.get(channel_id))


def _redact_probe_text(text: str, *, limit: int = 500) -> str:
    out = text or ""
    for pattern in AUTH_REDACTION_PATTERNS:
        out = pattern.sub(lambda match: f"{match.group(1)}[REDACTED]" if match.groups() else "[REDACTED]", out)
    out = out.replace("\r", "\n").strip()
    if len(out) > limit:
        out = out[:limit].rstrip() + "... [truncated]"
    return out


def _normalized_path(path: Path) -> Path:
    return path.expanduser().resolve(strict=False)


def _path_matches(raw_path: str, expected: Path) -> bool:
    if not raw_path.strip():
        return False
    return _normalized_path(Path(raw_path)) == _normalized_path(expected)


def _load_plist(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        with path.open("rb") as fh:
            data = plistlib.load(fh)
    except Exception as exc:
        return None, str(exc)
    if not isinstance(data, dict):
        return None, "plist root is not a dictionary"
    return data, None


def _plist_env(data: dict[str, Any]) -> dict[str, str]:
    env = data.get("EnvironmentVariables")
    env = env if isinstance(env, dict) else {}
    return {str(key): str(value) for key, value in env.items() if str(value).strip()}


def _codex_bridge_url_problem(raw_url: str) -> str:
    raw_url = raw_url.strip()
    if not raw_url:
        return "Codex bridge URL is missing"
    parsed = urlparse(raw_url)
    if parsed.scheme != "http":
        return "Codex bridge URL must use local http"
    if parsed.username or parsed.password:
        return "Codex bridge URL must not include credentials"
    if not parsed.hostname:
        return "Codex bridge URL must include a host"
    if parsed.hostname.lower() not in CODEX_BRIDGE_LOOPBACK_HOSTS:
        return "Codex bridge URL must point to localhost, 127.0.0.1, or ::1"
    try:
        port = parsed.port
    except ValueError:
        return "Codex bridge URL contains an invalid port"
    if port is not None and not (1 <= port <= 65535):
        return "Codex bridge URL port is out of range"
    if parsed.query or parsed.fragment:
        return "Codex bridge URL must not include query or fragment text"
    return ""


def _codex_bridge_health_url(raw_url: str) -> str:
    return f"{raw_url.rstrip('/')}/health"


def _codex_worker_reauth_action(codex_home: str) -> str:
    return (
        "Pause Discord Codex worker traffic, then run "
        f"`CODEX_HOME={codex_home!s} codex logout` followed by "
        f"`CODEX_HOME={codex_home!s} codex login` in an operator terminal. "
        "After login, rerun this preflight. Do not read, copy, or print auth.json."
    )


def _worker_lock_path(codex_home: str) -> Path:
    return Path(codex_home).expanduser() / CODEX_WORKER_LOCK_FILE_NAME


def _acquire_codex_worker_probe_lock(codex_home: str):
    if fcntl is None:
        return None, ""
    lock_path = _worker_lock_path(codex_home)
    lock_file = None
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_file = lock_path.open("a+", encoding="utf-8")
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if lock_file is not None:
            lock_file.close()
        return None, "Codex worker is busy; CODEX_HOME file lock is held by another worker process"
    except OSError as exc:
        if lock_file is not None:
            lock_file.close()
        return None, f"Codex worker lock unavailable: {_redact_probe_text(str(exc))}"
    return lock_file, ""


def _release_codex_worker_probe_lock(lock_file) -> None:
    if lock_file is None or fcntl is None:
        return
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        lock_file.close()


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
    pools: dict[str, Any] = {}
    for key in ("channel_workdir_pools", "workdir_pools"):
        pools.update(_mapping(router.get(key)))
    has_any_workdir = bool(workdirs) or any(_as_list(value) for value in pools.values())
    if not has_any_workdir:
        report.add("BLOCKED", "router.channel_workdirs", "No channel_workdirs or channel_workdir_pools configured; live worker tasks will ask one workdir question instead of starting Codex")
        report.action("Configure qwen_codex_router.channel_workdirs or channel_workdir_pools with the test Discord channel ID mapped to clean disposable absolute Git worktree(s).")
        return

    ids = [channel_id] if channel_id else sorted({str(key) for key in workdirs} | {str(key) for key in pools})
    invalid: list[str] = []
    missing: list[str] = []
    dirty: list[str] = []
    for cid in ids:
        if cid is None:
            continue
        raw_values: list[Any] = []
        raw = workdirs.get(str(cid))
        if raw:
            raw_values.append(raw)
        raw_values.extend(_as_list(pools.get(str(cid))))
        if not raw_values:
            missing.append(str(cid))
            continue
        paths = [Path(str(raw_value)).expanduser() for raw_value in raw_values]
        if any(not path.is_absolute() or not path.is_dir() or not _git_worktree(path) for path in paths):
            invalid.append(str(cid))
            continue
        if not _channel_allow_dirty(router, str(cid)) and all(_git_worktree_dirty(path) for path in paths):
            dirty.append(str(cid))
    if missing:
        report.add("BLOCKED", "router.channel_workdirs", "Requested Discord channel has no workdir mapping")
        report.action("Add a channel_workdirs or channel_workdir_pools entry for the exact live-smoke Discord channel.")
    elif invalid:
        report.add("REVISE", "router.channel_workdirs", "One or more channel_workdirs/channel_workdir_pools entries are not absolute existing Git worktrees")
        report.action("Map live-smoke channels only to clean disposable Git worktrees.")
    elif dirty:
        report.add("BLOCKED", "router.channel_workdirs.clean", "All configured channel_workdirs/channel_workdir_pools candidates are dirty for: " + ", ".join(dirty))
        report.action("Clean one configured scratch Git worktree, map the channel to a clean disposable worktree, or explicitly operator-gate allow_dirty for a scoped task.")
    else:
        report.add("PASS", "router.channel_workdirs", "Configured channel_workdirs/channel_workdir_pools resolve to absolute Git worktrees")
        report.add("PASS", "router.channel_workdirs.clean", "At least one configured Git worktree per checked channel is clean or explicitly allow_dirty-gated")


def _check_discord_toolsets(
    report: Report,
    config: dict[str, Any],
    *,
    allow_discord_actions: set[str] | None = None,
) -> None:
    allow_discord_actions = allow_discord_actions or set()
    platform_toolsets = _mapping(config.get("platform_toolsets"))
    discord = platform_toolsets.get("discord")
    if not isinstance(discord, list):
        report.add("REVISE", "discord.toolsets", "platform_toolsets.discord must be an explicit empty list")
        return
    configured = {str(item).strip() for item in discord if str(item).strip()}
    if allow_discord_actions:
        unexpected_actions = sorted(allow_discord_actions - SAFE_DISCORD_ACTIONS)
        if unexpected_actions:
            report.add("REVISE", "discord.action_allowlist", "Unsupported temporary Discord action(s): " + ", ".join(unexpected_actions))
            report.action("Use only create_thread/archive_thread or create_category/create_text_channel/delete_channel for reversible Discord action smokes.")
        unexpected_toolsets = sorted(configured - SAFE_DISCORD_ACTION_TOOLSETS)
        if unexpected_toolsets:
            report.add("REVISE", "discord.toolsets", "Temporary Discord action smoke exposes unsupported toolset(s): " + ", ".join(unexpected_toolsets))
            report.action("For the reversible Discord action smoke, expose only the exact required discord/discord_admin toolset(s).")
        elif configured and configured <= SAFE_DISCORD_ACTION_TOOLSETS:
            report.add("PASS", "discord.toolsets", "Temporary Discord action smoke exposes only scoped Discord toolsets")
        else:
            report.add("REVISE", "discord.toolsets", "Temporary Discord action smoke requires a scoped Discord toolset")
            report.action("Temporarily set platform_toolsets.discord to the exact required toolset(s), then restore [].")

        server_actions = {
            str(item).strip()
            for item in _as_list(_mapping(config.get("discord")).get("server_actions"))
            if str(item).strip()
        }
        missing_actions = sorted(allow_discord_actions - server_actions)
        extra_actions = sorted(server_actions - allow_discord_actions)
        if missing_actions:
            report.add("REVISE", "discord.server_actions", "Temporary Discord action smoke is missing server_actions: " + ", ".join(missing_actions))
            report.action("Temporarily set discord.server_actions to exactly the requested reversible action list.")
        elif extra_actions:
            report.add("REVISE", "discord.server_actions", "Temporary Discord action smoke exposes extra action(s): " + ", ".join(extra_actions))
            report.action("Limit discord.server_actions to the reversible smoke actions only.")
        else:
            report.add("PASS", "discord.server_actions", "Temporary Discord action allowlist is exactly scoped")
    elif configured:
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


def _check_launch_agent(report: Report, plist_path: Path) -> dict[str, str]:
    if not plist_path.exists():
        report.add("INFO", "launch_agent", "LaunchAgent plist not found at expected project path")
        return {}
    data, error = _load_plist(plist_path)
    if error or data is None:
        report.add("REVISE", "launch_agent", f"LaunchAgent plist is unreadable: {error}")
        return {}
    env = _plist_env(data)
    missing = [key for key in ("HERMES_HOME", "CODEX_HOME", "PATH") if not str(env.get(key) or "").strip()]
    if missing:
        report.add("REVISE", "launch_agent", "LaunchAgent missing environment variable(s): " + ", ".join(missing))
    else:
        report.add("PASS", "launch_agent", "LaunchAgent exposes HERMES_HOME, CODEX_HOME, and PATH shape")
    codex_home = str(env.get("CODEX_HOME") or "")
    if codex_home and _path_matches(codex_home, EXPECTED_CODEX_HOME):
        report.add("PASS", "launch_agent.codex_home", "LaunchAgent uses the dedicated Hermes Codex worker CODEX_HOME")
    elif codex_home:
        report.add(
            "REVISE",
            "launch_agent.codex_home",
            f"LaunchAgent CODEX_HOME must be {EXPECTED_CODEX_HOME}, not {codex_home}",
        )
        report.action("Move Gateway/Codex worker auth to the dedicated runtime CODEX_HOME; do not use the operator's normal ~/.codex profile.")
    path_value = str(env.get("PATH") or "")
    if "codex" in path_value or shutil.which("codex"):
        report.add("PASS", "launch_agent.codex_path", "Codex CLI is reachable from current PATH or LaunchAgent PATH shape")
    else:
        report.add("BLOCKED", "launch_agent.codex_path", "Codex CLI is not visible on PATH")
    return env


def _check_codex_bridge_launch_agent(report: Report, plist_path: Path, bridge_url: str) -> None:
    if not plist_path.exists():
        report.add("REVISE", "codex_bridge.launch_agent", f"Codex Bridge LaunchAgent plist is missing at {plist_path}")
        report.action("Install a dedicated ai.hermes.codex-bridge LaunchAgent before requiring bridge mode.")
        return
    data, error = _load_plist(plist_path)
    if error or data is None:
        report.add("REVISE", "codex_bridge.launch_agent", f"Codex Bridge LaunchAgent plist is unreadable: {error}")
        return

    label = str(data.get("Label") or "")
    program_args = [str(item) for item in data.get("ProgramArguments") or []]
    working_dir = str(data.get("WorkingDirectory") or "")
    env = _plist_env(data)

    if label == "ai.hermes.codex-bridge" and any(item == "tools.codex_bridge_gateway" for item in program_args):
        report.add("PASS", "codex_bridge.launch_agent", "Codex Bridge LaunchAgent runs tools.codex_bridge_gateway")
    else:
        report.add("REVISE", "codex_bridge.launch_agent", "Codex Bridge LaunchAgent must run tools.codex_bridge_gateway with label ai.hermes.codex-bridge")

    if working_dir and _path_matches(working_dir, EXPECTED_CODEX_BRIDGE_WORKDIR):
        report.add("PASS", "codex_bridge.working_directory", "Codex Bridge LaunchAgent starts inside the Hermes agent runtime")
    else:
        report.add("REVISE", "codex_bridge.working_directory", f"Codex Bridge WorkingDirectory must be {EXPECTED_CODEX_BRIDGE_WORKDIR}")

    codex_home = str(env.get("CODEX_HOME") or "")
    if codex_home and _path_matches(codex_home, EXPECTED_CODEX_HOME):
        report.add("PASS", "codex_bridge.codex_home", "Codex Bridge uses the dedicated Hermes Codex worker CODEX_HOME")
    else:
        report.add("REVISE", "codex_bridge.codex_home", f"Codex Bridge CODEX_HOME must be {EXPECTED_CODEX_HOME}")
        report.action("Set CODEX_HOME on both Gateway and Codex Bridge LaunchAgents to the same dedicated runtime path.")

    host = str(env.get(CODEX_BRIDGE_HOST_ENV) or "127.0.0.1").strip()
    if host.lower() in CODEX_BRIDGE_LOOPBACK_HOSTS:
        report.add("PASS", "codex_bridge.host", "Codex Bridge bind host is loopback-only")
    else:
        report.add("REVISE", "codex_bridge.host", "Codex Bridge bind host must be localhost, 127.0.0.1, or ::1")
        report.action("Bind the Codex Bridge only to loopback; never expose it on LAN/WAN interfaces.")

    parsed = urlparse(bridge_url)
    bridge_port = parsed.port or 80
    raw_port = str(env.get(CODEX_BRIDGE_PORT_ENV) or "8765").strip()
    try:
        launch_port = int(raw_port)
    except ValueError:
        launch_port = -1
    if launch_port == bridge_port:
        report.add("PASS", "codex_bridge.port", "Codex Bridge LaunchAgent port matches the Gateway bridge URL")
    else:
        report.add("REVISE", "codex_bridge.port", f"Codex Bridge port {raw_port!r} does not match Gateway URL port {bridge_port}")


def _check_codex_bridge_source(report: Report) -> None:
    if not CODEX_BRIDGE_OVERLAY_FILE.exists():
        report.add("REVISE", "codex_bridge.source_of_truth", f"Tracked Codex Bridge overlay is missing at {CODEX_BRIDGE_OVERLAY_FILE}")
        report.action("Restore overlays/hermes-agent/tools/codex_bridge_gateway.py, then run `python3 scripts/apply_codex_bridge_overlay.py --apply`.")
        return
    if not CODEX_BRIDGE_RUNTIME_FILE.exists():
        report.add("REVISE", "codex_bridge.source_of_truth", f"Live Codex Bridge runtime file is missing at {CODEX_BRIDGE_RUNTIME_FILE}")
        report.action("Run `python3 scripts/apply_codex_bridge_overlay.py --apply`, restart ai.hermes.codex-bridge, then rerun preflight.")
        return
    try:
        overlay_hash = _hash_file(CODEX_BRIDGE_OVERLAY_FILE)
        runtime_hash = _hash_file(CODEX_BRIDGE_RUNTIME_FILE)
    except OSError as exc:
        report.add("REVISE", "codex_bridge.source_of_truth", f"Codex Bridge source hash check failed: {exc}")
        report.action("Repair file permissions for the tracked overlay and live runtime bridge file, then rerun preflight.")
        return
    if overlay_hash == runtime_hash:
        report.add("PASS", "codex_bridge.source_of_truth", "Live Codex Bridge runtime matches the tracked overlay source")
    else:
        report.add("REVISE", "codex_bridge.source_of_truth", "Live Codex Bridge runtime differs from the tracked overlay source")
        report.action("Run `python3 scripts/apply_codex_bridge_overlay.py --apply`, restart ai.hermes.codex-bridge, then rerun preflight.")


def _check_codex_bridge_health(report: Report, bridge_url: str) -> None:
    request = urllib.request.Request(_codex_bridge_health_url(bridge_url), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=2.0) as response:
            body = response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        report.add("BLOCKED", "codex_bridge.health", f"Codex Bridge health check failed: {type(exc).__name__}")
        report.action("Start or reload ai.hermes.codex-bridge, then rerun preflight with bridge health enabled.")
        return
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        report.add("BLOCKED", "codex_bridge.health", "Codex Bridge /health did not return JSON")
        return
    if isinstance(payload, dict) and payload.get("status") == "ok" and payload.get("version") == "v1":
        report.add("PASS", "codex_bridge.health", "Codex Bridge /health returned status=ok version=v1")
        if (
            payload.get("foreground_tasks_serialized") is True
            and payload.get("background_tasks_supported") is False
            and payload.get("busy_policy") == "reject"
            and payload.get("worker_lock") == "codex_home_file_lock"
        ):
            report.add("PASS", "codex_bridge.serialization", "Codex Bridge serializes foreground tasks for the shared worker CODEX_HOME")
        else:
            report.add("REVISE", "codex_bridge.serialization", "Codex Bridge /health does not advertise nonblocking CODEX_HOME file-lock serialization")
            report.action("Restart ai.hermes.codex-bridge after installing the Bridge-Lock build, then rerun preflight with bridge health enabled.")
    else:
        report.add("BLOCKED", "codex_bridge.health", "Codex Bridge /health returned an unexpected payload")


def _check_codex_bridge(
    report: Report,
    launch_env: dict[str, str],
    *,
    bridge_launch_agent: Path,
    require_codex_bridge: bool,
    codex_bridge_health: bool,
) -> None:
    bridge_url = str(launch_env.get(CODEX_BRIDGE_URL_ENV) or "").strip()
    bridge_required = require_codex_bridge or _truthy(launch_env.get(CODEX_BRIDGE_REQUIRED_ENV))
    if not bridge_required and not bridge_url:
        report.add("INFO", "codex_bridge.required", "Codex Bridge is not required by the Gateway LaunchAgent")
        return

    if bridge_required and not _truthy(launch_env.get(CODEX_BRIDGE_REQUIRED_ENV)):
        report.add("REVISE", "codex_bridge.required", f"Gateway LaunchAgent must set {CODEX_BRIDGE_REQUIRED_ENV}=1")
        report.action("Enable required bridge mode only after the dedicated Codex Bridge LaunchAgent is configured.")
    else:
        report.add("PASS", "codex_bridge.required", "Gateway LaunchAgent requires the local Codex Bridge")

    problem = _codex_bridge_url_problem(bridge_url)
    if problem:
        report.add("REVISE", "codex_bridge.url", problem)
        report.action(f"Set {CODEX_BRIDGE_URL_ENV}=http://127.0.0.1:8765 on the Gateway LaunchAgent.")
        return
    report.add("PASS", "codex_bridge.url", "Gateway LaunchAgent bridge URL is local HTTP")
    timeout_raw = str(launch_env.get(CODEX_BRIDGE_TIMEOUT_ENV) or "").strip()
    try:
        timeout_value = float(timeout_raw)
    except ValueError:
        timeout_value = 0.0
    if timeout_value >= MIN_CODEX_BRIDGE_TIMEOUT_SECONDS:
        report.add("PASS", "codex_bridge.timeout", "Gateway waits long enough for foreground Codex Bridge tasks")
    else:
        report.add("REVISE", "codex_bridge.timeout", f"Gateway LaunchAgent must set {CODEX_BRIDGE_TIMEOUT_ENV}>=180")
        report.action(f"Set {CODEX_BRIDGE_TIMEOUT_ENV}=180 on the Gateway LaunchAgent and reload it.")
    _check_codex_bridge_launch_agent(report, bridge_launch_agent, bridge_url)
    _check_codex_bridge_source(report)
    if codex_bridge_health:
        _check_codex_bridge_health(report, bridge_url)


def _check_codex_worker_auth(report: Report, launch_env: dict[str, str]) -> None:
    path_value = str(launch_env.get("PATH") or os.environ.get("PATH") or "")
    codex_path = shutil.which("codex", path=path_value) or shutil.which("codex")
    if not codex_path:
        report.add("BLOCKED", "codex.auth", "Codex CLI is not available for the worker auth probe")
        report.action("Install or expose the Codex CLI on the LaunchAgent PATH, then rerun live preflight.")
        return

    codex_home = str(launch_env.get("CODEX_HOME") or DEFAULT_HERMES_HOME.parent / "codex-hermes-discord")
    env = os.environ.copy()
    env.update({key: value for key, value in launch_env.items() if value})
    env["CODEX_HOME"] = codex_home
    lock_file, lock_error = _acquire_codex_worker_probe_lock(codex_home)
    if lock_error:
        report.add("BLOCKED", "codex.auth", lock_error)
        report.action("Wait for the current Codex worker task to finish, then rerun live preflight. Do not start a parallel manual codex exec with the same CODEX_HOME.")
        return
    command = [
        codex_path,
        "exec",
        "--json",
        "--sandbox",
        "read-only",
        f"Return {CODEX_AUTH_PROBE_MARKER}",
    ]
    try:
        try:
            completed = subprocess.run(
                command,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=45,
                env=env,
            )
        finally:
            _release_codex_worker_probe_lock(lock_file)
    except subprocess.TimeoutExpired:
        report.add("BLOCKED", "codex.auth", "Codex worker auth probe timed out before a verified response")
        report.action("Run an interactive Codex worker reauth/check in the operator terminal, then rerun live preflight.")
        return
    except OSError as exc:
        report.add("BLOCKED", "codex.auth", f"Codex worker auth probe could not start: {_redact_probe_text(str(exc))}")
        report.action("Fix Codex CLI availability for the LaunchAgent PATH, then rerun live preflight.")
        return

    combined = f"{completed.stdout}\n{completed.stderr}"
    redacted = _redact_probe_text(combined)
    if completed.returncode == 0 and CODEX_AUTH_PROBE_MARKER in combined:
        report.add("PASS", "codex.auth", "Codex worker auth probe returned the expected marker")
        return

    if CODEX_AUTH_BLOCKER_RE.search(combined):
        detail = f": {redacted}" if redacted else ""
        report.add("BLOCKED", "codex.auth", "Codex worker auth is expired or requires reauthentication" + detail)
        report.action(_codex_worker_reauth_action(codex_home))
        return

    detail = f": {redacted}" if redacted else ""
    report.add("BLOCKED", "codex.auth", "Codex worker auth probe did not return the expected marker" + detail)
    report.action("Inspect the redacted Codex CLI probe output locally, repair the worker environment, and rerun live preflight. Do not read, copy, or print auth.json.")


def evaluate(
    *,
    hermes_home: Path,
    launch_agent: Path,
    codex_bridge_launch_agent: Path = DEFAULT_CODEX_BRIDGE_LAUNCH_AGENT,
    channel_id: str | None = None,
    allow_discord_actions: set[str] | None = None,
    require_codex_bridge: bool = False,
    codex_bridge_health: bool = False,
    codex_auth_probe: bool = False,
) -> Report:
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
    _check_discord_toolsets(report, config, allow_discord_actions=allow_discord_actions)
    _check_discord_access(report, config)
    _check_api_server_surface(report, config)
    _check_hooks(report, hermes_home, config)
    launch_env = _check_launch_agent(report, launch_agent)
    _check_codex_bridge(
        report,
        launch_env,
        bridge_launch_agent=codex_bridge_launch_agent,
        require_codex_bridge=require_codex_bridge,
        codex_bridge_health=codex_bridge_health,
    )
    if codex_auth_probe:
        _check_codex_worker_auth(report, launch_env)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes-home", type=Path, default=DEFAULT_HERMES_HOME)
    parser.add_argument("--launch-agent", type=Path, default=DEFAULT_LAUNCH_AGENT)
    parser.add_argument("--codex-bridge-launch-agent", type=Path, default=DEFAULT_CODEX_BRIDGE_LAUNCH_AGENT)
    parser.add_argument("--channel-id", help="Optional Discord channel ID expected to be mapped in qwen_codex_router.channel_workdirs")
    parser.add_argument(
        "--allow-discord-actions",
        help=(
            "Comma-separated temporary reversible Discord action allowlist for action smokes "
            "(create_thread,archive_thread,create_category,create_text_channel,delete_channel)"
        ),
    )
    parser.add_argument(
        "--require-codex-bridge",
        action="store_true",
        help="Require Gateway LaunchAgent bridge mode and validate the dedicated Codex Bridge LaunchAgent.",
    )
    parser.add_argument(
        "--check-codex-bridge-health",
        action="store_true",
        help="Probe the local Codex Bridge /health endpoint. Reads no auth/env secret files.",
    )
    parser.add_argument(
        "--skip-codex-auth-probe",
        action="store_true",
        help="Skip the no-secret Codex CLI auth probe; config-only checks still run.",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    allow_discord_actions = {
        item.strip()
        for item in str(args.allow_discord_actions or "").split(",")
        if item.strip()
    }
    report = evaluate(
        hermes_home=args.hermes_home,
        launch_agent=args.launch_agent,
        codex_bridge_launch_agent=args.codex_bridge_launch_agent,
        channel_id=args.channel_id,
        allow_discord_actions=allow_discord_actions,
        require_codex_bridge=args.require_codex_bridge,
        codex_bridge_health=args.check_codex_bridge_health,
        codex_auth_probe=not args.skip_codex_auth_probe,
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
