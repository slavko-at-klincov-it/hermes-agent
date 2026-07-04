#!/usr/bin/env python3
"""No-secret live preflight for the Discord Codex Orchestrator clean-start.

This script validates whether it is safe to run a real Discord -> Gateway ->
codex_orchestrator -> Codex CLI smoke. It does not read auth files, env files,
Discord tokens, or Codex token contents. Token checks are boolean-only.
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
from typing import Any
from urllib.parse import urlparse


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_HERMES_HOME = PROJECT_HOME / "runtime" / "hermes"
DEFAULT_GATEWAY_LAUNCH_AGENT = PROJECT_HOME / "launchd" / "ai.hermes.gateway.plist"
DEFAULT_BRIDGE_LAUNCH_AGENT = PROJECT_HOME / "launchd" / "ai.hermes.codex-bridge.plist"
EXPECTED_CODEX_HOME = PROJECT_HOME / "runtime" / "codex-hermes-discord"
EXPECTED_AGENT_ROOT = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
EXPECTED_BRIDGE_URL = "http://127.0.0.1:8765"
CODEX_PROBE_MARKER = "HERMES_DISCORD_CODEX_PREFLIGHT_OK"
REQUIRED_OVERLAY_PAIRS = (
    ("gateway/codex_orchestrator.py", "gateway/codex_orchestrator.py"),
    ("gateway/qwen_codex_router.py", "gateway/qwen_codex_router.py"),
    ("gateway/run.py", "gateway/run.py"),
    ("tools/codex_delegate_tool.py", "tools/codex_delegate_tool.py"),
    ("tools/codex_bridge_gateway.py", "tools/codex_bridge_gateway.py"),
)
SAFE_DISCORD_ACTIONS = {"create_thread", "archive_thread", "create_category", "create_text_channel", "delete_channel"}
SAFE_REGULAR_SLASH = {"status"}
CODEX_AUTH_BLOCKER_RE = re.compile(
    r"refresh_token_reused|token_expired|invalid_grant|invalid_token|"
    r"provider authentication failed|not logged in|login required|reauth|oauth|"
    r"\b(?:401|403)\b",
    re.IGNORECASE,
)
REDACTION_PATTERNS = (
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
        rank = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
        if rank[status] > rank[self.status]:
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
                "discord_token_printed": False,
                "inspected": [
                    "runtime/hermes/config.yaml",
                    "launchd plists",
                    "tracked overlay/runtime file hashes",
                    "codex --version/help output",
                    "optional local bridge health endpoint",
                    "optional Codex CLI marker probe output redacted",
                ],
            },
        }


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(f"PyYAML is required: {exc}") from exc
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise RuntimeError(f"{path} must contain a YAML mapping")
    return data


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return [value]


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


def _configured(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set)):
        return any(str(item).strip() for item in value)
    return value not in (None, "", [], (), set())


def _redact(text: str, *, limit: int = 600) -> str:
    out = text or ""
    for pattern in REDACTION_PATTERNS:
        out = pattern.sub(lambda match: f"{match.group(1)}[REDACTED]" if match.groups() else "[REDACTED]", out)
    out = out.replace("\r", "\n").strip()
    if len(out) > limit:
        out = out[:limit].rstrip() + "... [truncated]"
    return out


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _path_matches(raw_path: str, expected: Path) -> bool:
    if not raw_path.strip():
        return False
    return Path(raw_path).expanduser().resolve(strict=False) == expected.expanduser().resolve(strict=False)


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


def _git_dirty(path: Path) -> bool:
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


def _has_qwen_text(value: Any) -> bool:
    return "qwen" in str(value or "").strip().lower()


def _check_qwen_removed_from_live_model(report: Report, config: dict[str, Any]) -> None:
    model = _mapping(config.get("model"))
    qwen_model_fields = [
        f"model.{key}"
        for key in ("default", "model", "provider")
        if _has_qwen_text(model.get(key))
    ]
    qwen_providers = []
    for index, provider in enumerate(_list(config.get("custom_providers"))):
        item = _mapping(provider)
        if not item:
            continue
        if any(_has_qwen_text(item.get(key)) for key in ("name", "model", "provider")):
            name = str(item.get("name") or item.get("model") or f"#{index}").strip()
            qwen_providers.append(name or f"#{index}")

    if qwen_model_fields or qwen_providers:
        details = []
        if qwen_model_fields:
            details.append("active fields: " + ", ".join(qwen_model_fields))
        if qwen_providers:
            details.append("custom providers: " + ", ".join(qwen_providers[:5]))
        report.add(
            "REVISE",
            "qwen.live_model",
            "Qwen remains in the active live model configuration (" + "; ".join(details) + ")",
        )
        report.action(
            "Remove Qwen from runtime/hermes/config.yaml model/default/custom_providers; keep codex_orchestrator as the Discord router."
        )
    else:
        report.add("PASS", "qwen.live_model", "No Qwen model is active in runtime model/default/custom_providers")


def _load_plist(path: Path) -> tuple[dict[str, Any] | None, str]:
    try:
        with path.open("rb") as fh:
            data = plistlib.load(fh)
    except Exception as exc:
        return None, str(exc)
    return data if isinstance(data, dict) else None, "" if isinstance(data, dict) else "plist root is not a dictionary"


def _plist_env(data: dict[str, Any]) -> dict[str, str]:
    env = data.get("EnvironmentVariables")
    env = env if isinstance(env, dict) else {}
    return {str(key): str(value) for key, value in env.items() if str(value).strip()}


def _check_orchestrator_config(report: Report, config: dict[str, Any], *, channel_id: str | None) -> None:
    router = _mapping(config.get("codex_orchestrator"))
    if _truthy(router.get("enabled")):
        report.add("PASS", "codex_orchestrator.enabled", "codex_orchestrator is enabled")
    else:
        report.add("REVISE", "codex_orchestrator.enabled", "codex_orchestrator.enabled must be true")
        report.action("Enable codex_orchestrator before live Discord/Codex smokes.")
        return

    legacy = _mapping(config.get("qwen_codex_router"))
    if legacy and not _truthy(legacy.get("enabled")):
        report.add("PASS", "qwen_codex_router.disabled", "legacy qwen_codex_router is disabled")
    elif legacy:
        report.add("REVISE", "qwen_codex_router.disabled", "legacy qwen_codex_router is still enabled")
        report.action("Set qwen_codex_router.enabled=false; keep only codex_orchestrator in the Discord path.")
    else:
        report.add("PASS", "qwen_codex_router.disabled", "legacy qwen_codex_router block is absent")

    _check_qwen_removed_from_live_model(report, config)

    policy = _mapping(router.get("model_policy"))
    if not policy:
        report.add("REVISE", "model_policy", "codex_orchestrator.model_policy is missing")
        return
    efforts = {str(item).strip() for item in _list(policy.get("verified_reasoning_efforts")) if str(item).strip()}
    if {"low", "medium", "high", "xhigh"} <= efforts:
        report.add("PASS", "model_policy.efforts", "verified reasoning efforts include low/medium/high/xhigh")
    else:
        report.add("REVISE", "model_policy.efforts", "verified reasoning efforts are incomplete")
    if str(policy.get("approval_policy") or "") == "never" and str(policy.get("sandbox") or "") == "workspace-write":
        report.add("PASS", "model_policy.sandbox", "Codex worker policy uses workspace-write with approval_policy=never")
    else:
        report.add("REVISE", "model_policy.sandbox", "Codex worker sandbox/approval policy differs from the verified local policy")

    workdirs = _mapping(router.get("channel_workdirs"))
    pools = _mapping(router.get("channel_workdir_pools"))
    candidates = [channel_id] if channel_id else sorted(set(workdirs) | set(pools))
    if not candidates:
        report.add("BLOCKED", "codex_orchestrator.channel_workdirs", "No channel workdir mapping configured")
        report.action("Configure codex_orchestrator.channel_workdirs or channel_workdir_pools for the live-smoke Discord channel.")
        return
    for candidate in candidates:
        if not candidate:
            continue
        raw_values = []
        if workdirs.get(str(candidate)):
            raw_values.append(workdirs[str(candidate)])
        raw_values.extend(_list(pools.get(str(candidate))))
        paths = [Path(str(item)).expanduser() for item in raw_values if str(item).strip()]
        if not paths:
            report.add("BLOCKED", "codex_orchestrator.channel_workdirs", f"No workdir mapping for channel {candidate}")
            report.action("Map the live-smoke Discord channel to a clean disposable Git worktree.")
            continue
        valid = [path for path in paths if path.is_absolute() and path.is_dir() and _git_worktree(path)]
        if not valid:
            report.add("REVISE", "codex_orchestrator.channel_workdirs", f"Channel {candidate} has no valid absolute Git worktree")
            continue
        allow_dirty = _truthy(router.get("allow_dirty"))
        if not allow_dirty and all(_git_dirty(path) for path in valid):
            report.add("BLOCKED", "codex_orchestrator.channel_workdirs.clean", f"All mapped worktrees for channel {candidate} are dirty")
            report.action("Clean one mapped scratch worktree or explicitly gate allow_dirty for this channel.")
        else:
            report.add("PASS", "codex_orchestrator.channel_workdirs", f"Channel {candidate} maps to usable Git worktree(s)")


def _discord_sections(config: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    sections: list[tuple[str, dict[str, Any]]] = []
    for label in ("discord",):
        value = config.get(label)
        if isinstance(value, dict):
            sections.append((label, value))
            if isinstance(value.get("extra"), dict):
                sections.append((f"{label}.extra", value["extra"]))
    platforms = _mapping(config.get("platforms"))
    if isinstance(platforms.get("discord"), dict):
        sections.append(("platforms.discord", platforms["discord"]))
    gateway_platforms = _mapping(_mapping(config.get("gateway")).get("platforms"))
    if isinstance(gateway_platforms.get("discord"), dict):
        sections.append(("gateway.platforms.discord", gateway_platforms["discord"]))
    return sections


def _first_configured(sections: list[tuple[str, dict[str, Any]]], keys: set[str]) -> str:
    for label, section in sections:
        for key in keys:
            if key in section and _configured(section.get(key)):
                return f"{label}.{key}"
    return ""


def _check_discord_surface(
    report: Report,
    config: dict[str, Any],
    *,
    require_token: bool,
    allow_discord_actions: set[str] | None = None,
) -> None:
    allow_discord_actions = allow_discord_actions or set()
    platform_toolsets = _mapping(config.get("platform_toolsets"))
    discord_tools = platform_toolsets.get("discord")
    configured = {str(item).strip() for item in _list(discord_tools) if str(item).strip()}
    if allow_discord_actions:
        unsupported = sorted(allow_discord_actions - SAFE_DISCORD_ACTIONS)
        if unsupported:
            report.add("REVISE", "discord.action_allowlist", "Unsupported temporary Discord action(s): " + ", ".join(unsupported))
        elif configured <= {"discord", "discord_admin"} and configured:
            report.add("PASS", "discord.toolsets", "Temporary Discord action smoke exposes only scoped Discord toolsets")
        else:
            report.add("REVISE", "discord.toolsets", "Temporary Discord action smoke requires scoped discord/discord_admin toolsets only")
    elif isinstance(discord_tools, list) and not configured:
        report.add("PASS", "discord.toolsets", "Discord has no direct agentic toolsets; Codex work goes through the orchestrator")
    else:
        report.add("REVISE", "discord.toolsets", "platform_toolsets.discord must be an explicit empty list outside scoped action smokes")
        report.action("Restore platform_toolsets.discord: [] after reversible Discord action tests.")

    sections = _discord_sections(config)
    gate = _first_configured(sections, {"allow_from", "allowed_users", "allowed_roles"})
    report.add("PASS" if gate else "REVISE", "discord.message_access", f"Discord message gate configured via {gate}" if gate else "Discord message allowlist is not visible in YAML")
    group_gate = _first_configured(sections, {"group_allow_admin_from"})
    report.add("PASS" if group_gate else "REVISE", "discord.group_admin", f"Discord group admin gate configured via {group_gate}" if group_gate else "Discord group admin gate is not visible in YAML")

    regular: set[str] = set()
    for _label, section in sections:
        for key in ("user_allowed_commands", "group_user_allowed_commands"):
            regular.update(str(item).strip().lstrip("/").lower() for item in _list(section.get(key)) if str(item).strip())
    unexpected = sorted(regular - SAFE_REGULAR_SLASH)
    if unexpected:
        report.add("REVISE", "discord.regular_slash", "Regular Discord users can run unsafe slash commands: " + ", ".join(unexpected))
    else:
        report.add("PASS", "discord.regular_slash", "Regular Discord slash commands are limited to /status or empty")

    actions = {str(item).strip() for item in _list(_mapping(config.get("discord")).get("server_actions")) if str(item).strip()}
    if allow_discord_actions:
        missing = sorted(allow_discord_actions - actions)
        extra = sorted(actions - allow_discord_actions)
        if missing:
            report.add("REVISE", "discord.server_actions", "Temporary Discord action smoke is missing server_actions: " + ", ".join(missing))
        elif extra:
            report.add("REVISE", "discord.server_actions", "Temporary Discord action smoke exposes extra server_actions: " + ", ".join(extra))
        else:
            report.add("PASS", "discord.server_actions", "Temporary Discord server actions are exactly scoped")
    else:
        unsafe = sorted(actions - SAFE_DISCORD_ACTIONS)
        if unsafe:
            report.add("REVISE", "discord.server_actions", "Discord server action allowlist contains unsupported actions: " + ", ".join(unsafe))
        else:
            report.add("PASS", "discord.server_actions", "Discord server actions are empty or reversible-test scoped")

    has_token = bool(os.environ.get("DISCORD_BOT_TOKEN"))
    if require_token and not has_token:
        report.add("BLOCKED", "discord.token", "DISCORD_BOT_TOKEN is not present in the current process environment")
        report.action("Export DISCORD_BOT_TOKEN in the operator shell or LaunchAgent environment, then rerun the live Discord smoke.")
    elif has_token:
        report.add("PASS", "discord.token", "DISCORD_BOT_TOKEN is present in process environment; value not printed")
    else:
        report.add("INFO", "discord.token", "DISCORD_BOT_TOKEN is not present; live Discord send/receive remains blocked unless LaunchAgent has credentials")


def _check_hooks(report: Report, config: dict[str, Any]) -> None:
    hooks = _mapping(config.get("hooks"))
    pre_llm = hooks.get("pre_llm_call")
    if not isinstance(pre_llm, list) or not pre_llm:
        report.add("PASS", "hooks.pre_llm_call", "No pre_llm_call hook is configured")
    else:
        text = json.dumps(pre_llm, ensure_ascii=False).lower()
        if "qwen" in text or "hermes-qwen-shadow" in text:
            report.add("REVISE", "hooks.pre_llm_call", "Qwen shadow hook remains in the pre-LLM path")
            report.action("Remove Qwen shadow hooks from hooks.pre_llm_call and reload the Gateway.")
        else:
            report.add("PASS", "hooks.pre_llm_call", "pre_llm_call hooks contain no Qwen shadow path")
    if _truthy(config.get("hooks_auto_accept")):
        report.add("REVISE", "hooks.auto_accept", "hooks_auto_accept is enabled")
    else:
        report.add("PASS", "hooks.auto_accept", "hooks_auto_accept is disabled")


def _check_launch_agent(report: Report, plist_path: Path, *, label: str, bridge: bool = False) -> dict[str, str]:
    if not plist_path.exists():
        report.add("REVISE", f"{label}.launch_agent", f"LaunchAgent plist is missing at {plist_path}")
        return {}
    data, error = _load_plist(plist_path)
    if error or data is None:
        report.add("REVISE", f"{label}.launch_agent", f"LaunchAgent plist is unreadable: {error}")
        return {}
    if str(data.get("Label") or "") == label:
        report.add("PASS", f"{label}.label", f"LaunchAgent label is {label}")
    else:
        report.add("REVISE", f"{label}.label", f"LaunchAgent label must be {label}")
    env = _plist_env(data)
    codex_home = str(env.get("CODEX_HOME") or "")
    if codex_home and _path_matches(codex_home, EXPECTED_CODEX_HOME):
        report.add("PASS", f"{label}.codex_home", "LaunchAgent uses the dedicated Hermes Codex CODEX_HOME")
    else:
        report.add("REVISE", f"{label}.codex_home", f"LaunchAgent CODEX_HOME must be {EXPECTED_CODEX_HOME}")
    path_value = str(env.get("PATH") or os.environ.get("PATH") or "")
    if shutil.which("codex", path=path_value) or shutil.which("codex"):
        report.add("PASS", f"{label}.codex_path", "Codex CLI is reachable from LaunchAgent/current PATH")
    else:
        report.add("BLOCKED", f"{label}.codex_path", "Codex CLI is not reachable on PATH")
    if bridge:
        workdir = str(data.get("WorkingDirectory") or "")
        if workdir and _path_matches(workdir, EXPECTED_AGENT_ROOT):
            report.add("PASS", f"{label}.working_directory", "Codex Bridge starts inside the Hermes agent runtime")
        else:
            report.add("REVISE", f"{label}.working_directory", f"Codex Bridge WorkingDirectory must be {EXPECTED_AGENT_ROOT}")
    return env


def _check_gateway_bridge_env(report: Report, env: dict[str, str]) -> None:
    url = str(env.get("HERMES_CODEX_BRIDGE_URL") or "")
    parsed = urlparse(url)
    if url == EXPECTED_BRIDGE_URL and parsed.hostname in {"127.0.0.1", "localhost"}:
        report.add("PASS", "gateway.bridge_url", "Gateway uses the local Codex Bridge URL")
    else:
        report.add("REVISE", "gateway.bridge_url", f"Gateway bridge URL must be {EXPECTED_BRIDGE_URL}")
    if _truthy(env.get("HERMES_CODEX_BRIDGE_REQUIRED")):
        report.add("PASS", "gateway.bridge_required", "Gateway requires the Codex Bridge")
    else:
        report.add("REVISE", "gateway.bridge_required", "Gateway must set HERMES_CODEX_BRIDGE_REQUIRED=1")
    try:
        timeout = float(str(env.get("HERMES_CODEX_BRIDGE_TIMEOUT") or "0"))
    except ValueError:
        timeout = 0
    if timeout >= 180:
        report.add("PASS", "gateway.bridge_timeout", "Gateway bridge timeout is >=180 seconds")
    else:
        report.add("REVISE", "gateway.bridge_timeout", "Gateway bridge timeout must be >=180 seconds")


def _check_loaded_launch_agent(report: Report, *, label: str, require_gateway_timeout: bool = False) -> None:
    try:
        completed = subprocess.run(
            ["launchctl", "print", f"gui/{os.getuid()}/{label}"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        report.add("INFO", f"{label}.loaded", f"Could not inspect loaded LaunchAgent state: {exc}")
        return
    if completed.returncode != 0:
        report.add("INFO", f"{label}.loaded", "LaunchAgent is not loaded in the current GUI session")
        return
    text = completed.stdout
    if "state = running" in text:
        report.add("PASS", f"{label}.loaded", "LaunchAgent is loaded and running")
    else:
        report.add("REVISE", f"{label}.loaded", "LaunchAgent is loaded but not running")
    if f"CODEX_HOME => {EXPECTED_CODEX_HOME}" in text:
        report.add("PASS", f"{label}.loaded_codex_home", "Loaded LaunchAgent uses the dedicated Hermes Codex CODEX_HOME")
    else:
        report.add("REVISE", f"{label}.loaded_codex_home", "Loaded LaunchAgent CODEX_HOME does not match the dedicated Hermes Codex profile")
    if require_gateway_timeout:
        match = re.search(r"HERMES_CODEX_BRIDGE_TIMEOUT\s*=>\s*(\d+(?:\.\d+)?)", text)
        timeout = float(match.group(1)) if match else 0.0
        if timeout >= 180:
            report.add("PASS", f"{label}.loaded_bridge_timeout", "Loaded Gateway bridge timeout is >=180 seconds")
        else:
            report.add("REVISE", f"{label}.loaded_bridge_timeout", "Loaded Gateway bridge timeout is below 180 seconds; bootout/bootstrap the LaunchAgent")


def _check_overlay_hashes(report: Report) -> None:
    for overlay_rel, runtime_rel in REQUIRED_OVERLAY_PAIRS:
        overlay = PROJECT_HOME / "overlays" / "hermes-agent" / overlay_rel
        runtime = EXPECTED_AGENT_ROOT / runtime_rel
        if not overlay.exists() or not runtime.exists():
            report.add("REVISE", f"overlay.{runtime_rel}", "Overlay or runtime file is missing")
            report.action("Run `python3 scripts/apply_codex_bridge_overlay.py --apply`, then rerun preflight.")
            continue
        if _hash(overlay) == _hash(runtime):
            report.add("PASS", f"overlay.{runtime_rel}", "Runtime file matches tracked overlay")
        else:
            report.add("REVISE", f"overlay.{runtime_rel}", "Runtime file differs from tracked overlay")
            report.action("Run `python3 scripts/apply_codex_bridge_overlay.py --apply`, restart Gateway/Codex Bridge, then rerun preflight.")


def _check_codex_cli(report: Report) -> None:
    codex_path = shutil.which("codex")
    if not codex_path:
        report.add("BLOCKED", "codex.cli", "Codex CLI is not on PATH")
        report.action("Install/expose codex CLI on PATH, then rerun preflight.")
        return
    try:
        version = subprocess.run(
            [codex_path, "--version"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        root_help = subprocess.run(
            [codex_path, "--help"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        exec_help = subprocess.run(
            [codex_path, "exec", "--help"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        resume_help = subprocess.run(
            [codex_path, "exec", "resume", "--help"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        report.add("BLOCKED", "codex.cli", f"Codex CLI help/version check failed: {exc}")
        return
    version_text = (version.stdout or version.stderr).strip()
    report.add("PASS" if version.returncode == 0 else "BLOCKED", "codex.version", version_text or "Codex version unavailable")
    root_text = f"{root_help.stdout}\n{root_help.stderr}"
    if "--ask-for-approval" in root_text:
        report.add("PASS", "codex.global_flags", "Codex root help exposes --ask-for-approval")
    else:
        report.add("REVISE", "codex.global_flags", "Codex root help is missing --ask-for-approval")
    help_text = f"{exec_help.stdout}\n{exec_help.stderr}"
    required_flags = {"--cd", "--sandbox", "--model"}
    missing = sorted(flag for flag in required_flags if flag not in help_text)
    if missing:
        report.add("REVISE", "codex.exec_flags", "Codex exec help is missing verified flag(s): " + ", ".join(missing))
    else:
        report.add("PASS", "codex.exec_flags", "Codex exec exposes verified workdir/sandbox/model flags")
    resume_text = f"{resume_help.stdout}\n{resume_help.stderr}"
    if "Usage:" in resume_text and "--model" in resume_text:
        report.add("PASS", "codex.resume_flags", "Codex exec resume exposes verified resume/model flags")
    else:
        report.add("REVISE", "codex.resume_flags", "Codex exec resume help did not expose the expected resume/model shape")


def _check_bridge_health(report: Report, url: str) -> None:
    request = urllib.request.Request(f"{url.rstrip('/')}/health", method="GET")
    try:
        with urllib.request.urlopen(request, timeout=2.0) as response:
            body = response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        report.add("BLOCKED", "codex_bridge.health", f"Codex Bridge health check failed: {type(exc).__name__}")
        report.action("Start or reload ai.hermes.codex-bridge, then rerun preflight.")
        return
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        report.add("BLOCKED", "codex_bridge.health", "Codex Bridge /health did not return JSON")
        return
    if payload.get("status") == "ok" and payload.get("version") == "v1":
        report.add("PASS", "codex_bridge.health", "Codex Bridge /health returned status=ok version=v1")
    else:
        report.add("BLOCKED", "codex_bridge.health", "Codex Bridge /health returned an unexpected payload")


def _check_codex_auth_probe(report: Report, launch_env: dict[str, str]) -> None:
    path_value = str(launch_env.get("PATH") or os.environ.get("PATH") or "")
    codex_path = shutil.which("codex", path=path_value) or shutil.which("codex")
    if not codex_path:
        report.add("BLOCKED", "codex.auth", "Codex CLI is not available for the worker auth probe")
        return
    env = os.environ.copy()
    env.update({key: value for key, value in launch_env.items() if value})
    env["CODEX_HOME"] = str(launch_env.get("CODEX_HOME") or EXPECTED_CODEX_HOME)
    command = [
        codex_path,
        "exec",
        "--json",
        "--sandbox",
        "read-only",
        f"Return {CODEX_PROBE_MARKER}",
    ]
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
    except subprocess.TimeoutExpired:
        report.add("BLOCKED", "codex.auth", "Codex worker auth probe timed out")
        return
    except OSError as exc:
        report.add("BLOCKED", "codex.auth", f"Codex worker auth probe could not start: {_redact(str(exc))}")
        return
    combined = f"{completed.stdout}\n{completed.stderr}"
    if completed.returncode == 0 and CODEX_PROBE_MARKER in combined:
        report.add("PASS", "codex.auth", "Codex worker auth probe returned the expected marker")
        return
    detail = _redact(combined)
    if CODEX_AUTH_BLOCKER_RE.search(combined):
        report.add("BLOCKED", "codex.auth", "Codex worker auth requires reauthentication: " + detail)
        report.action(f"Pause worker traffic, run `CODEX_HOME={env['CODEX_HOME']} codex login`, then rerun preflight. Do not print auth.json.")
    else:
        report.add("BLOCKED", "codex.auth", "Codex worker auth probe did not return the expected marker: " + detail)


def evaluate(
    *,
    hermes_home: Path,
    gateway_launch_agent: Path,
    bridge_launch_agent: Path,
    channel_id: str | None,
    check_bridge_health: bool,
    codex_auth_probe: bool,
    require_discord_token: bool,
    allow_discord_actions: set[str] | None = None,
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

    _check_orchestrator_config(report, config, channel_id=channel_id)
    _check_discord_surface(
        report,
        config,
        require_token=require_discord_token,
        allow_discord_actions=allow_discord_actions,
    )
    _check_hooks(report, config)
    gateway_env = _check_launch_agent(report, gateway_launch_agent, label="ai.hermes.gateway")
    _check_gateway_bridge_env(report, gateway_env)
    _check_loaded_launch_agent(report, label="ai.hermes.gateway", require_gateway_timeout=True)
    _check_launch_agent(report, bridge_launch_agent, label="ai.hermes.codex-bridge", bridge=True)
    _check_loaded_launch_agent(report, label="ai.hermes.codex-bridge")
    _check_overlay_hashes(report)
    _check_codex_cli(report)
    if check_bridge_health:
        _check_bridge_health(report, str(gateway_env.get("HERMES_CODEX_BRIDGE_URL") or EXPECTED_BRIDGE_URL))
    if codex_auth_probe:
        _check_codex_auth_probe(report, gateway_env)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes-home", type=Path, default=DEFAULT_HERMES_HOME)
    parser.add_argument("--gateway-launch-agent", type=Path, default=DEFAULT_GATEWAY_LAUNCH_AGENT)
    parser.add_argument("--codex-bridge-launch-agent", type=Path, default=DEFAULT_BRIDGE_LAUNCH_AGENT)
    parser.add_argument("--channel-id", help="Discord channel ID that must have a codex_orchestrator workdir mapping")
    parser.add_argument("--check-codex-bridge-health", action="store_true")
    parser.add_argument("--skip-codex-auth-probe", action="store_true")
    parser.add_argument("--require-discord-token", action="store_true")
    parser.add_argument(
        "--allow-discord-actions",
        help="Comma-separated reversible Discord actions allowed for a temporary action smoke",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = evaluate(
        hermes_home=args.hermes_home,
        gateway_launch_agent=args.gateway_launch_agent,
        bridge_launch_agent=args.codex_bridge_launch_agent,
        channel_id=args.channel_id,
        check_bridge_health=args.check_codex_bridge_health,
        codex_auth_probe=not args.skip_codex_auth_probe,
        require_discord_token=args.require_discord_token,
        allow_discord_actions={item.strip() for item in str(args.allow_discord_actions or "").split(",") if item.strip()},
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
