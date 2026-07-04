#!/usr/bin/env python3
"""Live single-gateway Discord -> Codex smoke for V1.

This smoke proves the V1 public surface: one real Hermes Gateway Discord bot,
internal `/agent` aliases/profiles, Codex Bridge delegation, Workbench artifact
generation, and a real Discord reply. It does not use or require visible
specialist sidecar bots.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

try:
    from . import discord_codex_conversation_smoke as conversation
    from . import operator_workbench_validate as workbench_validate
except ImportError:  # CLI execution via python scripts/<tool>.py
    import discord_codex_conversation_smoke as conversation  # type: ignore
    import operator_workbench_validate as workbench_validate  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_CHANNEL_ID = "1519265058272575649"
DEFAULT_GUILD_ID = "1516381327212019722"
DEFAULT_GATEWAY_LOG = PROJECT_HOME / "runtime" / "hermes" / "logs" / "gateway.log"
DEFAULT_ENV_PATH = PROJECT_HOME / "runtime" / "hermes" / ".env"
DEFAULT_BOT_ID = conversation.DEFAULT_BOT_ID
RUN_ID_RE = re.compile(r"^[A-Z0-9_:-]{8,80}$")
DEFAULT_MESSAGE = (
    "agent marketing-team {run_id}: Erstelle einen kurzen ops-report in der Workbench "
    "zum Gateway-Bot-V1 Smoke. Halte alles draft-only."
)


class Report:
    def __init__(self) -> None:
        self.status = "PASS"
        self.checks: list[dict[str, str]] = []
        self.next_actions: list[str] = []

    def add(self, status: str, name: str, message: str) -> None:
        rank = {"PASS": 0, "INFO": 0, "BLOCKED": 1, "REVISE": 2}
        if rank[status] > rank[self.status]:
            self.status = status
        self.checks.append({"status": status, "name": name, "message": message})

    def action(self, message: str) -> None:
        if message not in self.next_actions:
            self.next_actions.append(message)


def _run_id() -> str:
    return "SGBV1_" + time.strftime("%Y%m%dT%H%M%S", time.gmtime())


def _render_message(template: str, run_id: str) -> str:
    message = str(template or DEFAULT_MESSAGE).replace("{run_id}", run_id).strip()
    if run_id not in message:
        message = f"{message} Run-ID: {run_id}".strip()
    return message


def _extract_line(segment: str, pattern: str) -> str:
    for line in segment.splitlines():
        if pattern in line:
            return line[-1000:]
    return ""


def _parse_workdir(line: str) -> str:
    match = re.search(r"workdir=([^ ]+)", line)
    return match.group(1) if match else ""


def _pass(status: str) -> bool:
    return str(status or "").upper() == "PASS"


def _text_fingerprint(text: str) -> dict[str, Any]:
    value = text or ""
    return {
        "sha256": hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest(),
        "length": len(value),
        "redacted": True,
    }


def _safe_expected_prefixes(prefixes: list[str] | tuple[str, ...]) -> list[str]:
    safe: list[str] = []
    for raw in prefixes:
        value = str(raw or "").strip()
        if value.startswith("/"):
            continue
        prefix = value.strip("/")
        if not prefix or prefix.startswith("../") or "/../" in f"/{prefix}/":
            continue
        if prefix not in safe:
            safe.append(prefix)
    return safe


def _artifact_snapshot(workbench: Path, prefixes: list[str] | tuple[str, ...]) -> dict[str, tuple[int, int]]:
    snapshot: dict[str, tuple[int, int]] = {}
    root = workbench.expanduser().resolve(strict=False)
    for prefix in _safe_expected_prefixes(prefixes):
        folder = (root / prefix).resolve(strict=False)
        try:
            folder.relative_to(root)
        except ValueError:
            continue
        if not folder.exists():
            continue
        for path in folder.rglob("*.md"):
            if not path.is_file():
                continue
            try:
                stat_result = path.stat()
                relative = str(path.resolve(strict=False).relative_to(root))
            except (OSError, ValueError):
                continue
            snapshot[relative] = (stat_result.st_mtime_ns, stat_result.st_size)
    return snapshot


def _changed_artifacts(
    workbench: Path,
    prefixes: list[str] | tuple[str, ...],
    before: dict[str, tuple[int, int]],
) -> list[str]:
    after = _artifact_snapshot(workbench, prefixes)
    changed = [
        relative
        for relative, current in after.items()
        if before.get(relative) != current
    ]
    changed.sort()
    return changed


def _prefix_has_changed_artifact(prefix: str, changed: list[str]) -> bool:
    normalized = str(prefix or "").strip().strip("/")
    return any(path == normalized or path.startswith(f"{normalized}/") for path in changed)


def run_smoke(
    *,
    guild_id: str,
    channel_id: str,
    bot_id: str,
    sender: str,
    env_path: Path,
    gateway_log: Path,
    workbench: Path,
    timeout: float,
    ui_delay: float,
    run_id: str,
    message_template: str = DEFAULT_MESSAGE,
    expected_reply_parts: tuple[str, ...] = (),
    expected_artifact_prefixes: tuple[str, ...] = (),
) -> dict[str, Any]:
    report = Report()
    if not RUN_ID_RE.fullmatch(run_id):
        report.add("REVISE", "run_id.shape", "Run id is malformed")
        return _payload(report, env_file_read=False, data={"run_id": run_id})
    message = _render_message(message_template, run_id)
    if len(message) > 1800:
        report.add("REVISE", "message.length", "Smoke message is too long for safe UI paste")
        return _payload(
            report,
            env_file_read=False,
            data={"run_id": run_id, "message_fingerprint": _text_fingerprint(message)},
        )

    env_values = conversation.load_env(env_path)
    token = os.environ.get("DISCORD_BOT_TOKEN") or env_values.get("DISCORD_BOT_TOKEN")
    env_file_read = bool(env_values) and not os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        report.add("BLOCKED", "discord.token", "DISCORD_BOT_TOKEN is missing; cannot observe live Discord replies")
        report.action(f"Set DISCORD_BOT_TOKEN or add it to {env_path}, then rerun this command.")
        return _payload(report, env_file_read=env_file_read, data={"run_id": run_id})

    expected_prefixes = tuple(_safe_expected_prefixes(expected_artifact_prefixes))
    artifact_before = _artifact_snapshot(workbench, expected_prefixes) if expected_prefixes else {}
    before_id = conversation.latest_message_id(channel_id, token)
    log_offset = gateway_log.stat().st_size if gateway_log.exists() else 0
    conversation.send_via_user_ui(sender, guild_id, channel_id, message, ui_delay=ui_delay)
    user_id = conversation.wait_for_user_message(
        channel_id,
        token,
        after_id=before_id,
        content=message,
        bot_id=bot_id,
        timeout=timeout,
    )
    report.add("PASS", "discord.user_message", "Real operator message was observed through Discord API")
    reply = conversation.wait_for_bot_reply(
        channel_id,
        token,
        after_id=user_id,
        expected=expected_reply_parts,
        bot_id=bot_id,
        timeout=timeout,
    )
    expected_reply_check_enabled = bool(expected_reply_parts)
    reply_observed = bool(reply.get("id"))
    if reply.get("matched") or (reply_observed and not expected_reply_check_enabled):
        report.add("PASS", "discord.gateway_bot_reply", "Real Hermes Gateway bot reply was observed in Discord")
    elif reply_observed:
        report.add("REVISE", "discord.gateway_bot_reply", "Hermes Gateway bot reply was observed but did not match the expected text shape")
    else:
        report.add("REVISE", "discord.gateway_bot_reply", "Hermes Gateway bot reply was not observed in Discord")

    segment = conversation.read_log_segment(gateway_log, log_offset) if gateway_log.exists() else ""
    route_line = _extract_line(segment, "codex_orchestrator route=delegate_codex")
    delegate_line = _extract_line(segment, "codex_orchestrator delegate_result")
    artifact_line = _extract_line(segment, "codex_orchestrator artifact_registry_recorded")
    direct_count = segment.count("codex_orchestrator route=direct_response")
    delegate_count = segment.count("codex_orchestrator route=delegate_codex")
    if route_line and "reason=discord_agent_fallback" in route_line:
        report.add("PASS", "gateway.route", "Gateway routed the `/agent` alias to delegate_codex with discord_agent_fallback")
    else:
        report.add("REVISE", "gateway.route", "Gateway log did not prove delegate_codex/discord_agent_fallback")
    if "expected_marker_found=True" in delegate_line and "start_error=False" in delegate_line:
        report.add("PASS", "codex_bridge.delegate", "Codex Bridge delegate result contains expected marker and no start error")
    else:
        report.add("REVISE", "codex_bridge.delegate", "Codex Bridge delegate result did not prove expected marker/no start error")
    if artifact_line:
        report.add("PASS", "artifact_registry", "Gateway recorded Workbench artifact registry output")
    else:
        report.add("REVISE", "artifact_registry", "Gateway artifact registry output was not observed")

    workbench_payload = workbench_validate.validate_workbench(workbench).as_dict()
    if _pass(workbench_payload.get("status")):
        report.add("PASS", "workbench.validation", "Workbench validates after the live roundtrip")
    else:
        report.add("REVISE", "workbench.validation", "Workbench validation did not pass after the live roundtrip")
    changed_artifacts = _changed_artifacts(workbench, expected_prefixes, artifact_before) if expected_prefixes else []
    for prefix in expected_prefixes:
        if _prefix_has_changed_artifact(prefix, changed_artifacts):
            report.add("PASS", f"workbench.changed.{prefix}", f"Changed artifact observed under {prefix}")
        else:
            report.add("REVISE", f"workbench.changed.{prefix}", f"No changed artifact observed under {prefix}")

    data = {
        "run_id": run_id,
        "message_fingerprint": _text_fingerprint(message),
        "sender": sender,
        "guild_id": guild_id,
        "channel_id": channel_id,
        "gateway_bot_user_id": bot_id,
        "user_message_id": user_id,
        "bot_reply_id": reply.get("id"),
        "bot_reply_observed": reply_observed,
        "bot_reply_matched_expected_text": bool(reply.get("matched")),
        "bot_reply_expected_text_check_enabled": expected_reply_check_enabled,
        "bot_reply_fingerprint": _text_fingerprint(str(reply.get("preview") or "")) if reply.get("preview") else None,
        "gateway_log": {
            "direct_response_count": direct_count,
            "delegate_codex_count": delegate_count,
            "contains_qwen": "qwen" in segment.lower(),
            "route_line_seen": bool(route_line),
            "delegate_result_line_seen": bool(delegate_line),
            "artifact_registry_line_seen": bool(artifact_line),
        },
        "route": "delegate_codex" if route_line else "",
        "routing_reason": "discord_agent_fallback" if "reason=discord_agent_fallback" in route_line else "",
        "expected_marker_found": "expected_marker_found=True" in delegate_line,
        "start_error": "start_error=True" in delegate_line,
        "workdir": _parse_workdir(route_line),
        "workbench_validation_status": workbench_payload.get("status"),
        "workbench_artifact_count": (workbench_payload.get("data") or {}).get("artifact_count")
        if isinstance(workbench_payload.get("data"), dict)
        else None,
        "expected_artifact_prefixes": list(expected_prefixes),
        "changed_artifacts": changed_artifacts[:80],
        "internal_profiles_only": True,
        "visible_sidecar_required": False,
        "single_gateway_bot_v1": True,
    }
    if data["gateway_log"]["contains_qwen"]:
        report.add("REVISE", "gateway.provider", "Gateway log segment contains qwen")
    else:
        report.add("PASS", "gateway.provider", "Gateway log segment does not contain qwen")
    return _payload(report, env_file_read=env_file_read, data=data)


def _payload(report: Report, *, env_file_read: bool, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": report.status,
        "checks": report.checks,
        "data": data,
        "next_actions": report.next_actions,
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": env_file_read,
            "env_file_contents_printed": False,
            "token_printed": False,
            "discord_token_printed": False,
            "cookies_read": False,
            "keychain_read": False,
            "browser_session_data_read": False,
            "live_discord_smoke_sent": True,
            "live_discord_smoke_observed": bool(data.get("user_message_id")),
            "live_mutation_attempted": False,
            "external_mutation_attempted": False,
        },
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guild-id", default=DEFAULT_GUILD_ID)
    parser.add_argument("--channel-id", default=DEFAULT_CHANNEL_ID)
    parser.add_argument("--bot-id", default=DEFAULT_BOT_ID)
    parser.add_argument("--sender", choices=("safari", "discord-app"), default="safari")
    parser.add_argument("--env-path", type=Path, default=DEFAULT_ENV_PATH)
    parser.add_argument("--gateway-log", type=Path, default=DEFAULT_GATEWAY_LOG)
    parser.add_argument("--workbench", type=Path, default=DEFAULT_WORKBENCH)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--ui-delay", type=float, default=1.0)
    parser.add_argument("--run-id", default="")
    parser.add_argument("--message", default=DEFAULT_MESSAGE)
    parser.add_argument("--expected-reply-part", action="append", default=[])
    parser.add_argument("--expected-artifact-prefix", action="append", default=[])
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = run_smoke(
        guild_id=str(args.guild_id),
        channel_id=str(args.channel_id),
        bot_id=str(args.bot_id),
        sender=str(args.sender),
        env_path=args.env_path,
        gateway_log=args.gateway_log,
        workbench=args.workbench,
        timeout=float(args.timeout),
        ui_delay=float(args.ui_delay),
        run_id=str(args.run_id or _run_id()),
        message_template=str(args.message),
        expected_reply_parts=tuple(args.expected_reply_part or []),
        expected_artifact_prefixes=tuple(args.expected_artifact_prefix or []),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        for check in payload["checks"]:
            print(f"{check['status']} {check['name']}: {check['message']}")
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
