#!/usr/bin/env python3
"""No-secret Codex worker auth canary.

Runs the live preflight auth probe through the same worker lock used by the
Bridge and writes a small JSON status snapshot for operators. It does not read
or print auth files or env files.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
PREFLIGHT_SCRIPT = PROJECT_HOME / "scripts" / "discord_codex_live_preflight.py"
DEFAULT_STATUS_PATH = PROJECT_HOME / "runtime" / "state" / "hermes-codex-bridge" / "codex-auth-canary.json"
DEFAULT_LIVE_CHANNEL_ID = "1516381329984327763"
WATCH_CHECKS = {
    "codex.auth",
    "codex_bridge.health",
    "gateway.bridge_required",
    "gateway.bridge_url",
    "gateway.bridge_timeout",
    "ai.hermes.gateway.loaded_bridge_timeout",
    "overlay.tools/codex_bridge_gateway.py",
}


def _load_preflight_module():
    spec = importlib.util.spec_from_file_location("discord_codex_live_preflight", PREFLIGHT_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def build_status_payload(report: Any, *, checked_at: str) -> dict[str, Any]:
    report_dict = report.as_dict()
    checks = {
        str(check.get("name")): {
            "status": str(check.get("status")),
            "message": str(check.get("message")),
        }
        for check in report_dict.get("checks", [])
        if str(check.get("name")) in WATCH_CHECKS
    }
    return {
        "checked_at": checked_at,
        "status": report_dict.get("status"),
        "checks": checks,
        "next_actions": report_dict.get("next_actions", []),
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "auth_file_contents_printed": False,
        },
    }


def write_status(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def run_canary(*, channel_id: str | None, status_path: Path, skip_auth_probe: bool = False) -> dict[str, Any]:
    preflight = _load_preflight_module()
    report = preflight.evaluate(
        hermes_home=preflight.DEFAULT_HERMES_HOME,
        gateway_launch_agent=preflight.DEFAULT_GATEWAY_LAUNCH_AGENT,
        bridge_launch_agent=preflight.DEFAULT_BRIDGE_LAUNCH_AGENT,
        channel_id=channel_id,
        check_bridge_health=True,
        codex_auth_probe=not skip_auth_probe,
        require_discord_token=False,
    )
    payload = build_status_payload(report, checked_at=_now())
    write_status(status_path, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel-id", default=DEFAULT_LIVE_CHANNEL_ID)
    parser.add_argument("--status-path", type=Path, default=DEFAULT_STATUS_PATH)
    parser.add_argument("--skip-auth-probe", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    payload = run_canary(
        channel_id=args.channel_id,
        status_path=args.status_path,
        skip_auth_probe=args.skip_auth_probe,
    )
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"status={payload['status']} status_path={args.status_path}")
        for name, check in payload["checks"].items():
            print(f"{check['status']} {name}: {check['message']}")
        if payload["next_actions"]:
            print("next_actions:")
            for action in payload["next_actions"]:
                print(f"- {action}")
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
