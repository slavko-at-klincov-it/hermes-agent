#!/usr/bin/env python3
"""Live Discord smoke for ordinary conversation through the Codex Orchestrator.

The smoke sends messages through a logged-in normal-user Discord UI so the
Gateway receives real user events. The Discord bot token is used only to observe
messages; it is never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_ENV_PATH = PROJECT_HOME / "runtime" / "hermes" / ".env"
DEFAULT_GATEWAY_LOG = PROJECT_HOME / "runtime" / "hermes" / "logs" / "gateway.log"
API_BASE = "https://discord.com/api/v10"
DEFAULT_BOT_ID = "1495888555174526976"


@dataclass
class Check:
    status: str
    name: str
    message: str


@dataclass
class Report:
    status: str = "PASS"
    checks: list[Check] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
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
            "data": self.data,
            "next_actions": self.next_actions,
            "secret_policy": {
                "discord_token_printed": False,
                "env_file_contents_printed": False,
                "cookies_read": False,
                "keychain_read": False,
                "browser_session_data_read": False,
            },
        }


@dataclass(frozen=True)
class Case:
    name: str
    message: str
    expected_reply_parts: tuple[str, ...]


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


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
            "User-Agent": "HermesDiscordCodexConversationSmoke/1.0",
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
            parsed = {"message": raw[:300]}
        return exc.code, parsed


def messages(channel_id: str, token: str, *, limit: int = 25, after: str | None = None) -> list[dict[str, Any]]:
    params = {"limit": str(limit)}
    if after:
        params["after"] = after
    status, data = request("GET", f"/channels/{channel_id}/messages", token, params=params)
    if status != 200 or not isinstance(data, list):
        raise RuntimeError(f"message fetch failed: status={status}")
    return data


def latest_message_id(channel_id: str, token: str) -> str | None:
    rows = messages(channel_id, token, limit=1)
    return str(rows[0]["id"]) if rows else None


def _apple_script_string(value: str) -> str:
    return json.dumps(value)


def send_via_discord_app(guild_id: str, channel_id: str, content: str) -> None:
    subprocess.run(["open", "-a", "Discord"], check=False)
    subprocess.run(["open", f"discord://-/channels/{guild_id}/{channel_id}"], check=True)
    time.sleep(2.0)
    old_clip = subprocess.run(["pbpaste"], check=False, capture_output=True).stdout
    try:
        subprocess.run(["pbcopy"], input=content.encode("utf-8"), check=True)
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
    key code 36
  end tell
end tell
'''
        result = subprocess.run(["osascript", "-e", script], text=True, capture_output=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "osascript failed")
    finally:
        subprocess.run(["pbcopy"], input=old_clip, check=False)


def send_via_safari(guild_id: str, channel_id: str, content: str, *, ui_delay: float = 5.0) -> None:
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


def send_via_user_ui(sender: str, guild_id: str, channel_id: str, content: str, *, ui_delay: float) -> None:
    if sender == "safari":
        send_via_safari(guild_id, channel_id, content, ui_delay=ui_delay)
        return
    send_via_discord_app(guild_id, channel_id, content)


def wait_for_user_message(channel_id: str, token: str, *, after_id: str | None, content: str, bot_id: str, timeout: float) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=20, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) == bot_id:
                continue
            if (msg.get("content") or "").strip() == content.strip():
                return str(msg["id"])
        time.sleep(1.0)
    raise RuntimeError("sent user message was not observed through Discord API")


def wait_for_bot_reply(channel_id: str, token: str, *, after_id: str, expected: tuple[str, ...], bot_id: str, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    seen = 0
    latest: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=30, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) != bot_id:
                continue
            seen += 1
            content = msg.get("content") or ""
            latest = {"id": str(msg["id"]), "preview": content.replace("\n", " ")[:500]}
            if not expected:
                return {"matched": True, **latest}
            if all(part in content for part in expected):
                return {"matched": True, **latest}
        time.sleep(1.5)
    if latest is not None:
        return {"matched": False, **latest, "seen_bot_messages": seen, "expected": list(expected)}
    return {"matched": False, "id": None, "seen_bot_messages": seen, "expected": list(expected)}


def read_log_segment(path: Path, offset: int) -> str:
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        fh.seek(offset)
        return fh.read()


def run_case(
    case: Case,
    *,
    token: str,
    bot_id: str,
    guild_id: str,
    channel_id: str,
    gateway_log: Path,
    timeout: float,
    sender: str,
    ui_delay: float,
) -> dict[str, Any]:
    before_id = latest_message_id(channel_id, token)
    log_offset = gateway_log.stat().st_size if gateway_log.exists() else 0
    send_via_user_ui(sender, guild_id, channel_id, case.message, ui_delay=ui_delay)
    user_id = wait_for_user_message(channel_id, token, after_id=before_id, content=case.message, bot_id=bot_id, timeout=timeout)
    reply = wait_for_bot_reply(channel_id, token, after_id=user_id, expected=case.expected_reply_parts, bot_id=bot_id, timeout=timeout)
    segment = read_log_segment(gateway_log, log_offset) if gateway_log.exists() else ""
    direct_count = segment.count("codex_orchestrator route=direct_response")
    delegate_count = segment.count("codex_orchestrator route=delegate_codex")
    return {
        "name": case.name,
        "message": case.message,
        "sender": sender,
        "user_message_id": user_id,
        "reply": reply,
        "gateway_log": {
            "direct_response_count": direct_count,
            "delegate_codex_count": delegate_count,
            "contains_qwen": "qwen" in segment.lower(),
        },
        "pass": bool(reply.get("matched")) and direct_count >= 1 and delegate_count == 0 and "qwen" not in segment.lower(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel-id", required=True)
    parser.add_argument("--guild-id", required=True)
    parser.add_argument("--bot-id", default=DEFAULT_BOT_ID)
    parser.add_argument("--env-path", type=Path, default=DEFAULT_ENV_PATH)
    parser.add_argument("--gateway-log", type=Path, default=DEFAULT_GATEWAY_LOG)
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--sender", choices=("discord-app", "safari"), default="discord-app")
    parser.add_argument("--ui-delay", type=float, default=5.0, help="Seconds to wait after opening the Discord UI before pasting.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = Report()
    token = os.environ.get("DISCORD_BOT_TOKEN") or load_env(args.env_path).get("DISCORD_BOT_TOKEN")
    if not token:
        report.add("BLOCKED", "discord.token", "DISCORD_BOT_TOKEN is missing; cannot observe live Discord replies")
        report.action(f"Set DISCORD_BOT_TOKEN or add it to {args.env_path}, then rerun this command.")
        payload = report.as_dict()
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else payload["status"])
        return 1

    cases = [
        Case(
            name="ping_test_direct_response",
            message="test",
            expected_reply_parts=("Empfangen", "online", "keinen Codex-Worker"),
        ),
        Case(
            name="identity_capability_direct_response",
            message="werb ist du was kannst du ? was machst du ?",
            expected_reply_parts=("Discord-Codex-Orchestrator", "Codex CLI Worker", "Gates"),
        ),
    ]

    results = []
    for case in cases:
        result = run_case(
            case,
            token=token,
            bot_id=str(args.bot_id),
            guild_id=str(args.guild_id),
            channel_id=str(args.channel_id),
            gateway_log=args.gateway_log,
            timeout=float(args.timeout),
            sender=str(args.sender),
            ui_delay=float(args.ui_delay),
        )
        results.append(result)
        if result["pass"]:
            report.add("PASS", case.name, "Discord conversation returned direct_response without Codex delegation")
        else:
            report.add("REVISE", case.name, "Discord conversation did not prove direct_response without Codex delegation")

    report.data["cases"] = results
    payload = report.as_dict()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"status={payload['status']}")
        for check in report.checks:
            print(f"{check.status} {check.name}: {check.message}")
    return 0 if report.status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
