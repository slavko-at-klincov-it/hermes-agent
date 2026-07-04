#!/usr/bin/env python3
"""Temporary Discord action smoke for the Discord Codex Orchestrator target.

The script does not read auth files or env files. It temporarily enables only
the scoped Discord toolsets plus reversible thread/category/channel actions,
restarts the Gateway, sends desktop Discord messages, observes Gateway logs,
cleans up created channels by ID, and restores the original config bytes before
exiting.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml

from qwen_codex_discord_worker_smoke import (
    AUTH_PATH_MARKERS,
    DEFAULT_CONFIG,
    DEFAULT_HERMES_HOME,
    DEFAULT_LAUNCH_AGENT,
    DEFAULT_LOG,
    FORBIDDEN_LOG_MARKERS,
    Report,
    _file_size,
    _load_yaml,
    _read_from_offset,
    _redact,
    infer_guild_id,
    send_via_discord_app,
)


CREATE_RE = re.compile(
    r"codex_orchestrator discord_action_result action=create_thread success=True thread_id=(\d+)"
)
ARCHIVE_RE = re.compile(
    r"codex_orchestrator discord_action_result action=archive_thread success=True thread_id=(\d+)"
)
CATEGORY_RE = re.compile(
    r"codex_orchestrator discord_action_result action=create_category success=True .*?(?:category_id|channel_id)=(\d+)"
)
TEXT_CHANNEL_RE = re.compile(
    r"codex_orchestrator discord_action_result action=create_text_channel success=True .*?channel_id=(\d+)"
)
DELETE_CHANNEL_RE = re.compile(
    r"codex_orchestrator discord_action_result action=delete_channel success=True .*?channel_id=(\d+)"
)
ACTION_NAMES = ("create_thread", "archive_thread", "create_category", "create_text_channel", "delete_channel")
ACTION_LOG_RE = re.compile(
    r"codex_orchestrator route=discord_action .*? action=(" + "|".join(ACTION_NAMES) + r")"
)


def _run_preflight(args: argparse.Namespace, *, allow_actions: bool) -> dict[str, Any]:
    cmd = [
        sys.executable,
        str(Path(__file__).with_name("discord_codex_live_preflight.py")),
        "--hermes-home",
        str(args.hermes_home),
        "--gateway-launch-agent",
        str(args.launch_agent),
        "--channel-id",
        str(args.channel_id),
        "--json",
    ]
    if allow_actions:
        cmd.extend(["--allow-discord-actions", ",".join(ACTION_NAMES)])
    if args.skip_codex_auth_probe:
        cmd.append("--skip-codex-auth-probe")
    proc = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        payload = {
            "status": "REVISE",
            "error": _redact((proc.stderr or proc.stdout or "preflight failed")[:500]),
        }
    payload["returncode"] = proc.returncode
    return payload


def _patch_config_for_actions(path: Path) -> bytes:
    original = path.read_bytes()
    config = yaml.safe_load(original.decode("utf-8")) or {}
    if not isinstance(config, dict):
        raise RuntimeError(f"{path} must contain a YAML mapping")
    platform_toolsets = config.setdefault("platform_toolsets", {})
    if not isinstance(platform_toolsets, dict):
        raise RuntimeError("platform_toolsets must be a mapping")
    platform_toolsets["discord"] = ["discord", "discord_admin"]
    discord = config.setdefault("discord", {})
    if not isinstance(discord, dict):
        raise RuntimeError("discord config must be a mapping")
    discord["server_actions"] = list(ACTION_NAMES)
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return original


def _restore_config(path: Path, original: bytes) -> None:
    path.write_bytes(original)


def _restart_gateway(args: argparse.Namespace, report: Report, label: str) -> bool:
    if args.restart_command:
        cmd = args.restart_command.split()
    else:
        cmd = ["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/ai.hermes.gateway"]
    proc = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        text=True,
        timeout=args.restart_timeout,
    )
    if proc.returncode != 0:
        report.add("REVISE", label, _redact((proc.stderr or proc.stdout or "restart failed")[:500]))
        return False
    report.add("PASS", label, "Gateway restart command completed")
    time.sleep(args.restart_wait)
    return True


def _log_segment_has_forbidden(segment: str) -> tuple[list[str], list[str]]:
    lowered = segment.lower()
    forbidden = sorted(item for item in FORBIDDEN_LOG_MARKERS if item in lowered)
    auth_paths = sorted(item for item in AUTH_PATH_MARKERS if item.lower() in lowered)
    return forbidden, auth_paths


def _wait_for(pattern: re.Pattern[str], log_path: Path, offset: int, timeout: float) -> re.Match[str] | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        match = pattern.search(_read_from_offset(log_path, offset))
        if match:
            return match
        time.sleep(1.5)
    return pattern.search(_read_from_offset(log_path, offset))


def _wait_for_delete_channel_id(log_path: Path, offset: int, channel_id: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        segment = _read_from_offset(log_path, offset)
        if any(match.group(1) == channel_id for match in DELETE_CHANNEL_RE.finditer(segment)):
            return True
        time.sleep(1.5)
    segment = _read_from_offset(log_path, offset)
    return any(match.group(1) == channel_id for match in DELETE_CHANNEL_RE.finditer(segment))


def _discord_cleanup_request(method: str, path: str, token: str) -> tuple[int, str]:
    req = urllib.request.Request(
        f"https://discord.com/api/v10{path}",
        method=method,
        headers={
            "Authorization": f"Bot {token}",
            "Content-Type": "application/json",
            "User-Agent": "Hermes-Agent smoke cleanup",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return int(resp.status), body
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return int(exc.code), body


def _delete_channel_for_cleanup(token: str, channel_id: str) -> tuple[bool, str]:
    status, body = _discord_cleanup_request("DELETE", f"/channels/{channel_id}", token)
    if status in {200, 204, 404}:
        return True, f"delete returned HTTP {status}"
    return False, _redact(f"delete returned HTTP {status}: {body[:240]}")


def _channel_absent(token: str, channel_id: str) -> tuple[bool, str]:
    status, body = _discord_cleanup_request("GET", f"/channels/{channel_id}", token)
    if status == 404:
        return True, "GET returned HTTP 404"
    return False, _redact(f"GET returned HTTP {status}: {body[:240]}")


def _delete_channel_via_gateway(
    *,
    args: argparse.Namespace,
    guild_id: str,
    log_offset: int,
    run_id: str,
    channel_id: str,
    channel_name: str,
) -> bool:
    message = (
        f"{run_id}: Loesche den Discord Test-Kanal `{channel_name}` "
        f"mit Channel-ID {channel_id} fuer die Hermes Live-Abnahme Cleanup."
    )
    send_via_discord_app(guild_id, args.channel_id, message)
    return _wait_for_delete_channel_id(args.gateway_log, log_offset, channel_id, args.timeout)


def evaluate(args: argparse.Namespace) -> Report:
    report = Report()
    config_path = args.config
    config = _load_yaml(config_path)
    guild_id = str(args.guild_id or infer_guild_id(config, args.launch_agent)).strip()
    if not guild_id:
        report.add("BLOCKED", "discord.guild_id", "Desktop send requires --guild-id or config/LaunchAgent guild ID")
        return report

    cleanup_token = os.getenv("DISCORD_BOT_TOKEN", "").strip()

    baseline_preflight = _run_preflight(args, allow_actions=False)
    report.data["baseline_preflight_status"] = baseline_preflight.get("status")
    if baseline_preflight.get("status") == "PASS":
        report.add("PASS", "preflight.baseline", "Baseline Discord Codex preflight passed before temporary Discord action mode")
    else:
        report.add("REVISE", "preflight.baseline", f"Baseline preflight returned {baseline_preflight.get('status')}")
        return report

    original = _patch_config_for_actions(config_path)
    restored = False
    created_category_id = ""
    created_text_channel_id = ""
    category_name = ""
    text_channel_name = ""
    text_channel_deleted = False
    category_deleted = False
    log_offset = 0
    run_id = ""
    try:
        if not _restart_gateway(args, report, "gateway.restart_action_mode"):
            return report

        action_preflight = _run_preflight(args, allow_actions=True)
        report.data["action_preflight_status"] = action_preflight.get("status")
        if action_preflight.get("status") == "PASS":
            report.add("PASS", "preflight.action_mode", "Temporary Discord action preflight passed")
        else:
            report.add("REVISE", "preflight.action_mode", f"Temporary Discord action preflight returned {action_preflight.get('status')}")
            return report

        log_offset = _file_size(args.gateway_log)
        run_id = args.run_id or f"ACTION{int(time.time())}"
        thread_name = f"hermes-live-abnahme-test-{run_id.lower()}"
        create_message = (
            f"{run_id}: Erstelle einen Test-Thread `{thread_name}` fuer die "
            "Hermes Live-Abnahme."
        )
        send_via_discord_app(guild_id, args.channel_id, create_message)
        create_match = _wait_for(CREATE_RE, args.gateway_log, log_offset, args.timeout)
        if not create_match:
            report.add("REVISE", "discord.create_thread", "Gateway log did not show successful create_thread action")
            return report
        thread_id = create_match.group(1)
        report.data["thread_id"] = thread_id
        report.data["thread_name"] = thread_name
        report.add("PASS", "discord.create_thread", "Gateway created the reversible Discord test thread")

        archive_message = f"{run_id}: Archiviere den Test-Thread {thread_id}."
        send_via_discord_app(guild_id, args.channel_id, archive_message)
        archive_match = _wait_for(ARCHIVE_RE, args.gateway_log, log_offset, args.timeout)
        if archive_match and archive_match.group(1) == thread_id:
            report.add("PASS", "discord.archive_thread", "Gateway archived the Discord test thread")
        else:
            report.add("REVISE", "discord.archive_thread", "Gateway log did not show successful archive_thread action")

        category_name = f"hermes-live-abnahme-test-{run_id.lower()}-cat"
        category_message = (
            f"{run_id}: Erstelle eine Discord Test-Kategorie `{category_name}` "
            "fuer die Hermes Live-Abnahme."
        )
        send_via_discord_app(guild_id, args.channel_id, category_message)
        category_match = _wait_for(CATEGORY_RE, args.gateway_log, log_offset, args.timeout)
        if not category_match:
            report.add("REVISE", "discord.create_category", "Gateway log did not show successful create_category action")
            return report
        created_category_id = category_match.group(1)
        report.data["category_id"] = created_category_id
        report.data["category_name"] = category_name
        report.add("PASS", "discord.create_category", "Gateway created the reversible Discord test category")

        text_channel_name = f"hermes-live-abnahme-test-{run_id.lower()}-text"
        text_channel_message = (
            f"{run_id}: Erstelle einen Discord Test-Kanal `{text_channel_name}` "
            f"unter Kategorie {created_category_id} fuer die Hermes Live-Abnahme."
        )
        send_via_discord_app(guild_id, args.channel_id, text_channel_message)
        text_channel_match = _wait_for(TEXT_CHANNEL_RE, args.gateway_log, log_offset, args.timeout)
        if not text_channel_match:
            report.add("REVISE", "discord.create_text_channel", "Gateway log did not show successful create_text_channel action")
            return report
        created_text_channel_id = text_channel_match.group(1)
        report.data["text_channel_id"] = created_text_channel_id
        report.data["text_channel_name"] = text_channel_name
        report.add("PASS", "discord.create_text_channel", "Gateway created the reversible Discord test text channel")

        if _delete_channel_via_gateway(
            args=args,
            guild_id=guild_id,
            log_offset=log_offset,
            run_id=run_id,
            channel_id=created_text_channel_id,
            channel_name=text_channel_name,
        ):
            text_channel_deleted = True
            report.add("PASS", "discord.delete_text_channel", "Gateway deleted the Discord test text channel")
        else:
            report.add("REVISE", "discord.delete_text_channel", "Gateway log did not show successful delete_channel action for the text channel")

        if _delete_channel_via_gateway(
            args=args,
            guild_id=guild_id,
            log_offset=log_offset,
            run_id=run_id,
            channel_id=created_category_id,
            channel_name=category_name,
        ):
            category_deleted = True
            report.add("PASS", "discord.delete_category", "Gateway deleted the Discord test category")
        else:
            report.add("REVISE", "discord.delete_category", "Gateway log did not show successful delete_channel action for the category")

        segment = _read_from_offset(args.gateway_log, log_offset)
        report.data["gateway_log"] = {
            "bytes_read": len(segment.encode("utf-8", errors="replace")),
            "discord_action_count": len(ACTION_LOG_RE.findall(segment)),
            "delegate_codex_count": segment.count("codex_orchestrator route=delegate_codex"),
        }
        forbidden, auth_paths = _log_segment_has_forbidden(segment)
        if forbidden:
            report.add("REVISE", "gateway.provider_markers", "Gateway log segment contains forbidden provider/runtime marker(s)")
        else:
            report.add("PASS", "gateway.provider_markers", "Gateway log segment has no forbidden Codex main-provider markers")
        if auth_paths:
            report.add("REVISE", "gateway.auth_paths", "Gateway log segment references protected auth/env path marker(s)")
        else:
            report.add("PASS", "gateway.auth_paths", "Gateway log segment has no protected auth/env path markers")
        if report.data["gateway_log"]["delegate_codex_count"] == 0:
            report.add("PASS", "gateway.no_codex_delegate", "Discord action smoke did not route through codex_delegate")
        else:
            report.add("REVISE", "gateway.no_codex_delegate", "Discord action smoke unexpectedly routed through codex_delegate")
        return report
    finally:
        if created_text_channel_id and not text_channel_deleted and log_offset and run_id:
            try:
                text_channel_deleted = _delete_channel_via_gateway(
                    args=args,
                    guild_id=guild_id,
                    log_offset=log_offset,
                    run_id=run_id,
                    channel_id=created_text_channel_id,
                    channel_name=text_channel_name or "hermes-live-abnahme-test",
                )
                report.add(
                    "PASS" if text_channel_deleted else "REVISE",
                    "cleanup.text_channel.gateway",
                    "Gateway cleanup attempted for text channel",
                )
            except Exception as exc:
                report.add("REVISE", "cleanup.text_channel.gateway", _redact(str(exc))[:240])
        if created_category_id and not category_deleted and log_offset and run_id:
            try:
                category_deleted = _delete_channel_via_gateway(
                    args=args,
                    guild_id=guild_id,
                    log_offset=log_offset,
                    run_id=run_id,
                    channel_id=created_category_id,
                    channel_name=category_name or "hermes-live-abnahme-test",
                )
                report.add(
                    "PASS" if category_deleted else "REVISE",
                    "cleanup.category.gateway",
                    "Gateway cleanup attempted for category",
                )
            except Exception as exc:
                report.add("REVISE", "cleanup.category.gateway", _redact(str(exc))[:240])
        if cleanup_token and created_text_channel_id:
            ok, detail = _delete_channel_for_cleanup(cleanup_token, created_text_channel_id)
            report.add("PASS" if ok else "REVISE", "cleanup.text_channel.delete", detail)
            gone, gone_detail = _channel_absent(cleanup_token, created_text_channel_id)
            report.add("PASS" if gone else "REVISE", "cleanup.text_channel.absent", gone_detail)
        if cleanup_token and created_category_id:
            ok, detail = _delete_channel_for_cleanup(cleanup_token, created_category_id)
            report.add("PASS" if ok else "REVISE", "cleanup.category.delete", detail)
            gone, gone_detail = _channel_absent(cleanup_token, created_category_id)
            report.add("PASS" if gone else "REVISE", "cleanup.category.absent", gone_detail)
        _restore_config(config_path, original)
        restored = True
        if restored:
            report.add("PASS", "config.restore", "Original config.yaml bytes restored")
        if not args.skip_final_restart:
            _restart_gateway(args, report, "gateway.restart_restored_mode")
        final_preflight = _run_preflight(args, allow_actions=False)
        report.data["final_preflight_status"] = final_preflight.get("status")
        if final_preflight.get("status") == "PASS":
            report.add("PASS", "preflight.restored", "Strict Discord Codex preflight passed after restore")
        else:
            report.add("REVISE", "preflight.restored", f"Strict preflight after restore returned {final_preflight.get('status')}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel-id", required=True)
    parser.add_argument("--guild-id")
    parser.add_argument("--hermes-home", type=Path, default=DEFAULT_HERMES_HOME)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--launch-agent", type=Path, default=DEFAULT_LAUNCH_AGENT)
    parser.add_argument("--gateway-log", type=Path, default=DEFAULT_LOG)
    parser.add_argument("--restart-command")
    parser.add_argument("--restart-wait", type=float, default=10.0)
    parser.add_argument("--restart-timeout", type=float, default=120.0)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--run-id")
    parser.add_argument("--skip-final-restart", action="store_true")
    parser.add_argument("--skip-codex-auth-probe", action="store_true", help="Pass --skip-codex-auth-probe to all internal live preflight checks")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = evaluate(args)
    payload = report.as_dict(env_file_read=False)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"Discord Codex Action Smoke: {payload['status']}")
        for check in payload["checks"]:
            print(f"{check['status']}: {check['name']}: {check['message']}")
    return 0 if report.status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
