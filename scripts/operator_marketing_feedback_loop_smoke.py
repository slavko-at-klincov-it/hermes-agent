#!/usr/bin/env python3
"""Offline smoke for redacted performance feedback into the agentic loop.

This smoke proves the local side of the marketing feedback loop without real
connector credentials or live platform calls:

1. copy the Operator Workbench to a temporary Git worktree,
2. create one source-backed campaign sprint,
3. create no-secret connector metadata and a redacted metrics snapshot,
4. prove the local connector feedback contract is PASS while live connector
   auth remains BLOCKED,
5. create a `marketing-team-iteration` artifact that causally uses the
   redacted performance snapshot.

It does not read env/auth files, call connector APIs, publish, schedule, send,
export, mutate CRM/support systems, change ad budgets, or approve live actions.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = "2026-06-27"
DEFAULT_SOURCE_URL = "https://example.com/operator-marketing-feedback-loop-smoke"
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

if str(PROJECT_HOME) not in sys.path:
    sys.path.insert(0, str(PROJECT_HOME))

from scripts import operator_marketing_connector_readiness as connector_readiness  # noqa: E402
from scripts import operator_marketing_team_iteration as team_iteration  # noqa: E402
from scripts import operator_marketing_team_run as team_run  # noqa: E402
from scripts import operator_marketing_team_smoke as one_shot_smoke  # noqa: E402
from scripts import operator_workbench_validate as validator  # noqa: E402


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "connector_auth_attempted": False,
        "connector_http_attempted": False,
        "live_mutation_attempted": False,
        "customer_system_mutated": False,
        "customer_data_exported": False,
        "publish_attempted": False,
        "send_attempted": False,
        "schedule_attempted": False,
    }


def _claim_boundary(status: str) -> dict[str, Any]:
    safe_claim = (
        "Feedback-loop local smoke passed with redacted metrics and Workbench artifacts; no autonomous live "
        "marketing team, connector auth, or external action is proven."
        if status == "PASS"
        else "No safe feedback-loop marketing-team claim yet."
    )
    return {
        "complete_agentic_marketing_team": "BLOCKED",
        "safe_claim": safe_claim,
        "unsafe_claim": "Do not claim a complete autonomous/live marketing team from this feedback-loop smoke.",
        "execution_scope": "offline_workbench_feedback_loop_with_synthetic_redacted_metrics",
        "status_pass_meaning": (
            "PASS means a source-backed campaign sprint, redacted metrics snapshot, local feedback contract, "
            "feedback-backed iteration artifact, and Workbench validation passed while connector auth, Codex, "
            "Discord clients, human approval, and external actions were not live."
        ),
        "blocked_gates": COMPLETE_TEAM_BLOCKED_GATES,
    }


def _configured_connector_contract() -> dict[str, Any]:
    payload = connector_readiness.connector_template_payload()
    for connector_id, item in payload["connectors"].items():
        item["status"] = "configured"
        item["mode"] = "read_only"
        item["human_approval_required"] = True
        item["token_env"] = f"HERMES_MARKETING_{connector_id.upper().replace('-', '_')}_READ_TOKEN"
    return payload


def _redacted_performance_snapshot(*, date: str) -> dict[str, Any]:
    payload = connector_readiness.performance_snapshot_template_payload()
    payload["sample"] = False
    payload["snapshot_date"] = date
    payload["source"] = "synthetic_redacted_read_only_export"
    channel_priorities = {
        "linkedin": ("Double down on proof-led local-AI posts.", "Assign copywriter to strengthen the LinkedIn proof CTA."),
        "shorts": ("Shorts need a sharper first sentence.", "Assign social-distribution to cut one shorter hook variant."),
        "podcast": ("Toilet Talk topics with concrete tooling examples keep listeners longer.", "Assign podcast-producer to script one vLLM/RAG episode angle."),
        "newsletter": ("Newsletter readers click implementation checklists.", "Assign newsletter-editor to lead with the checklist format."),
        "website": ("Website proof sections drive qualified clicks.", "Assign growth-analytics to define the next read-only measurement check."),
        "seo": ("RAG safety keywords deserve a focused brief.", "Assign seo-content to refresh the FAQ cluster."),
        "ads": ("Paid traffic remains draft-only until approval, but proof assets can be ranked.", "Assign ads-planner to draft one no-launch variant."),
        "crm": ("CRM signals must stay aggregated and redacted.", "Assign revops-automation to draft a read-only routing concept."),
        "support": ("Support questions expose trust objections.", "Assign customer-insights to convert objections into a FAQ draft."),
    }
    for index, item in enumerate(payload["channels"], start=1):
        channel = str(item["channel"])
        decision, followup = channel_priorities.get(
            channel,
            (f"Use the redacted {channel} signal for the next draft iteration.", f"Assign one {channel} improvement task."),
        )
        item["window"] = "2026-W26"
        item["metrics"] = {
            "impressions": 900 + index * 17,
            "engagements": 80 + index * 5,
            "clicks": 12 + index,
            "leads": index % 3,
        }
        item["top_assets"] = [f"redacted-{channel}-asset-a", f"redacted-{channel}-asset-b"]
        item["decisions"] = [decision]
        item["followups"] = [followup]
    return payload


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _has_check(payload: dict[str, Any], name: str, status: str) -> bool:
    checks = payload.get("checks") if isinstance(payload.get("checks"), list) else []
    return any(isinstance(check, dict) and check.get("name") == name and check.get("status") == status for check in checks)


async def run_smoke(
    *,
    source_workbench: Path = DEFAULT_WORKBENCH,
    date: str = DEFAULT_DATE,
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

    temp_root = Path(tempfile.mkdtemp(prefix="hermes-marketing-feedback-loop-smoke-"))
    cleanup = not keep_temp
    try:
        workbench = temp_root / "HermesOperatorWorkbench"
        one_shot_smoke._copy_workbench(source_workbench, workbench)
        campaign = team_run.build_marketing_team_run(
            workbench=workbench,
            brief="Feedback-loop campaign sprint for local AI consulting and customer-safe RAG proof.",
            slug="feedback-loop-smoke",
            date=date,
            sources=[DEFAULT_SOURCE_URL],
            require_sources=True,
            overwrite=True,
        )
        connector_config = _write_json(temp_root / "marketing-connectors.json", _configured_connector_contract())
        performance_snapshot = _write_json(
            temp_root / "marketing-performance-snapshot.json",
            _redacted_performance_snapshot(date=date),
        )
        connector = connector_readiness.build_connector_readiness(
            connector_config=connector_config,
            performance_snapshot=performance_snapshot,
        )
        iteration = team_iteration.build_iteration(
            workbench=workbench,
            operator_note="Use redacted performance feedback for the next agentic revision; keep all live actions held.",
            performance_snapshot=performance_snapshot,
            require_runs=True,
            write_artifact=True,
            date=date,
            overwrite=True,
        )
        validation = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
        iteration_artifact = iteration.get("artifact") if isinstance(iteration.get("artifact"), dict) else {}
        artifact_path = workbench / str(iteration_artifact.get("relative_path") or "")
        artifact_text = artifact_path.read_text(encoding="utf-8") if artifact_path.is_file() else ""
        campaign_path = next(
            (str(item.get("relative_path") or "") for item in campaign.get("artifacts", []) if isinstance(item, dict) and item.get("type") == "campaign-sprint-pack"),
            "",
        )
        signals = [str(item) for item in iteration.get("revision_signals", []) if item]
        ok = (
            campaign.get("status") == "PASS"
            and connector.get("data", {}).get("local_feedback_contract_status") == "PASS"
            and _has_check(connector, "local_feedback.contract", "PASS")
            and connector.get("status") == "BLOCKED"
            and iteration.get("status") == "PASS"
            and iteration.get("performance_feedback", {}).get("status") == "PASS"
            and iteration.get("selected_run", {}).get("path") == campaign_path
            and any("Performance feedback" in signal for signal in signals)
            and "Redacted performance feedback is a causal input" in artifact_text
            and validation.get("status") == "PASS"
        )
        status = "PASS" if ok else "FAIL"
        return {
            "status": status,
            "workbench": str(workbench),
            "campaign": {
                "status": campaign.get("status"),
                "campaign_run_path": campaign_path,
                "artifact_count": len(campaign.get("artifacts", [])) if isinstance(campaign.get("artifacts"), list) else 0,
            },
            "connector_readiness": {
                "status": connector.get("status"),
                "local_feedback_contract_status": connector.get("data", {}).get("local_feedback_contract_status"),
                "live_auth_check": "PASS" if _has_check(connector, "connectors.live_auth_preflight", "BLOCKED") else "MISSING",
                "live_mutation_check": "PASS" if _has_check(connector, "connectors.live_mutation_preflight", "BLOCKED") else "MISSING",
            },
            "iteration": {
                "status": iteration.get("status"),
                "artifact": iteration_artifact,
                "performance_feedback": iteration.get("performance_feedback", {}),
                "selected_run_path": iteration.get("selected_run", {}).get("path") if isinstance(iteration.get("selected_run"), dict) else "",
                "revision_signal_count": len(signals),
                "performance_signal_count": len([signal for signal in signals if "Performance feedback" in signal]),
                "top_agents": [
                    str(item.get("agent") or "")
                    for item in (iteration.get("agent_assignments") if isinstance(iteration.get("agent_assignments"), list) else [])[:5]
                    if isinstance(item, dict)
                ],
            },
            "validator": {"status": validation.get("status")},
            "temp_root": str(temp_root) if keep_temp else "",
            "claim_boundary": _claim_boundary(status),
            "secret_policy": _secret_policy(),
        }
    finally:
        if cleanup:
            shutil.rmtree(temp_root, ignore_errors=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-workbench", type=Path, default=DEFAULT_WORKBENCH)
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--keep-temp", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = asyncio.run(
        run_smoke(
            source_workbench=args.source_workbench,
            date=str(args.date),
            keep_temp=bool(args.keep_temp),
        )
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        claim_boundary = payload.get("claim_boundary") if isinstance(payload.get("claim_boundary"), dict) else {}
        print(f"complete_agentic_marketing_team={claim_boundary.get('complete_agentic_marketing_team', 'BLOCKED')}")
        print(f"safe_claim={claim_boundary.get('safe_claim', 'No safe feedback-loop marketing-team claim yet.')}")
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
