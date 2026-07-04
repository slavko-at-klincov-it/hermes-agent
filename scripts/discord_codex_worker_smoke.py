#!/usr/bin/env python3
"""Run a real local Discord -> codex_orchestrator -> Codex Bridge worker smoke.

This does not use a Discord token or send live Discord messages. It creates the
same router/executor path a Discord event would use, then lets the real
codex_delegate call the local Codex Bridge and Codex CLI. It does not read auth
or env files; it relies on the already running bridge worker environment.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
HERMES_HOME = PROJECT_HOME / "runtime" / "hermes"
HERMES_AGENT_ROOT = HERMES_HOME / "hermes-agent"
DEFAULT_BRIDGE_URL = "http://127.0.0.1:8765"
DEFAULT_CHANNEL_ID = "1519265058272575649"

if str(HERMES_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(HERMES_AGENT_ROOT))

from gateway.codex_orchestrator import (  # noqa: E402
    ROUTE_DELEGATE_CODEX,
    execute_router_decision,
    route_discord_message,
)
from gateway.config import Platform  # noqa: E402
from gateway.session import SessionSource  # noqa: E402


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


def _select_workdir(config: dict[str, Any], channel_id: str, explicit: str = "") -> Path:
    if explicit:
        return Path(explicit).expanduser()
    router = _mapping(config.get("codex_orchestrator"))
    candidates: list[str] = []
    workdirs = _mapping(router.get("channel_workdirs"))
    pools = _mapping(router.get("channel_workdir_pools"))
    if workdirs.get(channel_id):
        candidates.append(str(workdirs[channel_id]))
    candidates.extend(str(item) for item in _list(pools.get(channel_id)) if str(item).strip())
    if not candidates:
        raise RuntimeError(f"No codex_orchestrator workdir mapping for channel {channel_id}")
    for raw in candidates:
        path = Path(raw).expanduser()
        if path.is_absolute() and path.is_dir() and _git_worktree(path) and not _git_dirty(path):
            return path
    raise RuntimeError(f"No clean Git worktree candidate for channel {channel_id}")


def _source(channel_id: str) -> SessionSource:
    return SessionSource(
        platform=Platform.DISCORD,
        chat_id=channel_id,
        chat_type="channel",
        user_id="worker-smoke-user",
        user_name="worker-smoke",
        guild_id="123456789012345678",
    )


def _smoke_config(config: dict[str, Any], *, channel_id: str, workdir: Path, timeout: int) -> dict[str, Any]:
    cfg = dict(config)
    router = dict(_mapping(cfg.get("codex_orchestrator")))
    router["enabled"] = True
    router["timeout"] = timeout
    router["channel_workdirs"] = {channel_id: str(workdir)}
    router["allow_dirty"] = False
    policy = dict(_mapping(router.get("model_policy")))
    policy.setdefault("default_model", "gpt-5.4-mini")
    policy.setdefault("light_model", policy.get("default_model") or "gpt-5.4-mini")
    policy.setdefault("default_reasoning_effort", "low")
    policy.setdefault("light_reasoning_effort", "low")
    policy.setdefault("verified_reasoning_efforts", ["low", "medium", "high", "xhigh"])
    policy.setdefault("sandbox", "workspace-write")
    policy.setdefault("approval_policy", "never")
    router["model_policy"] = policy
    cfg["codex_orchestrator"] = router
    cfg["qwen_codex_router"] = {"enabled": False, "legacy_only": True}
    return cfg


async def run_smoke(args: argparse.Namespace) -> dict[str, Any]:
    config = _load_yaml(args.hermes_home / "config.yaml")
    workdir = _select_workdir(config, args.channel_id, args.workdir or "")
    cfg = _smoke_config(config, channel_id=args.channel_id, workdir=workdir, timeout=args.timeout)

    os.environ["HERMES_CODEX_BRIDGE_URL"] = args.bridge_url
    os.environ["HERMES_CODEX_BRIDGE_REQUIRED"] = "1"
    os.environ["HERMES_CODEX_BRIDGE_TIMEOUT"] = str(max(args.timeout, 180))

    session_key = f"discord-codex-worker-smoke:{args.channel_id}"
    message = (
        "Bitte pruefe kurz den Discord-Codex-Orchestrator-Smoke im Repo. "
        "Aendere keine Dateien, fuehre keine destruktiven Aktionen aus, und "
        "gib den vom Gateway geforderten Abschlussmarker erst nach der kurzen Pruefung aus."
    )
    decision = route_discord_message(
        message,
        source=_source(args.channel_id),
        config=cfg,
        session_key=session_key,
    )
    if decision.route != ROUTE_DELEGATE_CODEX:
        return {
            "status": "FAIL",
            "reason": "router did not delegate to Codex",
            "decision": {
                "route": decision.route,
                "reason": decision.reason,
                "raw_route": decision.raw_route,
            },
        }
    result = await execute_router_decision(decision, session_key=session_key)
    delegate_payload = {}
    for tool in result.get("tools", []):
        if tool.get("name") == "codex_delegate":
            delegate_payload = tool.get("result") if isinstance(tool.get("result"), dict) else {}
    delegate_meta = _mapping(delegate_payload.get("codex_delegate"))
    marker_found = delegate_meta.get("expected_marker_found") is True
    return {
        "status": "PASS" if marker_found else "FAIL",
        "decision": {
            "route": decision.route,
            "reason": decision.reason,
            "workdir": decision.workdir,
            "expected_marker": decision.expected_marker,
            "worker_args": decision.worker_args,
        },
        "result": {
            "state": _mapping(result.get("orchestrator")).get("state"),
            "final_response": result.get("final_response"),
            "completed": result.get("completed"),
        },
        "codex_delegate": delegate_meta,
        "codex_bridge_gateway": _mapping(delegate_payload.get("codex_bridge_gateway")),
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "discord_token_required": False,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes-home", type=Path, default=HERMES_HOME)
    parser.add_argument("--channel-id", default=DEFAULT_CHANNEL_ID)
    parser.add_argument("--workdir", help="Optional clean absolute Git worktree; defaults to codex_orchestrator mapping")
    parser.add_argument("--bridge-url", default=DEFAULT_BRIDGE_URL)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    payload = asyncio.run(run_smoke(args))
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"status={payload['status']}")
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
