#!/usr/bin/env python3
"""Live Discord -> Codex Orchestrator -> Codex CLI worker smoke.

Default secret policy: this script does not read auth files or env files. Set
``DISCORD_BOT_TOKEN`` in the process environment. Operators may pass
``--env-file`` explicitly for local use; the token value is never printed.
"""

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import os
import plistlib
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(os.getenv("HERMES_AGENT_PROJECT_HOME", "/Users/slavkoklincov/Code/HermesAgent"))
DEFAULT_HERMES_HOME = PROJECT_HOME / "runtime" / "hermes"
DEFAULT_CONFIG = DEFAULT_HERMES_HOME / "config.yaml"
DEFAULT_LAUNCH_AGENT = PROJECT_HOME / "launchd" / "ai.hermes.gateway.plist"
DEFAULT_LOG = DEFAULT_HERMES_HOME / "logs" / "gateway.log"
API_BASE = "https://discord.com/api/v10"
ROUTER_MARKER_RE = re.compile(r"\bHERMES_CODEX_[A-F0-9]{12}_OK\b")
DELEGATE_LOG_MARKER = "codex_orchestrator route=delegate_codex"
ASK_CLARIFICATION_LOG_MARKER = "codex_orchestrator route=ask_clarification"
AGENT_FALLBACK_LOG_MARKER = "reason=discord_agent_fallback"
SENDING_RESPONSE_LOG_MARKER = "Sending response"
DELEGATE_RESULT_LOG_MARKER = "codex_orchestrator delegate_result"
SCENARIO_BASIC_CODE = "basic_code"
SCENARIO_DEEP_WORK = "deep_work"
SCENARIO_WORKDIR_FOLLOWUP_EXTRA = "workdir_followup_extra"
SCENARIO_WORKDIR_FOLLOWUP_RESTART = "workdir_followup_restart"
SCENARIO_ATTACHMENT_DELEGATION = "attachment_delegation"
SCENARIO_MEDIA_INTENT_MAPPED = "media_intent_mapped"
SCENARIO_MEDIA_WORKDIR_FOLLOWUP = "media_workdir_followup"
SCENARIO_TWO_TASK_BURST = "two_task_burst"
SCENARIO_WORKER_FAILURE_NO_MARKER = "worker_failure_no_marker"
SCENARIO_AGENT_FALLBACK = "agent_fallback"
SCENARIOS = (
    SCENARIO_BASIC_CODE,
    SCENARIO_DEEP_WORK,
    SCENARIO_WORKDIR_FOLLOWUP_EXTRA,
    SCENARIO_WORKDIR_FOLLOWUP_RESTART,
    SCENARIO_ATTACHMENT_DELEGATION,
    SCENARIO_MEDIA_INTENT_MAPPED,
    SCENARIO_MEDIA_WORKDIR_FOLLOWUP,
    SCENARIO_TWO_TASK_BURST,
    SCENARIO_WORKER_FAILURE_NO_MARKER,
    SCENARIO_AGENT_FALLBACK,
)
ATTACHMENT_SCENARIOS = {
    SCENARIO_ATTACHMENT_DELEGATION,
    SCENARIO_MEDIA_INTENT_MAPPED,
    SCENARIO_MEDIA_WORKDIR_FOLLOWUP,
}
UNMAPPED_SCENARIOS = {
    SCENARIO_WORKDIR_FOLLOWUP_EXTRA,
    SCENARIO_WORKDIR_FOLLOWUP_RESTART,
    SCENARIO_MEDIA_WORKDIR_FOLLOWUP,
}
MEDIA_ONLY_SCENARIOS = {
    SCENARIO_MEDIA_INTENT_MAPPED,
    SCENARIO_MEDIA_WORKDIR_FOLLOWUP,
}
DEFAULT_ATTACHMENT_DIR = Path(
    os.getenv("HERMES_QWEN_CODEX_ATTACHMENT_SMOKE_DIR", "/Users/slavkoklincov/Code/hermes-codex-smoke-attachments")
)
DEFAULT_ATTACHMENT_PDF_B64 = (
    "JVBERi0xLjQKMSAwIG9iago8PCAvVHlwZSAvQ2F0YWxvZyAvUGFnZXMgMiAwIFIgPj4K"
    "ZW5kb2JqCjIgMCBvYmoKPDwgL1R5cGUgL1BhZ2VzIC9LaWRzIFszIDAgUl0gL0NvdW50"
    "IDEgPj4KZW5kb2JqCjMgMCBvYmoKPDwgL1R5cGUgL1BhZ2UgL1BhcmVudCAyIDAgUiAv"
    "TWVkaWFCb3ggWzAgMCAyMDAgMjAwXSAvQ29udGVudHMgNCAwIFIgPj4KZW5kb2JqCjQg"
    "MCBvYmoKPDwgL0xlbmd0aCA0NCA+PgpzdHJlYW0KQlQKL0YxIDEyIFRmCjIwIDEwMCBU"
    "ZAooSGVybWVzIGF0dGFjaG1lbnQgc21va2UpIFRqCkVUCmVuZHN0cmVhbQplbmRvYmoK"
    "eHJlZgowIDUKMDAwMDAwMDAwMCA2NTUzNSBmIAowMDAwMDAwMDA5IDAwMDAwIG4gCjAw"
    "MDAwMDAwNTggMDAwMDAgbiAKMDAwMDAwMDExNSAwMDAwMCBuIAowMDAwMDAwMjA2IDAw"
    "MDAwIG4gCnRyYWlsZXIKPDwgL1Jvb3QgMSAwIFIgL1NpemUgNSA+PgpzdGFydHhyZWYK"
    "MzAwCiUlRU9GCg=="
)
FORBIDDEN_LOG_MARKERS = (
    "openai-codex",
    "codex_app_server",
    "chatgpt.com/backend-api/codex",
    "/backend-api/codex",
)
AUTH_PATH_MARKERS = (
    ".codex/auth.json",
    ".hermes/auth.json",
    ".hermes/.env",
    "runtime/hermes/.env",
    "$CODEX_HOME/auth.json",
    "$HERMES_HOME/auth.json",
)
PROTECTED_SECRET_SUFFIXES = (
    ".codex/auth.json",
    ".hermes/auth.json",
    ".hermes/.env",
    "runtime/hermes/.env",
)
TOKEN_REDACTIONS = (
    re.compile(r"\bsk-[A-Za-z0-9][A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{20,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"),
    re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._\-]{20,}\b"),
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

    def as_dict(self, *, env_file_read: bool = False) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [check.__dict__ for check in self.checks],
            "next_actions": self.next_actions,
            "data": self.data,
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": env_file_read,
                "env_file_opt_in": env_file_read,
                "token_printed": False,
                "cookies_read": False,
                "keychain_read": False,
                "browser_session_data_read": False,
            },
        }


def _redact(text: str) -> str:
    out = text or ""
    for pattern in TOKEN_REDACTIONS:
        out = pattern.sub("[REDACTED]", out)
    return out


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
    return [value]


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def protected_secret_path(path: Path) -> bool:
    text = str(path.expanduser())
    normalized = text.replace("\\", "/")
    return any(normalized.endswith(suffix) for suffix in PROTECTED_SECRET_SUFFIXES)


def token_from_sources(env: dict[str, str], env_file: Path | None) -> tuple[str, bool]:
    if env_file is not None and protected_secret_path(env_file):
        raise RuntimeError(f"refusing to read protected auth/env file path: {env_file}")
    token = str(env.get("DISCORD_BOT_TOKEN") or "").strip()
    if token:
        return token, False
    if env_file is None:
        return "", False
    return str(load_env_file(env_file).get("DISCORD_BOT_TOKEN") or "").strip(), True


def configured_workdirs(config: dict[str, Any], channel_id: str, parent_channel_id: str | None = None) -> list[str]:
    router = dict(_mapping(_mapping(config.get("discord")).get("qwen_codex_router")))
    router.update(_mapping(config.get("qwen_codex_router")))
    router.update(_mapping(_mapping(config.get("discord")).get("codex_orchestrator")))
    router.update(_mapping(config.get("codex_orchestrator")))
    pools: dict[str, Any] = {}
    for key in ("channel_workdir_pools", "workdir_pools"):
        pools.update(_mapping(router.get(key)))
    for candidate in (channel_id, parent_channel_id, router.get("default_channel")):
        if candidate and str(candidate) in pools:
            values = _as_list(pools[str(candidate)])
            return [str(item).strip() for item in values if str(item).strip()]
    workdirs: dict[str, Any] = {}
    for key in ("channel_workdirs", "workdirs"):
        workdirs.update(_mapping(router.get(key)))
    for candidate in (channel_id, parent_channel_id, router.get("default_channel")):
        if candidate and str(candidate) in workdirs:
            return [str(workdirs[str(candidate)])]
    default = str(router.get("default_workdir") or "").strip()
    return [default] if default else []


def configured_workdir(config: dict[str, Any], channel_id: str, parent_channel_id: str | None = None) -> str:
    workdirs = configured_workdirs(config, channel_id, parent_channel_id)
    return workdirs[0] if workdirs else ""


def smoke_ids(run_id: str | None = None) -> tuple[str, str, str]:
    rid = run_id or f"LIVE{int(time.time())}{os.getpid()}"
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", rid)[:48]
    artifact_safe = re.sub(r"(?i)live", "smoke", safe) or "smoke"
    file_name = f"hermes-codex-smoke-{artifact_safe}.txt"
    payload = f"HERMES_DISCORD_CODEX_FILE_{artifact_safe}_OK"
    return safe, file_name, payload


def smoke_pair_ids(run_id: str | None = None) -> tuple[tuple[str, str, str], tuple[str, str, str]]:
    base, _file_name, _payload = smoke_ids(run_id)
    base = base[:46]
    return smoke_ids(f"{base}_A"), smoke_ids(f"{base}_B")


