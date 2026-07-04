#!/usr/bin/env python3
"""Fail-closed local audit for the Hermes Agent Members V2 goal.

This audit reads only repository/runtime metadata. It does not read auth files,
env secret files, or Discord bot tokens. The optional live preflight uses the
existing no-secret preflight script.
"""

from __future__ import annotations

import argparse
import json
import plistlib
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
MIN_BRIDGE_TIMEOUT_SECONDS = 180.0
DISCORD_ID_RE = re.compile(r"^\d{15,25}$")
DEFAULT_LIVE_PREFLIGHT_CHANNEL_IDS = ("1519265058272575649",)
DEFAULT_OPERATOR_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_RUNTIME_CONFIG = PROJECT_HOME / "runtime/hermes/config.yaml"
OPERATOR_WORKBENCH_ALIASES = (
    "hermes-operator",
    "kb",
    "content",
    "support",
    "local-ai",
    "marketing",
    "marketing-team",
    "campaign-sprint",
    "marketing-strategy",
    "audience-research",
    "campaign-planner",
    "copywriter",
    "social-distribution",
    "podcast-producer",
    "newsletter-editor",
    "growth-analytics",
    "customer-insights",
    "seo-content",
    "ads-planner",
    "email-lifecycle",
    "community-pr",
    "revops-automation",
    "seo",
    "ads",
    "email",
    "lifecycle",
    "analytics",
    "revops",
)
OPERATOR_AGENT_IDS = (
    "capture",
    "local-ai",
    "content",
    "support",
    "marketing-team",
    "marketing-strategy",
    "audience-research",
    "campaign-planner",
    "copywriter",
    "social-distribution",
    "podcast-producer",
    "newsletter-editor",
    "growth-analytics",
    "customer-insights",
    "seo-content",
    "ads-planner",
    "email-lifecycle",
    "community-pr",
    "revops-automation",
)
OPERATOR_WORKBENCH_DIRS = (
    "inbox",
    "kb/local-ai",
    "kb/rag",
    "kb/tools",
    "wiki",
    "wiki/concepts",
    "wiki/sources",
    "research/briefs",
    "content/social",
    "content/shorts",
    "content/podcast",
    "content/newsletter",
    "content/assets",
    "content/repurposing",
    "marketing/strategy",
    "marketing/audience",
    "marketing/campaigns",
    "marketing/calendar",
    "marketing/distribution",
    "marketing/analytics",
    "marketing/voice",
    "marketing/experiments",
    "marketing/approvals",
    "marketing/customer-insights",
    "marketing/seo",
    "marketing/ads",
    "marketing/email",
    "marketing/lifecycle",
    "marketing/community-pr",
    "marketing/revops",
    "marketing/team-runs",
    "support/drafts",
    "ops/reports",
    "ops/workflows",
    "templates",
)
OPERATOR_WORKBENCH_TEMPLATES = (
    "templates/knowledge-entry.md",
    "templates/research-brief.md",
    "templates/llm-wiki-index.md",
    "templates/llm-wiki-concept.md",
    "templates/llm-wiki-source-map.md",
    "templates/rag-index-report.md",
    "templates/rag-query-report.md",
    "templates/godmode-control-report.md",
    "templates/content-pack.md",
    "templates/support-draft.md",
    "templates/ops-report.md",
    "templates/marketing-strategy.md",
    "templates/audience-profile.md",
    "templates/campaign-plan.md",
    "templates/editorial-calendar.md",
    "templates/social-draft-pack.md",
    "templates/short-video-script-pack.md",
    "templates/repurposing-plan.md",
    "templates/podcast-production-pack.md",
    "templates/newsletter-issue.md",
    "templates/analytics-report.md",
    "templates/distribution-plan.md",
    "templates/marketing-approval-pack.md",
    "templates/marketing-handoff-log.md",
    "templates/marketing-team-review.md",
    "templates/marketing-team-iteration.md",
    "templates/brand-voice-guide.md",
    "templates/customer-insight-brief.md",
    "templates/experiment-plan.md",
    "templates/seo-content-brief.md",
    "templates/ads-campaign-plan.md",
    "templates/email-lifecycle-plan.md",
    "templates/community-pr-plan.md",
    "templates/revops-workflow-draft.md",
    "templates/marketing-team-workflow.md",
    "templates/marketing-team-run.md",
    "templates/campaign-sprint-pack.md",
)

