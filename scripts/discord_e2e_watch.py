#!/usr/bin/env python3
"""Watch a Discord channel for the Hermes E2E smoke response."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


API_BASE = "https://discord.com/api/v10"
PROJECT_HOME = Path(os.getenv("HERMES_AGENT_PROJECT_HOME", "/Users/slavkoklincov/Code/HermesAgent"))
HERMES_HOME = Path(os.getenv("HERMES_HOME", str(PROJECT_HOME / "runtime/hermes")))
ENV_PATH = Path(os.getenv("HERMES_ENV_PATH", str(HERMES_HOME / ".env")))
BOT_ID = "1495888555174526976"
DEFAULT_CHANNEL = "1516383150660522156"
DEFAULT_EXPECTED = "DISCORD_E2E_CODEX_OK"


def load_env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in ENV_PATH.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def request(path: str, token: str, params: dict[str, str] | None = None) -> tuple[int, Any]:
    url = API_BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bot {token}",
            "Content-Type": "application/json",
            "User-Agent": "HermesDiscordE2EWatch/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed: Any = json.loads(raw)
        except Exception:
            parsed = {"message": raw[:500]}
        return exc.code, parsed


def compact_message(message: dict[str, Any]) -> dict[str, Any]:
    author = message.get("author") or {}
    return {
        "id": message.get("id"),
        "author_id": author.get("id"),
        "author": author.get("username") or author.get("global_name"),
        "bot": author.get("bot"),
        "timestamp": message.get("timestamp"),
        "content": message.get("content"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default=DEFAULT_CHANNEL)
    parser.add_argument("--expected", default=DEFAULT_EXPECTED)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--jsonl", type=Path)
    args = parser.parse_args()

    token = load_env().get("DISCORD_BOT_TOKEN") or os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        raise SystemExit("DISCORD_BOT_TOKEN missing")

    seen: set[str] = set()
    started = time.monotonic()
    user_seen = False
    bot_seen = False
    events: list[dict[str, Any]] = []

    while time.monotonic() - started < args.timeout:
        status, data = request(f"/channels/{args.channel}/messages", token, {"limit": "20"})
        if status != 200 or not isinstance(data, list):
            print(json.dumps({"status": status, "error": data}, ensure_ascii=False), flush=True)
            time.sleep(5)
            continue
        for message in reversed(data):
            msg_id = str(message.get("id"))
            if msg_id in seen:
                continue
            seen.add(msg_id)
            compact = compact_message(message)
            content = compact.get("content") or ""
            if args.expected in content:
                events.append(compact)
                print(json.dumps({"event": "match", "message": compact}, ensure_ascii=False), flush=True)
                if compact.get("author_id") == BOT_ID or compact.get("bot"):
                    bot_seen = True
                else:
                    user_seen = True
            elif re.search(r"Hermes smoke|DISCORD_E2E", content, re.I):
                events.append(compact)
                print(json.dumps({"event": "related", "message": compact}, ensure_ascii=False), flush=True)

        if user_seen and bot_seen:
            result = {"ok": True, "events": events}
            if args.jsonl:
                args.jsonl.parent.mkdir(parents=True, exist_ok=True)
                args.jsonl.write_text(json.dumps(result, indent=2, ensure_ascii=False))
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        time.sleep(3)

    result = {"ok": False, "user_seen": user_seen, "bot_seen": bot_seen, "events": events}
    if args.jsonl:
        args.jsonl.parent.mkdir(parents=True, exist_ok=True)
        args.jsonl.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