def attachment_fixture_name(run_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", run_id)[:48]
    return f"hermes-live-codex-attachment-{safe}.pdf"


def create_attachment_fixture(run_id: str, attachment_file: Path | None = None) -> Path:
    if attachment_file is not None:
        path = attachment_file.expanduser()
        if protected_secret_path(path):
            raise RuntimeError(f"refusing to attach protected auth/env file path: {path}")
        if not path.is_absolute() or not path.is_file():
            raise RuntimeError("attachment file must be an existing absolute file path")
        return path
    DEFAULT_ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)
    path = DEFAULT_ATTACHMENT_DIR / attachment_fixture_name(run_id)
    path.write_bytes(base64.b64decode(DEFAULT_ATTACHMENT_PDF_B64))
    return path


def build_smoke_message(run_id: str, file_name: str, payload: str) -> str:
    return (
        f"{run_id}: Bitte bearbeite diese Codex-Worker-Aufgabe im gemappten "
        f"Git-Worktree. Erstelle genau die Datei `{file_name}` mit genau dieser "
        f"einen Zeile: `{payload}`. Fuehre danach `git status --short -- "
        f"{file_name}` aus. Veraendere keine anderen Dateien und antworte erst "
        "nach verifiziertem Erfolg."
    )


def build_deep_work_message(run_id: str, file_name: str, payload: str) -> str:
    return (
        f"{run_id}: Vergleiche Architektur und Produktziel fuer diesen Hermes "
        "Discord-Codex-Orchestrator-Zielpfad und gib eine knappe kritische Empfehlung. Halte "
        "die Analyse lokal im gemappten Git-Worktree fest, indem du genau die "
        f"Datei `{file_name}` mit genau dieser einen Zeile erstellst: "
        f"`{payload}`. Veraendere keine anderen Dateien und antworte erst nach "
        "verifiziertem Erfolg."
    )


def build_worker_failure_message(run_id: str) -> str:
    return (
        f"{run_id}: Dies ist ein Failure-Recovery-Smoke fuer den Codex-Worker. "
        "Fuehre absichtlich einen fehlgeschlagenen Check aus: "
        "`python -c 'raise SystemExit(7)'`. Erstelle keine Dateien, editiere "
        "nichts und drucke keinen Erfolgsmarker. Berichte stattdessen knapp, "
        "dass die Verifikation absichtlich fehlgeschlagen ist."
    )


def build_agent_fallback_message(
    run_id: str,
    file_name: str,
    payload: str,
    *,
    agent_alias: str = "architect",
    command_prefix: str = "/agent",
) -> str:
    alias = re.sub(r"[^A-Za-z0-9_.-]", "", agent_alias.strip()) or "architect"
    prefix = command_prefix.strip() or "/agent"
    return (
        f"{prefix} {alias} {run_id}: Dies ist ein Smoke fuer den "
        "Discord-Agent-Fallback. Bearbeite die Aufgabe im gemappten Git-Worktree. "
        f"Erstelle genau die Datei `{file_name}` mit genau dieser einen Zeile: "
        f"`{payload}`. Fuehre danach `git status --short -- {file_name}` aus. "
        "Veraendere keine anderen Dateien und antworte erst nach verifiziertem Erfolg."
    )


def build_workdir_followup_initial_message(run_id: str, file_name: str, payload: str) -> str:
    return (
        f"{run_id}: Bitte implementiere den Fix im Repo. Erstelle genau die "
        f"Datei `{file_name}` mit genau dieser einen Zeile: `{payload}`. "
        "Veraendere keine anderen Dateien."
    )


def build_attachment_delegation_message(run_id: str, file_name: str, payload: str) -> str:
    return (
        f"{run_id}: Analysiere den PDF-Anhang und pruefe, ob der "
        "Attachment-Kontext im Codex-Worker ankommt. Erstelle danach genau die "
        f"Datei `{file_name}` mit genau dieser einen Zeile: `{payload}`. "
        "Veraendere keine anderen Dateien und antworte erst nach verifiziertem Erfolg."
    )


def build_media_only_trigger_message(bot_id: str) -> str:
    return f"<@{bot_id}>" if bot_id else ""


def build_media_intent_reply(run_id: str, file_name: str, payload: str) -> str:
    return (
        f"{run_id}: Analysiere den Anhang und erstelle genau die Datei "
        f"`{file_name}` mit genau dieser einen Zeile: `{payload}`. "
        "Veraendere keine anderen Dateien."
    )


def build_media_workdir_followup_reply(run_id: str, workdir: Path, file_name: str, payload: str) -> str:
    return (
        f"{run_id}: Analysiere den Anhang, nutze {workdir}, und erstelle genau "
        f"die Datei `{file_name}` mit genau dieser einen Zeile: `{payload}`. "
        f"Fuehre danach `git status --short -- {file_name}` aus."
    )


def build_workdir_followup_reply(run_id: str, workdir: Path, file_name: str) -> str:
    return (
        f"{run_id}: Nutze {workdir} und fuehre danach "
        f"`git status --short -- {file_name}` aus."
    )


def build_message_for_scenario(
    scenario: str,
    run_id: str,
    file_name: str,
    payload: str,
    *,
    agent_alias: str = "architect",
    agent_command_prefix: str = "/agent",
) -> str:
    if scenario == SCENARIO_DEEP_WORK:
        return build_deep_work_message(run_id, file_name, payload)
    if scenario in {SCENARIO_WORKDIR_FOLLOWUP_EXTRA, SCENARIO_WORKDIR_FOLLOWUP_RESTART}:
        return build_workdir_followup_initial_message(run_id, file_name, payload)
    if scenario == SCENARIO_ATTACHMENT_DELEGATION:
        return build_attachment_delegation_message(run_id, file_name, payload)
    if scenario == SCENARIO_TWO_TASK_BURST:
        return build_smoke_message(run_id, file_name, payload)
    if scenario == SCENARIO_WORKER_FAILURE_NO_MARKER:
        return build_worker_failure_message(run_id)
    if scenario == SCENARIO_AGENT_FALLBACK:
        return build_agent_fallback_message(
            run_id,
            file_name,
            payload,
            agent_alias=agent_alias,
            command_prefix=agent_command_prefix,
        )
    return build_smoke_message(run_id, file_name, payload)


def request(method: str, path: str, token: str, body: dict[str, Any] | None = None, params: dict[str, str] | None = None) -> tuple[int, Any]:
    url = API_BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bot {token}",
            "Content-Type": "application/json",
            "User-Agent": "HermesDiscordCodexWorkerSmoke/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed: Any = json.loads(raw)
        except Exception:
            parsed = {"message": raw[:500]}
        return exc.code, parsed


def messages(channel_id: str, token: str, *, limit: int = 25, after: str | None = None) -> list[dict[str, Any]]:
    params = {"limit": str(limit)}
    if after:
        params["after"] = after
    status, data = request("GET", f"/channels/{channel_id}/messages", token, params=params)
    if status != 200 or not isinstance(data, list):
        raise RuntimeError(f"message fetch failed: status={status} data={_redact(str(data))[:300]!r}")
    return data


def latest_message_id(channel_id: str, token: str) -> str | None:
    rows = messages(channel_id, token, limit=1)
    return str(rows[0]["id"]) if rows else None


def _message_sort_key(msg: dict[str, Any]) -> tuple[int, str]:
    raw = str(msg.get("id") or "")
    try:
        return int(raw), raw
    except ValueError:
        return 0, raw


def bot_identity(token: str) -> tuple[str, str]:
    status, data = request("GET", "/users/@me", token)
    if status != 200 or not isinstance(data, dict):
        raise RuntimeError(f"bot identity fetch failed: status={status} data={_redact(str(data))[:300]!r}")
    return str(data.get("id") or ""), str(data.get("username") or "")


def _apple_script_string(value: str) -> str:
    return json.dumps(value)


def send_via_discord_app(
    guild_id: str,
    channel_id: str,
    content: str,
    *,
    attachment: Path | None = None,
    attachment_upload_delay: float = 3.0,
) -> None:
    subprocess.run(["open", "-a", "Discord"], check=False)
    subprocess.run(["open", f"discord://-/channels/{guild_id}/{channel_id}"], check=True)
    time.sleep(2.0)
    old_clip = subprocess.run(["pbpaste"], check=False, capture_output=True).stdout
    try:
        subprocess.run(["pbcopy"], input=content.encode("utf-8"), check=True)
        submit_after_text = "key code 36" if attachment is None else ""
        script = f'''
tell application "Discord" to activate
delay 0.35
tell application "System Events"
  tell process "Discord"
    set frontmost to true
    set win to front window
    set {{wx, wy}} to position of win
    set {{ww, wh}} to size of win
    click at {{wx + (ww div 2), wy + wh - 52}}
    delay 0.15
    keystroke "a" using {{command down}}
    delay 0.05
    key code 51
    delay 0.05
    keystroke "v" using {{command down}}
    delay 0.15
    {submit_after_text}
  end tell
end tell
'''
        result = subprocess.run(["osascript", "-e", script], text=True, capture_output=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "osascript failed")
        if attachment is not None:
            attachment_path = str(attachment.expanduser())
            script = f'''
set the clipboard to (POSIX file {_apple_script_string(attachment_path)})
tell application "Discord" to activate
delay 0.35
tell application "System Events"
  tell process "Discord"
    set frontmost to true
    set win to front window
    set {{wx, wy}} to position of win
    set {{ww, wh}} to size of win
    click at {{wx + (ww div 2), wy + wh - 52}}
    delay 0.15
    keystroke "v" using {{command down}}
    delay {max(0.5, float(attachment_upload_delay))}
    key code 36
  end tell
end tell
'''
            result = subprocess.run(["osascript", "-e", script], text=True, capture_output=True)
            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "osascript attachment paste failed")
    finally:
        subprocess.run(["pbcopy"], input=old_clip, check=False)


