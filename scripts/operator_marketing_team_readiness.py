#!/usr/bin/env python3
"""Fail-closed readiness audit for the Hermes marketing-team claim.

This script exists to prevent an inflated claim such as "the complete agentic
marketing team is done" when the current evidence only proves a local,
draft-only scaffold. It reads repository/workbench metadata and Markdown
artifacts only; it does not read env files, auth files, tokens, raw attachments,
or customer exports.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import operator_marketing_connector_readiness as connector_readiness
    import operator_marketing_live_target_command as target_command
    import operator_marketing_team_status as team_status
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_team_readiness in tests
    from scripts import operator_marketing_connector_readiness as connector_readiness  # type: ignore
    from scripts import operator_marketing_live_target_command as target_command  # type: ignore
    from scripts import operator_marketing_team_status as team_status  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_MANIFEST = PROJECT_HOME / "config/hermes-discord-agent-members.json"
DEFAULT_PROFILES_ROOT = PROJECT_HOME / "runtime" / "hermes" / "profiles"
DEFAULT_RUNTIME_CONFIG = PROJECT_HOME / "runtime" / "hermes" / "config.yaml"
DISCORD_ID_RE = re.compile(r"^\d{15,25}$")

REQUIRED_MARKETING_AGENT_IDS = (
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
WORKBENCH_ALIASES = (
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
TARGETS = ("complete-agentic-team", "local-agentic-loop", "draft-scaffold")
COMPLETE_TEAM_BLOCKED_GATES = [
    "non_simulated_codex_gateway_smoke",
    "read_only_connector_live_preflight",
    "signed_target_evidence",
    "final_live_acceptance_pack",
    "approved_live_connector_workflows",
    "performance_feedback",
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
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "raw_customer_files_read": False,
                "token_printed": False,
            },
        }


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml  # type: ignore

        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _run(cmd: list[str], *, cwd: Path = PROJECT_HOME, timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, check=False, capture_output=True, text=True, timeout=timeout)


def _git_is_tracked(path: str) -> bool:
    return _run(["git", "ls-files", "--error-unmatch", "--", path], timeout=10).returncode == 0


def _frontmatter_sources_have_url(path: Path) -> bool:
    try:
        frontmatter, _body = validator._parse_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return False
    return "http://" in frontmatter.get("sources", "") or "https://" in frontmatter.get("sources", "")


def _artifact_has_provenance(path: Path) -> bool:
    try:
        _frontmatter, body = validator._parse_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return False
    sections = validator._section_content(body)
    provenance = sections.get("Agentic Provenance", "")
    return "generation_mode:" in provenance and "live_codex_worker:" in provenance


def _date_value(value: Any) -> str:
    text = str(value or "").strip()
    return text if re.match(r"^\d{4}-\d{2}-\d{2}$", text) else ""


def _run_artifact_paths(workbench: Path, run: dict[str, Any]) -> list[Path]:
    paths: list[Path] = []
    run_path = workbench / str(run.get("path") or "")
    if run_path.is_file():
        paths.append(run_path)
        try:
            _frontmatter, body = validator._parse_frontmatter(run_path.read_text(encoding="utf-8", errors="replace"))
            sections = validator._section_content(body)
            manifest_paths = validator._manifest_paths(sections.get("Artifact Manifest", ""))
        except OSError:
            manifest_paths = []
    else:
        manifest_paths = []
    for rel in manifest_paths:
        if not rel or rel.startswith("/") or ".." in Path(rel).parts:
            continue
        target = workbench / rel
        if target.is_file():
            paths.append(target)
    return paths


def _check_manifest(report: Report, *, manifest_path: Path, profiles_root: Path) -> dict[str, Any]:
    manifest = _load_json(manifest_path)
    agents = manifest.get("agents") if isinstance(manifest.get("agents"), list) else []
    enabled = [agent for agent in agents if isinstance(agent, dict) and agent.get("enabled") is not False]
    by_id = {str(agent.get("id") or ""): agent for agent in enabled}
    missing_agents = [agent_id for agent_id in REQUIRED_MARKETING_AGENT_IDS if agent_id not in by_id]
    missing_profiles = [
        agent_id
        for agent_id in REQUIRED_MARKETING_AGENT_IDS
        if agent_id in by_id and not (profiles_root / str(by_id[agent_id].get("profile") or agent_id) / "profile.yaml").is_file()
    ]
    missing_client_ids = [
        agent_id
        for agent_id in REQUIRED_MARKETING_AGENT_IDS
        if agent_id in by_id and not str(by_id[agent_id].get("client_id") or "").strip()
    ]
    malformed_client_ids = [
        agent_id
        for agent_id in REQUIRED_MARKETING_AGENT_IDS
        if agent_id in by_id
        and str(by_id[agent_id].get("client_id") or "").strip()
        and not DISCORD_ID_RE.match(str(by_id[agent_id].get("client_id") or "").strip())
    ]
    report.data["manifest"] = {
        "path": str(manifest_path),
        "required_marketing_agents": list(REQUIRED_MARKETING_AGENT_IDS),
        "missing_agents": missing_agents,
        "missing_profiles": missing_profiles,
        "missing_client_ids": missing_client_ids,
        "malformed_client_ids": malformed_client_ids,
    }
    if missing_agents:
        report.add("REVISE", "draft_scaffold.agent_roster", "Marketing specialist agent(s) missing: " + ", ".join(missing_agents))
        report.action("Update config/hermes-discord-agent-members.json with every marketing specialist.")
    else:
        report.add("PASS", "draft_scaffold.agent_roster", f"{len(REQUIRED_MARKETING_AGENT_IDS)} marketing specialist agents are declared")
    if missing_profiles:
        report.add("REVISE", "draft_scaffold.profiles", "Marketing specialist profile(s) missing: " + ", ".join(missing_profiles))
        report.action("Run scripts/hermes_agent_factory.py apply --json, then rerun this readiness audit.")
    else:
        report.add("PASS", "draft_scaffold.profiles", "Marketing specialist Hermes profiles exist")
    if missing_client_ids:
        report.add(
            "INFO",
            "legacy_visible_discord_members",
            "Legacy visible-agent mode is optional for V1; missing Discord client_id values do not block Single-Gateway-Bot V1: " + ", ".join(missing_client_ids),
        )
        report.action("Legacy only: run scripts/operator_marketing_team_visible_agents.py --write-default-templates --json if visible specialist bots are separately approved later.")
    elif malformed_client_ids:
        report.add(
            "INFO",
            "legacy_visible_discord_members",
            "Legacy visible-agent Discord client_id values are malformed and ignored for V1: " + ", ".join(malformed_client_ids),
        )
    else:
        report.add("INFO", "legacy_visible_discord_members", "Legacy visible-agent Discord client IDs are configured, but V1 uses one Gateway bot")
    return by_id


def _check_workbench_aliases(report: Report, *, runtime_config: Path, workbench: Path) -> None:
    config = _load_yaml(runtime_config)
    router = config.get("codex_orchestrator") if isinstance(config.get("codex_orchestrator"), dict) else {}
    workdirs = router.get("project_workdirs") if isinstance(router.get("project_workdirs"), dict) else {}
    missing: list[str] = []
    wrong: list[str] = []
    not_dirty_allowed: list[str] = []
    for alias in WORKBENCH_ALIASES:
        value = workdirs.get(alias)
        if not value:
            missing.append(alias)
            continue
        if isinstance(value, dict):
            mapped = str(value.get("workdir") or value.get("path") or "")
            allow_dirty = bool(value.get("allow_dirty"))
        else:
            mapped = str(value)
            allow_dirty = bool(router.get("allow_dirty"))
        if mapped != str(workbench):
            wrong.append(alias)
        if not allow_dirty:
            not_dirty_allowed.append(alias)
    report.data["runtime_aliases"] = {
        "config": str(runtime_config),
        "missing": missing,
        "wrong": wrong,
        "not_dirty_allowed": not_dirty_allowed,
    }
    if missing or wrong or not_dirty_allowed:
        report.add("REVISE", "draft_scaffold.workbench_aliases", "Runtime config does not map every marketing alias to the Workbench with allow_dirty=true")
        report.action("Fix codex_orchestrator.project_workdirs for the marketing aliases.")
    else:
        report.add("PASS", "draft_scaffold.workbench_aliases", "Runtime config maps marketing aliases to the Workbench")


def _check_workbench(report: Report, *, workbench: Path) -> dict[str, Any]:
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    report.data["workbench_validation"] = {
        "status": validation.get("status"),
        "artifact_count": validation.get("data", {}).get("artifact_count") if isinstance(validation.get("data"), dict) else None,
    }
    if validation.get("status") == "PASS":
        report.add("PASS", "draft_scaffold.workbench_contract", "Workbench layout, templates, and no-secret policy validate")
    else:
        report.add("REVISE", "draft_scaffold.workbench_contract", "Workbench validator is not PASS")
        report.action("Run scripts/operator_workbench_validate.py --json and fix reported Workbench contract issues.")
    return validation


def _check_team_artifacts(report: Report, *, workbench: Path) -> dict[str, Any]:
    status_payload = team_status.build_status(workbench=workbench, require_runs=True)
    runs = status_payload.get("runs") if isinstance(status_payload.get("runs"), list) else []
    iterations = status_payload.get("iterations") if isinstance(status_payload.get("iterations"), list) else []
    approvals = status_payload.get("approvals") if isinstance(status_payload.get("approvals"), list) else []
    complete_runs = [run for run in runs if isinstance(run, dict) and not run.get("missing_types")]
    source_backed_runs = [
        run
        for run in complete_runs
        if _frontmatter_sources_have_url(workbench / str(run.get("path") or ""))
    ]
    live_approved_runs = [
        run
        for run in complete_runs
        if str(run.get("live_status") or "") == "approved_for_live"
    ]
    provenance_missing = sorted(
        {
            path.relative_to(workbench).as_posix()
            for run in complete_runs
            for path in _run_artifact_paths(workbench, run)
            if not _artifact_has_provenance(path)
        }
    )
    iteration_count = int(status_payload.get("iteration_count") or 0)
    approval_count = int(status_payload.get("approval_count") or 0)
    linked_iteration_paths = {
        str(iteration.get("source_run_path") or ""): str(iteration.get("path") or "")
        for iteration in iterations
        if isinstance(iteration, dict) and iteration.get("source_run_path") and iteration.get("path")
    }
    iteration_paths_by_run: dict[str, set[str]] = {}
    iterations_by_path: dict[str, dict[str, Any]] = {}
    for iteration in iterations:
        if not isinstance(iteration, dict):
            continue
        source_run = str(iteration.get("source_run_path") or "")
        iteration_path = str(iteration.get("path") or "")
        if not source_run or not iteration_path:
            continue
        iteration_paths_by_run.setdefault(source_run, set()).add(iteration_path)
        iterations_by_path[iteration_path] = iteration
    linked_approval_paths: dict[str, str] = {}
    linked_approval_iteration_paths: dict[str, str] = {}
    invalid_approval_boundary_paths: list[str] = []
    approval_iteration_link_errors: list[str] = []
    for approval in approvals:
        if not isinstance(approval, dict):
            continue
        source_run = str(approval.get("source_run_path") or "")
        source_iteration = str(approval.get("source_iteration_path") or "")
        selected_asset = str(approval.get("selected_asset_path") or "")
        approval_path = str(approval.get("path") or "")
        if not source_run or not selected_asset or not approval_path:
            continue
        matching_run = next((run for run in complete_runs if str(run.get("path") or "") == source_run), {})
        manifest_artifacts = matching_run.get("manifest_artifacts") if isinstance(matching_run.get("manifest_artifacts"), list) else []
        manifest_paths = {
            str(record.get("relative_path") or "")
            for record in manifest_artifacts
            if isinstance(record, dict) and record.get("relative_path")
        }
        if selected_asset in manifest_paths:
            if str(approval.get("claim_boundary_status") or "").upper() == "PASS":
                valid_iteration_paths = iteration_paths_by_run.get(source_run, set())
                if not source_iteration:
                    approval_iteration_link_errors.append(
                        f"{approval_path}: approval pack must reference the source-run iteration"
                    )
                elif source_iteration not in valid_iteration_paths:
                    approval_iteration_link_errors.append(
                        f"{approval_path}: approval iteration {source_iteration} does not match an iteration for {source_run}"
                    )
                else:
                    linked_approval_paths[source_run] = approval_path
                    linked_approval_iteration_paths[source_run] = source_iteration
            else:
                invalid_approval_boundary_paths.append(approval_path)
    causal_run_paths = sorted(
        str(run.get("path") or "")
        for run in source_backed_runs
        if str(run.get("path") or "") in linked_iteration_paths
        and str(run.get("path") or "") in linked_approval_paths
    )
    iterations_by_run = {
        str(iteration.get("source_run_path") or ""): iteration
        for iteration in iterations
        if isinstance(iteration, dict) and iteration.get("source_run_path")
    }
    approvals_by_run = {
        str(approval.get("source_run_path") or ""): approval
        for approval in approvals
        if isinstance(approval, dict) and approval.get("source_run_path")
    }
    approvals_by_path = {
        str(approval.get("path") or ""): approval
        for approval in approvals
        if isinstance(approval, dict) and approval.get("path")
    }
    chronology_errors: list[str] = []
    chronological_causal_run_paths: list[str] = []
    for run in source_backed_runs:
        run_path = str(run.get("path") or "")
        if run_path not in causal_run_paths:
            continue
        iteration = iterations_by_path.get(linked_approval_iteration_paths.get(run_path, ""), iterations_by_run.get(run_path, {}))
        approval = approvals_by_path.get(linked_approval_paths.get(run_path, ""), approvals_by_run.get(run_path, {}))
        run_date = _date_value(run.get("date"))
        iteration_date = _date_value(iteration.get("date") if isinstance(iteration, dict) else "")
        approval_date = _date_value(approval.get("date") if isinstance(approval, dict) else "")
        if not run_date or not iteration_date or not approval_date:
            chronology_errors.append(f"{run_path}: missing run/iteration/approval date")
            continue
        if run_date <= iteration_date <= approval_date:
            chronological_causal_run_paths.append(run_path)
        else:
            chronology_errors.append(
                f"{run_path}: chronology must be run <= iteration <= approval, got {run_date} <= {iteration_date} <= {approval_date}"
            )
    report.data["team_status"] = {
        "status": status_payload.get("status"),
        "run_count": status_payload.get("run_count"),
        "complete_run_count": len(complete_runs),
        "source_backed_run_count": len(source_backed_runs),
        "iteration_count": iteration_count,
        "approval_count": approval_count,
        "linked_iteration_count": len(linked_iteration_paths),
        "linked_approval_count": len(linked_approval_paths),
        "linked_approval_iteration_count": len(linked_approval_iteration_paths),
        "invalid_approval_boundary_paths": invalid_approval_boundary_paths,
        "approval_iteration_link_errors": approval_iteration_link_errors,
        "causal_loop_run_count": len(causal_run_paths),
        "causal_loop_run_paths": causal_run_paths,
        "chronological_causal_loop_run_count": len(chronological_causal_run_paths),
        "chronological_causal_loop_run_paths": chronological_causal_run_paths,
        "chronology_errors": chronology_errors,
        "live_approved_run_count": len(live_approved_runs),
        "provenance_missing": provenance_missing,
        "errors": status_payload.get("errors") or [],
    }
    team_status_state = str(status_payload.get("status") or "").upper()
    team_status_errors = [str(item) for item in (status_payload.get("errors") or [])]
    if team_status_state != "PASS":
        message = "Team-Status dashboard is not PASS"
        if team_status_errors:
            message += ": " + "; ".join(team_status_errors[:6])
        report.add("REVISE", "local_agentic_loop.team_status", message)
        report.action(
            "Run scripts/operator_marketing_team_status.py --require-runs --json and repair reported dashboard artifacts before claiming local loop readiness."
        )
    else:
        report.add(
            "PASS",
            "local_agentic_loop.team_status",
            "Team-Status dashboard validates displayed runs, iterations, and approval packs",
        )
    if not complete_runs:
        report.add("REVISE", "local_agentic_loop.campaign_package", "No complete marketing-team campaign package exists in the Workbench")
        report.action("Create a source-backed campaign sprint with scripts/operator_marketing_team_run.py --require-sources --source <url> --json.")
    else:
        report.add("PASS", "local_agentic_loop.campaign_package", f"{len(complete_runs)} complete campaign package(s) exist")
    if complete_runs and not source_backed_runs:
        report.add("REVISE", "local_agentic_loop.source_discipline", "Complete campaign packages exist but none has URL sources in frontmatter")
        report.action("Create or refresh a campaign run with URL sources before using it as current technical marketing evidence.")
    elif source_backed_runs:
        report.add("PASS", "local_agentic_loop.source_discipline", f"{len(source_backed_runs)} complete campaign package(s) are source-backed")
    if provenance_missing:
        report.add(
            "REVISE",
            "local_agentic_loop.provenance",
            "Campaign artifacts are missing Agentic Provenance sections: " + ", ".join(provenance_missing[:6]),
        )
        report.action("Regenerate or update campaign artifacts so every role output records generation_mode and live_codex_worker provenance.")
    elif complete_runs:
        report.add("PASS", "local_agentic_loop.provenance", "Complete campaign artifacts include machine-checkable provenance")
    if iteration_count <= 0:
        report.add("REVISE", "local_agentic_loop.feedback_iteration", "No marketing-team iteration artifact exists; the loop is not yet agentic beyond first-pass draft generation")
        report.action("Run scripts/operator_marketing_team_iteration.py --require-runs --write-artifact --json after a campaign sprint.")
    elif not any(str(run.get("path") or "") in linked_iteration_paths for run in source_backed_runs):
        report.add("REVISE", "local_agentic_loop.feedback_iteration", "Iteration artifacts exist but none references a complete source-backed campaign run")
        report.action("Run scripts/operator_marketing_team_iteration.py --require-runs --write-artifact --json after the source-backed campaign sprint.")
    else:
        report.add("PASS", "local_agentic_loop.feedback_iteration", f"{len(linked_iteration_paths)} iteration artifact(s) reference source runs")
    if approval_count <= 0:
        report.add("REVISE", "local_agentic_loop.human_approval_bridge", "No marketing approval pack exists")
        report.action("Run scripts/operator_marketing_approval_pack.py --require-runs --write-artifact --json for human review.")
    elif invalid_approval_boundary_paths:
        report.add(
            "REVISE",
            "local_agentic_loop.human_approval_bridge",
            "Approval packs select source-run assets but are missing the draft-only claim boundary: "
            + ", ".join(invalid_approval_boundary_paths[:6]),
        )
        report.action("Regenerate approval packs with scripts/operator_marketing_approval_pack.py --require-runs --write-artifact --overwrite --json so explicit_operator_approval remains blocked.")
    elif not any(str(run.get("path") or "") in linked_approval_paths for run in source_backed_runs):
        report.add("REVISE", "local_agentic_loop.human_approval_bridge", "Approval packs exist but none selects an asset from a complete source-backed campaign run")
        report.action("Run scripts/operator_marketing_approval_pack.py --require-runs --write-artifact --json after the source-backed campaign sprint.")
    else:
        report.add("PASS", "local_agentic_loop.human_approval_bridge", f"{len(linked_approval_paths)} approval pack artifact(s) reference source runs")
    if source_backed_runs and approval_iteration_link_errors:
        report.add(
            "REVISE",
            "local_agentic_loop.causal_chain",
            "Approval packs are not linked to the source-run iteration: "
            + "; ".join(approval_iteration_link_errors[:4]),
        )
        report.action("Regenerate approval packs after the iteration with scripts/operator_marketing_approval_pack.py --require-runs --write-artifact --overwrite --json.")
    elif source_backed_runs and causal_run_paths and not chronology_errors:
        report.add("PASS", "local_agentic_loop.causal_chain", f"{len(causal_run_paths)} source-backed run(s) have linked chronological iteration and approval artifacts")
    elif source_backed_runs and causal_run_paths:
        report.add("REVISE", "local_agentic_loop.causal_chain", "Linked loop artifacts are not chronological: " + "; ".join(chronology_errors[:4]))
        report.action("Regenerate the campaign, iteration, and approval pack in causal order with current dates.")
    elif source_backed_runs:
        report.add("REVISE", "local_agentic_loop.causal_chain", "No source-backed campaign run has both a linked iteration and a linked approval pack")
        report.action("Run scripts/operator_marketing_agentic_cycle.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --brief <brief> --source <url> --json to create the local agentic loop in one pass.")
    if live_approved_runs:
        report.add("REVISE", "safety.draft_only_boundary", "A run appears approved for live action even though V1 is draft-only")
        report.action("Keep V1 runs blocked until a separate live workflow exists.")
    else:
        report.add("PASS", "safety.draft_only_boundary", "No campaign run is approved for live action")
    return status_payload


def _check_gate_scripts(report: Report) -> None:
    required = (
        "scripts/operator_marketing_team_smoke.py",
        "scripts/operator_marketing_team_loop_smoke.py",
        "scripts/operator_marketing_agentic_cycle.py",
        "scripts/operator_marketing_team_live_codex_smoke.py",
        "scripts/operator_marketing_team_visible_agents.py",
        "scripts/operator_marketing_visible_dispatch_smoke.py",
        "scripts/operator_marketing_visible_pilot_drill.py",
        "scripts/operator_marketing_connector_readiness.py",
        "scripts/operator_marketing_connector_pilot_drill.py",
        "scripts/operator_marketing_connector_live_preflight.py",
        "scripts/operator_marketing_feedback_loop_smoke.py",
        "scripts/operator_marketing_daily_brief_smoke.py",
        "scripts/operator_solo_operator_workday_smoke.py",
        "scripts/operator_marketing_team_readiness.py",
        "scripts/operator_marketing_live_acceptance_pack.py",
        "scripts/operator_marketing_live_activation_runbook.py",
        "scripts/operator_marketing_live_activation_runner.py",
        "scripts/operator_marketing_live_handoff_pack.py",
        "scripts/operator_marketing_live_input_doctor.py",
        "scripts/operator_marketing_live_target_bootstrap.py",
        "scripts/operator_marketing_live_evidence_bundle.py",
        "scripts/operator_marketing_live_target_runner.py",
    )
    missing = [rel for rel in required if not (PROJECT_HOME / rel).is_file()]
    untracked = [rel for rel in required if (PROJECT_HOME / rel).is_file() and not _git_is_tracked(rel)]
    report.data["gate_scripts"] = {"required": list(required), "missing": missing, "untracked": untracked}
    if missing:
        report.add("REVISE", "draft_scaffold.offline_gates", "Required offline gate script(s) are missing: " + ", ".join(missing))
    else:
        report.add("PASS", "draft_scaffold.offline_gates", "Offline campaign, Discord-facing agentic loop, redacted feedback loop, agentic cycle, daily, Workday, readiness, live acceptance pack, live activation runbook/runner, live handoff pack, live input doctor, live target bootstrap, live evidence bundle, live target runner, fail-closed live Codex, visible-agent setup, visible dispatch smoke, visible pilot drill, connector feedback, connector pilot drill, and connector live-preflight gates exist")
    if untracked:
        report.add("INFO", "release_packaging.git_tracked", f"{len(untracked)} readiness-related gate script(s) are not tracked yet")
        report.action("Stage/commit the durable Solo-Operator source files before release packaging.")
    else:
        report.add("PASS", "release_packaging.git_tracked", "Readiness-related gate scripts are tracked by git")


def _add_target_only_complete_gates(report: Report) -> None:
    connector_config = connector_readiness.DEFAULT_CONNECTOR_TEMPLATE
    performance_snapshot = connector_readiness.DEFAULT_PERFORMANCE_TEMPLATE
    connector_payload = connector_readiness.build_connector_readiness(
        connector_config=connector_config if connector_config.is_file() else None,
        performance_snapshot=performance_snapshot if performance_snapshot.is_file() else None,
    )
    report.data["connector_readiness"] = {
        "status": connector_payload.get("status"),
        "connector_config": str(connector_config),
        "connector_config_exists": connector_config.is_file(),
        "performance_snapshot": str(performance_snapshot),
        "performance_snapshot_exists": performance_snapshot.is_file(),
        "local_feedback_contract_status": connector_payload.get("data", {}).get("local_feedback_contract_status") if isinstance(connector_payload.get("data"), dict) else None,
        "secret_policy": connector_payload.get("secret_policy"),
    }
    report.add(
        "BLOCKED",
        "complete_team.live_discord_worker",
        "Real Discord worker smoke is target-only until explicit operator intent and suitable credentials are available",
    )
    report.add(
        "BLOCKED",
        "complete_team.connector_mutations",
        "Publishing, scheduling, customer sends, CRM/analytics/ads mutations, and connector auth intentionally have no approved live workflow in V1; use operator_marketing_connector_readiness.py for no-secret connector setup evidence and operator_marketing_connector_live_preflight.py for explicit read-only live preflight",
    )
    report.add(
        "BLOCKED",
        "complete_team.performance_feedback",
        "Closed-loop performance feedback from real channels is not available until a redacted read-only metrics snapshot and approved connector preflights exist",
    )
    report.action("Run scripts/operator_marketing_connector_readiness.py --write-default-templates --json, fill no-secret connector metadata and redacted metrics, rerun scripts/operator_marketing_connector_readiness.py --json, then run scripts/operator_marketing_connector_live_preflight.py --write-default-template --json and enable it only after explicit operator approval and credentials.")
    report.action("Run scripts/operator_marketing_live_activation_runbook.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --write-runbook --overwrite --json to generate the ordered target-environment activation sequence.")
    report.action("Run scripts/operator_marketing_live_activation_runner.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --write-report --overwrite --json to execute the no-secret activation status loop and identify the next target-only command.")
    report.action("Run scripts/operator_marketing_live_handoff_pack.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --write-report --overwrite --json to generate the operator input handoff pack for the remaining target-only gates.")
    report.action("Run scripts/operator_marketing_live_target_bootstrap.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --write-missing-templates --write-report --json to create missing no-secret target templates and one bootstrap report without overwriting filled inputs.")
    report.action("Run scripts/operator_marketing_live_input_doctor.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --write-report --overwrite --json after filling target input files to verify no-secret files and private env metadata before live validation.")
    report.action(
        "Run runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_evidence_signature.py --create-keypair --private-key secrets/hermes/marketing-live-evidence-ed25519-signing-key.pem --public-key config/hermes/marketing-live-evidence-ed25519-public.pem --json once in the target environment before signed live evidence capture."
    )
    report.action(
        "Run "
        + target_command.guarded_target_runner_command(workbench=DEFAULT_WORKBENCH)
        + " only in the target environment after explicit operator approval; the runner uses the Single-Gateway Discord smoke and signed redacted evidence."
    )
    report.action(
        "Run runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_evidence_bundle.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --evidence-public-key config/hermes/marketing-live-evidence-ed25519-public.pem --require-signature --bundle-output runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json --write-report --overwrite --json after saving redacted signed target-only JSON outputs."
    )
    report.action(
        "Run runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_acceptance_pack.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --evidence-bundle runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json --evidence-public-key config/hermes/marketing-live-evidence-ed25519-public.pem --write-report --overwrite --json before any complete marketing-team claim."
    )


def _tier_status(checks: list[Check], prefix: str) -> str:
    selected = [check.status for check in checks if check.name.startswith(prefix)]
    if not selected:
        return "PASS"
    if "REVISE" in selected:
        return "REVISE"
    if "BLOCKED" in selected:
        return "BLOCKED"
    return "PASS"


def _safe_claim(*, draft_status: str, local_loop_status: str, complete_status: str) -> str:
    if complete_status == "PASS":
        return "Complete live agentic marketing team is proven by target-environment evidence."
    if local_loop_status == "PASS":
        return "Local source-backed draft loop is ready for human review; no agentic AI method, live Hermes agents, or external action is proven."
    if draft_status == "PASS":
        return "Local draft scaffold and gate contracts are present; no agentic AI method, Hermes agents, or live team is proven."
    return "No safe marketing-team readiness claim yet."


def build_readiness(
    *,
    workbench: Path = DEFAULT_WORKBENCH,
    manifest: Path = DEFAULT_MANIFEST,
    profiles_root: Path = DEFAULT_PROFILES_ROOT,
    runtime_config: Path = DEFAULT_RUNTIME_CONFIG,
    target: str = "complete-agentic-team",
) -> dict[str, Any]:
    if target not in TARGETS:
        raise ValueError("target must be one of: " + ", ".join(TARGETS))
    report = Report()
    workbench = workbench.expanduser()
    _check_manifest(report, manifest_path=manifest.expanduser(), profiles_root=profiles_root.expanduser())
    _check_workbench(report, workbench=workbench)
    _check_workbench_aliases(report, runtime_config=runtime_config.expanduser(), workbench=workbench)
    _check_team_artifacts(report, workbench=workbench)
    _check_gate_scripts(report)
    _add_target_only_complete_gates(report)
    payload = report.as_dict()
    draft_status = _tier_status(report.checks, "draft_scaffold.")
    local_loop_status = _tier_status(report.checks, "local_agentic_loop.")
    complete_status = _tier_status(report.checks, "complete_team.")
    if local_loop_status == "PASS" and _tier_status(report.checks, "safety.") != "PASS":
        local_loop_status = "REVISE"
    payload["tiers"] = {
        "draft_scaffold": draft_status,
        "local_agentic_loop": local_loop_status,
        "complete_agentic_marketing_team": complete_status,
    }
    target_to_tier = {
        "draft-scaffold": draft_status,
        "local-agentic-loop": local_loop_status,
        "complete-agentic-team": complete_status if report.status != "REVISE" else "REVISE",
    }
    target_status = target_to_tier[target]
    payload["claim_boundary"] = {
        "complete_agentic_marketing_team": complete_status,
        "local_draft_loop_complete": local_loop_status == "PASS",
        "agentic_ai_method_proven": False,
        "hermes_agents_executed": False,
        "safe_claim": _safe_claim(
            draft_status=draft_status,
            local_loop_status=local_loop_status,
            complete_status=complete_status,
        ),
        "unsafe_claim": "Do not claim a complete high-complexity autonomous/visible/live marketing team unless complete_agentic_marketing_team is PASS.",
        "current_target": target,
        "current_target_status": target_status,
        "status_pass_meaning": (
            "PASS is scoped to the selected target tier only; it does not imply complete_agentic_marketing_team=PASS, agentic_ai_method_proven=true, or hermes_agents_executed=true."
            if target_status == "PASS" and complete_status != "PASS"
            else "PASS means the selected target tier is proven by the available evidence."
        ),
        "blocked_gates": [] if complete_status == "PASS" else COMPLETE_TEAM_BLOCKED_GATES,
    }
    payload["status"] = target_status
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--profiles-root", default=str(DEFAULT_PROFILES_ROOT))
    parser.add_argument("--runtime-config", default=str(DEFAULT_RUNTIME_CONFIG))
    parser.add_argument("--target", choices=TARGETS, default="complete-agentic-team")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_readiness(
        workbench=Path(args.workbench),
        manifest=Path(args.manifest),
        profiles_root=Path(args.profiles_root),
        runtime_config=Path(args.runtime_config),
        target=str(args.target),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        for name, value in payload.get("tiers", {}).items():
            print(f"{name}={value}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe marketing-team readiness claim yet.')}")
        for action in payload.get("next_actions", [])[:8]:
            print(f"- {action}")
    return 0 if payload.get("status") == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