REQUIRED_SOURCE_FILES = (
    "config/hermes-discord-agent-members.json",
    "scripts/hermes_agent_goal_audit.py",
    "scripts/operator_workbench_validate.py",
    "scripts/operator_workbench_capture.py",
    "scripts/operator_llm_wiki_compile.py",
    "scripts/operator_knowledge_rag.py",
    "scripts/operator_godmode.py",
    "scripts/operator_local_ai_research_brief.py",
    "scripts/operator_content_draft_pack.py",
    "scripts/operator_video_content_autopilot.py",
    "scripts/operator_support_draft.py",
    "scripts/operator_marketing_specialist_draft.py",
    "scripts/operator_marketing_agentic_cycle.py",
    "scripts/operator_solo_operator_mission_control.py",
    "scripts/operator_solo_operator_workday.py",
    "scripts/operator_marketing_approval_pack.py",
    "scripts/operator_marketing_team_iteration.py",
    "scripts/operator_marketing_team_run.py",
    "scripts/operator_marketing_team_readiness.py",
    "scripts/operator_marketing_live_acceptance_pack.py",
    "scripts/operator_marketing_team_status.py",
    "scripts/operator_marketing_daily_brief.py",
    "scripts/operator_marketing_team_smoke.py",
    "scripts/operator_marketing_team_loop_smoke.py",
    "scripts/operator_marketing_team_live_codex_smoke.py",
    "scripts/operator_marketing_team_visible_agents.py",
    "scripts/operator_marketing_visible_dispatch_smoke.py",
    "scripts/operator_marketing_visible_pilot_drill.py",
    "scripts/operator_marketing_connector_readiness.py",
    "scripts/operator_marketing_connector_pilot_drill.py",
    "scripts/operator_marketing_connector_live_preflight.py",
    "scripts/operator_marketing_path_safety.py",
    "scripts/operator_marketing_feedback_loop_smoke.py",
    "scripts/operator_marketing_live_activation_runbook.py",
    "scripts/operator_marketing_live_activation_runner.py",
    "scripts/operator_marketing_live_handoff_pack.py",
    "scripts/operator_marketing_live_input_doctor.py",
    "scripts/operator_marketing_live_target_bootstrap.py",
    "scripts/operator_marketing_live_evidence_bundle.py",
    "scripts/operator_marketing_live_evidence_signature.py",
    "scripts/operator_marketing_live_target_command.py",
    "scripts/operator_marketing_live_target_runner.py",
    "scripts/operator_solo_operator_workday_smoke.py",
    "scripts/operator_marketing_daily_brief_smoke.py",
    "scripts/hermes_discord_setup_audit.py",
    "scripts/hermes_agent_factory.py",
    "scripts/hermes_discord_agent_members.py",
    "scripts/apply_codex_bridge_overlay.py",
    "scripts/discord_codex_live_preflight.py",
    "scripts/discord_codex_conversation_smoke.py",
    "scripts/discord_codex_single_gateway_smoke.py",
    "scripts/discord_codex_discord_action_smoke.py",
    "scripts/discord_codex_discord_worker_smoke.py",
    "scripts/codex_orchestrator_eval.py",
    "scripts/discord_codex_acceptance.py",
    "scripts/discord_codex_worker_smoke.py",
    "tests/test_hermes_agent_goal_audit.py",
    "tests/test_operator_workbench_validate.py",
    "tests/test_operator_workbench_capture.py",
    "tests/test_operator_llm_wiki_compile.py",
    "tests/test_operator_knowledge_rag.py",
    "tests/test_operator_godmode.py",
    "tests/test_operator_local_ai_research_brief.py",
    "tests/test_operator_content_draft_pack.py",
    "tests/test_operator_video_content_autopilot.py",
    "tests/test_operator_support_draft.py",
    "tests/test_operator_marketing_specialist_draft.py",
    "tests/test_operator_marketing_agentic_cycle.py",
    "tests/test_operator_solo_operator_mission_control.py",
    "tests/test_operator_solo_operator_workday.py",
    "tests/test_operator_marketing_approval_pack.py",
    "tests/test_operator_marketing_team_iteration.py",
    "tests/test_operator_marketing_team_run.py",
    "tests/test_operator_marketing_team_readiness.py",
    "tests/test_operator_marketing_live_acceptance_pack.py",
    "tests/test_operator_marketing_team_status.py",
    "tests/test_operator_marketing_daily_brief.py",
    "tests/test_operator_marketing_team_smoke.py",
    "tests/test_operator_marketing_team_loop_smoke.py",
    "tests/test_operator_marketing_team_live_codex_smoke.py",
    "tests/test_operator_marketing_team_visible_agents.py",
    "tests/test_operator_marketing_visible_dispatch_smoke.py",
    "tests/test_operator_marketing_visible_pilot_drill.py",
    "tests/test_operator_marketing_connector_readiness.py",
    "tests/test_operator_marketing_connector_pilot_drill.py",
    "tests/test_operator_marketing_connector_live_preflight.py",
    "tests/test_operator_marketing_feedback_loop_smoke.py",
    "tests/test_operator_marketing_live_activation_runbook.py",
    "tests/test_operator_marketing_live_activation_runner.py",
    "tests/test_operator_marketing_live_handoff_pack.py",
    "tests/test_operator_marketing_live_input_doctor.py",
    "tests/test_operator_marketing_live_target_bootstrap.py",
    "tests/test_operator_marketing_live_evidence_bundle.py",
    "tests/test_operator_marketing_live_target_runner.py",
    "tests/test_operator_solo_operator_workday_smoke.py",
    "tests/test_operator_marketing_daily_brief_smoke.py",
    "tests/test_hermes_discord_setup_audit.py",
    "tests/test_codex_orchestrator_cleanstart.py",
    "tests/test_discord_codex_live_preflight.py",
    "tests/test_codex_delegate_command_builder.py",
    "tests/test_qwen_codex_discord_action_smoke.py",
    "tests/test_hermes_agent_factory.py",
    "tests/test_hermes_discord_agent_members.py",
    "tests/test_apply_codex_bridge_overlay.py",
    "tests/test_qwen_codex_discord_worker_smoke.py",
    "overlays/hermes-agent/tools/codex_bridge_gateway.py",
    "overlays/hermes-agent/tools/codex_delegate_tool.py",
    "overlays/hermes-agent/gateway/codex_orchestrator.py",
    "overlays/hermes-agent/gateway/qwen_codex_router.py",
    "overlays/hermes-agent/gateway/run.py",
    "launchd/ai.hermes.gateway.plist",
    "launchd/ai.hermes.codex-bridge.plist",
    "launchd/ai.hermes.discord-agent-members.plist",
    "README.md",
    "docs/RUNBOOK.md",
    "docs/SECRET_POLICY.md",
    "docs/TEST_PROTOCOL.md",
    "docs/DISCORD_CODEX_ORCHESTRATOR.md",
)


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
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "token_printed": False,
            },
        }


