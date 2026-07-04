#!/usr/bin/env python3
"""Build a draft-only analytics report from redacted marketing performance data.

This helper is the local bridge between read-only platform exports and the
Operator Workbench. It reads only no-secret, redacted aggregate JSON snapshots
and writes one validated `analytics-report` Markdown artifact. It does not read
env/auth files, authenticate connectors, call platform APIs, export customer
data, publish, schedule, send, change ads/CRM/support state, or mutate external
systems.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    import operator_marketing_connector_readiness as connector_readiness
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_performance_analysis in tests
    from scripts import operator_marketing_connector_readiness as connector_readiness  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_PERFORMANCE_SNAPSHOT = connector_readiness.DEFAULT_PERFORMANCE_TEMPLATE
DEFAULT_DATE = dt.date.today().isoformat()
MAX_TOPIC_CHARS = 220
MAX_SLUG_CHARS = 80
PROTECTED_VALUE_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)


def _slugify(value: str) -> str:
    lowered = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return (lowered or "marketing-performance-analysis")[:MAX_SLUG_CHARS].strip("-")


def _safe_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _frontmatter(*, date: str, sources: list[str], tags: list[str]) -> str:
    return "\n".join(
        [
            "---",
            "type: analytics-report",
            f"date: {date}",
            f"sources: {_json_list(sources[:30])}",
            f"tags: {_json_list(tags[:16])}",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _source_label(path: Path, workbench: Path) -> str:
    expanded = path.expanduser().resolve(strict=False)
    for root in (workbench.expanduser().resolve(strict=False), PROJECT_HOME.resolve(strict=False)):
        try:
            return expanded.relative_to(root).as_posix()
        except ValueError:
            continue
    return str(expanded)


def _rate(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return round((numerator / denominator) * 100, 2)


def _safe_input_errors(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        if len(value) > MAX_TOPIC_CHARS:
            errors.append(f"{label} exceeds {MAX_TOPIC_CHARS} characters")
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINT_RE.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _empty_secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "connector_auth_attempted": False,
        "connector_http_attempted": False,
        "customer_data_exported": False,
        "live_publish_attempted": False,
        "live_mutation_attempted": False,
    }


def _load_snapshot(path: Path) -> tuple[dict[str, Any], list[str], list[str]]:
    expanded = path.expanduser()
    blocked: list[str] = []
    revise: list[str] = []
    if connector_readiness._protected_path(expanded):
        revise.append(f"performance_snapshot uses protected path: {expanded}")
        return {}, blocked, revise
    try:
        text = expanded.read_text(encoding="utf-8")
    except FileNotFoundError:
        blocked.append(f"performance_snapshot is missing: {expanded}")
        return {}, blocked, revise
    except OSError as exc:
        revise.append(f"performance_snapshot cannot be read: {exc}")
        return {}, blocked, revise
    if connector_readiness.SECRET_VALUE_RE.search(text):
        revise.append("performance_snapshot contains token-like or private-key-like content")
        return {}, blocked, revise
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        revise.append(f"performance_snapshot JSON is malformed: {exc}")
        return {}, blocked, revise
    if not isinstance(payload, dict):
        revise.append("performance_snapshot root must be an object")
        return {}, blocked, revise
    return payload, blocked, revise


def _validate_and_summarize_snapshot(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    blocked: list[str] = []
    revise: list[str] = []
    if payload.get("sample") is True:
        blocked.append("performance_snapshot is still sample/template data")
        return [], blocked, revise
    snapshot_date = str(payload.get("snapshot_date") or "")
    if not connector_readiness.DATE_RE.match(snapshot_date):
        revise.append("performance_snapshot snapshot_date must be YYYY-MM-DD")
    channels = payload.get("channels")
    if not isinstance(channels, list):
        revise.append("performance_snapshot channels must be a list")
        return [], blocked, revise

    seen: set[str] = set()
    summaries: list[dict[str, Any]] = []
    for item in channels:
        if not isinstance(item, dict):
            revise.append("performance_snapshot channel entry must be an object")
            continue
        serialized = json.dumps(item, sort_keys=True)
        if connector_readiness.SECRET_VALUE_RE.search(serialized) or connector_readiness.PII_VALUE_RE.search(serialized):
            revise.append("performance_snapshot channel contains token-like, email, or phone-like content")
            continue
        channel = _safe_text(item.get("channel", ""))
        if channel:
            seen.add(channel)
        metrics = item.get("metrics")
        if not isinstance(metrics, dict) or not metrics:
            revise.append(f"performance_snapshot channel {channel or '<missing>'} needs numeric metrics")
            continue
        numeric_metrics: dict[str, float] = {}
        for key, value in metrics.items():
            if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
                revise.append(f"performance_snapshot channel {channel or '<missing>'} has invalid metric {key}")
                continue
            numeric_metrics[str(key)] = float(value)
        decisions = [
            _safe_text(value)
            for value in item.get("decisions", [])
            if _safe_text(value)
        ] if isinstance(item.get("decisions"), list) else []
        followups = [
            _safe_text(value)
            for value in item.get("followups", [])
            if _safe_text(value)
        ] if isinstance(item.get("followups"), list) else []
        if not decisions or not followups:
            revise.append(f"performance_snapshot channel {channel or '<missing>'} needs decisions and followups")
        top_assets = [
            _safe_text(value)
            for value in item.get("top_assets", [])
            if _safe_text(value)
        ] if isinstance(item.get("top_assets"), list) else []
        impressions = numeric_metrics.get("impressions", 0.0)
        engagements = numeric_metrics.get("engagements", 0.0)
        clicks = numeric_metrics.get("clicks", 0.0)
        leads = numeric_metrics.get("leads", 0.0)
        summaries.append(
            {
                "channel": channel,
                "window": _safe_text(item.get("window", "")),
                "metrics": numeric_metrics,
                "engagement_rate": _rate(engagements, impressions),
                "click_rate": _rate(clicks, impressions),
                "lead_rate": _rate(leads, max(clicks, 1.0)),
                "top_assets": top_assets,
                "decisions": decisions,
                "followups": followups,
            }
        )
    missing_channels = [channel for channel in connector_readiness.REQUIRED_FEEDBACK_CHANNELS if channel not in seen]
    if missing_channels:
        blocked.append("performance_snapshot missing channel(s): " + ", ".join(missing_channels))
    return summaries, blocked, revise


def _channel_table(channels: list[dict[str, Any]]) -> str:
    lines = [
        "| Channel | Window | Impressions | Engagements | Clicks | Leads | Engagement Rate | Click Rate | Lead Rate |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in channels:
        metrics = item["metrics"]
        lines.append(
            "| {channel} | {window} | {impressions:g} | {engagements:g} | {clicks:g} | {leads:g} | {engagement_rate:.2f}% | {click_rate:.2f}% | {lead_rate:.2f}% |".format(
                channel=item["channel"] or "unknown",
                window=item["window"] or "-",
                impressions=metrics.get("impressions", 0.0),
                engagements=metrics.get("engagements", 0.0),
                clicks=metrics.get("clicks", 0.0),
                leads=metrics.get("leads", 0.0),
                engagement_rate=item["engagement_rate"],
                click_rate=item["click_rate"],
                lead_rate=item["lead_rate"],
            )
        )
    return "\n".join(lines)


def _asset_lines(channels: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in channels:
        assets = item.get("top_assets") or []
        if assets:
            lines.append(f"- `{item['channel']}`: " + ", ".join(str(asset) for asset in assets[:5]))
    return "\n".join(lines) if lines else "- No top_assets supplied; keep content-performance claims qualitative."


def _decision_lines(channels: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in channels:
        for decision in item.get("decisions") or []:
            lines.append(f"- `{item['channel']}`: {decision}")
    return "\n".join(lines) if lines else "- No channel decisions supplied."


def _followup_lines(channels: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in channels:
        for followup in item.get("followups") or []:
            lines.append(f"- `{item['channel']}`: {followup}")
    return "\n".join(lines) if lines else "- No next experiments supplied."


def _audience_signal_lines(channels: list[dict[str, Any]]) -> str:
    sorted_channels = sorted(channels, key=lambda item: (item["lead_rate"], item["click_rate"], item["engagement_rate"]), reverse=True)
    lines = [
        f"- `{item['channel']}` is a priority read-only signal: engagement_rate={item['engagement_rate']:.2f}%, click_rate={item['click_rate']:.2f}%, lead_rate={item['lead_rate']:.2f}%."
        for item in sorted_channels[:5]
    ]
    return "\n".join(lines) if lines else "- No audience signal could be derived from the snapshot."


def _hypothesis_lines(channels: list[dict[str, Any]]) -> str:
    if not channels:
        return "- No hypotheses available without channel metrics."
    best_engagement = max(channels, key=lambda item: item["engagement_rate"])
    best_clicks = max(channels, key=lambda item: item["click_rate"])
    best_leads = max(channels, key=lambda item: item["lead_rate"])
    return "\n".join(
        [
            f"- `{best_engagement['channel']}` may carry the strongest conversation signal; test one proof-led follow-up draft.",
            f"- `{best_clicks['channel']}` may carry the strongest traffic signal; test a clearer CTA before changing distribution.",
            f"- `{best_leads['channel']}` may carry the strongest qualified-intent signal; inspect the associated redacted asset pattern before scaling.",
            "- Do not infer causality from aggregate read-only metrics alone; treat this as hypothesis input for the next draft iteration.",
        ]
    )


def _markdown(
    *,
    topic: str,
    snapshot_path: Path,
    snapshot_payload: dict[str, Any],
    channel_summaries: list[dict[str, Any]],
    source_label: str,
    date: str,
) -> str:
    snapshot_date = str(snapshot_payload.get("snapshot_date") or "")
    source = str(snapshot_payload.get("source") or "redacted_read_only_export")
    return (
        _frontmatter(
            date=date,
            sources=[source_label],
            tags=["analytics", "performance-feedback", "read-only", "marketing-team"],
        )
        + f"# Marketing Performance Analysis - {topic}\n\n"
        + "## Summary\n\n"
        + f"Draft-only analytics report from a redacted read-only performance snapshot dated `{snapshot_date}`. "
        + "This report can guide internal draft iteration, but it does not approve publishing, scheduling, sending, exporting, connector auth, ad changes, CRM updates, support actions, or customer communication.\n\n"
        + "## Inputs\n\n"
        + f"- Snapshot path: `{source_label}`\n"
        + f"- Snapshot source label: `{source}`\n"
        + f"- Snapshot date: `{snapshot_date}`\n"
        + f"- Channel records: `{len(channel_summaries)}`\n"
        + "- Data class: redacted aggregate metrics only; no raw customer exports, tokens, auth files, or connector API calls.\n\n"
        + "## Channel Performance\n\n"
        + _channel_table(channel_summaries)
        + "\n\n## Content Performance\n\n"
        + _asset_lines(channel_summaries)
        + "\n\n## Audience Signals\n\n"
        + _audience_signal_lines(channel_summaries)
        + "\n\n## Hypotheses\n\n"
        + _hypothesis_lines(channel_summaries)
        + "\n\n## Decisions\n\n"
        + _decision_lines(channel_summaries)
        + "\n- Keep this report draft-only until human approval and live gates pass.\n"
        + "- Use these signals for content/support/strategy iteration, not external mutation.\n\n"
        + "## Next Experiments\n\n"
        + _followup_lines(channel_summaries)
        + "\n- Before any platform action, run connector readiness and human approval gates.\n\n"
        + "## Open Questions\n\n"
        + "- Which channel signal is backed by enough volume to trust?\n"
        + "- Which top asset can be inspected without exposing customer or platform-private data?\n"
        + "- Which hypothesis should become the next draft-only experiment plan?\n\n"
        + "## Follow-ups\n\n"
        + "- Run operator_workbench_validate.py --json.\n"
        + "- Feed the strongest read-only signal into operator_marketing_team_iteration.py.\n"
        + "- Keep publish, schedule, send, export, connector auth, ads, CRM, support, and customer-data actions blocked.\n"
    )


def build_performance_analysis(
    *,
    workbench: Path,
    performance_snapshot: Path = DEFAULT_PERFORMANCE_SNAPSHOT,
    topic: str = "Marketing performance feedback",
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    snapshot_path = performance_snapshot.expanduser()
    clean_topic = _safe_text(topic)
    errors = _safe_input_errors([("topic", clean_topic), ("slug", slug)])
    blocked: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
    payload, load_blocked, load_revise = _load_snapshot(snapshot_path)
    blocked.extend(load_blocked)
    errors.extend(load_revise)
    channel_summaries: list[dict[str, Any]] = []
    if payload:
        channel_summaries, snapshot_blocked, snapshot_revise = _validate_and_summarize_snapshot(payload)
        blocked.extend(snapshot_blocked)
        errors.extend(snapshot_revise)
    if errors:
        status = "REVISE"
    elif blocked:
        status = "BLOCKED"
    else:
        status = "PASS"
    analysis_slug = _slugify(slug or clean_topic)
    path = workbench / "marketing" / "analytics" / f"{date}-{analysis_slug}.md"
    rel = path.relative_to(workbench).as_posix()
    base_payload: dict[str, Any] = {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "topic": clean_topic,
        "errors": errors,
        "blocked": blocked,
        "artifact": {},
        "artifacts": [],
        "performance_snapshot": str(snapshot_path),
        "channel_count": len(channel_summaries),
        "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
        "live_actions_held": True,
        "secret_policy": _empty_secret_policy(),
    }
    if status != "PASS":
        base_payload["next_actions"] = [
            "Provide a real redacted aggregate performance snapshot with sample=false, concrete snapshot_date, required channels, numeric metrics, decisions, and followups.",
            "Rerun operator_marketing_performance_analysis.py with --performance-snapshot pointing at that no-secret JSON file.",
        ]
        return base_payload
    if path.exists() and not overwrite:
        base_payload["status"] = "REVISE"
        base_payload["errors"] = [f"artifact already exists: {rel}"]
        return base_payload
    source_label = _source_label(snapshot_path, workbench)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        _markdown(
            topic=clean_topic,
            snapshot_path=snapshot_path,
            snapshot_payload=payload,
            channel_summaries=channel_summaries,
            source_label=source_label,
            date=date,
        ),
        encoding="utf-8",
    )
    artifact_errors = validator.validate_markdown_file(path, workbench, template=False)
    report = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    if report.get("status") != "PASS":
        artifact_errors.append("workbench validation failed after performance analysis")
    base_payload.update(
        {
            "status": "PASS" if not artifact_errors else "REVISE",
            "errors": artifact_errors,
            "artifact": {"type": "analytics-report", "relative_path": rel, "path": str(path)},
            "artifacts": [{"type": "analytics-report", "relative_path": rel, "path": str(path)}],
            "validator": report,
            "source_label": source_label,
            "next_actions": [
                "Feed this analytics-report into the next marketing-team iteration.",
                "Keep connector live preflight and all external mutations blocked until explicit approval and credentials.",
            ],
        }
    )
    return base_payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--performance-snapshot", type=Path, default=DEFAULT_PERFORMANCE_SNAPSHOT)
    parser.add_argument("--topic", default="Marketing performance feedback")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_performance_analysis(
        workbench=Path(args.workbench),
        performance_snapshot=args.performance_snapshot,
        topic=str(args.topic or ""),
        date=str(args.date),
        slug=str(args.slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        artifact = payload.get("artifact") if isinstance(payload.get("artifact"), dict) else {}
        if artifact:
            print(artifact.get("relative_path", ""))
        for item in payload.get("blocked", []):
            print(f"blocked: {item}", file=sys.stderr)
        for error in payload.get("errors", []):
            print(f"error: {error}", file=sys.stderr)
    return 0 if payload.get("status") == "PASS" else 2 if payload.get("status") == "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
