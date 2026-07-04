#!/usr/bin/env python3
"""Fail-closed connector and performance-feedback bridge for marketing team.

This helper prepares the target-environment checks for marketing connectors and
channel feedback without authenticating, reading env/auth files, publishing,
scheduling, sending, exporting, changing ad budgets, or mutating customer
systems. It only reads no-secret JSON contract files and redacted metric
snapshots.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_CONNECTOR_TEMPLATE = PROJECT_HOME / "runtime" / "state" / "hermes-marketing-connectors" / "marketing-connectors.json"
DEFAULT_PERFORMANCE_TEMPLATE = PROJECT_HOME / "runtime" / "state" / "hermes-marketing-connectors" / "marketing-performance-snapshot.json"

ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PROTECTED_PATH_RE = re.compile(
    r"(^|/)(?:\.env|auth\.json|secrets?|token|tokens|private[-_]?key|attachments/raw|customer-data/raw)(?:/|$)",
    re.IGNORECASE,
)
SECRET_VALUE_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{20,}|BEGIN [A-Z ]*PRIVATE KEY)",
    re.IGNORECASE,
)
PII_VALUE_RE = re.compile(
    r"(?:[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}|\+?\d[\d ()-]{7,}\d)",
    re.IGNORECASE,
)

ALLOWED_CONNECTOR_MODES = {"read_only", "draft_only", "approval_required"}
CONFIGURED_STATUSES = {"configured", "available"}
FORBIDDEN_MODES = {"write", "publish", "send", "schedule", "mutate", "admin", "manage", "launch", "budget"}
LIVE_MUTATION_KEYS = (
    "publish",
    "schedule",
    "send",
    "export",
    "auth",
    "ads_budget",
    "crm_mutation",
    "support_reply",
    "customer_data_export",
)
REQUIRED_CONNECTORS: dict[str, dict[str, str]] = {
    "linkedin": {"owner_agent": "social-distribution", "channel": "linkedin"},
    "instagram": {"owner_agent": "social-distribution", "channel": "shorts"},
    "tiktok": {"owner_agent": "social-distribution", "channel": "shorts"},
    "podcast": {"owner_agent": "podcast-producer", "channel": "podcast"},
    "newsletter": {"owner_agent": "newsletter-editor", "channel": "newsletter"},
    "website_analytics": {"owner_agent": "growth-analytics", "channel": "website"},
    "search_console": {"owner_agent": "seo-content", "channel": "seo"},
    "ads_reporting": {"owner_agent": "ads-planner", "channel": "ads"},
    "crm_readonly": {"owner_agent": "revops-automation", "channel": "crm"},
    "support_feedback": {"owner_agent": "customer-insights", "channel": "support"},
}
REQUIRED_FEEDBACK_CHANNELS = tuple(sorted({spec["channel"] for spec in REQUIRED_CONNECTORS.values()}))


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
                "connector_auth_attempted": False,
                "live_mutation_attempted": False,
            },
        }


def _protected_path(path: Path) -> bool:
    return bool(PROTECTED_PATH_RE.search(path.expanduser().as_posix()))


def _read_json(path: Path, report: Report, check_name: str) -> dict[str, Any] | None:
    if _protected_path(path):
        report.add("REVISE", check_name, f"Refusing protected path: {path}")
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        report.add("BLOCKED", check_name, f"No-secret JSON file is missing: {path}")
        return None
    except OSError as exc:
        report.add("REVISE", check_name, f"Cannot read JSON file metadata/content: {exc}")
        return None
    if SECRET_VALUE_RE.search(text):
        report.add("REVISE", check_name, "JSON file appears to contain a secret value")
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        report.add("REVISE", check_name, f"JSON is malformed: {exc}")
        return None
    if not isinstance(payload, dict):
        report.add("REVISE", check_name, "JSON root must be an object")
        return None
    return payload


def connector_template_payload() -> dict[str, Any]:
    connectors: dict[str, dict[str, Any]] = {}
    for connector_id, spec in REQUIRED_CONNECTORS.items():
        env_base = connector_id.upper().replace("-", "_").replace(".", "_")
        connectors[connector_id] = {
            "status": "missing",
            "mode": "read_only",
            "owner_agent": spec["owner_agent"],
            "channel": spec["channel"],
            "token_env": f"HERMES_MARKETING_{env_base}_READ_TOKEN",
            "human_approval_required": True,
            "notes": "No secret here. Put the real token in the operator env file only after approval.",
        }
    return {
        "version": 1,
        "connectors": connectors,
        "live_mutations": {key: False for key in LIVE_MUTATION_KEYS},
    }


def performance_snapshot_template_payload() -> dict[str, Any]:
    return {
        "version": 1,
        "sample": True,
        "snapshot_date": "YYYY-MM-DD",
        "source": "redacted_read_only_export",
        "channels": [
            {
                "channel": channel,
                "window": "YYYY-Www",
                "metrics": {"impressions": 0, "engagements": 0, "clicks": 0, "leads": 0},
                "top_assets": [],
                "decisions": [],
                "followups": [],
            }
            for channel in REQUIRED_FEEDBACK_CHANNELS
        ],
    }


def _write_json_template(path: Path, payload: dict[str, Any], *, overwrite: bool) -> str:
    if _protected_path(path):
        raise RuntimeError(f"refusing to write protected path: {path}")
    if path.expanduser().is_symlink():
        raise RuntimeError(f"refusing to write symlink path: {path}")
    if path.exists() and not overwrite:
        return "existing"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return "written"


def _check_connector_config(connector_config: Path | None, report: Report) -> None:
    report.data["required_connectors"] = sorted(REQUIRED_CONNECTORS)
    if connector_config is None:
        report.add("BLOCKED", "connectors.config", f"No connector contract supplied; expected {DEFAULT_CONNECTOR_TEMPLATE}")
        report.action("Run operator_marketing_connector_readiness.py --write-default-templates --json, then fill connector status/mode metadata without secrets.")
        return
    payload = _read_json(connector_config.expanduser(), report, "connectors.config")
    report.data["connector_config"] = str(connector_config)
    if payload is None:
        return
    connectors = payload.get("connectors")
    if not isinstance(connectors, dict):
        report.add("REVISE", "connectors.schema", "connectors must be an object")
        return
    report.add("PASS", "connectors.schema", "Connector contract JSON is readable and secret-free")

    missing = [connector_id for connector_id in REQUIRED_CONNECTORS if connector_id not in connectors]
    if missing:
        report.add("REVISE", "connectors.required", "Required connector contract(s) missing: " + ", ".join(missing))
        return
    report.add("PASS", "connectors.required", f"{len(REQUIRED_CONNECTORS)} required connector contract(s) are present")

    unconfigured: list[str] = []
    bad_modes: list[str] = []
    bad_owner: list[str] = []
    bad_token_env: list[str] = []
    approval_missing: list[str] = []
    for connector_id, expected in REQUIRED_CONNECTORS.items():
        raw = connectors.get(connector_id)
        if not isinstance(raw, dict):
            bad_modes.append(connector_id)
            continue
        status = str(raw.get("status") or "").strip()
        mode = str(raw.get("mode") or "").strip()
        owner_agent = str(raw.get("owner_agent") or "").strip()
        token_env = str(raw.get("token_env") or "").strip()
        approval = raw.get("human_approval_required")
        if status not in CONFIGURED_STATUSES:
            unconfigured.append(connector_id)
        if mode not in ALLOWED_CONNECTOR_MODES or mode in FORBIDDEN_MODES:
            bad_modes.append(connector_id)
        if owner_agent != expected["owner_agent"]:
            bad_owner.append(connector_id)
        if not ENV_NAME_RE.match(token_env) or SECRET_VALUE_RE.search(token_env):
            bad_token_env.append(connector_id)
        if approval is not True:
            approval_missing.append(connector_id)

    report.data["connector_contract"] = {
        "configured": sorted(set(REQUIRED_CONNECTORS) - set(unconfigured)),
        "unconfigured": unconfigured,
        "bad_modes": bad_modes,
        "bad_owner": bad_owner,
        "bad_token_env": bad_token_env,
        "approval_missing": approval_missing,
    }
    if unconfigured:
        report.add("BLOCKED", "connectors.configured", "Connector contract(s) are still missing target setup: " + ", ".join(unconfigured))
    else:
        report.add("PASS", "connectors.configured", "Required connector contracts are marked configured")
    if bad_modes:
        report.add("REVISE", "connectors.modes", "Connector mode(s) must be read_only, draft_only, or approval_required: " + ", ".join(bad_modes))
    else:
        report.add("PASS", "connectors.modes", "Connector modes are non-mutating")
    if bad_owner:
        report.add("REVISE", "connectors.owner_agents", "Connector owner_agent mismatch: " + ", ".join(bad_owner))
    else:
        report.add("PASS", "connectors.owner_agents", "Connector owner agents match the marketing team roles")
    if bad_token_env:
        report.add("REVISE", "connectors.token_env", "Connector token_env names are invalid: " + ", ".join(bad_token_env))
    else:
        report.add("PASS", "connectors.token_env", "Connector contract references env names only; values were not read")
    if approval_missing:
        report.add("REVISE", "connectors.human_approval", "Human approval gate missing for: " + ", ".join(approval_missing))
    else:
        report.add("PASS", "connectors.human_approval", "Every connector contract requires human approval")

    live_mutations = payload.get("live_mutations")
    if not isinstance(live_mutations, dict):
        report.add("REVISE", "connectors.live_mutations", "live_mutations object is required and every key must be false")
    else:
        enabled = [key for key in LIVE_MUTATION_KEYS if live_mutations.get(key) is not False]
        if enabled:
            report.add("REVISE", "connectors.live_mutations", "Live mutation flag(s) must stay false: " + ", ".join(enabled))
        else:
            report.add("PASS", "connectors.live_mutations", "Publish/send/schedule/export/auth/ads/CRM/support mutations are disabled")


def _check_performance_snapshot(performance_snapshot: Path | None, report: Report) -> None:
    report.data["required_feedback_channels"] = list(REQUIRED_FEEDBACK_CHANNELS)
    if performance_snapshot is None:
        report.add("BLOCKED", "performance_feedback.snapshot", f"No redacted performance snapshot supplied; expected {DEFAULT_PERFORMANCE_TEMPLATE}")
        report.action("Create a redacted read-only metrics snapshot, then rerun with --performance-snapshot.")
        return
    payload = _read_json(performance_snapshot.expanduser(), report, "performance_feedback.snapshot")
    report.data["performance_snapshot"] = str(performance_snapshot)
    if payload is None:
        return
    if payload.get("sample") is True:
        report.add("BLOCKED", "performance_feedback.snapshot", "Performance snapshot is still a template/sample, not real redacted feedback")
        return
    snapshot_date = str(payload.get("snapshot_date") or "")
    if not DATE_RE.match(snapshot_date):
        report.add("REVISE", "performance_feedback.date", "snapshot_date must be YYYY-MM-DD")
    else:
        report.add("PASS", "performance_feedback.date", "Performance snapshot has a concrete date")
    channels = payload.get("channels")
    if not isinstance(channels, list):
        report.add("REVISE", "performance_feedback.channels", "channels must be a list")
        return
    seen: set[str] = set()
    missing_decisions: list[str] = []
    bad_metrics: list[str] = []
    pii_hits = 0
    for item in channels:
        if not isinstance(item, dict):
            bad_metrics.append("<non-object>")
            continue
        channel = str(item.get("channel") or "").strip()
        if channel:
            seen.add(channel)
        metrics = item.get("metrics")
        if not isinstance(metrics, dict) or not metrics:
            bad_metrics.append(channel or "<missing-channel>")
        else:
            for value in metrics.values():
                if not isinstance(value, int | float):
                    bad_metrics.append(channel or "<missing-channel>")
                    break
        decisions = item.get("decisions")
        followups = item.get("followups")
        if not isinstance(decisions, list) or not decisions or not isinstance(followups, list) or not followups:
            missing_decisions.append(channel or "<missing-channel>")
        serialized = json.dumps(item, sort_keys=True)
        if PII_VALUE_RE.search(serialized) or SECRET_VALUE_RE.search(serialized):
            pii_hits += 1
    missing_channels = [channel for channel in REQUIRED_FEEDBACK_CHANNELS if channel not in seen]
    report.data["performance_feedback"] = {
        "channels_present": sorted(seen),
        "missing_channels": missing_channels,
        "bad_metrics": bad_metrics,
        "missing_decisions": missing_decisions,
        "pii_or_secret_record_count": pii_hits,
    }
    if missing_channels:
        report.add("BLOCKED", "performance_feedback.channels", "Redacted feedback is missing channel(s): " + ", ".join(missing_channels))
    else:
        report.add("PASS", "performance_feedback.channels", "Redacted feedback covers required marketing channels")
    if bad_metrics:
        report.add("REVISE", "performance_feedback.metrics", "Metric values must be numeric for: " + ", ".join(sorted(set(bad_metrics))))
    else:
        report.add("PASS", "performance_feedback.metrics", "Performance metrics are numeric")
    if missing_decisions:
        report.add("REVISE", "performance_feedback.decisions", "Each channel needs decisions and followups: " + ", ".join(sorted(set(missing_decisions))))
    else:
        report.add("PASS", "performance_feedback.decisions", "Performance feedback includes decisions and followups")
    if pii_hits:
        report.add("REVISE", "performance_feedback.redaction", f"{pii_hits} channel record(s) look like they contain PII or secrets")
    else:
        report.add("PASS", "performance_feedback.redaction", "No obvious email, phone, or secret values found in the snapshot")


def _add_local_feedback_contract_status(report: Report) -> None:
    relevant_prefixes = ("connectors.", "performance_feedback.")
    relevant = [
        check
        for check in report.checks
        if check.name.startswith(relevant_prefixes)
    ]
    statuses = [check.status for check in relevant]
    if "REVISE" in statuses:
        status = "REVISE"
        message = "Local connector feedback contract has schema, redaction, or safety errors"
    elif "BLOCKED" in statuses or not relevant:
        status = "BLOCKED"
        message = "Local connector feedback contract is incomplete until configured connector metadata and redacted snapshot pass"
    else:
        status = "PASS"
        message = "Local connector metadata and redacted performance feedback can drive draft-only iteration"
    report.data["local_feedback_contract_status"] = status
    report.add(status, "local_feedback.contract", message)


def build_connector_readiness(
    *,
    connector_config: Path | None = None,
    performance_snapshot: Path | None = None,
    connector_template: Path | None = None,
    performance_template: Path | None = None,
    overwrite: bool = False,
    use_default_inputs: bool = False,
) -> dict[str, Any]:
    report = Report()
    default_inputs = {
        "enabled": use_default_inputs,
        "connector_config": None,
        "performance_snapshot": None,
    }
    if use_default_inputs:
        if connector_config is None and DEFAULT_CONNECTOR_TEMPLATE.is_file():
            connector_config = DEFAULT_CONNECTOR_TEMPLATE
            default_inputs["connector_config"] = str(DEFAULT_CONNECTOR_TEMPLATE)
        if performance_snapshot is None and DEFAULT_PERFORMANCE_TEMPLATE.is_file():
            performance_snapshot = DEFAULT_PERFORMANCE_TEMPLATE
            default_inputs["performance_snapshot"] = str(DEFAULT_PERFORMANCE_TEMPLATE)
    report.data["default_inputs"] = default_inputs

    if connector_template is not None:
        template_status = _write_json_template(connector_template.expanduser(), connector_template_payload(), overwrite=overwrite)
        message = (
            f"Connector template already exists at {connector_template}; not overwritten"
            if template_status == "existing"
            else f"Wrote no-secret connector template to {connector_template}"
        )
        report.add("PASS", "templates.connector_config", message)
        report.data["connector_template_path"] = str(connector_template)
    else:
        report.add("INFO", "templates.connector_config", "Pass --write-connector-template to create a connector contract template")
    if performance_template is not None:
        template_status = _write_json_template(performance_template.expanduser(), performance_snapshot_template_payload(), overwrite=overwrite)
        message = (
            f"Performance snapshot template already exists at {performance_template}; not overwritten"
            if template_status == "existing"
            else f"Wrote redacted performance snapshot template to {performance_template}"
        )
        report.add("PASS", "templates.performance_snapshot", message)
        report.data["performance_template_path"] = str(performance_template)
    else:
        report.add("INFO", "templates.performance_snapshot", "Pass --write-performance-template to create a performance snapshot template")

    _check_connector_config(connector_config, report)
    _check_performance_snapshot(performance_snapshot, report)
    _add_local_feedback_contract_status(report)
    report.add(
        "BLOCKED",
        "connectors.live_auth_preflight",
        "Real connector auth/read checks require explicit operator credentials and a separate live preflight",
    )
    report.add(
        "BLOCKED",
        "connectors.live_mutation_preflight",
        "Publishing, scheduling, sending, exporting, ads budget changes, CRM/support mutations, and connector auth remain held",
    )
    report.data["next_commands"] = [
        "python3 scripts/operator_marketing_connector_readiness.py --write-default-templates --json",
        "python3 scripts/operator_marketing_connector_readiness.py --json",
        "python3 scripts/operator_marketing_performance_snapshot_import.py --write-default-template --json",
        "python3 scripts/operator_marketing_performance_snapshot_import.py --csv /path/to/redacted-performance.csv --output runtime/state/hermes-marketing-connectors/marketing-performance-snapshot.json --snapshot-date YYYY-MM-DD --json",
        "python3 scripts/operator_marketing_connector_readiness.py --connector-config runtime/state/hermes-marketing-connectors/marketing-connectors.json --performance-snapshot runtime/state/hermes-marketing-connectors/marketing-performance-snapshot.json --json",
        "python3 scripts/operator_marketing_performance_analysis.py --performance-snapshot runtime/state/hermes-marketing-connectors/marketing-performance-snapshot.json --json",
        "python3 scripts/operator_marketing_connector_pilot_drill.py --json",
        "python3 scripts/operator_marketing_connector_live_preflight.py --write-default-template --json",
        "python3 scripts/operator_marketing_connector_live_preflight.py --preflight-plan runtime/state/hermes-marketing-connectors/marketing-live-preflight.json --env-file secrets/hermes/marketing-connectors.env --enable-live --json",
        "python3 scripts/operator_marketing_team_readiness.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --json",
    ]
    report.action("Fill only no-secret connector metadata and redacted aggregate metrics; keep real credentials in private env storage.")
    report.action("Run a separate approved live connector preflight before treating any external channel as connected.")
    return report.as_dict()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connector-config", type=Path)
    parser.add_argument("--performance-snapshot", type=Path)
    parser.add_argument("--write-connector-template", type=Path)
    parser.add_argument("--write-performance-template", type=Path)
    parser.add_argument("--write-default-templates", action="store_true")
    parser.add_argument("--no-default-inputs", action="store_true", help="Do not auto-read existing canonical no-secret connector/readiness JSON files.")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    connector_template = args.write_connector_template
    performance_template = args.write_performance_template
    if args.write_default_templates:
        connector_template = connector_template or DEFAULT_CONNECTOR_TEMPLATE
        performance_template = performance_template or DEFAULT_PERFORMANCE_TEMPLATE
    try:
        payload = build_connector_readiness(
            connector_config=args.connector_config,
            performance_snapshot=args.performance_snapshot,
            connector_template=connector_template,
            performance_template=performance_template,
            overwrite=bool(args.overwrite),
            use_default_inputs=not bool(args.no_default_inputs),
        )
    except Exception as exc:
        report = Report(status="REVISE")
        report.add("REVISE", "marketing_connector_readiness.error", str(exc))
        payload = report.as_dict()
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(payload["status"])
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