def _run(cmd: list[str], *, cwd: Path = PROJECT_HOME, timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, check=False, capture_output=True, text=True, timeout=timeout)


def _is_git_worktree(path: Path) -> bool:
    proc = _run(["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"], timeout=10)
    return proc.returncode == 0 and proc.stdout.strip().lower() == "true"


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _git_check_ignored(path: str) -> bool:
    return _run(["git", "check-ignore", "-q", "--", path], timeout=10).returncode == 0


def _git_is_tracked(path: str) -> bool:
    return _run(["git", "ls-files", "--error-unmatch", "--", path], timeout=10).returncode == 0


def check_source_files(
    report: Report,
    *,
    required_files: tuple[str, ...] = REQUIRED_SOURCE_FILES,
    require_git_tracked: bool = False,
) -> None:
    missing: list[str] = []
    ignored: list[str] = []
    untracked: list[str] = []
    for rel_path in required_files:
        path = PROJECT_HOME / rel_path
        if not path.is_file():
            missing.append(rel_path)
            continue
        if _git_check_ignored(rel_path):
            ignored.append(rel_path)
        elif not _git_is_tracked(rel_path):
            untracked.append(rel_path)

    report.data["source_files"] = {
        "required": list(required_files),
        "missing": missing,
        "ignored": ignored,
        "untracked": untracked,
        "require_git_tracked": require_git_tracked,
    }
    if missing:
        report.add("REVISE", "source.files", "Required durable source file(s) are missing")
    elif ignored:
        report.add("REVISE", "source.files", "Required durable source file(s) are git-ignored")
    else:
        report.add("PASS", "source.files", f"{len(required_files)} durable source file(s) exist and are not ignored")
    if untracked and require_git_tracked:
        report.add("REVISE", "source.git_tracked", "Required source file(s) are not yet tracked by git")
        report.action("Stage/commit the required Hermes Agent Members V2 source files before treating a clean checkout as reproducible.")
    elif untracked:
        report.add("INFO", "source.git_tracked", f"{len(untracked)} required source file(s) are present but not tracked yet")
    else:
        report.add("PASS", "source.git_tracked", "Required source file(s) are tracked by git")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def check_manifest(
    report: Report,
    manifest_path: Path = PROJECT_HOME / "config/hermes-discord-agent-members.json",
    *,
    require_visible_members: bool = False,
    required_agent_ids: tuple[str, ...] = (),
) -> None:
    try:
        manifest = load_json(manifest_path)
    except Exception as exc:
        report.add("REVISE", "manifest.load", f"Could not load agent member manifest: {exc}")
        return
    agents = manifest.get("agents") if isinstance(manifest, dict) else None
    if not isinstance(agents, list):
        report.add("REVISE", "manifest.agents", "Manifest must contain an agents list")
        return
    enabled = [agent for agent in agents if isinstance(agent, dict) and agent.get("enabled") is not False]
    agent_ids = [str(agent.get("id") or "") for agent in enabled]
    profiles = [str(agent.get("profile") or "") for agent in enabled]
    missing_contract = [
        str(agent.get("id") or "<unknown>")
        for agent in enabled
        if not agent.get("id") or not agent.get("display_name") or not agent.get("profile") or not agent.get("skills")
    ]
    client_ids = [str(agent.get("client_id") or "").strip() for agent in enabled]
    report.data["manifest"] = {
        "enabled_agents": agent_ids,
        "profiles": profiles,
        "real_client_ids_configured": sum(1 for value in client_ids if value),
    }
    if len(enabled) < 5:
        report.add("REVISE", "manifest.enabled_agents", "Expected at least five specialist agents")
    else:
        report.add("PASS", "manifest.enabled_agents", f"{len(enabled)} specialist agent(s) declared")
    if len(set(agent_ids)) != len(agent_ids) or len(set(profiles)) != len(profiles):
        report.add("REVISE", "manifest.uniqueness", "Agent ids and profiles must be unique")
    else:
        report.add("PASS", "manifest.uniqueness", "Agent ids and profiles are unique")
    if missing_contract:
        report.add("REVISE", "manifest.contract", "Agent member contract fields are missing")
    else:
        report.add("PASS", "manifest.contract", "Agent member contracts include display/profile/skills")
    missing_required_agents = [agent_id for agent_id in required_agent_ids if agent_id not in agent_ids]
    report.data["manifest"]["missing_required_agents"] = missing_required_agents
    if missing_required_agents:
        report.add("REVISE", "manifest.operator_agents", "Required Solo-Operator marketing agent(s) are missing: " + ", ".join(missing_required_agents))
        report.action("Update config/hermes-discord-agent-members.json and run hermes_agent_factory.py apply.")
    elif required_agent_ids:
        report.add("PASS", "manifest.operator_agents", "Required Solo-Operator marketing agents are declared")
    missing_client_ids = [
        str(agent.get("id") or "<unknown>")
        for agent, client_id in zip(enabled, client_ids)
        if not client_id
    ]
    malformed_client_ids = [
        str(agent.get("id") or "<unknown>")
        for agent, client_id in zip(enabled, client_ids)
        if client_id and not DISCORD_ID_RE.match(client_id)
    ]
    if require_visible_members and missing_client_ids:
        report.add(
            "BLOCKED",
            "manifest.visible_members",
            "Visible Discord member mode requires client_id for every enabled agent; missing: " + ", ".join(missing_client_ids),
        )
        report.action("Create Discord applications, apply client IDs, then rerun hermes_agent_goal_audit.py --require-visible-members.")
    elif require_visible_members and malformed_client_ids:
        report.add(
            "REVISE",
            "manifest.visible_members",
            "Visible Discord member client_id values must be Discord snowflakes; invalid: " + ", ".join(malformed_client_ids),
        )
    elif require_visible_members:
        report.add("PASS", "manifest.visible_members", "Every enabled agent has a Discord client_id for visible-member routing")
    elif any(client_ids):
        report.add("INFO", "manifest.visible_members", "One or more real Discord client IDs are configured; visible sidecar mode is archived/optional for V1")
    else:
        report.add("INFO", "manifest.visible_members", "No real Discord client IDs configured; Single-Gateway-Bot V1 fallback is the active path")


