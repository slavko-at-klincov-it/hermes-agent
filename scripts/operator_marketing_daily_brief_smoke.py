#!/usr/bin/env python3
"""Offline end-to-end smoke for `/agent marketing-team ... Tagesplan`.

The only faked boundary is the Codex CLI delegate: instead of asking Codex to
execute the generated task, this smoke extracts the Daily-Brief command from the
router task and runs that CLI directly. Routing, workdir selection, artifact
discovery, post-delegate Workbench validation, and safety metadata stay on the
real Gateway path.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
HERMES_AGENT_ROOT = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_MESSAGE = "/agent marketing-team erstelle den Tagesplan und die Content Queue"
DEFAULT_CHANNEL_ID = "1519265058272575649"
EXPECTED_ARTIFACT_TYPES = {"ops-report"}
COMPLETE_TEAM_BLOCKED_GATES = [
    "local_agentic_loop",
    "human_approval_bridge",
    "visible_agent_client_ids",
    "visible_route_preflight",
    "sidecar_readiness",
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "explicit_operator_approval",
]

if str(HERMES_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(HERMES_AGENT_ROOT))
if str(PROJECT_HOME) not in sys.path:
    sys.path.insert(0, str(PROJECT_HOME))

from gateway.codex_orchestrator import (  # noqa: E402
    ROUTE_DELEGATE_CODEX,
    execute_router_decision,
    route_discord_message,
)
from gateway.config import Platform  # noqa: E402
from gateway.session import SessionSource  # noqa: E402


def _source(channel_id: str) -> SessionSource:
    return SessionSource(
        platform=Platform.DISCORD,
        chat_id=channel_id,
        chat_type="channel",
        user_id="operator-marketing-daily-brief-smoke-user",
        user_name="operator-marketing-daily-brief-smoke",
        guild_id="123456789012345678",
    )


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "discord_token_required": False,
        "codex_auth_required": False,
        "network_required": False,
    }


def _claim_boundary(status: str) -> dict[str, Any]:
    safe_claim = (
        "Daily-brief Discord fallback smoke passed with simulated Codex; no autonomous live marketing team or external action is proven."
        if status == "PASS"
        else "No safe Daily-Brief Discord fallback claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete autonomous/live marketing team from this Daily-Brief smoke.",
        "execution_scope": "offline_discord_fallback_daily_brief_with_simulated_codex_cli",
        "status_pass_meaning": (
            "PASS means fallback routing, one generated Daily-Brief helper command, changed Workbench ops-report, "
            "and post-delegate validation passed while Codex, Discord clients, feedback loops, approvals, "
            "and external actions were not live."
        ),
        "blocked_gates": COMPLETE_TEAM_BLOCKED_GATES,
    }


def _run(cmd: list[str], *, cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=cwd,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )


def _copy_workbench(source: Path, target: Path) -> None:
    shutil.copytree(
        source,
        target,
        ignore=shutil.ignore_patterns(".git", "__pycache__", ".DS_Store"),
    )
    completed = _run(["git", "init"], cwd=target)
    if completed.returncode != 0:
        raise RuntimeError(f"git init failed: {completed.stderr.strip()}")


def _seed_source_backed_research(workbench: Path, *, date: str) -> dict[str, Any]:
    completed = _run(
        [
            sys.executable,
            str(PROJECT_HOME / "scripts" / "operator_workbench_capture.py"),
            "--workbench",
            str(workbench),
            "--artifact-type",
            "research-brief",
            "--title",
            "Daily Brief Smoke vLLM Serving Signal",
            "--summary",
            "Current vLLM serving note for a source-backed local-AI daily content queue.",
            "--source",
            "https://example.com/hermes-daily-brief-smoke-vllm",
            "--tag",
            "local-ai",
            "--tag",
            "vllm",
            "--notes",
            "Smoke fixture only. Verify real model serving claims against primary sources before publishing.",
            "--question",
            "Which local-AI serving detail needs a fresh source before it can become public content?",
            "--date",
            date,
            "--slug",
            "daily-brief-smoke-vllm-serving",
            "--overwrite",
            "--json",
        ],
        cwd=PROJECT_HOME,
        timeout=60,
    )
    try:
        payload = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        payload = {"status": "REVISE", "raw_stdout": completed.stdout[:1000]}
    if completed.returncode != 0 or payload.get("status") != "PASS":
        error = completed.stderr.strip() or str(payload.get("errors") or payload)
        raise RuntimeError(f"source-backed capture seed failed: {error[:1000]}")
    return payload


def _remove_existing_daily_report(workbench: Path, *, date: str) -> None:
    report = workbench / "ops" / "reports" / f"{date}-marketing-daily-brief.md"
    if report.exists():
        report.unlink()


def _baseline_git_worktree(workbench: Path) -> None:
    add = _run(["git", "add", "."], cwd=workbench)
    if add.returncode != 0:
        raise RuntimeError(f"git add failed: {add.stderr.strip()}")
    commit = _run(
        [
            "git",
            "-c",
            "user.email=hermes-smoke@example.invalid",
            "-c",
            "user.name=Hermes Smoke",
            "commit",
            "-m",
            "baseline daily brief smoke workbench",
        ],
        cwd=workbench,
    )
    if commit.returncode != 0:
        raise RuntimeError(f"git commit failed: {commit.stderr.strip() or commit.stdout.strip()}")


def _write_manifest_and_profile(base: Path) -> tuple[Path, Path]:
    manifest = base / "members.json"
    profiles_root = base / "profiles"
    profile_dir = profiles_root / "marketing-team"
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "profile.yaml").write_text("name: marketing-team\n", encoding="utf-8")
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "marketing-team",
                        "display_name": "Hermes Marketing Team",
                        "profile": "marketing-team",
                        "skills": ["plan", "llm-wiki", "blogwatcher", "humanizer"],
                        "token_env": "HERMES_DISCORD_AGENT_MARKETING_TEAM_TOKEN",
                        "client_id": "",
                        "permissions": "0",
                        "presence": "Marketing Team",
                    }
                ],
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return manifest, profiles_root


def _config(*, workbench: Path, manifest: Path, profiles_root: Path) -> dict[str, Any]:
    return {
        "codex_orchestrator": {
            "enabled": True,
            "timeout": 600,
            "discord_agent_fallback": {
                "enabled": True,
                "manifest": str(manifest),
                "profiles_root": str(profiles_root),
            },
            "operator_workbench_validation": {
                "enabled": True,
                "workbench": str(workbench),
                "script": str(PROJECT_HOME / "scripts" / "operator_workbench_validate.py"),
                "require_artifacts": True,
                "require_changed_artifacts": True,
            },
            "project_workdirs": {
                "marketing-team": {
                    "workdir": str(workbench),
                    "allow_dirty": True,
                }
            },
            "model_policy": {
                "default_model": "gpt-5.5",
                "light_model": "gpt-5.4-mini",
                "default_reasoning_effort": "medium",
                "light_reasoning_effort": "low",
                "verified_reasoning_efforts": ["low", "medium", "high", "xhigh"],
                "sandbox": "workspace-write",
                "approval_policy": "never",
            },
        },
        "qwen_codex_router": {"enabled": False, "legacy_only": True},
        "platform_toolsets": {"discord": []},
    }


def _extract_daily_brief_command(task: str) -> list[str]:
    match = re.search(r"run `([^`]*operator_marketing_daily_brief\.py[^`]*)`", task)
    if not match:
        raise ValueError("router task does not contain operator_marketing_daily_brief.py command")
    return shlex.split(match.group(1))


def _read_frontmatter_type(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if not text.startswith("---\n"):
        return ""
    end = text.find("\n---\n", 4)
    if end == -1:
        return ""
    for line in text[4:end].splitlines():
        if line.startswith("type:"):
            return line.split(":", 1)[1].strip()
    return ""


def _tool_payload(result: dict[str, Any], tool_name: str) -> dict[str, Any]:
    for tool in result.get("tools", []):
        if tool.get("name") == tool_name and isinstance(tool.get("result"), dict):
            return tool["result"]
    return {}


def _daily_delegate_factory(calls: list[dict[str, Any]]):
    def fake_delegate(args: dict[str, Any], **kwargs: Any) -> str:
        calls.append({"args": dict(args), "kwargs": dict(kwargs)})
        marker = str(args["expected_marker"])
        try:
            command = _extract_daily_brief_command(str(args.get("task") or ""))
            completed = _run(command, cwd=PROJECT_HOME, timeout=120)
            daily_payload = json.loads(completed.stdout or "{}")
            daily_passed = completed.returncode == 0 and daily_payload.get("status") == "PASS"
            error = "" if daily_passed else (completed.stderr.strip() or completed.stdout.strip())[:1000]
        except Exception as exc:  # pragma: no cover - defensive smoke guard
            command = []
            daily_payload = {}
            daily_passed = False
            error = str(exc)
        return json.dumps(
            {
                "output": marker if daily_passed else error,
                "operator_marketing_daily_brief": daily_payload,
                "codex_delegate": {
                    "expected_marker": marker,
                    "expected_marker_found": daily_passed,
                    "mode": args.get("mode"),
                    "workdir": args.get("workdir"),
                    "command": command,
                    "simulated_codex_cli": True,
                },
                "error": error,
            },
            ensure_ascii=False,
        )

    return fake_delegate


async def run_smoke(
    *,
    source_workbench: Path = DEFAULT_WORKBENCH,
    message: str = DEFAULT_MESSAGE,
    channel_id: str = DEFAULT_CHANNEL_ID,
    keep_temp: bool = False,
) -> dict[str, Any]:
    source_workbench = source_workbench.expanduser()
    if not source_workbench.is_dir():
        status = "FAIL"
        return {
            "status": status,
            "reason": f"source workbench missing: {source_workbench}",
            "claim_boundary": _claim_boundary(status),
            "secret_policy": _secret_policy(),
        }

    temp_root = Path(tempfile.mkdtemp(prefix="hermes-marketing-daily-smoke-"))
    cleanup = not keep_temp
    old_registry = os.environ.get("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY")
    registry = temp_root / "artifact-registry.json"
    os.environ["HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY"] = str(registry)
    try:
        smoke_date = dt.date.today().isoformat()
        workbench = temp_root / "HermesOperatorWorkbench"
        _copy_workbench(source_workbench, workbench)
        _seed_source_backed_research(workbench, date=smoke_date)
        _remove_existing_daily_report(workbench, date=smoke_date)
        _baseline_git_worktree(workbench)
        manifest, profiles_root = _write_manifest_and_profile(temp_root)
        session_key = "operator-marketing-daily-brief-smoke"
        decision = route_discord_message(
            message.strip() or DEFAULT_MESSAGE,
            source=_source(channel_id),
            config=_config(workbench=workbench, manifest=manifest, profiles_root=profiles_root),
            session_key=session_key,
        )
        calls: list[dict[str, Any]] = []
        if decision.route != ROUTE_DELEGATE_CODEX:
            status = "FAIL"
            return {
                "status": status,
                "reason": "router did not delegate marketing-team daily brief request",
                "decision": {"route": decision.route, "reason": decision.reason},
                "temp_root": str(temp_root) if keep_temp else "",
                "claim_boundary": _claim_boundary(status),
                "secret_policy": _secret_policy(),
            }
        result = await execute_router_decision(
            decision,
            session_key=session_key,
            delegate_handler=_daily_delegate_factory(calls),
        )
        delegate_payload = _tool_payload(result or {}, "codex_delegate")
        delegate_meta = delegate_payload.get("codex_delegate") if isinstance(delegate_payload.get("codex_delegate"), dict) else {}
        daily_payload = delegate_payload.get("operator_marketing_daily_brief")
        if not isinstance(daily_payload, dict):
            daily_payload = {}
        changed_records = delegate_payload.get("artifacts") if isinstance(delegate_payload.get("artifacts"), list) else []
        changed_types = {
            _read_frontmatter_type(Path(str(item.get("path") or "")))
            for item in changed_records
            if isinstance(item, dict) and item.get("path")
        }
        validation = delegate_payload.get("operator_workbench_validation")
        if not isinstance(validation, dict):
            validation = {}
        tool_args = decision.tool_args if isinstance(decision.tool_args, dict) else {}
        validation_args = tool_args.get("operator_workbench_validation") if isinstance(tool_args.get("operator_workbench_validation"), dict) else {}
        ok = (
            delegate_meta.get("expected_marker_found") is True
            and daily_payload.get("status") == "PASS"
            and int(daily_payload.get("external_source_count") or 0) >= 1
            and validation.get("status") == "PASS"
            and "ops-report" in changed_types
            and len(calls) == 1
        )
        status = "PASS" if ok else "FAIL"
        return {
            "status": status,
            "decision": {
                "route": decision.route,
                "reason": decision.reason,
                "workdir": decision.workdir,
                "specialist_agent_id": decision.specialist_agent_id,
                "task_has_daily_brief": "operator_marketing_daily_brief.py" in str(decision.task or ""),
                "artifact_mode": validation_args.get("artifact_mode"),
            },
            "result": {
                "route": (result or {}).get("orchestrator", {}).get("route"),
                "state": (result or {}).get("orchestrator", {}).get("state"),
                "completed": (result or {}).get("completed"),
                "final_response": (result or {}).get("final_response"),
            },
            "daily_brief": {
                "status": daily_payload.get("status"),
                "source_count": daily_payload.get("source_count"),
                "external_source_count": daily_payload.get("external_source_count"),
                "report": daily_payload.get("report"),
                "live_actions_held": daily_payload.get("live_actions_held") is True,
            },
            "orchestrator_validation": {
                "status": validation.get("status"),
                "changed_record_count": len(changed_records),
                "changed_types": sorted(item for item in changed_types if item),
            },
            "delegate": {
                "calls": len(calls),
                "expected_marker_found": delegate_meta.get("expected_marker_found") is True,
                "simulated_codex_cli": delegate_meta.get("simulated_codex_cli") is True,
            },
            "artifact_registry": {
                "path": str(registry),
                "exists": registry.exists(),
            },
            "temp_root": str(temp_root) if keep_temp else "",
            "claim_boundary": _claim_boundary(status),
            "secret_policy": _secret_policy(),
        }
    finally:
        if old_registry is None:
            os.environ.pop("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", None)
        else:
            os.environ["HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY"] = old_registry
        if cleanup:
            shutil.rmtree(temp_root, ignore_errors=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-workbench", type=Path, default=DEFAULT_WORKBENCH)
    parser.add_argument("--message", default=DEFAULT_MESSAGE)
    parser.add_argument("--channel-id", default=DEFAULT_CHANNEL_ID)
    parser.add_argument("--keep-temp", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = asyncio.run(
        run_smoke(
            source_workbench=args.source_workbench,
            message=str(args.message or ""),
            channel_id=str(args.channel_id),
            keep_temp=bool(args.keep_temp),
        )
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe Daily-Brief Discord fallback claim yet.')}")
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
