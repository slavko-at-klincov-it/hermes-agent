#!/usr/bin/env python3
"""Create a draft-only agentic revision plan for a marketing-team run.

The helper reads validator-safe Workbench Markdown and optional redacted
performance-feedback JSON. It turns an existing campaign sprint's review queue,
handoff open loops, operator note, and aggregate channel feedback into a new
validated `marketing-team-iteration` artifact. It never publishes, schedules,
sends, exports, authenticates connectors, changes ad budgets, or mutates
customer systems.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

try:
    import operator_marketing_connector_readiness as connector_readiness
    import operator_marketing_performance_analysis as performance_analysis
    import operator_marketing_team_status as team_status
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_team_iteration in tests
    from scripts import operator_marketing_connector_readiness as connector_readiness  # type: ignore
    from scripts import operator_marketing_performance_analysis as performance_analysis  # type: ignore
    from scripts import operator_marketing_team_status as team_status  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_NOTE_CHARS = 1800
MAX_SLUG_CHARS = 72
PROTECTED_VALUE_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)
LIVE_ACTION_RE = re.compile(
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|poste|post live|"
    r"schedule|terminiere|send|sende|versende|export|exportiere|authenticate|"
    r"auth|connect|verbinde|launch|starte|budget|activate|aktiviere|crm update|"
    r"ticket schliessen|ticket schließen|close ticket)\b",
    re.IGNORECASE,
)


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    return (lowered or "marketing-team-iteration")[:MAX_SLUG_CHARS].strip("-") or "marketing-team-iteration"


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _safe_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = _safe_text(value)
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
    return result


def _safe_input_errors(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        if len(value) > MAX_NOTE_CHARS:
            errors.append(f"{label} exceeds {MAX_NOTE_CHARS} characters")
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINT_RE.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _frontmatter(*, date: str, sources: list[str], tags: list[str]) -> str:
    return "\n".join(
        [
            "---",
            "type: marketing-team-iteration",
            f"date: {date}",
            f"sources: {_json_list(sources[:24])}",
            f"tags: {_json_list(tags[:16])}",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _agent_for_signal(signal: str) -> str:
    text = signal.lower()
    checks: list[tuple[str, str]] = [
        (r"\b(?:source|sources|quelle|quellen|current|aktuell|latest|link|links|claim|technical|vllm|ollama|rag|llm|local[- ]?ai)\b", "local-ai"),
        (r"\b(?:customer|kunde|kunden|proof|evidence|objection|support)\b", "customer-insights"),
        (r"\b(?:lead asset|polish|copy|linkedin|post|hook|short|instagram|tiktok|draft)\b", "copywriter"),
        (r"\b(?:podcast|toilet talk|episode|record|clip)\b", "podcast-producer"),
        (r"\b(?:newsletter|email issue|recap)\b", "newsletter-editor"),
        (r"\b(?:seo|search|keyword|serp)\b", "seo-content"),
        (r"\b(?:ads?|budget|campaign spend|google ads)\b", "ads-planner"),
        (r"\b(?:email|lifecycle|deliverability|spf|dkim|dmarc)\b", "email-lifecycle"),
        (r"\b(?:community|pr|comment|partner)\b", "community-pr"),
        (r"\b(?:revops|hubspot|crm|workflow|automation)\b", "revops-automation"),
        (r"\b(?:metric|analytics|measurement|experiment|hypothesis|performance)\b", "growth-analytics"),
        (r"\b(?:distribution|calendar|schedule|channel|cadence)\b", "social-distribution"),
        (r"\b(?:audience|segment|persona|pain|language)\b", "audience-research"),
        (r"\b(?:strategy|positioning|offer|pillar|decision)\b", "marketing-strategy"),
    ]
    for pattern, agent in checks:
        if re.search(pattern, text):
            return agent
    return "campaign-planner"


def _task_for(agent: str, signal: str) -> str:
    if agent == "local-ai":
        return "Verify source links and mark every current/local-AI claim as sourced or assumption."
    if agent == "customer-insights":
        return "Replace assumptions with redacted customer-safe evidence or mark the gap explicitly."
    if agent == "copywriter":
        return "Polish one lead asset into a stronger draft while keeping it blocked before publish."
    if agent == "social-distribution":
        return "Turn the revised lead asset into a channel cadence without scheduling anything."
    if agent == "growth-analytics":
        return "Define the read-only measurement check and the next experiment decision."
    if agent == "marketing-strategy":
        return "Resolve the positioning or offer decision before content polishing."
    if agent == "audience-research":
        return "Tighten audience pain, objection, and language assumptions."
    return f"Revise this lane from the signal: {signal}"


def _assignment_records(signals: list[str]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for signal in signals:
        agent = _agent_for_signal(signal)
        records.append(
            {
                "rank": len(records) + 1,
                "agent": agent,
                "signal": signal,
                "task": _task_for(agent, signal),
            }
        )
    if not records:
        records.append(
            {
                "rank": 1,
                "agent": "marketing-team",
                "signal": "No explicit revision queue found.",
                "task": "Review the latest sprint manually and choose the first safe revision.",
            }
        )
    return records[:12]


def _select_run(runs: list[Any], requested: str) -> tuple[dict[str, Any], list[str]]:
    valid_runs = [run for run in runs if isinstance(run, dict)]
    if not requested:
        return (valid_runs[0] if valid_runs else {}, [])
    matches: list[dict[str, Any]] = []
    for run in valid_runs:
        path = str(run.get("path") or "")
        source_file = str(run.get("source_file") or "")
        haystack = f"{path} {source_file}"
        if requested == path or requested == source_file or requested in haystack:
            matches.append(run)
    if not matches:
        return {}, ["source_run did not match any marketing-team run"]
    if len(matches) > 1:
        return {}, ["source_run matched multiple marketing-team runs; use the full relative path"]
    return matches[0], []


def _signals_from_run(run: dict[str, Any], operator_note: str) -> list[str]:
    review = run.get("review") if isinstance(run.get("review"), dict) else {}
    handoff = run.get("handoff") if isinstance(run.get("handoff"), dict) else {}
    signals: list[str] = []
    if operator_note:
        signals.append(f"Operator note: {operator_note}")
    signals.extend(str(item) for item in review.get("revision_queue", []) if item)
    signals.extend(str(item) for item in handoff.get("open_loops", []) if item)
    signals.extend(str(item) for item in run.get("open_questions", []) if item)
    signals.extend(str(item) for item in run.get("followups", []) if item)
    return _unique(signals)[:12]


def _source_paths(run: dict[str, Any]) -> list[str]:
    sources: list[str] = []
    for key in ("path",):
        value = str(run.get(key) or "")
        if value:
            sources.append(value)
    for nested_key in ("review", "handoff"):
        nested = run.get(nested_key)
        if isinstance(nested, dict):
            value = str(nested.get("path") or "")
            if value:
                sources.append(value)
    return _unique(sources)


def _analysis_slug(selected_run: dict[str, Any], note: str) -> str:
    source = str(selected_run.get("path") or note or "marketing-team-iteration")
    return _slugify(f"{source}-performance-feedback")


def _load_performance_feedback(performance_snapshot: Path | None) -> tuple[list[str], dict[str, Any], list[str], list[str]]:
    if performance_snapshot is None:
        return [], {}, [], []
    path = performance_snapshot.expanduser()
    errors: list[str] = []
    if connector_readiness._protected_path(path):
        return [], {"path": str(path), "status": "REVISE"}, [f"performance_snapshot uses protected path: {path}"], []
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], {"path": str(path), "status": "BLOCKED"}, [f"performance_snapshot is missing: {path}"], []
    except OSError as exc:
        return [], {"path": str(path), "status": "REVISE"}, [f"performance_snapshot cannot be read: {exc}"], []
    if connector_readiness.SECRET_VALUE_RE.search(text):
        return [], {"path": str(path), "status": "REVISE"}, ["performance_snapshot contains token-like or private-key-like content"], []
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return [], {"path": str(path), "status": "REVISE"}, [f"performance_snapshot JSON is malformed: {exc}"], []
    if not isinstance(payload, dict):
        return [], {"path": str(path), "status": "REVISE"}, ["performance_snapshot root must be an object"], []
    if payload.get("sample") is True:
        errors.append("performance_snapshot is still sample/template data")
    snapshot_date = str(payload.get("snapshot_date") or "")
    if not connector_readiness.DATE_RE.match(snapshot_date):
        errors.append("performance_snapshot snapshot_date must be YYYY-MM-DD")
    channels = payload.get("channels")
    if not isinstance(channels, list):
        errors.append("performance_snapshot channels must be a list")
        channels = []
    seen: set[str] = set()
    signals: list[str] = []
    channel_summaries: list[dict[str, Any]] = []
    for item in channels:
        if not isinstance(item, dict):
            errors.append("performance_snapshot channel entry must be an object")
            continue
        serialized = json.dumps(item, sort_keys=True)
        if connector_readiness.SECRET_VALUE_RE.search(serialized) or connector_readiness.PII_VALUE_RE.search(serialized):
            errors.append("performance_snapshot channel contains token-like, email, or phone-like content")
            continue
        channel = _safe_text(str(item.get("channel") or ""))
        if channel:
            seen.add(channel)
        metrics = item.get("metrics")
        if not isinstance(metrics, dict) or not metrics:
            errors.append(f"performance_snapshot channel {channel or '<missing>'} needs numeric metrics")
            metric_summary = ""
        else:
            bad_metric = next((key for key, value in metrics.items() if not isinstance(value, int | float) or value < 0), "")
            if bad_metric:
                errors.append(f"performance_snapshot channel {channel or '<missing>'} has invalid metric {bad_metric}")
            metric_summary = ", ".join(f"{key}={value}" for key, value in sorted(metrics.items())[:6])
        decisions = [_safe_text(str(value)) for value in item.get("decisions", []) if _safe_text(str(value))] if isinstance(item.get("decisions"), list) else []
        followups = [_safe_text(str(value)) for value in item.get("followups", []) if _safe_text(str(value))] if isinstance(item.get("followups"), list) else []
        if not decisions or not followups:
            errors.append(f"performance_snapshot channel {channel or '<missing>'} needs decisions and followups")
        for decision in decisions[:2]:
            signals.append(f"Performance feedback {channel}: decision {decision}. Metrics: {metric_summary}")
        for followup in followups[:2]:
            signals.append(f"Performance feedback {channel}: follow-up {followup}.")
        channel_summaries.append(
            {
                "channel": channel,
                "window": _safe_text(str(item.get("window") or "")),
                "decision_count": len(decisions),
                "followup_count": len(followups),
            }
        )
    missing_channels = [channel for channel in connector_readiness.REQUIRED_FEEDBACK_CHANNELS if channel not in seen]
    if missing_channels:
        errors.append("performance_snapshot missing channel(s): " + ", ".join(missing_channels))
    meta = {
        "path": str(path),
        "status": "PASS" if not errors else "REVISE",
        "snapshot_date": snapshot_date,
        "channels": channel_summaries,
        "missing_channels": missing_channels,
    }
    return _unique(signals)[:24], meta, _unique(errors), [str(path)]


def _markdown(payload: dict[str, Any], *, date: str) -> str:
    run = payload.get("selected_run") if isinstance(payload.get("selected_run"), dict) else {}
    signals = payload.get("revision_signals") if isinstance(payload.get("revision_signals"), list) else []
    assignments = payload.get("agent_assignments") if isinstance(payload.get("agent_assignments"), list) else []
    held = payload.get("held_live_actions") if isinstance(payload.get("held_live_actions"), list) else []
    sources = payload.get("sources") if isinstance(payload.get("sources"), list) else []
    feedback = payload.get("performance_feedback") if isinstance(payload.get("performance_feedback"), dict) else {}
    assignment_lines = [
        f"- Rank {item['rank']}: `{item['agent']}` -> {item['task']} Signal: {item['signal']}"
        for item in assignments
        if isinstance(item, dict)
    ]
    return (
        _frontmatter(date=date, sources=[str(item) for item in sources], tags=["marketing-team", "iteration", "revision"])
        + "# Marketing Team Iteration\n\n"
        + "## Summary\n\n"
        + f"Draft-only revision loop for `{run.get('path', 'no source run')}`. "
        + f"Live status remains `{run.get('live_status', 'blocked_until_human_approval')}`.\n\n"
        + "## Source Run\n\n"
        + f"- Run: `{run.get('path', 'missing')}`\n"
        + f"- Review: `{(run.get('review') or {}).get('path', 'missing') if isinstance(run.get('review'), dict) else 'missing'}`\n"
        + f"- Handoff: `{(run.get('handoff') or {}).get('path', 'missing') if isinstance(run.get('handoff'), dict) else 'missing'}`\n"
        + f"- Live status: `{run.get('live_status', 'blocked_until_human_approval')}`\n\n"
        + (f"- Performance snapshot: `{feedback.get('path')}`\n- Snapshot date: `{feedback.get('snapshot_date')}`\n\n" if feedback else "")
        + "## Revision Signals\n\n"
        + ("\n".join(f"- {item}" for item in signals) if signals else "- No revision signals found; manual review required.")
        + "\n\n"
        + "## Agent Assignments\n\n"
        + ("\n".join(assignment_lines) if assignment_lines else "- `marketing-team` -> choose first safe revision.")
        + "\n\n"
        + "## Revised Decisions\n\n"
        + "- Treat this as the next internal iteration, not live approval.\n"
        + ("- Redacted performance feedback is a causal input for these assignments, but not connector/live approval.\n" if feedback else "")
        + "- Source verification and customer-safe evidence outrank copy polishing.\n"
        + "- Pick one lead asset only after source and approval gates are clear.\n"
        + ("\n- Held live-action request(s): " + "; ".join(held) if held else "\n- No live-action request approved by this iteration.")
        + "\n\n"
        + "## Approval Gates\n\n"
        + "- Human approval required before publish, schedule, send, export, connector auth, ad launch, budget change, CRM activation, ticket closure, or customer communication.\n"
        + "- Current technical claims require source URLs before public reuse.\n"
        + "- Customer examples must stay redacted and generalized.\n\n"
        + "## Open Questions\n\n"
        + "- Which assignment should become the next concrete specialist artifact?\n"
        + "- Which technical claim still needs a source URL?\n"
        + "- Which customer-safe proof point can be reused?\n\n"
        + "## Follow-ups\n\n"
        + "- Run the assigned specialist helper for the top-ranked lane.\n"
        + "- Rerun `scripts/operator_workbench_validate.py --json` after changes.\n"
        + "- Rerun the marketing-team status dashboard before any approval discussion.\n"
    )


def build_iteration(
    *,
    workbench: Path,
    operator_note: str = "",
    source_run: str = "",
    performance_snapshot: Path | None = None,
    limit: int = 5,
    require_runs: bool = True,
    write_artifact: bool = False,
    write_performance_analysis: bool = False,
    date: str = DEFAULT_DATE,
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    note = _safe_text(operator_note)
    requested_run = _safe_text(source_run)
    errors = _safe_input_errors([("operator_note", note), ("source_run", requested_run)])
    held_live_actions = _unique(LIVE_ACTION_RE.findall(note))
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    feedback_signals, feedback_meta, feedback_errors, feedback_sources = _load_performance_feedback(performance_snapshot)
    errors.extend(feedback_errors)
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
    status_payload = team_status.build_status(workbench=workbench, limit=max(1, limit), require_runs=require_runs)
    if status_payload.get("status") != "PASS":
        errors.extend(str(item) for item in status_payload.get("errors", []))
    runs = status_payload.get("runs") if isinstance(status_payload.get("runs"), list) else []
    if require_runs and not runs and "no marketing-team runs found" not in errors:
        errors.append("no marketing-team runs found")
    selected_run, run_errors = _select_run(runs, requested_run)
    errors.extend(run_errors)
    signals = _signals_from_run(selected_run, note) if selected_run else ([f"Operator note: {note}"] if note else [])
    signals = _unique(signals + feedback_signals)[:24]
    assignments = _assignment_records(signals)
    source_slug = _slugify(str(selected_run.get("path") or note or "marketing-team-iteration"))
    iteration_artifact_path = workbench / "marketing" / "team-runs" / f"{date}-{source_slug}-iteration.md"
    if write_artifact and iteration_artifact_path.exists() and not overwrite:
        errors.append(f"artifact already exists: {_rel(iteration_artifact_path, workbench)}")
    analytics_payload: dict[str, Any] = {}
    analytics_sources: list[str] = []
    if write_performance_analysis:
        if performance_snapshot is None:
            errors.append("write_performance_analysis requires performance_snapshot")
            analytics_payload = {"status": "REVISE", "errors": ["write_performance_analysis requires performance_snapshot"]}
        elif feedback_errors:
            analytics_payload = {
                "status": "REVISE",
                "errors": feedback_errors,
                "performance_snapshot": str(performance_snapshot.expanduser()),
            }
        elif not errors:
            analytics_payload = performance_analysis.build_performance_analysis(
                workbench=workbench,
                performance_snapshot=performance_snapshot,
                topic=f"Marketing iteration feedback for {str(selected_run.get('path') or note or 'operator note')}",
                date=date,
                slug=_analysis_slug(selected_run, note),
                overwrite=overwrite,
            )
            if analytics_payload.get("status") != "PASS":
                errors.extend(
                    f"performance_analysis: {item}"
                    for item in _unique(
                        [str(item) for item in analytics_payload.get("blocked", [])]
                        + [str(item) for item in analytics_payload.get("errors", [])]
                    )
                )
            artifact = analytics_payload.get("artifact") if isinstance(analytics_payload.get("artifact"), dict) else {}
            relative_path = str(artifact.get("relative_path") or "")
            if relative_path:
                analytics_sources.append(relative_path)
        else:
            analytics_payload = {"status": "SKIPPED", "errors": ["iteration inputs did not validate"]}
    sources = _unique((_source_paths(selected_run) if selected_run else []) + feedback_sources + analytics_sources)
    payload: dict[str, Any] = {
        "status": "PASS" if not errors else "REVISE",
        "workbench": str(workbench),
        "run_count": len(runs),
        "selected_run": selected_run,
        "source_run": requested_run,
        "revision_signals": signals,
        "agent_assignments": assignments,
        "held_live_actions": held_live_actions,
        "errors": _unique(errors),
        "sources": sources,
        "performance_feedback": feedback_meta,
        "analytics_report": analytics_payload,
        "artifacts": [],
        "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
        "secret_policy": _secret_policy(),
    }
    if analytics_sources:
        artifact = analytics_payload.get("artifact") if isinstance(analytics_payload.get("artifact"), dict) else {}
        if artifact:
            payload["artifacts"].append(artifact)
    if write_artifact and not errors:
        iteration_artifact_path.parent.mkdir(parents=True, exist_ok=True)
        iteration_artifact_path.write_text(_markdown(payload, date=date), encoding="utf-8")
        iteration_artifact = {
            "type": "marketing-team-iteration",
            "relative_path": _rel(iteration_artifact_path, workbench),
            "path": str(iteration_artifact_path),
        }
        payload["artifact"] = iteration_artifact
        payload["artifacts"].append(iteration_artifact)
        artifact_errors = validator.validate_markdown_file(iteration_artifact_path, workbench, template=False)
        if artifact_errors:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).extend(artifact_errors)
    return payload


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--operator-note", default="")
    parser.add_argument("--source-run", default="")
    parser.add_argument("--performance-snapshot", type=Path)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--require-runs", action="store_true")
    parser.add_argument("--write-artifact", action="store_true")
    parser.add_argument("--write-performance-analysis", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_iteration(
        workbench=Path(args.workbench),
        operator_note=str(args.operator_note),
        source_run=str(args.source_run),
        performance_snapshot=args.performance_snapshot,
        limit=max(1, int(args.limit)),
        require_runs=bool(args.require_runs),
        write_artifact=bool(args.write_artifact),
        write_performance_analysis=bool(args.write_performance_analysis),
        date=str(args.date),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        for item in payload.get("agent_assignments", [])[:5]:
            print(f"- {item['agent']}: {item['task']}")
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