def check_operator_workbench(
    report: Report,
    *,
    workbench_path: Path = DEFAULT_OPERATOR_WORKBENCH,
    runtime_config_path: Path = DEFAULT_RUNTIME_CONFIG,
) -> None:
    missing_dirs = [
        rel_path
        for rel_path in OPERATOR_WORKBENCH_DIRS
        if not (workbench_path / rel_path).is_dir()
    ]
    missing_templates = [
        rel_path
        for rel_path in OPERATOR_WORKBENCH_TEMPLATES
        if not (workbench_path / rel_path).is_file()
    ]
    report.data["operator_workbench"] = {
        "path": str(workbench_path),
        "runtime_config": str(runtime_config_path),
        "missing_dirs": missing_dirs,
        "missing_templates": missing_templates,
        "aliases": list(OPERATOR_WORKBENCH_ALIASES),
    }
    if not workbench_path.is_dir():
        report.add("REVISE", "operator_workbench.path", "Hermes Operator Workbench directory is missing")
        report.action(f"Create the operator workbench at {workbench_path}.")
        return
    if not _is_git_worktree(workbench_path):
        report.add("REVISE", "operator_workbench.git", "Hermes Operator Workbench must be a Git worktree")
        report.action(f"Run git init in {workbench_path} or point the alias to an existing Git worktree.")
    else:
        report.add("PASS", "operator_workbench.git", "Hermes Operator Workbench is a Git worktree")
    if missing_dirs or missing_templates:
        report.add("REVISE", "operator_workbench.layout", "Hermes Operator Workbench layout or templates are missing")
        report.action("Restore the inbox/kb/research/content/support/ops/templates workbench layout.")
    else:
        report.add("PASS", "operator_workbench.layout", "Hermes Operator Workbench layout and templates are present")

    config = _load_yaml(runtime_config_path)
    router = config.get("codex_orchestrator") if isinstance(config.get("codex_orchestrator"), dict) else {}
    aliases = router.get("project_workdirs") if isinstance(router.get("project_workdirs"), dict) else {}
    missing_aliases: list[str] = []
    wrong_aliases: list[str] = []
    not_dirty_allowed: list[str] = []
    for alias in OPERATOR_WORKBENCH_ALIASES:
        value = aliases.get(alias)
        if not value:
            missing_aliases.append(alias)
            continue
        if isinstance(value, dict):
            path_value = str(value.get("workdir") or value.get("path") or "")
            allow_dirty = bool(value.get("allow_dirty"))
        else:
            path_value = str(value)
            allow_dirty = bool(router.get("allow_dirty"))
        if path_value != str(workbench_path):
            wrong_aliases.append(alias)
        if not allow_dirty:
            not_dirty_allowed.append(alias)
    report.data["operator_workbench"]["missing_aliases"] = missing_aliases
    report.data["operator_workbench"]["wrong_aliases"] = wrong_aliases
    report.data["operator_workbench"]["not_dirty_allowed"] = not_dirty_allowed
    if missing_aliases or wrong_aliases or not_dirty_allowed:
        report.add("REVISE", "operator_workbench.aliases", "Runtime config must map all Solo-Operator aliases to the workbench with allow_dirty=true")
        report.action("Update runtime/hermes/config.yaml codex_orchestrator.project_workdirs for all Solo-Operator and marketing aliases.")
    else:
        report.add("PASS", "operator_workbench.aliases", "Runtime config maps Solo-Operator aliases to the workbench")

    validation = router.get("operator_workbench_validation") if isinstance(router.get("operator_workbench_validation"), dict) else {}
    validation_enabled = bool(validation.get("enabled"))
    validation_workbench = str(validation.get("workbench") or validation.get("path") or "")
    require_artifacts = bool(validation.get("require_artifacts"))
    require_changed_artifacts = bool(validation.get("require_changed_artifacts"))
    report.data["operator_workbench"]["validation"] = {
        "enabled": validation_enabled,
        "workbench": validation_workbench,
        "require_artifacts": require_artifacts,
        "require_changed_artifacts": require_changed_artifacts,
    }
    if (
        not validation_enabled
        or validation_workbench != str(workbench_path)
        or not require_artifacts
        or not require_changed_artifacts
    ):
        report.add(
            "REVISE",
            "operator_workbench.validation",
            "Runtime config must enforce post-delegate Workbench validation with changed Markdown artifacts",
        )
        report.action("Enable codex_orchestrator.operator_workbench_validation for the operator workbench.")
    else:
        report.add("PASS", "operator_workbench.validation", "Runtime config enforces post-delegate Workbench validation")


