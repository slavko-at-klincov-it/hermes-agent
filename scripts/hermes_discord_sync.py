#!/usr/bin/env python3
"""Create Hermes Discord channels and remap local Hermes config IDs."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


API_BASE = "https://discord.com/api/v10"
PROJECT_HOME = Path(os.getenv("HERMES_AGENT_PROJECT_HOME", "/Users/slavkoklincov/Code/HermesAgent"))
HERMES_HOME = Path(os.getenv("HERMES_HOME", str(PROJECT_HOME / "runtime/hermes")))
ENV_PATH = Path(os.getenv("HERMES_ENV_PATH", str(HERMES_HOME / ".env")))
CONFIG_PATH = Path(os.getenv("HERMES_CONFIG_PATH", str(HERMES_HOME / "config.yaml")))
STATE_DIR = Path(os.getenv("HERMES_AGENT_STATE_DIR", str(PROJECT_HOME / "runtime/state/hermes-codex-bridge")))
BACKUP_DIR = STATE_DIR / "backups"
EVIDENCE_DIR = STATE_DIR / "discord"

GUILD_ID = "1516381327212019722"
GUILD_NAME = "Hermes_Agent"

CHANNELS: list[tuple[str, str]] = [
    ("1495905329278353448", "helmi"),
    ("1495905356268699678", "geofrey"),
    ("1495905379664531556", "meusai"),
    ("1495905420219256892", "anomyze"),
    ("1495906808810967282", "infrastructure"),
    ("1495906961491890207", "shortquestions"),
    ("1496052198587498518", "lokalo"),
    ("1496052211015225414", "ane-training"),
    ("1496052217013211207", "ane-training-iphone"),
    ("1496052222549688391", "ane-personalai"),
    ("1496052228262199447", "m4-re"),
    ("1496052233710866443", "fiber-inference"),
    ("1496052247157673995", "recherche-tool"),
    ("1496052253574828117", "decision-guard"),
    ("1496052260193439848", "claude-thinking-tokens"),
    ("1496052266367717520", "laei-localaieventlog"),
    ("1496052277859975258", "websites"),
    ("1496052283878674493", "linkedin"),
    ("1496052290249822409", "youtube"),
    ("1496052296612581386", "ttt"),
]


def load_env(path: Path = ENV_PATH) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def request(method: str, path: str, token: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        API_BASE + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bot {token}",
            "Content-Type": "application/json",
            "User-Agent": "HermesDiscordSync/1.0",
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


def require_ok(status: int, data: Any, action: str) -> Any:
    if 200 <= status < 300:
        return data
    raise RuntimeError(f"{action} failed: status={status} data={data}")


def list_channels(token: str) -> list[dict[str, Any]]:
    status, data = request("GET", f"/guilds/{GUILD_ID}/channels", token)
    return require_ok(status, data, "list channels")


def ensure_text_category(token: str, channels: list[dict[str, Any]]) -> str:
    for channel in channels:
        if channel.get("type") == 4 and channel.get("name") == "Textkanäle":
            return str(channel["id"])
    status, data = request(
        "POST",
        f"/guilds/{GUILD_ID}/channels",
        token,
        {"name": "Textkanäle", "type": 4},
    )
    created = require_ok(status, data, "create Textkanäle category")
    return str(created["id"])


def ensure_channels(token: str) -> dict[str, str]:
    channels = list_channels(token)
    parent_id = ensure_text_category(token, channels)
    channels = list_channels(token)
    existing_by_name = {
        str(channel.get("name")).lower(): channel
        for channel in channels
        if channel.get("type") == 0
    }

    mapping: dict[str, str] = {}
    created: list[dict[str, Any]] = []
    for position, (old_id, name) in enumerate(CHANNELS, start=1):
        existing = existing_by_name.get(name.lower())
        if existing:
            mapping[old_id] = str(existing["id"])
            continue
        status, data = request(
            "POST",
            f"/guilds/{GUILD_ID}/channels",
            token,
            {
                "name": name,
                "type": 0,
                "parent_id": parent_id,
                "position": position,
                "topic": f"Hermes/Codex channel for {name}",
            },
        )
        channel = require_ok(status, data, f"create #{name}")
        mapping[old_id] = str(channel["id"])
        created.append({"id": channel["id"], "name": channel.get("name")})
        existing_by_name[name.lower()] = channel
        time.sleep(0.4)

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence = {
        "guild": {"id": GUILD_ID, "name": GUILD_NAME},
        "created": created,
        "mapping": mapping,
        "channels": [{"old_id": old, "new_id": mapping[old], "name": name} for old, name in CHANNELS],
    }
    evidence_path = EVIDENCE_DIR / f"channel-sync-{time.strftime('%Y%m%d-%H%M%S')}.json"
    evidence_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False))
    return mapping


def replace_env_value(text: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    line = f"{key}={value}"
    if pattern.search(text):
        return pattern.sub(line, text)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + line + "\n"


def backup_file(path: Path, stamp: str) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"{path.name}.{stamp}.bak"
    shutil.copy2(path, target)
    return target


def apply_config_mapping(mapping: dict[str, str]) -> dict[str, Any]:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    config_backup = backup_file(CONFIG_PATH, stamp)
    env_backup = backup_file(ENV_PATH, stamp)

    config_text = CONFIG_PATH.read_text(errors="replace")
    for old_id, new_id in mapping.items():
        config_text = config_text.replace(old_id, new_id)
    CONFIG_PATH.write_text(config_text)

    name_to_new = {name: mapping[old] for old, name in CHANNELS}
    env_text = ENV_PATH.read_text(errors="replace")
    env_text = replace_env_value(env_text, "DISCORD_HOME_CHANNEL", name_to_new["infrastructure"])
    env_text = replace_env_value(env_text, "DISCORD_HOME_CHANNEL_NAME", "infrastructure")
    ENV_PATH.write_text(env_text)

    return {
        "config_backup": str(config_backup),
        "env_backup": str(env_backup),
        "home_channel": name_to_new["infrastructure"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-config", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    token = load_env().get("DISCORD_BOT_TOKEN") or os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        raise SystemExit("DISCORD_BOT_TOKEN missing")

    mapping = ensure_channels(token)
    result: dict[str, Any] = {
        "guild": {"id": GUILD_ID, "name": GUILD_NAME},
        "mapping": mapping,
        "channels": [{"old_id": old, "new_id": mapping[old], "name": name} for old, name in CHANNELS],
    }
    if args.apply_config:
        result["config"] = apply_config_mapping(mapping)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"guild: {GUILD_NAME} ({GUILD_ID})")
        for old_id, name in CHANNELS:
            print(f"{old_id} -> {mapping[old_id]} #{name}")
        if "config" in result:
            print(f"config_backup: {result['config']['config_backup']}")
            print(f"env_backup: {result['config']['env_backup']}")
            print(f"home_channel: {result['config']['home_channel']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
