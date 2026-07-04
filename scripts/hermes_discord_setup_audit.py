#!/usr/bin/env python3
"""Sequenced Hermes Discord setup audit.

This runner is intentionally boring: it executes existing JSON gates one after
another so Codex-worker auth probes never race each other on the same
``CODEX_HOME``. The default mode is no-secret and does not send Discord smoke
messages. Live smokes are opt-in.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_CHANNEL_IDS = ("1519265058272575649",)
DEFAULT_GUILD_ID = "1516381327212019722"
DEFAULT_UNMAPPED_CHANNEL_ID = "1516383150660522156"
DEFAULT_WORKDIR = Path("/Users/slavkoklincov/Code/hermes-codex-smoke-worktree")
DISCORD_ID_RE = re.compile(r"^\d{15,25}$")
WORKER_ARTIFACT_RE = re.compile(r"^hermes-codex-smoke-[A-Za-z0-9_.-]+\.txt$")
TOKEN_REDACTIONS = (
    re.compile(r"\bsk-[A-Za-z0-9][A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{20,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"),
    re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._\-]{20,}\b"),
)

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
WORKER_SCENARIOS = (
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
DEFAULT_ALL_WORKER_SCENARIOS = (
    SCENARIO_BASIC_CODE,
    SCENARIO_DEEP_WORK,
    SCENARIO_TWO_TASK_BURST,
    SCENARIO_WORKER_FAILURE_NO_MARKER,
    SCENARIO_ATTACHMENT_DELEGATION,
    SCENARIO_MEDIA_INTENT_MAPPED,
    SCENARIO_WORKDIR_FOLLOWUP_EXTRA,
    SCENARIO_WORKDIR_FOLLOWUP_RESTART,
    SCENARIO_MEDIA_WORKDIR_FOLLOWUP,
    SCENARIO_AGENT_FALLBACK,
)
UNMAPPED_SCENARIOS = {
    SCENARIO_WORKDIR_FOLLOWUP_EXTRA,
    SCENARIO_WORKDIR_FOLLOWUP_RESTART,
    SCENARIO_MEDIA_WORKDIR_FOLLOWUP,
}
MEDIA_ONLY_SCENARIOS = {
    SCENARIO_MEDIA_INTENT_MAPPED,
    SCENARIO_MEDIA_WORKDIR_FOLLOWUP,
}


@dataclass
class Check:
    status: str
    name: str
    message: str


@dataclass
class GateSpec:
    name: str
    command: list[str]
    timeout: float
    required: bool = True
    require_no_secret_policy: bool = False
    kind: str = "command"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class GateResult:
    returncode: int
    status: str
    payload: dict[str, Any]
    duration_seconds: float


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
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "token_printed": False,
            },
        }


def _redact(text: str) -> str:
    out = text or ""
    for pattern in TOKEN_REDACTIONS:
        out = pattern.sub("[REDACTED]", out)
    return out


def _normalize_channel_ids(values: list[str] | None) -> tuple[str, ...]:
    selected = values or list(DEFAULT_CHANNEL_IDS)
    normalized: list[str] = []
    for value in selected:
        clean = str(value).strip()
        if clean and clean not in normalized:
            normalized.append(clean)
    return tuple(normalized)


def _validate_channel_ids(report: Report, *, label: str, channel_ids: tuple[str, ...]) -> bool:
    invalid = [channel_id for channel_id in channel_ids if not DISCORD_ID_RE.match(channel_id)]
    if not channel_ids:
        report.add("REVISE", label, "At least one Discord channel ID is required")
        return False
    if invalid:
        report.add("REVISE", label, "Discord channel IDs must be snowflakes; invalid: " + ", ".join(invalid))
        return False
    return True


def _secret_policy_violations(payload: dict[str, Any]) -> list[str]:
    policy = payload.get("secret_policy")
    if not isinstance(policy, dict):
        return ["missing child secret_policy"]
    violations: list[str] = []
    for key in ("auth_files_read", "env_files_read", "token_printed"):
        if bool(policy.get(key)):
            violations.append(f"{key}=true")
    return violations


def _python_script(name: str) -> str:
    return str(PROJECT_HOME / "scripts" / name)


def _router_eval_violations(summary: dict[str, Any], *, expected_total: int) -> list[str]:
    violations: list[str] = []
    if int(summary.get("total") or 0) != expected_total:
        violations.append(f"total={summary.get('total')} expected={expected_total}")
    if not bool(summary.get("pass")):
        violations.append("pass=false")
    if float(summary.get("accuracy") or 0.0) < 1.0:
        violations.append(f"accuracy={summary.get('accuracy')}")
    if float(summary.get("json_valid_rate") or 0.0) < 1.0:
        violations.append(f"json_valid_rate={summary.get('json_valid_rate')}")
    for key in ("false_local", "false_delegate"):
        if int(summary.get(key) or 0) != 0:
            violations.append(f"{key}={summary.get(key)}")
    return violations


def _worker_command(args: argparse.Namespace, scenario: str) -> list[str]:
    channel_id = args.unmapped_channel_id if scenario in UNMAPPED_SCENARIOS else args.channel_id[0]
    command = [
        sys.executable,
        _python_script("discord_codex_discord_worker_smoke.py"),
        "--channel-id",
        str(channel_id),
        "--guild-id",
        str(args.guild_id),
        "--scenario",
        scenario,
        "--observe",
        "log",
        "--send",
        "desktop",
        "--timeout",
        str(args.worker_timeout),
        "--user-timeout",
        str(args.worker_user_timeout),
        "--json",
    ]
    if scenario in UNMAPPED_SCENARIOS:
        command.extend(["--workdir", str(args.workdir)])
    if scenario == SCENARIO_WORKDIR_FOLLOWUP_RESTART:
        restart_command = args.restart_command or f"launchctl kickstart -k gui/{os.getuid()}/ai.hermes.gateway"
        command.extend(["--restart-command", restart_command])
    if scenario in MEDIA_ONLY_SCENARIOS:
        command.append("--empty-media-trigger")
    if scenario == SCENARIO_AGENT_FALLBACK:
        command.extend(["--agent-command-prefix", "agent"])
    if args.allow_dirty_baseline:
        command.append("--allow-dirty-baseline")
    return command


def _command_arg(command: list[str], name: str) -> str:
    try:
        idx = command.index(name)
    except ValueError:
        return ""
    if idx + 1 >= len(command):
        return ""
    return str(command[idx + 1])


def _worker_artifact_expectations(payload: dict[str, Any]) -> dict[str, str]:
    data = payload.get("data")
    if not isinstance(data, dict):
        return {}
    expected: dict[str, str] = {}
    file_name = str(data.get("file_name") or "")
    payload_marker = str(data.get("payload_marker") or "")
    if file_name and payload_marker:
        expected[file_name] = payload_marker
    for task in data.get("burst_tasks") or []:
        if not isinstance(task, dict):
            continue
        task_file = str(task.get("file_name") or "")
        task_payload = str(task.get("payload_marker") or "")
        if task_file and task_payload:
            expected[task_file] = task_payload
    return {
        file_name: payload_marker
        for file_name, payload_marker in expected.items()
        if WORKER_ARTIFACT_RE.match(file_name)
    }


def _worker_artifact_workdirs(args: argparse.Namespace, gate: GateSpec, payload: dict[str, Any]) -> list[Path]:
    candidates: list[Path] = []
    data = payload.get("data")
    if isinstance(data, dict):
        worktree = data.get("worktree")
        if isinstance(worktree, dict):
            for file_result in (worktree.get("files") or {}).values():
                if not isinstance(file_result, dict):
                    continue
                for key in ("exact_in", "exists_in"):
                    for raw in file_result.get(key) or []:
                        candidates.append(Path(str(raw)).expanduser())
            for raw in (worktree.get("changed_by_workdir") or {}).keys():
                candidates.append(Path(str(raw)).expanduser())
    command_workdir = _command_arg(gate.command, "--workdir")
    if command_workdir:
        candidates.append(Path(command_workdir).expanduser())
    if getattr(args, "workdir", None):
        candidates.append(Path(args.workdir).expanduser())

    unique: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = str(path)
        if key not in seen and path.is_absolute() and path.is_dir():
            seen.add(key)
            unique.append(path)
    return unique


def _cleanup_worker_artifacts(args: argparse.Namespace, gate: GateSpec, result: GateResult) -> list[str]:
    if getattr(args, "keep_worker_artifacts", False):
        return []
    if not gate.name.startswith("worker."):
        return []
    expected = _worker_artifact_expectations(result.payload)
    if not expected:
        return []
    cleaned: list[str] = []
    for workdir in _worker_artifact_workdirs(args, gate, result.payload):
        for file_name, marker in expected.items():
            target = workdir / file_name
            if not target.is_file():
                continue
            content = target.read_text(encoding="utf-8", errors="replace")
            if content not in {marker, marker + "\n"}:
                continue
            target.unlink()
            cleaned.append(str(target))
    return cleaned


def build_gate_plan(args: argparse.Namespace) -> list[GateSpec]:
    gates: list[GateSpec] = []
    goal_command = [
        sys.executable,
        _python_script("hermes_agent_goal_audit.py"),
        "--json",
    ]
    if args.auth_mode == "goal-live":
        goal_command.append("--live-preflight")
        for channel_id in _normalize_channel_ids(args.channel_id):
            goal_command.extend(["--channel-id", channel_id])
    if args.require_visible_members:
        goal_command.append("--require-visible-members")
    gates.append(
        GateSpec(
            name="goal.audit",
            command=goal_command,
            timeout=args.goal_timeout,
            require_no_secret_policy=True,
        )
    )
    if args.auth_mode in {"canary", "skip"}:
        for channel_id in _normalize_channel_ids(args.channel_id):
            gates.append(
                GateSpec(
                    name=f"live.preflight.noauth.{channel_id}",
                    command=[
                        sys.executable,
                        _python_script("discord_codex_live_preflight.py"),
                        "--check-codex-bridge-health",
                        "--channel-id",
                        channel_id,
                        "--skip-codex-auth-probe",
                        "--json",
                    ],
                    timeout=args.live_preflight_timeout,
                    require_no_secret_policy=True,
                )
            )
    if args.auth_mode == "canary":
        gates.append(
            GateSpec(
                name="codex.auth_canary",
                command=[
                    sys.executable,
                    _python_script("codex_worker_auth_canary.py"),
                    "--channel-id",
                    str(args.channel_id[0]),
                    "--json",
                ],
                timeout=args.auth_canary_timeout,
                require_no_secret_policy=True,
            )
        )
    if not args.skip_acceptance:
        gates.append(
            GateSpec(
                name="acceptance",
                command=[sys.executable, _python_script("discord_codex_acceptance.py"), "--json"],
                timeout=args.acceptance_timeout,
            )
        )
    if not args.skip_router_eval:
        gates.append(
            GateSpec(
                name="router.eval",
                command=[
                    sys.executable,
                    _python_script("codex_orchestrator_eval.py"),
                    "--json",
                ],
                timeout=args.router_eval_timeout,
                require_no_secret_policy=True,
                kind="router_eval",
                metadata={"expected_total": args.router_eval_expected_total},
            )
        )
    if not args.skip_overlay_check:
        gates.append(
            GateSpec(
                name="overlay.check",
                command=[sys.executable, _python_script("apply_codex_bridge_overlay.py"), "--check", "--json"],
                timeout=args.overlay_timeout,
                require_no_secret_policy=True,
            )
        )
    worker_scenarios = list(args.worker_scenario or [])
    if args.all_worker_smokes:
        worker_scenarios = list(DEFAULT_ALL_WORKER_SCENARIOS)
    seen: set[str] = set()
    for scenario in worker_scenarios:
        if scenario in seen:
            continue
        seen.add(scenario)
        gates.append(
            GateSpec(
                name=f"worker.{scenario}",
                command=_worker_command(args, scenario),
                timeout=args.worker_timeout + 90,
                require_no_secret_policy=True,
            )
        )
    if args.include_action_smoke:
        action_command = [
            sys.executable,
            _python_script("discord_codex_discord_action_smoke.py"),
            "--channel-id",
            str(args.channel_id[0]),
            "--guild-id",
            str(args.guild_id),
            "--timeout",
            str(args.action_timeout),
            "--json",
        ]
        if args.auth_mode in {"canary", "skip"}:
            action_command.append("--skip-codex-auth-probe")
        gates.append(
            GateSpec(
                name="action.smoke",
                command=action_command,
                timeout=args.action_timeout + 90,
                require_no_secret_policy=True,
            )
        )
    if args.include_sidecar_readiness:
        if args.sidecar_env_file is None:
            gates.append(
                GateSpec(
                    name="sidecar.readiness",
                    command=[],
                    timeout=0,
                    required=True,
                )
            )
        else:
            gates.append(
                GateSpec(
                    name="sidecar.readiness",
                    command=[
                        sys.executable,
                        _python_script("hermes_discord_agent_members.py"),
                        "sidecar-readiness",
                        "--env-file",
                        str(args.sidecar_env_file),
                        "--json",
                    ],
                    timeout=args.sidecar_timeout,
                )
            )
    return gates


def _remaining(deadline: float) -> float:
    return max(1.0, deadline - time.monotonic())


def _run_router_eval_gate(gate: GateSpec) -> GateResult:
    started = time.monotonic()
    deadline = started + gate.timeout
    expected_total = int(gate.metadata.get("expected_total") or 0)
    eval_proc = subprocess.run(
        [sys.executable, _python_script("codex_orchestrator_eval.py"), "--json"],
        cwd=PROJECT_HOME,
        check=False,
        capture_output=True,
        text=True,
        timeout=_remaining(deadline),
    )
    try:
        eval_payload = json.loads(eval_proc.stdout)
    except json.JSONDecodeError:
        return GateResult(
            returncode=eval_proc.returncode or 1,
            status="REVISE",
            payload={
                "status": "REVISE",
                "error": "codex_orchestrator eval did not return JSON",
                "stdout_preview": _redact(eval_proc.stdout[:500]),
                "stderr_preview": _redact(eval_proc.stderr[:500]),
                "secret_policy": {
                    "auth_files_read": False,
                    "env_files_read": False,
                    "token_printed": False,
                },
            },
            duration_seconds=time.monotonic() - started,
        )
    summary = eval_payload.get("summary") if isinstance(eval_payload, dict) else {}
    if not isinstance(summary, dict):
        summary = {}
    violations = _router_eval_violations(summary, expected_total=expected_total)
    status = "PASS" if eval_proc.returncode == 0 and not violations else "REVISE"
    return GateResult(
        returncode=eval_proc.returncode,
        status=status,
        payload={
            "status": status,
            "fixture": {
                "count": summary.get("total"),
                "name": "codex_orchestrator_eval",
            },
            "summary": summary,
            "violations": violations,
            "next_actions": [] if status == "PASS" else ["Fix deterministic codex_orchestrator regressions, then rerun hermes_discord_setup_audit.py."],
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "token_printed": False,
            },
        },
        duration_seconds=time.monotonic() - started,
    )


def _run_gate(gate: GateSpec) -> GateResult:
    if gate.kind == "router_eval":
        try:
            return _run_router_eval_gate(gate)
        except subprocess.TimeoutExpired as exc:
            return GateResult(
                returncode=124,
                status="REVISE",
                payload={
                    "status": "REVISE",
                    "error": f"router eval timed out after {gate.timeout:.0f}s",
                    "stdout_preview": _redact((exc.stdout or "")[:500] if isinstance(exc.stdout, str) else ""),
                    "stderr_preview": _redact((exc.stderr or "")[:500] if isinstance(exc.stderr, str) else ""),
                    "secret_policy": {
                        "auth_files_read": False,
                        "env_files_read": False,
                        "token_printed": False,
                    },
                },
                duration_seconds=gate.timeout,
            )
    if not gate.command:
        return GateResult(
            returncode=2,
            status="BLOCKED",
            payload={
                "status": "BLOCKED",
                "next_actions": ["Pass --sidecar-env-file when --include-sidecar-readiness is used."],
            },
            duration_seconds=0.0,
        )
    started = time.monotonic()
    try:
        proc = subprocess.run(
            gate.command,
            cwd=PROJECT_HOME,
            check=False,
            capture_output=True,
            text=True,
            timeout=gate.timeout,
        )
    except subprocess.TimeoutExpired as exc:
        return GateResult(
            returncode=124,
            status="REVISE",
            payload={
                "status": "REVISE",
                "error": f"gate timed out after {gate.timeout:.0f}s",
                "stdout_preview": _redact((exc.stdout or "")[:500] if isinstance(exc.stdout, str) else ""),
                "stderr_preview": _redact((exc.stderr or "")[:500] if isinstance(exc.stderr, str) else ""),
                "secret_policy": {
                    "auth_files_read": False,
                    "env_files_read": False,
                    "token_printed": False,
                },
            },
            duration_seconds=time.monotonic() - started,
        )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        payload = {
            "status": "REVISE",
            "error": "gate did not return JSON",
            "stdout_preview": _redact(proc.stdout[:500]),
            "stderr_preview": _redact(proc.stderr[:500]),
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "token_printed": False,
            },
        }
    status = str(payload.get("status") or "")
    if not status:
        status = "REVISE"
        payload["status"] = status
    return GateResult(proc.returncode, status, payload, time.monotonic() - started)


def _record_gate_result(report: Report, gate: GateSpec, result: GateResult) -> None:
    next_actions = [str(action) for action in result.payload.get("next_actions") or []]
    report.data.setdefault("gates", {})[gate.name] = {
        "command": gate.command,
        "required": gate.required,
        "returncode": result.returncode,
        "status": result.status,
        "duration_seconds": round(result.duration_seconds, 3),
        "next_actions": next_actions,
    }
    if isinstance(result.payload.get("secret_policy"), dict):
        report.data["gates"][gate.name]["secret_policy"] = result.payload["secret_policy"]
    for key in ("summary", "fixture", "violations", "error", "stdout_preview", "stderr_preview"):
        if key in result.payload:
            report.data["gates"][gate.name][key] = result.payload[key]
    if gate.name.startswith("worker.") and isinstance(result.payload.get("data"), dict):
        report.data["gates"][gate.name]["data"] = result.payload["data"]
    if gate.require_no_secret_policy:
        violations = _secret_policy_violations(result.payload)
        if violations:
            report.add("REVISE", f"{gate.name}.secret_policy", "Child gate violated no-secret policy: " + ", ".join(violations))
            return
    if result.returncode == 0 and result.status == "PASS":
        report.add("PASS", gate.name, "Gate returned PASS")
    else:
        status = result.status if result.status in {"BLOCKED", "REVISE"} else "REVISE"
        report.add(status, gate.name, f"Gate returned {result.status or 'unknown'}")
        for action in next_actions:
            report.action(action)


def evaluate(
    args: argparse.Namespace,
    *,
    runner: Callable[[GateSpec], GateResult] | None = None,
) -> Report:
    report = Report()
    channel_ids = _normalize_channel_ids(args.channel_id)
    args.channel_id = list(channel_ids)
    report.data["channel_ids"] = list(channel_ids)
    report.data["guild_id"] = args.guild_id
    if not _validate_channel_ids(report, label="channels", channel_ids=channel_ids):
        return report
    if args.unmapped_channel_id and not DISCORD_ID_RE.match(str(args.unmapped_channel_id)):
        report.add("REVISE", "channels.unmapped", "Unmapped channel ID must be a Discord snowflake")
        return report
    gates = build_gate_plan(args)
    report.data["planned_gates"] = [
        {
            "name": gate.name,
            "command": gate.command,
            "timeout": gate.timeout,
            "required": gate.required,
            "require_no_secret_policy": gate.require_no_secret_policy,
            "kind": gate.kind,
        }
        for gate in gates
    ]
    if args.dry_run:
        report.add("PASS", "plan", f"{len(gates)} gate(s) planned; dry run did not execute them")
        return report
    run = runner or _run_gate
    for gate in gates:
        result = run(gate)
        _record_gate_result(report, gate, result)
        cleaned = _cleanup_worker_artifacts(args, gate, result)
        if cleaned:
            report.data.setdefault("worker_artifact_cleanup", {})[gate.name] = cleaned
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel-id", action="append", default=None, help=f"Mapped Discord channel ID. May be repeated. Default: {DEFAULT_CHANNEL_IDS[0]}")
    parser.add_argument("--guild-id", default=DEFAULT_GUILD_ID)
    parser.add_argument("--unmapped-channel-id", default=DEFAULT_UNMAPPED_CHANNEL_ID)
    parser.add_argument("--workdir", type=Path, default=DEFAULT_WORKDIR)
    parser.add_argument(
        "--auth-mode",
        choices=("canary", "goal-live", "skip"),
        default="canary",
        help=(
            "canary: channel preflights skip Codex auth and one auth canary runs; "
            "goal-live: hermes_agent_goal_audit owns live auth probing; "
            "skip: no Codex auth probe"
        ),
    )
    parser.add_argument("--require-visible-members", action="store_true", help="Make visible right-sidebar Discord bot members a hard gate")
    parser.add_argument("--include-sidecar-readiness", action="store_true", help="Run token-backed visible-agent sidecar readiness as a hard gate")
    parser.add_argument("--sidecar-env-file", type=Path, help="Dedicated visible-agent env file for sidecar-readiness")
    parser.add_argument("--include-action-smoke", action="store_true", help="Run reversible Discord admin action smoke")
    parser.add_argument("--worker-scenario", action="append", choices=WORKER_SCENARIOS, help="Run one live worker smoke scenario; may be repeated")
    parser.add_argument("--all-worker-smokes", action="store_true", help="Run every worker smoke scenario in the documented order")
    parser.add_argument(
        "--allow-dirty-baseline",
        action="store_true",
        help="Forward explicit dirty-baseline approval to live worker smokes for disposable or intentionally dirty test worktrees",
    )
    parser.add_argument("--keep-worker-artifacts", action="store_true", help="Leave generated worker-smoke marker files in place after each worker gate")
    parser.add_argument("--restart-command", help="Gateway restart command for workdir_followup_restart")
    parser.add_argument("--skip-acceptance", action="store_true")
    parser.add_argument("--skip-router-eval", action="store_true")
    parser.add_argument("--skip-overlay-check", action="store_true")
    parser.add_argument("--goal-timeout", type=float, default=240.0)
    parser.add_argument("--live-preflight-timeout", type=float, default=180.0)
    parser.add_argument("--auth-canary-timeout", type=float, default=180.0)
    parser.add_argument("--acceptance-timeout", type=float, default=240.0)
    parser.add_argument("--router-eval-timeout", type=float, default=240.0)
    parser.add_argument("--router-eval-expected-total", type=int, default=25)
    parser.add_argument("--overlay-timeout", type=float, default=60.0)
    parser.add_argument("--action-timeout", type=float, default=180.0)
    parser.add_argument("--worker-timeout", type=float, default=180.0)
    parser.add_argument("--worker-user-timeout", type=float, default=180.0)
    parser.add_argument("--sidecar-timeout", type=float, default=60.0)
    parser.add_argument("--dry-run", action="store_true", help="Print the planned sequenced gates without executing them")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report = evaluate(args)
    payload = report.as_dict()
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(payload["status"])
        for check in payload["checks"]:
            print(f"{check['status']} {check['name']}: {check['message']}")
        for action in payload["next_actions"]:
            print(f"next: {action}")
    return 0 if report.status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