def _secret_policy_violations(payload: dict[str, Any]) -> list[str]:
    policy = payload.get("secret_policy")
    if not isinstance(policy, dict):
        return ["missing child secret_policy"]
    violations: list[str] = []
    for key in ("auth_files_read", "env_files_read", "token_printed"):
        if bool(policy.get(key)):
            violations.append(f"{key}=true")
    return violations


def _run_json_gate(
    report: Report,
    *,
    name: str,
    command: list[str],
    timeout: float = 120.0,
    require_no_secret_policy: bool = False,
) -> None:
    proc = _run(command, timeout=timeout)
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        report.add("REVISE", name, "Gate did not return JSON")
        report.data[name] = {
            "returncode": proc.returncode,
            "stdout_preview": proc.stdout[:500],
            "stderr_preview": proc.stderr[:500],
        }
        return
    status = str(payload.get("status") or "")
    report.data[name] = {
        "returncode": proc.returncode,
        "status": status,
        "next_actions": payload.get("next_actions") or [],
    }
    if isinstance(payload.get("secret_policy"), dict):
        report.data[name]["secret_policy"] = payload["secret_policy"]
    if require_no_secret_policy:
        violations = _secret_policy_violations(payload)
        if violations:
            report.add("REVISE", f"{name}.secret_policy", "Child gate violated no-secret policy: " + ", ".join(violations))
            return
    if proc.returncode == 0 and status == "PASS":
        report.add("PASS", name, "Gate returned PASS")
    else:
        report.add(status if status in {"BLOCKED", "REVISE"} else "REVISE", name, f"Gate returned {status or 'unknown'}")
        for action in payload.get("next_actions") or []:
            report.action(str(action))


