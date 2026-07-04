#!/usr/bin/env python3
"""Synthetic connector/performance pilot drill for the marketing team.

This drill rehearses the connector side of the complete marketing-team claim
without touching real social, CRM, ads, newsletter, analytics, or support
systems. It creates temporary no-secret connector metadata, a redacted
performance snapshot, a localhost-only live preflight plan, and a private dummy
env file. It then executes the existing public CLI gates as subprocesses.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

try:
    import operator_marketing_connector_live_preflight as live_preflight
    import operator_marketing_connector_readiness as connector_readiness
except ModuleNotFoundError:  # imported as scripts.operator_marketing_connector_pilot_drill in tests
    from scripts import operator_marketing_connector_live_preflight as live_preflight  # type: ignore
    from scripts import operator_marketing_connector_readiness as connector_readiness  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
SNAPSHOT_DATE = "2026-06-26"
COMPLETE_TEAM_BLOCKED_GATES = [
    "real_connector_contracts",
    "real_redacted_performance_snapshot",
    "read_only_connector_target_endpoints",
    "read_only_connector_target_tokens",
    "visible_agent_sidecars",
    "non_simulated_codex_gateway_smoke",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]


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

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [check.__dict__ for check in self.checks],
            "next_actions": self.next_actions,
            "data": self.data,
            "claim_boundary": _claim_boundary(self.status),
            "secret_policy": {
                "auth_files_read": False,
                "real_env_files_read": False,
                "synthetic_env_file_read": bool(self.data.get("synthetic_env_file_read")),
                "raw_customer_files_read": False,
                "token_printed": False,
                "response_body_printed": False,
                "external_http_called": False,
                "localhost_http_called": bool(self.data.get("localhost_http_called")),
                "live_mutation_attempted": False,
            },
        }


def _claim_boundary(status: str) -> dict[str, Any]:
    safe_claim = (
        "Synthetic connector pilot drill passed with localhost read-only checks and dummy env values; "
        "no live external connector feedback loop or complete marketing team is proven."
        if status == "PASS"
        else "No safe synthetic connector-pilot claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim live connector feedback or a complete marketing team from synthetic localhost checks and dummy env values.",
        "execution_scope": "synthetic_connector_feedback_pilot_drill",
        "status_pass_meaning": (
            "PASS means the connector-readiness and live-preflight command shapes worked against temporary metadata, "
            "a redacted synthetic snapshot, localhost read-only HTTP, and dummy env values. It does not prove real connector "
            "contracts, external read-only endpoints, target credentials, visible-agent sidecars, non-simulated Codex/Gateway "
            "execution, signed target evidence, final acceptance, or operator approval."
        ),
        "blocked_gates": COMPLETE_TEAM_BLOCKED_GATES,
    }


class _HealthHandler(BaseHTTPRequestHandler):
    def do_HEAD(self) -> None:  # noqa: N802
        self.send_response(204)
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        self.send_response(204)
        self.end_headers()

    def log_message(self, _format: str, *_args: Any) -> None:
        return


class LocalReadOnlyServer:
    def __init__(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _HealthHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url_base(self) -> str:
        host, port = self.server.server_address
        return f"http://{host}:{port}"

    def __enter__(self) -> "LocalReadOnlyServer":
        self.thread.start()
        return self

    def __exit__(self, _exc_type: object, _exc: object, _tb: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def _configured_connector_contract() -> dict[str, Any]:
    payload = connector_readiness.connector_template_payload()
    for connector_id, item in payload["connectors"].items():
        item["status"] = "configured"
        item["mode"] = "read_only"
        item["human_approval_required"] = True
        item["token_env"] = f"HERMES_MARKETING_{connector_id.upper().replace('-', '_')}_READ_TOKEN"
    return payload


def _redacted_performance_snapshot() -> dict[str, Any]:
    payload = connector_readiness.performance_snapshot_template_payload()
    payload["sample"] = False
    payload["snapshot_date"] = SNAPSHOT_DATE
    payload["source"] = "synthetic_redacted_read_only_export"
    for index, item in enumerate(payload["channels"], start=1):
        channel = str(item["channel"])
        item["window"] = "2026-W26"
        item["metrics"] = {
            "impressions": 1000 + index,
            "engagements": 100 + index,
            "clicks": 20 + index,
            "leads": index,
        }
        item["top_assets"] = [f"redacted-{channel}-asset-a", f"redacted-{channel}-asset-b"]
        item["decisions"] = [f"Use the redacted {channel} signal for the next draft iteration."]
        item["followups"] = [f"Assign one {channel} improvement task to the owning specialist."]
    return payload


def _live_preflight_plan(url_base: str) -> dict[str, Any]:
    payload = live_preflight.connector_live_preflight_template_payload()
    for connector_id, item in payload["connectors"].items():
        item["status"] = "configured"
        item["mode"] = "read_only"
        item["human_approval_required"] = True
        item["auth_type"] = "bearer"
        item["read_checks"] = [
            {
                "name": "synthetic_local_identity",
                "method": "HEAD",
                "url": f"{url_base}/{connector_id}/identity",
                "expected_status": [204],
            }
        ]
    return payload


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _write_dummy_env(path: Path, plan: dict[str, Any]) -> tuple[Path, list[str]]:
    dummy_values: list[str] = []
    lines = ["# Synthetic connector read tokens for localhost-only drill."]
    connectors = plan.get("connectors") if isinstance(plan.get("connectors"), dict) else {}
    for index, (connector_id, item) in enumerate(connectors.items(), start=1):
        if not isinstance(item, dict):
            continue
        token_env = str(item.get("token_env") or "")
        value = f"synthetic-connector-token-{connector_id}-{index}"
        lines.append(f"{token_env}={value}")
        dummy_values.append(value)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return path, dummy_values


def _run_json(cmd: list[str], *, timeout: float = 120.0) -> dict[str, Any]:
    completed = subprocess.run(
        cmd,
        cwd=PROJECT_HOME,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    try:
        payload: Any = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        payload = {}
    return {
        "cmd": cmd,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "payload": payload if isinstance(payload, dict) else {},
    }


def _command_shape(cmd: list[str]) -> list[str]:
    return [Path(cmd[0]).name, *cmd[1:]]


def _child_summary(result: dict[str, Any]) -> dict[str, Any]:
    payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    return {
        "returncode": result.get("returncode"),
        "status": payload.get("status"),
        "check_count": len(checks),
        "failed_checks": [
            {
                "name": check.get("name"),
                "status": check.get("status"),
                "message": check.get("message"),
            }
            for check in checks
            if isinstance(check, dict) and check.get("status") not in {"PASS", "INFO"}
        ][:8],
        "secret_policy": payload.get("secret_policy") if isinstance(payload.get("secret_policy"), dict) else {},
    }


def _has_check(payload: dict[str, Any], name: str, status: str) -> bool:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    return any(isinstance(check, dict) and check.get("name") == name and check.get("status") == status for check in checks)


def _assert_expected_blocked_with_pass(
    report: Report,
    name: str,
    result: dict[str, Any],
    *,
    required_pass_check: str,
    message: str,
) -> None:
    payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
    if result.get("returncode") == 2 and payload.get("status") == "BLOCKED" and _has_check(payload, required_pass_check, "PASS"):
        report.add("PASS", name, message)
    else:
        report.add("REVISE", name, f"{message} failed: rc={result.get('returncode')} status={payload.get('status')}")


def _assert_pass(report: Report, name: str, result: dict[str, Any], message: str) -> None:
    payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
    if result.get("returncode") == 0 and payload.get("status") == "PASS":
        report.add("PASS", name, message)
    else:
        report.add("REVISE", name, f"{message} failed: rc={result.get('returncode')} status={payload.get('status')}")


def build_connector_pilot_drill(*, keep_temp: bool = False) -> dict[str, Any]:
    report = Report()
    temp_root = Path(tempfile.mkdtemp(prefix="hermes-marketing-connector-pilot-"))
    cleanup = not keep_temp
    try:
        with LocalReadOnlyServer() as server:
            connector_config = _write_json(temp_root / "marketing-connectors.json", _configured_connector_contract())
            performance_snapshot = _write_json(temp_root / "marketing-performance-snapshot.json", _redacted_performance_snapshot())
            live_plan_payload = _live_preflight_plan(server.url_base)
            live_plan = _write_json(temp_root / "marketing-live-preflight.json", live_plan_payload)
            env_file, dummy_values = _write_dummy_env(temp_root / "marketing-connectors.env", live_plan_payload)

            readiness_result = _run_json([
                sys.executable,
                "scripts/operator_marketing_connector_readiness.py",
                "--connector-config",
                str(connector_config),
                "--performance-snapshot",
                str(performance_snapshot),
                "--json",
            ])
            disabled_live_result = _run_json([
                sys.executable,
                "scripts/operator_marketing_connector_live_preflight.py",
                "--preflight-plan",
                str(live_plan),
                "--allow-localhost",
                "--json",
            ])
            enabled_live_result = _run_json([
                sys.executable,
                "scripts/operator_marketing_connector_live_preflight.py",
                "--preflight-plan",
                str(live_plan),
                "--env-file",
                str(env_file),
                "--expected-env-file",
                str(env_file),
                "--enable-live",
                "--allow-localhost",
                "--timeout",
                "3",
                "--json",
            ])

            child_results = {
                "connector_readiness": readiness_result,
                "live_preflight_disabled": disabled_live_result,
                "live_preflight_enabled_localhost": enabled_live_result,
            }
            combined_output = "\n".join(
                str(result.get("stdout") or "") + "\n" + str(result.get("stderr") or "")
                for result in child_results.values()
            )
            leaked = [value for value in dummy_values if value in combined_output]

            _assert_expected_blocked_with_pass(
                report,
                "connector_pilot.local_feedback_contract",
                readiness_result,
                required_pass_check="local_feedback.contract",
                message="Connector metadata and redacted performance feedback pass the local feedback contract while live gates stay blocked",
            )
            _assert_expected_blocked_with_pass(
                report,
                "connector_pilot.live_preflight_disabled",
                disabled_live_result,
                required_pass_check="live_preflight.read_checks",
                message="Live preflight validates read checks but blocks until explicit --enable-live",
            )
            disabled_policy = (
                disabled_live_result.get("payload", {}).get("secret_policy", {})
                if isinstance(disabled_live_result.get("payload"), dict)
                else {}
            )
            if disabled_policy.get("env_files_read") is False and disabled_policy.get("read_only_http_attempted") is False:
                report.add("PASS", "connector_pilot.disabled_no_io", "Disabled live preflight reads no env file and attempts no HTTP")
            else:
                report.add("REVISE", "connector_pilot.disabled_no_io", "Disabled live preflight attempted env or HTTP IO")
            _assert_pass(
                report,
                "connector_pilot.live_preflight_enabled_localhost",
                enabled_live_result,
                "Explicit enabled preflight passes against a localhost read-only target with the private dummy env file",
            )
            enabled_policy = (
                enabled_live_result.get("payload", {}).get("secret_policy", {})
                if isinstance(enabled_live_result.get("payload"), dict)
                else {}
            )
            if enabled_policy.get("env_files_read") is True and enabled_policy.get("read_only_http_attempted") is True:
                report.add("PASS", "connector_pilot.enabled_io_scope", "Enabled local preflight reads only the dummy env file and performs read-only localhost HTTP")
                report.data["synthetic_env_file_read"] = True
                report.data["localhost_http_called"] = True
            else:
                report.add("REVISE", "connector_pilot.enabled_io_scope", "Enabled local preflight did not exercise the expected env/http path")
            if leaked:
                report.add("REVISE", "connector_pilot.secret_leak", "Dummy token value(s) leaked into command output")
            else:
                report.add("PASS", "connector_pilot.secret_leak", "Dummy connector token values stayed out of all child command output")

            report.data.update({
                "temp_root": str(temp_root) if keep_temp else "",
                "connector_count": len(connector_readiness.REQUIRED_CONNECTORS),
                "feedback_channels": list(connector_readiness.REQUIRED_FEEDBACK_CHANNELS),
                "localhost_base_url": server.url_base,
                "commands": {name: _command_shape(result["cmd"]) for name, result in child_results.items()},
                "child_results": {name: _child_summary(result) for name, result in child_results.items()},
                "dummy_token_leak_count": len(leaked),
            })
            report.action("Replace synthetic connector metadata, redacted metrics, endpoints, and env values with operator-approved real target inputs before claiming live connector feedback.")
            return report.as_dict()
    except Exception as exc:
        report.add("REVISE", "connector_pilot.error", f"{type(exc).__name__}: {exc}")
        report.data["temp_root"] = str(temp_root) if keep_temp else ""
        return report.as_dict()
    finally:
        if cleanup:
            shutil.rmtree(temp_root, ignore_errors=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep-temp", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_connector_pilot_drill(keep_temp=bool(args.keep_temp))
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"status={payload['status']}")
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe synthetic connector-pilot claim yet.')}")
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