def send_via_safari(
    guild_id: str,
    channel_id: str,
    content: str,
    *,
    attachment: Path | None = None,
    attachment_upload_delay: float = 3.0,
    ui_delay: float = 5.0,
) -> None:
    if attachment is not None:
        raise RuntimeError("Safari send mode does not support attachment upload in this smoke")
    target_url = f"https://discord.com/channels/{guild_id}/{channel_id}"
    select_target_script = f'''
set targetUrl to {_apple_script_string(target_url)}
tell application "Safari"
  activate
  if not (exists front window) then make new document with properties {{URL:targetUrl}}
  repeat with w in windows
    repeat with t in tabs of w
      if URL of t is targetUrl then
        set current tab of w to t
        set index of w to 1
        return URL of current tab of w
      end if
    end repeat
  end repeat
  tell front window
    set newTab to make new tab at end of tabs with properties {{URL:targetUrl}}
    set current tab to newTab
  end tell
  delay 0.2
  if URL of current tab of front window is not targetUrl then error "Safari target channel URL mismatch"
  return URL of current tab of front window
end tell
'''
    result = subprocess.run(["osascript", "-e", select_target_script], text=True, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "Safari navigation failed")
    current_url = (result.stdout or "").strip()
    if current_url != target_url:
        raise RuntimeError(f"Safari navigation landed on unexpected URL: {current_url}")
    time.sleep(ui_delay)
    old_clip = subprocess.run(["pbpaste"], check=False, capture_output=True).stdout
    try:
        subprocess.run(["pbcopy"], input=content.encode("utf-8"), check=True)
        selected = subprocess.run(["osascript", "-e", select_target_script], text=True, capture_output=True)
        if selected.returncode != 0 or (selected.stdout or "").strip() != target_url:
            raise RuntimeError(selected.stderr.strip() or selected.stdout.strip() or "Safari target tab selection failed before paste")
        focus_script = f'''
set targetUrl to {_apple_script_string(target_url)}
tell application "Safari"
  activate
  if URL of current tab of front window is not targetUrl then error "Safari target channel URL mismatch before focus"
  set focusResult to do JavaScript "(() => {{ const nodes = Array.from(document.querySelectorAll('[role=\\\"textbox\\\"], textarea, [contenteditable=\\\"true\\\"]')).filter((node) => node.offsetParent !== null); const node = nodes[nodes.length - 1]; if (!node) return 'no-textbox'; node.focus(); node.click(); return 'focused'; }})()" in current tab of front window
  if focusResult is not "focused" then error "Safari Discord textbox not found"
  if URL of current tab of front window is not targetUrl then error "Safari target channel URL mismatch after focus"
  return focusResult & "|" & URL of current tab of front window
end tell
'''
        focus = subprocess.run(["osascript", "-e", focus_script], text=True, capture_output=True)
        coordinate_click = False
        if focus.returncode != 0:
            focus_error = focus.stderr.strip() or focus.stdout.strip()
            if "Allow JavaScript from Apple Events" in focus_error:
                verify_script = f'''
set targetUrl to {_apple_script_string(target_url)}
tell application "Safari"
  activate
  if URL of current tab of front window is not targetUrl then error "Safari target channel URL mismatch before coordinate fallback"
  return URL of current tab of front window
end tell
'''
                verified = subprocess.run(["osascript", "-e", verify_script], text=True, capture_output=True)
                if verified.returncode != 0 or (verified.stdout or "").strip() != target_url:
                    raise RuntimeError(verified.stderr.strip() or verified.stdout.strip() or "Safari coordinate fallback URL guard failed")
                coordinate_click = True
            else:
                raise RuntimeError(focus_error or "Safari textbox focus failed")
        elif (focus.stdout or "").strip() != f"focused|{target_url}":
            raise RuntimeError(f"Safari textbox focus landed on unexpected target: {(focus.stdout or '').strip()}")
        click_block = """
    set win to front window
    set {wx, wy} to position of win
    set {ww, wh} to size of win
    click at {wx + (ww div 2), wy + wh - 86}
""" if coordinate_click else ""
        script = f'''
tell application "Safari" to activate
delay 0.5
tell application "System Events"
  tell process "Safari"
    set frontmost to true
{click_block}
    delay 0.2
    keystroke "a" using {{command down}}
    delay 0.05
    key code 51
    delay 0.05
    keystroke "v" using {{command down}}
    delay 0.2
    key code 36
  end tell
end tell
'''
        result = subprocess.run(["osascript", "-e", script], text=True, capture_output=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "osascript failed")
    finally:
        subprocess.run(["pbcopy"], input=old_clip, check=False)


def message_matches_run(msg: dict[str, Any], run_id: str) -> bool:
    if run_id in str(msg.get("content") or ""):
        return True
    for attachment in msg.get("attachments") or []:
        if not isinstance(attachment, dict):
            continue
        for key in ("filename", "url", "proxy_url"):
            if run_id in str(attachment.get(key) or ""):
                return True
    return False


def wait_for_user_message(channel_id: str, token: str, run_id: str, after_id: str | None, bot_id: str, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=30, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) == bot_id or author.get("bot"):
                continue
            if message_matches_run(msg, run_id):
                return msg
        time.sleep(1.5)
    raise TimeoutError(f"user smoke message with run_id={run_id} was not observed")


def extract_router_marker(content: str) -> str:
    match = ROUTER_MARKER_RE.search(content or "")
    return match.group(0) if match else ""


def wait_for_bot_reply(channel_id: str, token: str, after_id: str, bot_id: str, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_bot: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=30, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) != bot_id and not author.get("bot"):
                continue
            last_bot = msg
            content = str(msg.get("content") or "")
            if "Codex CLI hat die Aufgabe abgeschlossen" in content and not extract_router_marker(content):
                return msg
        time.sleep(2.0)
    if last_bot:
        return last_bot
    raise TimeoutError("no bot reply observed after smoke message")


def wait_for_bot_marker_replies(
    channel_id: str,
    token: str,
    after_id: str,
    bot_id: str,
    *,
    expected_count: int,
    timeout: float,
) -> list[dict[str, Any]]:
    deadline = time.monotonic() + timeout
    found: dict[str, dict[str, Any]] = {}
    last_bot: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=50, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) != bot_id and not author.get("bot"):
                continue
            last_bot = msg
            content = str(msg.get("content") or "")
            if "Codex CLI hat die Aufgabe abgeschlossen" in content and not extract_router_marker(content):
                found[str(msg.get("id") or len(found))] = msg
        if len(found) >= expected_count:
            rows = list(found.values())
            return sorted(rows, key=_message_sort_key)
        time.sleep(2.0)
    if found:
        return sorted(found.values(), key=_message_sort_key)
    if last_bot:
        return [last_bot]
    raise TimeoutError(f"observed {len(found)} bot marker replies, expected {expected_count}")


def wait_for_bot_failure_reply(channel_id: str, token: str, after_id: str, bot_id: str, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_bot: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=30, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) != bot_id and not author.get("bot"):
                continue
            last_bot = msg
            content = str(msg.get("content") or "")
            if extract_router_marker(content):
                continue
            if (
                "ohne verifizierten Erfolgsmarker" in content
                or "nicht sicher verifiziert" in content
                or "wurde nicht gestartet" in content
            ):
                return msg
        time.sleep(2.0)
    if last_bot:
        return last_bot
    raise TimeoutError("no bot failure/recovery reply observed after smoke message")


def wait_for_bot_workdir_question(channel_id: str, token: str, after_id: str, bot_id: str, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_bot: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=30, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) != bot_id and not author.get("bot"):
                continue
            last_bot = msg
            content = str(msg.get("content") or "")
            if "Git-Worktree" in content and content.count("?") == 1:
                return msg
        time.sleep(2.0)
    if last_bot:
        return last_bot
    raise TimeoutError("no bot Git-worktree clarification observed after smoke message")


def wait_for_bot_attachment_question(
    channel_id: str,
    token: str,
    after_id: str,
    bot_id: str,
    timeout: float,
    *,
    require_workdir: bool,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_bot: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=30, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) != bot_id and not author.get("bot"):
                continue
            last_bot = msg
            content = str(msg.get("content") or "")
            has_attachment_question = "Anhang" in content and content.count("?") == 1
            has_workdir = "Git-Worktree" in content
            if has_attachment_question and has_workdir == require_workdir:
                return msg
        time.sleep(2.0)
    if last_bot:
        return last_bot
    raise TimeoutError("no bot attachment clarification observed after smoke message")


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _read_from_offset(path: Path, offset: int) -> str:
    if not path.exists():
        return ""
    size = _file_size(path)
    start = offset if 0 <= offset <= size else 0
    with path.open("rb") as fh:
        fh.seek(start)
        return fh.read().decode("utf-8", errors="replace")


def inspect_gateway_log_markers(log_path: Path, offset: int, markers: list[str]) -> dict[str, Any]:
    segment = _read_from_offset(log_path, offset)
    lowered = segment.lower()
    forbidden = sorted(item for item in FORBIDDEN_LOG_MARKERS if item in lowered)
    auth_paths = sorted(item for item in AUTH_PATH_MARKERS if item.lower() in lowered)
    expected_markers = [marker for marker in markers if marker]
    marker_log_count = sum(1 for marker in expected_markers if marker in segment)
    delegate_result_lines = [
        line for line in segment.splitlines()
        if DELEGATE_RESULT_LOG_MARKER in line
    ]
    delegate_start_error = any("start_error=True" in line for line in delegate_result_lines)
    delegate_expected_marker_found = any("expected_marker_found=True" in line for line in delegate_result_lines)
    delegate_result_success = any(
        "expected_marker_found=True" in line and "start_error=False" in line
        for line in delegate_result_lines
    )
    return {
        "exists": log_path.exists(),
        "delegate_log": DELEGATE_LOG_MARKER in segment,
        "delegate_log_count": segment.count(DELEGATE_LOG_MARKER),
        "agent_fallback_log": AGENT_FALLBACK_LOG_MARKER in segment,
        "delegate_result_log": bool(delegate_result_lines),
        "delegate_result_success": delegate_result_success,
        "delegate_start_error": delegate_start_error,
        "delegate_expected_marker_found": delegate_expected_marker_found,
        "marker_log": bool(expected_markers and expected_markers[0] in segment),
        "marker_log_count": marker_log_count,
        "all_markers_log": bool(expected_markers) and marker_log_count == len(expected_markers),
        "forbidden_provider_markers": forbidden,
        "auth_path_markers": auth_paths,
        "bytes_read": len(segment.encode("utf-8", errors="replace")),
    }


def inspect_gateway_log(log_path: Path, offset: int, marker: str) -> dict[str, Any]:
    return inspect_gateway_log_markers(log_path, offset, [marker] if marker else [])