def _plist_env(path: Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        data = plistlib.load(fh)
    env = data.get("EnvironmentVariables") if isinstance(data, dict) else {}
    return env if isinstance(env, dict) else {}


def check_gateway_launchd_timeout(
    report: Report,
    *,
    repo_plist: Path = PROJECT_HOME / "launchd/ai.hermes.gateway.plist",
    loaded_plist: Path = Path.home() / "Library/LaunchAgents/ai.hermes.gateway.plist",
) -> None:
    values: dict[str, float] = {}
    for label, path in (("repo", repo_plist), ("loaded", loaded_plist)):
        try:
            raw = str(_plist_env(path).get("HERMES_CODEX_BRIDGE_TIMEOUT") or "")
            values[label] = float(raw)
        except Exception:
            values[label] = 0.0
    report.data["gateway_launchd_timeout"] = values
    if all(value >= MIN_BRIDGE_TIMEOUT_SECONDS for value in values.values()):
        report.add("PASS", "launchd.gateway_bridge_timeout", "Repo and loaded Gateway LaunchAgents wait long enough for Codex Bridge tasks")
    else:
        report.add("REVISE", "launchd.gateway_bridge_timeout", "Gateway LaunchAgent bridge timeout must be at least 180 seconds")
        report.action("Set HERMES_CODEX_BRIDGE_TIMEOUT=180 in both launchd/ai.hermes.gateway.plist and ~/Library/LaunchAgents/ai.hermes.gateway.plist, then reload the service.")


def check_v1_visible_sidecar_archived(
    report: Report,
    *,
    launch_agent: Path = PROJECT_HOME / "launchd/ai.hermes.discord-agent-members.plist",
) -> None:
    try:
        with launch_agent.open("rb") as fh:
            data = plistlib.load(fh)
    except Exception as exc:
        report.add("REVISE", "sidecar.v1_archived", f"Could not read visible sidecar LaunchAgent plist: {exc}")
        return
    if not isinstance(data, dict):
        report.add("REVISE", "sidecar.v1_archived", "Visible sidecar LaunchAgent plist root must be a dictionary")
        return
    disabled = data.get("Disabled") is True
    keepalive_disabled = data.get("KeepAlive") is False
    run_at_load_disabled = data.get("RunAtLoad") is False
    report.data["single_gateway_bot_v1"] = {
        "visible_sidecar_required": False,
        "sidecar_launch_agent": str(launch_agent),
        "sidecar_launch_agent_disabled": disabled,
        "sidecar_keepalive_disabled": keepalive_disabled,
        "sidecar_run_at_load_disabled": run_at_load_disabled,
    }
    if disabled and keepalive_disabled and run_at_load_disabled:
        report.add("PASS", "sidecar.v1_archived", "Visible sidecar LaunchAgent is disabled; Single-Gateway-Bot V1 remains the active path")
    else:
        report.add("REVISE", "sidecar.v1_archived", "Visible sidecar LaunchAgent must stay disabled for Single-Gateway-Bot V1")
        report.action("Set Disabled=true, KeepAlive=false, and RunAtLoad=false in launchd/ai.hermes.discord-agent-members.plist, or run --require-visible-members only for the legacy diagnostic.")


def check_visible_member_gates(report: Report) -> None:
    _run_json_gate(
        report,
        name="route.preflight",
        command=[
            sys.executable,
            str(PROJECT_HOME / "scripts/hermes_discord_agent_members.py"),
            "route-preflight",
            "--json",
        ],
    )
    _run_json_gate(
        report,
        name="launchd.preflight",
        command=[
            sys.executable,
            str(PROJECT_HOME / "scripts/hermes_discord_agent_members.py"),
            "launchd-preflight",
            "--json",
        ],
    )


def _normalize_live_channel_ids(channel_ids: tuple[str, ...] | None) -> tuple[str, ...]:
    selected = channel_ids or DEFAULT_LIVE_PREFLIGHT_CHANNEL_IDS
    normalized: list[str] = []
    for channel_id in selected:
        clean = str(channel_id).strip()
        if clean and clean not in normalized:
            normalized.append(clean)
    return tuple(normalized)


def check_live_preflight_gates(report: Report, *, channel_ids: tuple[str, ...] | None = None) -> None:
    selected = _normalize_live_channel_ids(channel_ids)
    report.data["live_preflight_channel_ids"] = list(selected)
    invalid = [channel_id for channel_id in selected if not DISCORD_ID_RE.match(channel_id)]
    if not selected:
        report.add("REVISE", "live.preflight.channels", "At least one Discord channel ID is required for live preflight")
        return
    if invalid:
        report.add(
            "REVISE",
            "live.preflight.channels",
            "Live preflight channel IDs must be Discord snowflakes; invalid: " + ", ".join(invalid),
        )
        return
    for channel_id in selected:
        gate_name = "live.preflight" if len(selected) == 1 else f"live.preflight.{channel_id}"
        _run_json_gate(
            report,
            name=gate_name,
            command=[
                sys.executable,
                str(PROJECT_HOME / "scripts/discord_codex_live_preflight.py"),
                "--check-codex-bridge-health",
                "--channel-id",
                channel_id,
                "--json",
            ],
            timeout=180,
            require_no_secret_policy=True,
        )


def evaluate(
    *,
    live_preflight: bool = False,
    live_channel_ids: tuple[str, ...] | None = None,
    require_git_tracked: bool = False,
    require_visible_members: bool = False,
) -> Report:
    report = Report()
    check_source_files(report, require_git_tracked=require_git_tracked)
    check_manifest(
        report,
        require_visible_members=require_visible_members,
        required_agent_ids=OPERATOR_AGENT_IDS,
    )
    check_operator_workbench(report)
    _run_json_gate(
        report,
        name="operator_workbench.validator",
        command=[
            sys.executable,
            str(PROJECT_HOME / "scripts/operator_workbench_validate.py"),
            "--json",
        ],
        require_no_secret_policy=True,
    )
    check_gateway_launchd_timeout(report)
    if require_visible_members:
        report.add("INFO", "sidecar.v1_archived", "Skipped V1 sidecar archive check because legacy --require-visible-members was requested")
    else:
        check_v1_visible_sidecar_archived(report)
    _run_json_gate(
        report,
        name="factory.preflight",
        command=[
            sys.executable,
            str(PROJECT_HOME / "scripts/hermes_agent_factory.py"),
            "preflight",
            "--require-profiles",
            "--json",
        ],
    )
    _run_json_gate(
        report,
        name="fallback.preflight",
        command=[
            sys.executable,
            str(PROJECT_HOME / "scripts/hermes_discord_agent_members.py"),
            "fallback-preflight",
            "--json",
        ],
    )
    if require_visible_members:
        check_visible_member_gates(report)
    _run_json_gate(
        report,
        name="overlay.check",
        command=[
            sys.executable,
            str(PROJECT_HOME / "scripts/apply_codex_bridge_overlay.py"),
            "--check",
            "--json",
        ],
    )
    if live_preflight:
        check_live_preflight_gates(report, channel_ids=live_channel_ids)
    else:
        report.data["live_preflight_channel_ids"] = list(_normalize_live_channel_ids(live_channel_ids))
        report.add("INFO", "live.preflight", "Skipped; pass --live-preflight to run the no-secret live preflight gate")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-preflight", action="store_true", help="Run the no-secret Discord Codex Orchestrator live preflight gate")
    parser.add_argument(
        "--channel-id",
        action="append",
        dest="live_channel_ids",
        help=(
            "Discord channel ID for --live-preflight. May be repeated. "
            f"Default: {DEFAULT_LIVE_PREFLIGHT_CHANNEL_IDS[0]}."
        ),
    )
    parser.add_argument("--require-git-tracked", action="store_true", help="Require required source files to be tracked by git")
    parser.add_argument("--require-visible-members", action="store_true", help="Legacy diagnostic only: require real Discord client IDs and visible-member routing/sidecar metadata gates")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = evaluate(
        live_preflight=bool(args.live_preflight),
        live_channel_ids=tuple(args.live_channel_ids or DEFAULT_LIVE_PREFLIGHT_CHANNEL_IDS),
        require_git_tracked=bool(args.require_git_tracked),
        require_visible_members=bool(args.require_visible_members),
    )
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
