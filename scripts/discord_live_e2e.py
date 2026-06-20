#!/usr/bin/env python3
"""Live Discord E2E checks through the desktop Discord app.

Messages are sent through the logged-in Discord desktop session so Hermes sees a
real user event. The bot token is only used to observe channel messages via the
Discord API; it is never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(os.getenv("HERMES_AGENT_PROJECT_HOME", "/Users/slavkoklincov/Code/HermesAgent"))
ENV_PATH = Path(os.getenv("HERMES_ENV_PATH", str(PROJECT_HOME / "runtime/hermes/.env")))
API_BASE = "https://discord.com/api/v10"
GUILD_ID = "1516381327212019722"
BOT_ID = "1495888555174526976"


@dataclass(frozen=True)
class Case:
    channel_id: str
    channel_name: str
    message: str
    expect: tuple[str, ...]
    timeout: float = 240.0
    after_previous_bot: bool = True


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def request(method: str, path: str, token: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        API_BASE + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bot {token}",
            "Content-Type": "application/json",
            "User-Agent": "HermesDiscordLiveE2E/1.0",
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
    query = {"limit": str(limit)}
    if after:
        query["after"] = after
    path = f"/channels/{channel_id}/messages?{urllib.parse.urlencode(query)}"
    status, data = request("GET", path, token)
    if status != 200 or not isinstance(data, list):
        raise RuntimeError(f"message fetch failed: status={status} data={data!r}")
    return data


def latest_message_id(channel_id: str, token: str) -> str | None:
    rows = messages(channel_id, token, limit=1)
    return str(rows[0]["id"]) if rows else None


def send_via_discord_app(channel_id: str, content: str) -> None:
    subprocess.run(["open", "-a", "Discord"], check=False)
    subprocess.run(["open", f"discord://-/channels/{GUILD_ID}/{channel_id}"], check=True)
    time.sleep(2.0)
    old_clip = subprocess.run(["pbpaste"], check=False, capture_output=True).stdout
    try:
        subprocess.run(["pbcopy"], input=content.encode("utf-8"), check=True)
        script = r'''
tell application "Discord" to activate
delay 0.35
tell application "System Events"
  tell process "Discord"
    set frontmost to true
    set win to front window
    set {wx, wy} to position of win
    set {ww, wh} to size of win
    click at {wx + (ww div 2), wy + wh - 52}
    delay 0.15
    keystroke "a" using {command down}
    delay 0.05
    key code 51
    delay 0.05
    keystroke "v" using {command down}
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


def wait_for_user_marker(channel_id: str, token: str, marker: str, after_id: str | None, timeout: float = 30.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=20, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) != BOT_ID and marker in (msg.get("content") or ""):
                return str(msg["id"])
        time.sleep(1.0)
    raise RuntimeError(f"user message not observed in channel {channel_id} for marker {marker}")


def wait_for_bot_reply(channel_id: str, token: str, after_id: str, expect: tuple[str, ...], timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    seen_bot_messages = 0
    while time.monotonic() < deadline:
        for msg in messages(channel_id, token, limit=30, after=after_id):
            author = msg.get("author") or {}
            if str(author.get("id")) != BOT_ID:
                continue
            seen_bot_messages += 1
            content = msg.get("content") or ""
            if all(part in content for part in expect):
                return {
                    "id": str(msg["id"]),
                    "matched": True,
                    "preview": content.replace("\n", " ")[:500],
                }
        time.sleep(2.0)
    return {
        "id": None,
        "matched": False,
        "preview": "",
        "seen_bot_messages": seen_bot_messages,
        "expected": list(expect),
    }


def run_case(case: Case, token: str) -> dict[str, Any]:
    before_id = latest_message_id(case.channel_id, token)
    marker = case.message.split(":", 1)[0]
    send_via_discord_app(case.channel_id, case.message)
    user_id = wait_for_user_marker(case.channel_id, token, marker, before_id)
    reply = wait_for_bot_reply(case.channel_id, token, user_id, case.expect, case.timeout)
    return {
        "channel": case.channel_name,
        "channel_id": case.channel_id,
        "marker": marker,
        "user_message_id": user_id,
        "reply": reply,
        "pass": bool(reply.get("matched")),
    }


def build_cases(prefix: str) -> list[Case]:
    return [
        Case(
            channel_id="1516383150660522156",
            channel_name="shortquestions",
            message=f"{prefix}_CTX1: Merke dir fuer diesen Live-E2E-Test das Kontextwort KONTEXT_{prefix}. Antworte exakt mit READY_{prefix}.",
            expect=(f"READY_{prefix}",),
        ),
        Case(
            channel_id="1516383150660522156",
            channel_name="shortquestions",
            message=f"{prefix}_CTX2: Welches Kontextwort habe ich dir gerade gegeben? Antworte exakt mit KONTEXT_{prefix}.",
            expect=(f"KONTEXT_{prefix}",),
        ),
        Case(
            channel_id="1516383147120398396",
            channel_name="infrastructure",
            message=f"{prefix}_INFRA: Welcher Kanal-Kontext gilt hier laut System? Antworte exakt mit Infrastructure.",
            expect=("Infrastructure",),
        ),
        Case(
            channel_id="1516383132448718878",
            channel_name="helmi",
            message=f"{prefix}_HELMI: Welcher Projektname steht im Kanal-Kontext? Antworte exakt mit Helmi.",
            expect=("Helmi",),
        ),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", default=f"E2E{int(time.time())}")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    token = load_env(ENV_PATH).get("DISCORD_BOT_TOKEN") or os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        raise SystemExit(f"DISCORD_BOT_TOKEN missing in env or {ENV_PATH}")

    results = []
    for case in build_cases(args.prefix):
        print(f"case_start channel={case.channel_name} marker={case.message.split(':', 1)[0]}", flush=True)
        result = run_case(case, token)
        results.append(result)
        print(
            f"case_result channel={result['channel']} pass={result['pass']} "
            f"reply_id={result['reply'].get('id')} preview={result['reply'].get('preview')!r}",
            flush=True,
        )

    summary = {"prefix": args.prefix, "pass": all(item["pass"] for item in results), "results": results}
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