def wait_for_log_delegations(
    log_path: Path,
    offset: int,
    *,
    expected_count: int,
    timeout: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_result: dict[str, Any] = {}
    while time.monotonic() < deadline:
        segment = _read_from_offset(log_path, offset)
        markers = ROUTER_MARKER_RE.findall(segment)
        result = inspect_gateway_log_markers(log_path, offset, markers)
        result["router_markers"] = markers
        last_result = result
        if result["delegate_log_count"] >= expected_count and len(markers) >= expected_count:
            return result
        time.sleep(2.0)
    return last_result or inspect_gateway_log_markers(log_path, offset, [])


def wait_for_log_delegate_result(log_path: Path, offset: int, *, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_result: dict[str, Any] = {}
    while time.monotonic() < deadline:
        segment = _read_from_offset(log_path, offset)
        markers = ROUTER_MARKER_RE.findall(segment)
        result = inspect_gateway_log_markers(log_path, offset, markers)
        result["router_markers"] = markers
        last_result = result
        if result.get("delegate_result_log"):
            return result
        time.sleep(2.0)
    return last_result or inspect_gateway_log_markers(log_path, offset, [])


def wait_for_log_clarification(log_path: Path, offset: int, *, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if ASK_CLARIFICATION_LOG_MARKER in _read_from_offset(log_path, offset):
            return True
        time.sleep(1.0)
    return False


def wait_for_log_responses(
    log_path: Path,
    offset: int,
    *,
    expected_count: int,
    timeout: float,
) -> int:
    deadline = time.monotonic() + timeout
    count = 0
    while time.monotonic() < deadline:
        count = _read_from_offset(log_path, offset).count(SENDING_RESPONSE_LOG_MARKER)
        if count >= expected_count:
            return count
        time.sleep(2.0)
    return count


def wait_for_worktree_file(
    workdir: Path,
    file_name: str,
    payload: str,
    baseline_status: list[str],
    *,
    timeout: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    result = inspect_worktree(workdir, file_name, payload, baseline_status)
    while time.monotonic() < deadline:
        result = inspect_worktree(workdir, file_name, payload, baseline_status)
        if result["file_exists"] and result["content_exact"]:
            return result
        time.sleep(2.0)
    return result


def wait_for_worktree_pool(
    workdirs: list[Path],
    expected_files: dict[str, str],
    baseline_statuses: dict[str, list[str]],
    *,
    timeout: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    result = inspect_worktree_pool(workdirs, expected_files, baseline_statuses)
    while time.monotonic() < deadline:
        result = inspect_worktree_pool(workdirs, expected_files, baseline_statuses)
        if result["all_files_exist"] and result["all_content_exact"]:
            return result
        time.sleep(2.0)
    return result


def git_status(workdir: Path) -> list[str]:
    completed = subprocess.run(
        ["git", "-C", str(workdir), "status", "--porcelain=v1"],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=20,
    )
    if completed.returncode != 0:
        raise RuntimeError((completed.stderr or completed.stdout or "git status failed").strip())
    return [line for line in completed.stdout.splitlines() if line.strip()]


def _status_path(line: str) -> str:
    text = line[3:] if len(line) > 3 else ""
    if " -> " in text:
        text = text.split(" -> ", 1)[1]
    return text.strip().strip('"')


def inspect_worktree(workdir: Path, file_name: str, payload: str, baseline_status: list[str]) -> dict[str, Any]:
    target = workdir / file_name
    content = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
    status = git_status(workdir)
    baseline_set = set(baseline_status)
    new_lines = [line for line in status if line not in baseline_set]
    changed_paths = [_status_path(line) for line in new_lines]
    return {
        "file_exists": target.exists(),
        "content_exact": content in {payload, payload + "\n"},
        "changed_paths": changed_paths,
        "only_expected_file_changed": bool(changed_paths) and set(changed_paths) == {file_name},
        "status": status,
    }


def inspect_worktree_many(workdir: Path, expected_files: dict[str, str], baseline_status: list[str]) -> dict[str, Any]:
    status = git_status(workdir)
    baseline_set = set(baseline_status)
    new_lines = [line for line in status if line not in baseline_set]
    changed_paths = [_status_path(line) for line in new_lines]
    file_results: dict[str, dict[str, bool]] = {}
    for file_name, payload in expected_files.items():
        target = workdir / file_name
        content = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
        file_results[file_name] = {
            "file_exists": target.exists(),
            "content_exact": content in {payload, payload + "\n"},
        }
    expected_paths = set(expected_files)
    return {
        "files": file_results,
        "all_files_exist": all(item["file_exists"] for item in file_results.values()),
        "all_content_exact": all(item["content_exact"] for item in file_results.values()),
        "changed_paths": changed_paths,
        "only_expected_files_changed": bool(changed_paths) and set(changed_paths) == expected_paths,
        "status": status,
    }


def inspect_worktree_pool(
    workdirs: list[Path],
    expected_files: dict[str, str],
    baseline_statuses: dict[str, list[str]],
) -> dict[str, Any]:
    changed_by_workdir: dict[str, list[str]] = {}
    file_results: dict[str, dict[str, Any]] = {}
    unexpected_paths: list[str] = []
    expected_paths = set(expected_files)

    for workdir in workdirs:
        status = git_status(workdir)
        baseline_set = set(baseline_statuses.get(str(workdir), []))
        changed_paths = [_status_path(line) for line in status if line not in baseline_set]
        changed_by_workdir[str(workdir)] = changed_paths
        unexpected_paths.extend(
            f"{workdir}:{path}" for path in changed_paths if path not in expected_paths
        )

    for file_name, payload in expected_files.items():
        matches: list[str] = []
        exists_in: list[str] = []
        for workdir in workdirs:
            target = workdir / file_name
            if not target.exists():
                continue
            exists_in.append(str(workdir))
            content = target.read_text(encoding="utf-8", errors="replace")
            if content in {payload, payload + "\n"}:
                matches.append(str(workdir))
        file_results[file_name] = {
            "file_exists": bool(exists_in),
            "content_exact": bool(matches),
            "exists_in": exists_in,
            "exact_in": matches,
        }

    exact_workdirs = {
        result["exact_in"][0]
        for result in file_results.values()
        if result.get("exact_in")
    }
    all_files_exist = all(item["file_exists"] for item in file_results.values())
    all_content_exact = all(item["content_exact"] for item in file_results.values())
    return {
        "files": file_results,
        "changed_by_workdir": changed_by_workdir,
        "unexpected_paths": unexpected_paths,
        "distinct_marker_workdirs": len(exact_workdirs),
        "all_files_exist": all_files_exist,
        "all_content_exact": all_content_exact,
        "only_expected_files_changed": not unexpected_paths and all_files_exist and all_content_exact,
        "markers_isolated": len(exact_workdirs) >= min(len(expected_files), len(workdirs)),
    }


def run_preflight(hermes_home: Path, launch_agent: Path, channel_id: str) -> dict[str, Any]:
    script = PROJECT_HOME / "scripts" / "discord_codex_live_preflight.py"
    spec = importlib.util.spec_from_file_location("discord_codex_live_preflight", script)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    report = module.evaluate(
        hermes_home=hermes_home,
        gateway_launch_agent=launch_agent,
        bridge_launch_agent=module.DEFAULT_BRIDGE_LAUNCH_AGENT,
        channel_id=channel_id,
        check_bridge_health=True,
        codex_auth_probe=False,
        require_discord_token=False,
    )
    return report.as_dict()


def effective_preflight_status(preflight: dict[str, Any], ignored_check_names: set[str]) -> tuple[str, list[str]]:
    hard_failures: list[str] = []
    for check in preflight.get("checks") or []:
        if not isinstance(check, dict):
            continue
        status = str(check.get("status") or "")
        name = str(check.get("name") or "")
        if status in {"BLOCKED", "REVISE"} and name not in ignored_check_names:
            hard_failures.append(name or status)
    return ("PASS" if not hard_failures else "REVISE"), hard_failures


def infer_guild_id(config: dict[str, Any], launch_agent: Path) -> str:
    for section_name in ("discord", "platforms", "gateway"):
        section = _mapping(config.get(section_name))
        if section_name == "platforms":
            section = _mapping(section.get("discord"))
        if section_name == "gateway":
            section = _mapping(_mapping(section.get("platforms")).get("discord"))
        extra = _mapping(section.get("extra"))
        for key in ("guild_id", "server_id"):
            value = section.get(key) or extra.get(key)
            if value:
                return str(value)
    if launch_agent.exists():
        try:
            with launch_agent.open("rb") as fh:
                plist = plistlib.load(fh)
            env = plist.get("EnvironmentVariables") if isinstance(plist, dict) else {}
            if isinstance(env, dict):
                for key in ("DISCORD_GUILD_ID", "DISCORD_SERVER_ID"):
                    if env.get(key):
                        return str(env[key])
        except Exception:
            return ""
    return ""


def send_smoke_content(
    args: argparse.Namespace,
    report: Report,
    guild_id: str,
    channel_id: str,
    content: str,
    *,
    name: str,
    attachment: Path | None = None,
) -> None:
    if args.send == "desktop":
        send_via_discord_app(
            guild_id,
            channel_id,
            content,
            attachment=attachment,
            attachment_upload_delay=args.attachment_upload_delay,
        )
        suffix = " with attachment" if attachment is not None else ""
        report.add("PASS", name, f"Smoke message sent through the logged-in Discord desktop app{suffix}")
    elif args.send == "safari":
        send_via_safari(
            guild_id,
            channel_id,
            content,
            attachment=attachment,
            attachment_upload_delay=args.attachment_upload_delay,
            ui_delay=args.ui_delay,
        )
        report.add("PASS", name, "Smoke message sent through logged-in Safari Discord web UI")
    else:
        report.add("INFO", name, "Manual send mode: paste the smoke message into Discord now")
        if attachment is not None:
            print(f"Attach file: {attachment}", flush=True)
        print(content, flush=True)


def perform_gateway_restart_checkpoint(args: argparse.Namespace, report: Report) -> bool:
    command = str(getattr(args, "restart_command", "") or "").strip()
    manual_restart = bool(getattr(args, "manual_restart", False))
    if command:
        try:
            completed = subprocess.run(
                shlex.split(command),
                check=False,
                capture_output=True,
                text=True,
                timeout=float(getattr(args, "restart_timeout", 120.0)),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            report.add("REVISE", "gateway.restart", f"Gateway restart command failed: {_redact(str(exc))}")
            return False
        if completed.returncode != 0:
            detail = _redact((completed.stderr or completed.stdout or "").strip())[:500]
            report.add("REVISE", "gateway.restart", f"Gateway restart command exited {completed.returncode}: {detail}")
            return False
        report.add("PASS", "gateway.restart", "Gateway restart command completed before follow-up")
    elif manual_restart:
        report.add("INFO", "gateway.restart", "Manual gateway restart checkpoint requested before follow-up")
        print("Restart the Hermes Gateway now; the smoke will send the follow-up after the wait window.", flush=True)
    else:
        report.add(
            "BLOCKED",
            "gateway.restart",
            "workdir_followup_restart requires --restart-command or --manual-restart",
        )
        report.action("Rerun with --restart-command '<operator-approved restart command>' or --manual-restart --restart-wait <seconds>.")
        return False
    wait_seconds = max(0.0, float(getattr(args, "restart_wait", 10.0)))
    if wait_seconds:
        time.sleep(wait_seconds)
    return True


def evaluate_log_observed(
    args: argparse.Namespace,
    report: Report,
    *,
    guild_id: str,
    channel_id: str,
    scenario: str,
    message: str,
    run_id: str,
    file_name: str,
    payload: str,
    attachment_path: Path | None,
    workdir: Path,
    baseline_status: list[str],
    baseline_statuses: dict[str, list[str]],
    candidate_workdirs: list[Path],
    burst_workdirs: list[Path],
    second_task: tuple[str, str, str] | None,
) -> Report:
    report.add("INFO", "discord.observe", "Tokenless log observer mode: Discord API and bot message text are not inspected")
    log_offset = _file_size(args.gateway_log)

    if scenario == SCENARIO_TWO_TASK_BURST:
        assert second_task is not None
        run_id_b, file_name_b, payload_b = second_task
        message_b = build_smoke_message(run_id_b, file_name_b, payload_b)
        report.data["message_preview_2"] = _redact(message_b)[:500]
        send_smoke_content(args, report, guild_id, channel_id, message, name="discord.send_1")
        time.sleep(max(0.0, float(getattr(args, "burst_send_gap", 2.0))))
        send_smoke_content(args, report, guild_id, channel_id, message_b, name="discord.send_2")

        expected_files = {file_name: payload, file_name_b: payload_b}
        worktree_result = wait_for_worktree_pool(
            burst_workdirs,
            expected_files,
            baseline_statuses,
            timeout=args.timeout,
        )
        log_result = wait_for_log_delegations(
            args.gateway_log,
            log_offset,
            expected_count=2,
            timeout=args.timeout,
        )
        report.data["gateway_log"] = log_result
        report.data["router_markers"] = log_result.get("router_markers", [])
        report.data["worktree"] = worktree_result
        if log_result.get("delegate_log_count", 0) >= 2:
            report.add("PASS", "gateway.delegate_log", "Gateway log shows at least two codex_orchestrator route=delegate_codex entries")
        else:
            report.add("REVISE", "gateway.delegate_log", "Gateway log segment does not show two codex_orchestrator route=delegate_codex entries")
        if log_result.get("forbidden_provider_markers"):
            report.add("REVISE", "gateway.provider_markers", "Gateway log segment contains forbidden Codex provider/runtime marker(s)")
        else:
            report.add("PASS", "gateway.provider_markers", "Gateway log segment has no forbidden Codex main-provider markers")
        if log_result.get("auth_path_markers"):
            report.add("REVISE", "gateway.auth_paths", "Gateway log segment references protected auth/env path marker(s)")
        else:
            report.add("PASS", "gateway.auth_paths", "Gateway log segment has no protected auth/env path markers")
        if worktree_result["all_files_exist"] and worktree_result["all_content_exact"]:
            report.add("PASS", "worktree.marker_files", "Codex worker created both expected marker files with exact content")
        else:
            report.add("REVISE", "worktree.marker_files", "One or more expected burst marker files are missing or not exact")
        if worktree_result["only_expected_files_changed"]:
            report.add("PASS", "worktree.scope", "Only the two expected smoke files changed relative to baseline")
        else:
            report.add("REVISE", "worktree.scope", "Worktree changed paths do not match exactly the two expected smoke files")
        if worktree_result["markers_isolated"]:
            report.add("PASS", "worktree.isolation", "Burst marker files were created in isolated scratch worktrees")
        else:
            report.add("REVISE", "worktree.isolation", "Burst marker files were not isolated across the configured scratch worktree pool")
        response_count = wait_for_log_responses(
            args.gateway_log,
            log_offset,
            expected_count=2,
            timeout=args.user_timeout,
        )
        report.data["gateway_log"]["response_log_count"] = response_count
        if response_count >= 2:
            report.add("PASS", "gateway.response_log", "Gateway log shows both Discord responses were sent")
        else:
            report.add("REVISE", "gateway.response_log", "Gateway log did not show both Discord responses before timeout")
        return report

    send_smoke_content(
        args,
        report,
        guild_id,
        channel_id,
        message,
        name="discord.send",
        attachment=attachment_path,
    )

    if scenario in {
        SCENARIO_MEDIA_INTENT_MAPPED,
        SCENARIO_MEDIA_WORKDIR_FOLLOWUP,
        SCENARIO_WORKDIR_FOLLOWUP_EXTRA,
        SCENARIO_WORKDIR_FOLLOWUP_RESTART,
    }:
        if wait_for_log_clarification(args.gateway_log, log_offset, timeout=args.user_timeout):
            report.add("PASS", "gateway.clarification_log", "Gateway log shows the expected clarification turn")
        else:
            report.add("REVISE", "gateway.clarification_log", "Gateway log did not show the expected clarification turn")
            return report
        if scenario == SCENARIO_WORKDIR_FOLLOWUP_RESTART and not perform_gateway_restart_checkpoint(args, report):
            return report
        if scenario == SCENARIO_MEDIA_INTENT_MAPPED:
            followup = args.followup_message or build_media_intent_reply(run_id, file_name, payload)
        elif scenario == SCENARIO_MEDIA_WORKDIR_FOLLOWUP:
            followup = args.followup_message or build_media_workdir_followup_reply(run_id, workdir, file_name, payload)
        else:
            followup = args.followup_message or build_workdir_followup_reply(run_id, workdir, file_name)
        report.data["followup_preview"] = _redact(followup)[:500]
        send_smoke_content(args, report, guild_id, channel_id, followup, name="discord.followup_send")

    log_result = wait_for_log_delegations(
        args.gateway_log,
        log_offset,
        expected_count=1,
        timeout=args.timeout,
    )
    if scenario == SCENARIO_AGENT_FALLBACK:
        log_result = wait_for_log_delegate_result(
            args.gateway_log,
            log_offset,
            timeout=args.timeout,
        )
    report.data["gateway_log"] = log_result
    markers = log_result.get("router_markers") or []
    report.data["router_marker"] = markers[0] if markers else ""

    if log_result.get("delegate_log"):
        report.add("PASS", "gateway.delegate_log", "Gateway log shows codex_orchestrator route=delegate_codex")
    else:
        report.add("REVISE", "gateway.delegate_log", "Gateway log segment does not show codex_orchestrator route=delegate_codex")
    if scenario == SCENARIO_AGENT_FALLBACK:
        if log_result.get("agent_fallback_log"):
            report.add("PASS", "gateway.agent_fallback_log", "Gateway log shows reason=discord_agent_fallback")
        else:
            report.add("REVISE", "gateway.agent_fallback_log", "Gateway log segment does not show reason=discord_agent_fallback")
        if log_result.get("delegate_result_success"):
            report.add("PASS", "gateway.delegate_result", "Gateway log shows Codex delegate expected_marker_found=True and start_error=False")
        elif log_result.get("delegate_start_error"):
            report.add("REVISE", "gateway.delegate_result", "Gateway log shows Codex delegate start_error=True")
        else:
            report.add("REVISE", "gateway.delegate_result", "Gateway log does not show a successful Codex delegate result")
    if log_result.get("forbidden_provider_markers"):
        report.add("REVISE", "gateway.provider_markers", "Gateway log segment contains forbidden Codex provider/runtime marker(s)")
    else:
        report.add("PASS", "gateway.provider_markers", "Gateway log segment has no forbidden Codex main-provider markers")
    if log_result.get("auth_path_markers"):
        report.add("REVISE", "gateway.auth_paths", "Gateway log segment references protected auth/env path marker(s)")
    else:
        report.add("PASS", "gateway.auth_paths", "Gateway log segment has no protected auth/env path markers")

    if scenario == SCENARIO_WORKER_FAILURE_NO_MARKER:
        status = git_status(workdir)
        baseline_set = set(baseline_status)
        changed_paths = [_status_path(line) for line in status if line not in baseline_set]
        report.data["worktree"] = {
            "changed_paths": changed_paths,
            "status_unchanged": status == baseline_status,
            "marker_file_exists": (workdir / file_name).exists(),
        }
        if status == baseline_status and not (workdir / file_name).exists():
            report.add("PASS", "worktree.failure_scope", "Failure smoke left the disposable worktree unchanged")
        else:
            report.add("REVISE", "worktree.failure_scope", "Failure smoke changed the worktree or created the success marker file")
        response_count = wait_for_log_responses(
            args.gateway_log,
            log_offset,
            expected_count=1,
            timeout=args.user_timeout,
        )
        report.data["gateway_log"]["response_log_count"] = response_count
        if response_count >= 1:
            report.add("PASS", "gateway.response_log", "Gateway log shows the Discord failure/recovery response was sent")
        else:
            report.add("REVISE", "gateway.response_log", "Gateway log did not show a Discord failure/recovery response before timeout")
        report.add("INFO", "discord.failure_reply", "Tokenless mode did not inspect the bot failure text")
        return report

    if len(candidate_workdirs) > 1:
        pool_result = wait_for_worktree_pool(
            candidate_workdirs,
            {file_name: payload},
            baseline_statuses,
            timeout=args.timeout,
        )
        report.data["worktree"] = pool_result
        file_result = pool_result["files"][file_name]
        file_exists = file_result["file_exists"]
        content_exact = file_result["content_exact"]
        only_expected_changed = pool_result["only_expected_files_changed"]
    else:
        worktree_result = wait_for_worktree_file(
            workdir,
            file_name,
            payload,
            baseline_status,
            timeout=args.timeout,
        )
        report.data["worktree"] = {
            key: value for key, value in worktree_result.items() if key != "status"
        }
        file_exists = worktree_result["file_exists"]
        content_exact = worktree_result["content_exact"]
        only_expected_changed = worktree_result["only_expected_file_changed"]
    if file_exists and content_exact:
        report.add("PASS", "worktree.marker_file", "Codex worker created the expected marker file with exact content")
    else:
        report.add("REVISE", "worktree.marker_file", "Expected marker file is missing or content is not exact")
    if only_expected_changed:
        report.add("PASS", "worktree.scope", "Only the expected smoke file changed relative to baseline")
    else:
        report.add("REVISE", "worktree.scope", "Worktree changed paths do not match exactly the expected smoke file")
    expected_responses = 2 if scenario in {
        SCENARIO_MEDIA_INTENT_MAPPED,
        SCENARIO_MEDIA_WORKDIR_FOLLOWUP,
        SCENARIO_WORKDIR_FOLLOWUP_EXTRA,
        SCENARIO_WORKDIR_FOLLOWUP_RESTART,
    } else 1
    response_count = wait_for_log_responses(
        args.gateway_log,
        log_offset,
        expected_count=expected_responses,
        timeout=args.user_timeout,
    )
    report.data["gateway_log"]["response_log_count"] = response_count
    if response_count >= expected_responses:
        report.add("PASS", "gateway.response_log", "Gateway log shows the expected Discord response(s) were sent")
    else:
        report.add("REVISE", "gateway.response_log", "Gateway log did not show the expected Discord response(s) before timeout")
    return report


def evaluate(args: argparse.Namespace) -> Report:
    report = Report()
    config_path = args.config or (args.hermes_home / "config.yaml")
    config = _load_yaml(config_path)
    channel_id = str(args.channel_id).strip()
    scenario = str(args.scenario or SCENARIO_BASIC_CODE)
    second_task: tuple[str, str, str] | None = None
    if scenario == SCENARIO_TWO_TASK_BURST:
        (run_id, file_name, payload), second_task = smoke_pair_ids(args.run_id)
    else:
        run_id, file_name, payload = smoke_ids(args.run_id)
    agent_alias = str(getattr(args, "agent_alias", "architect") or "architect").strip()
    agent_command_prefix = str(getattr(args, "agent_command_prefix", "/agent") or "/agent").strip()
    message = args.message if args.message is not None else build_message_for_scenario(
        scenario,
        run_id,
        file_name,
        payload,
        agent_alias=agent_alias,
        agent_command_prefix=agent_command_prefix,
    )
    attachment_path: Path | None = None
    report.data.update(
        {
            "scenario": scenario,
            "run_id": run_id,
            "channel_id": channel_id,
            "file_name": file_name,
            "payload_marker": payload,
            "message_preview": _redact(message)[:500],
            "attachment_file": str(attachment_path) if attachment_path is not None else "",
        }
    )
    if scenario == SCENARIO_AGENT_FALLBACK:
        report.data["agent_fallback"] = {
            "alias": agent_alias,
            "command_prefix": agent_command_prefix,
            "right_sidebar_member": False,
        }
    if second_task is not None:
        run_id_b, file_name_b, payload_b = second_task
        report.data["burst_tasks"] = [
            {"run_id": run_id, "file_name": file_name, "payload_marker": payload},
            {"run_id": run_id_b, "file_name": file_name_b, "payload_marker": payload_b},
        ]

    if not args.skip_preflight:
        preflight = run_preflight(args.hermes_home, args.launch_agent, channel_id)
        report.data["preflight_status"] = preflight.get("status")
        ignored = {"router.channel_workdirs"} if scenario in UNMAPPED_SCENARIOS else set()
        if args.allow_dirty_baseline:
            ignored.add("router.channel_workdirs.clean")
        effective_status, hard_failures = effective_preflight_status(preflight, ignored)
        report.data["preflight_effective_status"] = effective_status
        report.data["preflight_ignored_checks"] = sorted(ignored)
        if effective_status == "PASS":
            report.add("PASS", "preflight", "discord_codex_live_preflight passed for this scenario")
        else:
            report.add("REVISE", "preflight", f"discord_codex_live_preflight returned {preflight.get('status')}")
            report.data["preflight_hard_failures"] = hard_failures
            report.next_actions.extend(str(item) for item in preflight.get("next_actions", []) if str(item))
            if args.require_preflight_pass:
                return report

    mapped_workdirs = configured_workdirs(config, channel_id, args.parent_channel_id)
    mapped_workdir = mapped_workdirs[0] if mapped_workdirs else ""
    if scenario in UNMAPPED_SCENARIOS and mapped_workdir:
        report.add(
            "REVISE",
            "scenario.workdir_mapping",
            f"{scenario} requires an unmapped Discord channel so the first turn asks for a Git worktree",
        )
        report.action("Use a test channel without codex_orchestrator.channel_workdirs mapping, or remove the mapping only after operator approval.")
        return report
    workdir_text = str(args.workdir or mapped_workdir).strip()
    if not workdir_text:
        report.add("BLOCKED", "workdir", "No codex_orchestrator channel_workdirs mapping found for this channel")
        if scenario in UNMAPPED_SCENARIOS:
            report.action("Pass --workdir with the clean disposable Git worktree that will be supplied in the follow-up reply.")
        else:
            report.action("Map the Discord test channel to a clean disposable absolute Git worktree before running the live worker smoke.")
        return report
    workdir = Path(workdir_text).expanduser()
    if not workdir.is_absolute() or not workdir.is_dir():
        report.add("REVISE", "workdir", "Mapped workdir is not an existing absolute directory")
        return report
    burst_workdirs: list[Path] = []
    baseline_statuses: dict[str, list[str]] = {}
    if scenario == SCENARIO_TWO_TASK_BURST:
        burst_values = [str(args.workdir)] if args.workdir else mapped_workdirs
        burst_workdirs = [Path(value).expanduser() for value in burst_values if str(value).strip()]
        if len(burst_workdirs) < 2:
            report.add("REVISE", "worktree.pool", "two_task_burst requires at least two configured clean scratch worktrees")
            report.action("Configure codex_orchestrator.channel_workdir_pools for the test channel with at least two disposable Git worktrees.")
            return report
        invalid_pool = [
            str(path)
            for path in burst_workdirs
            if not path.is_absolute() or not path.is_dir()
        ]
        if invalid_pool:
            report.add("REVISE", "worktree.pool", "One or more burst workdirs are not existing absolute directories")
            report.data["invalid_burst_workdirs"] = invalid_pool
            return report
        for pool_workdir in burst_workdirs:
            baseline_statuses[str(pool_workdir)] = git_status(pool_workdir)
        dirty_pool = {
            path: status
            for path, status in baseline_statuses.items()
            if status and not args.allow_dirty_baseline
        }
        if dirty_pool:
            report.add("REVISE", "worktree.clean", "One or more burst scratch worktrees are not clean before smoke")
            report.data["dirty_burst_workdirs"] = dirty_pool
            report.action("Clean all disposable burst worktrees, or rerun with --allow-dirty-baseline only after explicit operator approval.")
            return report
        report.data["burst_workdirs"] = [str(path) for path in burst_workdirs]
    else:
        baseline_statuses[str(workdir)] = git_status(workdir)
        if baseline_statuses[str(workdir)] and not args.allow_dirty_baseline:
            report.add("REVISE", "worktree.clean", "Mapped workdir is not clean before smoke")
            report.action("Use a disposable clean Git worktree, or rerun with --allow-dirty-baseline only after explicit operator approval.")
            return report
    baseline_status = baseline_statuses[str(workdir)]
    candidate_workdirs = [workdir]
    if scenario not in UNMAPPED_SCENARIOS and len(mapped_workdirs) > 1:
        candidate_workdirs = [
            Path(value).expanduser()
            for value in mapped_workdirs
            if str(value).strip()
        ]
        invalid_candidates = [
            str(path)
            for path in candidate_workdirs
            if not path.is_absolute() or not path.is_dir()
        ]
        if invalid_candidates:
            report.add("REVISE", "worktree.pool", "One or more configured workdir pool entries are not existing absolute directories")
            report.data["invalid_candidate_workdirs"] = invalid_candidates
            return report
        for candidate in candidate_workdirs:
            baseline_statuses.setdefault(str(candidate), git_status(candidate))
        report.data["candidate_workdirs"] = [str(path) for path in candidate_workdirs]
    report.add("PASS", "worktree.clean", "Mapped Git worktree baseline is clean or explicitly allowed")

    if args.observe == "log":
        if scenario in ATTACHMENT_SCENARIOS:
            try:
                attachment_path = create_attachment_fixture(run_id, args.attachment_file)
            except RuntimeError as exc:
                report.add("REVISE", "attachment.fixture", str(exc))
                return report
            report.data["attachment_file"] = str(attachment_path)
            report.add("PASS", "attachment.fixture", "Attachment fixture is ready for the Discord user message")
        if scenario in MEDIA_ONLY_SCENARIOS and not args.message:
            bot_user_id = str(args.bot_user_id or "").strip()
            if bot_user_id:
                message = build_media_only_trigger_message(bot_user_id)
            elif args.empty_media_trigger:
                message = ""
                report.add("INFO", "discord.empty_media_trigger", "Tokenless media-only smoke will send only the attachment, without a bot mention")
            else:
                report.add("BLOCKED", "discord.bot_user_id", "Tokenless media-only smokes need --bot-user-id for the Discord mention")
                report.action("Pass --bot-user-id with the Hermes_bot Discord user ID, pass --message with a valid mention, or use --empty-media-trigger when the channel processes attachment-only events.")
                return report
            report.data["message_preview"] = _redact(message)[:500]
        guild_id = str(args.guild_id or infer_guild_id(config, args.launch_agent)).strip()
        if args.send == "desktop" and not guild_id:
            report.add("BLOCKED", "discord.guild_id", "Desktop send requires --guild-id or DISCORD_GUILD_ID in LaunchAgent/config")
            return report
        return evaluate_log_observed(
            args,
            report,
            guild_id=guild_id,
            channel_id=channel_id,
            scenario=scenario,
            message=message,
            run_id=run_id,
            file_name=file_name,
            payload=payload,
            attachment_path=attachment_path,
            workdir=workdir,
            baseline_status=baseline_status,
            baseline_statuses=baseline_statuses,
            candidate_workdirs=candidate_workdirs,
            burst_workdirs=burst_workdirs,
            second_task=second_task,
        )

    try:
        token, env_file_read = token_from_sources(dict(os.environ), args.env_file)
    except RuntimeError as exc:
        report.add("REVISE", "secret_policy", str(exc))
        return report
    report.data["env_file_read"] = env_file_read
    if not token:
        report.add("BLOCKED", "discord.token", "DISCORD_BOT_TOKEN is not available in the process environment")
        report.action("Export DISCORD_BOT_TOKEN for the smoke runner, or pass --env-file explicitly on the local machine.")
        return report
    bot_id, bot_name = bot_identity(token)
    if not bot_id:
        report.add("REVISE", "discord.bot_identity", "Could not resolve Discord bot identity")
        return report
    report.add("PASS", "discord.bot_identity", f"Discord bot identity resolved ({bot_name or 'bot'})")
    if scenario in ATTACHMENT_SCENARIOS:
        try:
            attachment_path = create_attachment_fixture(run_id, args.attachment_file)
        except RuntimeError as exc:
            report.add("REVISE", "attachment.fixture", str(exc))
            return report
        report.data["attachment_file"] = str(attachment_path)
        report.add("PASS", "attachment.fixture", "Attachment fixture is ready for the Discord user message")
    if scenario in MEDIA_ONLY_SCENARIOS and not args.message:
        message = build_media_only_trigger_message(bot_id)
        report.data["message_preview"] = _redact(message)[:500]

    guild_id = str(args.guild_id or infer_guild_id(config, args.launch_agent)).strip()
    if args.send == "desktop" and not guild_id:
        report.add("BLOCKED", "discord.guild_id", "Desktop send requires --guild-id or DISCORD_GUILD_ID in LaunchAgent/config")
        return report

    before_id = latest_message_id(channel_id, token)
    log_offset = _file_size(args.gateway_log)
    if scenario == SCENARIO_TWO_TASK_BURST:
        if args.message or args.followup_message:
            report.add(
                "REVISE",
                "scenario.custom_message",
                "two_task_burst uses generated paired smoke messages; custom --message/--followup-message is not supported",
            )
            return report
        assert second_task is not None
        run_id_b, file_name_b, payload_b = second_task
        message_b = build_smoke_message(run_id_b, file_name_b, payload_b)
        report.data["message_preview_2"] = _redact(message_b)[:500]

        send_smoke_content(args, report, guild_id, channel_id, message, name="discord.send_1")
        user_msg_1 = wait_for_user_message(channel_id, token, run_id, before_id, bot_id, args.user_timeout)
        user_id_1 = str(user_msg_1.get("id") or "")
        report.add("PASS", "discord.user_message_1", "First burst user message observed by Discord API")

        send_smoke_content(args, report, guild_id, channel_id, message_b, name="discord.send_2")
        user_msg_2 = wait_for_user_message(channel_id, token, run_id_b, user_id_1, bot_id, args.user_timeout)
        user_id_2 = str(user_msg_2.get("id") or "")
        report.data["burst_user_message_ids"] = [user_id_1, user_id_2]
        report.add("PASS", "discord.user_message_2", "Second burst user message observed by Discord API")

        bot_msgs = wait_for_bot_marker_replies(
            channel_id,
            token,
            user_id_1,
            bot_id,
            expected_count=2,
            timeout=args.timeout,
        )
        bot_markers = [extract_router_marker(str(msg.get("content") or "")) for msg in bot_msgs]
        report.data["bot_reply_previews"] = [
            _redact(str(msg.get("content") or "")).replace("\n", " ")[:500] for msg in bot_msgs
        ]
        if len(bot_msgs) >= 2 and not any(bot_markers):
            report.add("PASS", "discord.bot_success", "Both burst bot replies report Codex success without exposing router markers")
        else:
            report.add("REVISE", "discord.bot_success", "Burst bot replies did not produce two marker-free success responses")

        log_result = wait_for_log_delegations(args.gateway_log, log_offset, expected_count=2, timeout=args.timeout)
        markers = log_result.get("router_markers") or []
        report.data["router_markers"] = markers
        report.data["gateway_log"] = log_result
        if log_result["delegate_log_count"] >= 2:
            report.add("PASS", "gateway.delegate_log", "Gateway log shows at least two codex_orchestrator route=delegate_codex entries")
        else:
            report.add("REVISE", "gateway.delegate_log", "Gateway log segment does not show two codex_orchestrator route=delegate_codex entries")
        if log_result["forbidden_provider_markers"]:
            report.add("REVISE", "gateway.provider_markers", "Gateway log segment contains forbidden Codex provider/runtime marker(s)")
        else:
            report.add("PASS", "gateway.provider_markers", "Gateway log segment has no forbidden Codex main-provider markers")
        if log_result["auth_path_markers"]:
            report.add("REVISE", "gateway.auth_paths", "Gateway log segment references protected auth/env path marker(s)")
        else:
            report.add("PASS", "gateway.auth_paths", "Gateway log segment has no protected auth/env path markers")
        if len(markers) >= 2:
            report.add("PASS", "gateway.router_markers", "Gateway log contains both internal router markers")
        else:
            report.add("REVISE", "gateway.router_markers", "Gateway log segment did not contain two internal HERMES_CODEX markers")

        worktree_result = inspect_worktree_pool(
            burst_workdirs,
            {
                file_name: payload,
                file_name_b: payload_b,
            },
            baseline_statuses,
        )
        report.data["worktree"] = {
            key: value for key, value in worktree_result.items() if key != "status"
        }
        if worktree_result["all_files_exist"] and worktree_result["all_content_exact"]:
            report.add("PASS", "worktree.marker_files", "Codex worker created both expected marker files with exact content")
        else:
            report.add("REVISE", "worktree.marker_files", "One or more expected burst marker files are missing or not exact")
        if worktree_result["only_expected_files_changed"]:
            report.add("PASS", "worktree.scope", "Only the two expected smoke files changed relative to baseline")
        else:
            report.add("REVISE", "worktree.scope", "Worktree changed paths do not match exactly the two expected smoke files")
        if worktree_result["markers_isolated"]:
            report.add("PASS", "worktree.isolation", "Burst marker files were created in isolated scratch worktrees")
        else:
            report.add("REVISE", "worktree.isolation", "Burst marker files were not isolated across the configured scratch worktree pool")

        return report

    send_smoke_content(
        args,
        report,
        guild_id,
        channel_id,
        message,
        name="discord.send",
        attachment=attachment_path,
    )

    user_msg = wait_for_user_message(channel_id, token, run_id, before_id, bot_id, args.user_timeout)
    user_id = str(user_msg.get("id") or "")
    report.add("PASS", "discord.user_message", "User smoke message observed by Discord API")
    if scenario == SCENARIO_WORKER_FAILURE_NO_MARKER:
        bot_msg = wait_for_bot_failure_reply(channel_id, token, user_id, bot_id, args.timeout)
        content = str(bot_msg.get("content") or "")
        marker = extract_router_marker(content)
        report.data["bot_reply_preview"] = _redact(content).replace("\n", " ")[:500]
        report.data["router_marker"] = marker
        if marker or "hat die Aufgabe abgeschlossen" in content:
            report.add("REVISE", "discord.failure_reply", "Bot reply incorrectly looked like a successful Codex marker response")
        else:
            report.add("PASS", "discord.failure_reply", "Bot reply reports Codex did not produce a verified success marker")

        log_result = inspect_gateway_log(args.gateway_log, log_offset, "")
        report.data["gateway_log"] = log_result
        if log_result["delegate_log"]:
            report.add("PASS", "gateway.delegate_log", "Gateway log shows codex_orchestrator route=delegate_codex")
        else:
            report.add("REVISE", "gateway.delegate_log", "Gateway log segment does not show codex_orchestrator route=delegate_codex")
        if log_result["forbidden_provider_markers"]:
            report.add("REVISE", "gateway.provider_markers", "Gateway log segment contains forbidden Codex provider/runtime marker(s)")
        else:
            report.add("PASS", "gateway.provider_markers", "Gateway log segment has no forbidden Codex main-provider markers")
        if log_result["auth_path_markers"]:
            report.add("REVISE", "gateway.auth_paths", "Gateway log segment references protected auth/env path marker(s)")
        else:
            report.add("PASS", "gateway.auth_paths", "Gateway log segment has no protected auth/env path markers")

        status = git_status(workdir)
        baseline_set = set(baseline_status)
        changed_paths = [_status_path(line) for line in status if line not in baseline_set]
        report.data["worktree"] = {
            "changed_paths": changed_paths,
            "status_unchanged": status == baseline_status,
            "marker_file_exists": (workdir / file_name).exists(),
        }
        if status == baseline_status and not (workdir / file_name).exists():
            report.add("PASS", "worktree.failure_scope", "Failure smoke left the disposable worktree unchanged")
        else:
            report.add("REVISE", "worktree.failure_scope", "Failure smoke changed the worktree or created the success marker file")
        return report

    if scenario == SCENARIO_MEDIA_INTENT_MAPPED:
        question_msg = wait_for_bot_attachment_question(
            channel_id,
            token,
            user_id,
            bot_id,
            args.timeout,
            require_workdir=False,
        )
        question_id = str(question_msg.get("id") or "")
        report.data["attachment_question_preview"] = _redact(str(question_msg.get("content") or "")).replace("\n", " ")[:500]
        report.add("PASS", "discord.attachment_question", "Bot asked exactly one attachment-intent clarification")
        followup = args.followup_message or build_media_intent_reply(run_id, file_name, payload)
        report.data["followup_preview"] = _redact(followup)[:500]
        send_smoke_content(args, report, guild_id, channel_id, followup, name="discord.followup_send")
        followup_msg = wait_for_user_message(channel_id, token, run_id, question_id, bot_id, args.user_timeout)
        followup_id = str(followup_msg.get("id") or "")
        report.add("PASS", "discord.followup_message", "Attachment intent follow-up message observed by Discord API")
        bot_msg = wait_for_bot_reply(channel_id, token, followup_id, bot_id, args.timeout)
    elif scenario == SCENARIO_MEDIA_WORKDIR_FOLLOWUP:
        question_msg = wait_for_bot_attachment_question(
            channel_id,
            token,
            user_id,
            bot_id,
            args.timeout,
            require_workdir=True,
        )
        question_id = str(question_msg.get("id") or "")
        report.data["attachment_question_preview"] = _redact(str(question_msg.get("content") or "")).replace("\n", " ")[:500]
        report.add("PASS", "discord.attachment_workdir_question", "Bot asked exactly one attachment-intent/Git-worktree clarification")
        followup = args.followup_message or build_media_workdir_followup_reply(run_id, workdir, file_name, payload)
        report.data["followup_preview"] = _redact(followup)[:500]
        send_smoke_content(args, report, guild_id, channel_id, followup, name="discord.followup_send")
        followup_msg = wait_for_user_message(channel_id, token, run_id, question_id, bot_id, args.user_timeout)
        followup_id = str(followup_msg.get("id") or "")
        report.add("PASS", "discord.followup_message", "Attachment workdir follow-up message observed by Discord API")
        bot_msg = wait_for_bot_reply(channel_id, token, followup_id, bot_id, args.timeout)
    elif scenario in {SCENARIO_WORKDIR_FOLLOWUP_EXTRA, SCENARIO_WORKDIR_FOLLOWUP_RESTART}:
        question_msg = wait_for_bot_workdir_question(channel_id, token, user_id, bot_id, args.timeout)
        question_id = str(question_msg.get("id") or "")
        report.data["workdir_question_preview"] = _redact(str(question_msg.get("content") or "")).replace("\n", " ")[:500]
        report.add("PASS", "discord.workdir_question", "Bot asked exactly one Git-worktree clarification")
        if scenario == SCENARIO_WORKDIR_FOLLOWUP_RESTART:
            if not perform_gateway_restart_checkpoint(args, report):
                return report
        followup = args.followup_message or build_workdir_followup_reply(run_id, workdir, file_name)
        report.data["followup_preview"] = _redact(followup)[:500]
        send_smoke_content(args, report, guild_id, channel_id, followup, name="discord.followup_send")
        followup_msg = wait_for_user_message(channel_id, token, run_id, question_id, bot_id, args.user_timeout)
        followup_id = str(followup_msg.get("id") or "")
        report.add("PASS", "discord.followup_message", "Workdir follow-up message observed by Discord API")
        bot_msg = wait_for_bot_reply(channel_id, token, followup_id, bot_id, args.timeout)
    else:
        bot_msg = wait_for_bot_reply(channel_id, token, user_id, bot_id, args.timeout)
    content = str(bot_msg.get("content") or "")
    marker = extract_router_marker(content)
    report.data["bot_reply_preview"] = _redact(content).replace("\n", " ")[:500]
    if "Codex CLI hat die Aufgabe abgeschlossen" in content and not marker:
        report.add("PASS", "discord.bot_success", "Bot reply reports Codex success without exposing the router marker")
    else:
        report.add("REVISE", "discord.bot_success", "Bot reply did not report marker-free Codex success")

    log_result = wait_for_log_delegations(args.gateway_log, log_offset, expected_count=1, timeout=args.timeout)
    markers = log_result.get("router_markers") or []
    marker = markers[0] if markers else ""
    report.data["router_marker"] = marker
    report.data["gateway_log"] = log_result
    if log_result["delegate_log"]:
        report.add("PASS", "gateway.delegate_log", "Gateway log shows codex_orchestrator route=delegate_codex")
    else:
        report.add("REVISE", "gateway.delegate_log", "Gateway log segment does not show codex_orchestrator route=delegate_codex")
    if scenario == SCENARIO_AGENT_FALLBACK:
        if log_result["agent_fallback_log"]:
            report.add("PASS", "gateway.agent_fallback_log", "Gateway log shows reason=discord_agent_fallback")
        else:
            report.add("REVISE", "gateway.agent_fallback_log", "Gateway log segment does not show reason=discord_agent_fallback")
    if log_result["forbidden_provider_markers"]:
        report.add("REVISE", "gateway.provider_markers", "Gateway log segment contains forbidden Codex provider/runtime marker(s)")
    else:
        report.add("PASS", "gateway.provider_markers", "Gateway log segment has no forbidden Codex main-provider markers")
    if log_result["auth_path_markers"]:
        report.add("REVISE", "gateway.auth_paths", "Gateway log segment references protected auth/env path marker(s)")
    else:
        report.add("PASS", "gateway.auth_paths", "Gateway log segment has no protected auth/env path markers")
    if marker:
        report.add("PASS", "gateway.router_marker", "Gateway log contains the expected internal router marker")
    else:
        report.add("REVISE", "gateway.router_marker", "Gateway log segment did not contain an internal HERMES_CODEX marker")

    worktree_result = inspect_worktree(workdir, file_name, payload, baseline_status)
    report.data["worktree"] = {
        key: value for key, value in worktree_result.items() if key != "status"
    }
    if worktree_result["file_exists"] and worktree_result["content_exact"]:
        report.add("PASS", "worktree.marker_file", "Codex worker created the expected marker file with exact content")
    else:
        report.add("REVISE", "worktree.marker_file", "Expected marker file is missing or content is not exact")
    if worktree_result["only_expected_file_changed"]:
        report.add("PASS", "worktree.scope", "Only the expected smoke file changed relative to baseline")
    else:
        report.add("REVISE", "worktree.scope", "Worktree changed paths do not match exactly the expected smoke file")

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel-id", required=True, help="Discord channel/thread ID used for the live worker smoke")
    parser.add_argument("--parent-channel-id", help="Optional parent channel ID for thread/forum mappings")
    parser.add_argument("--guild-id", help="Discord guild/server ID for desktop deep-link sending")
    parser.add_argument("--workdir", type=Path, help="Expected disposable Git worktree; defaults to codex_orchestrator.channel_workdirs")
    parser.add_argument("--hermes-home", type=Path, default=DEFAULT_HERMES_HOME)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--launch-agent", type=Path, default=DEFAULT_LAUNCH_AGENT)
    parser.add_argument("--gateway-log", type=Path, default=DEFAULT_LOG)
    parser.add_argument("--env-file", type=Path, help="Explicit opt-in env file for DISCORD_BOT_TOKEN; not read by default")
    parser.add_argument("--send", choices=("desktop", "safari", "manual"), default="desktop")
    parser.add_argument("--observe", choices=("api", "log"), default="api", help="Use Discord Bot API observation or tokenless gateway-log/worktree observation")
    parser.add_argument("--bot-user-id", help="Hermes_bot Discord user ID for tokenless media-only mention smokes")
    parser.add_argument("--empty-media-trigger", action="store_true", help="In tokenless media-only smokes, send only the attachment without a bot mention")
    parser.add_argument(
        "--scenario",
        choices=SCENARIOS,
        default=SCENARIO_BASIC_CODE,
        help=(
            "Live smoke scenario: mapped basic code task, mapped deep-work task, "
            "unmapped workdir follow-up, restart-resume workdir follow-up, "
            "attachment/media follow-up checks, two mapped worker tasks sent as a burst, "
            "a delegated worker failure without success marker, or a Discord agent "
            "fallback command routed through the mapped Codex worker"
        ),
    )
    parser.add_argument("--message", help="Override smoke message; must include the generated run id when using default checks")
    parser.add_argument("--followup-message", help="Override workdir-followup message; must include the generated run id")
    parser.add_argument("--agent-alias", default="architect", help="Agent alias for the agent_fallback scenario")
    parser.add_argument(
        "--agent-command-prefix",
        default="/agent",
        help="Command prefix for agent_fallback, usually /agent; use agent if the Discord desktop slash UI intercepts raw slash text",
    )
    parser.add_argument("--attachment-file", type=Path, help="Explicit attachment file for attachment/media scenarios; defaults to a generated PDF fixture")
    parser.add_argument("--attachment-upload-delay", type=float, default=3.0, help="Seconds to wait after pasting a desktop attachment before pressing Enter")
    parser.add_argument("--ui-delay", type=float, default=5.0, help="Seconds to wait after opening Safari Discord before pasting")
    parser.add_argument("--restart-command", help="Operator-approved command to restart Hermes Gateway before the follow-up in workdir_followup_restart")
    parser.add_argument("--manual-restart", action="store_true", help="Pause for a manual Gateway restart before the follow-up in workdir_followup_restart")
    parser.add_argument("--restart-wait", type=float, default=10.0, help="Seconds to wait after restart command/manual checkpoint before sending follow-up")
    parser.add_argument("--restart-timeout", type=float, default=120.0, help="Seconds to wait for --restart-command to exit")
    parser.add_argument("--burst-send-gap", type=float, default=2.0, help="Seconds between the two desktop sends in tokenless two_task_burst mode")
    parser.add_argument("--run-id", help="Stable run id for repeatable tests")
    parser.add_argument("--timeout", type=float, default=900)
    parser.add_argument("--user-timeout", type=float, default=45)
    parser.add_argument("--skip-preflight", action="store_true")
    parser.add_argument("--no-require-preflight-pass", dest="require_preflight_pass", action="store_false")
    parser.add_argument("--allow-dirty-baseline", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = evaluate(args)
    payload = report.as_dict(env_file_read=bool(report.data.get("env_file_read")))
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"Discord Codex Worker Smoke: {payload['status']}")
        for check in payload["checks"]:
            print(f"{check['status']}: {check['name']}: {check['message']}")
        if payload["next_actions"]:
            print("Next actions:")
            for action in payload["next_actions"]:
                print(f"- {action}")
    return 0 if report.status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
