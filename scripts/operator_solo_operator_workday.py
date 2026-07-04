#!/usr/bin/env python3
"""Run a source-backed, draft-only Solo Operator Workday pack.

This helper turns one messy operator brief plus URL sources into local
Workbench artifacts. It never publishes, sends, schedules, exports,
authenticates connectors, installs models, exposes services, reads env/auth
files, or reads raw customer data.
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
    import operator_content_draft_pack as content_pack
    import operator_local_ai_research_brief as local_ai
    import operator_marketing_daily_brief as daily
    import operator_marketing_team_run as team_run
    import operator_support_draft as support_draft
    import operator_workbench_capture as capture
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_solo_operator_workday in tests
    from scripts import operator_content_draft_pack as content_pack  # type: ignore
    from scripts import operator_local_ai_research_brief as local_ai  # type: ignore
    from scripts import operator_marketing_daily_brief as daily  # type: ignore
    from scripts import operator_marketing_team_run as team_run  # type: ignore
    from scripts import operator_support_draft as support_draft  # type: ignore
    from scripts import operator_workbench_capture as capture  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_BRIEF_CHARS = 4000
MAX_SLUG_CHARS = 80
PROTECTED_VALUE_HINTS = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)
LOCAL_AI_HINTS = re.compile(
    r"\b(?:local[- ]?ai|lokale ki|llm|rag|vllm|ollama|llama\.cpp|mlx|"
    r"open webui|huggingface|model|modell|quant|embedding|vector|eval)\b",
    re.IGNORECASE,
)
SOURCE_SENSITIVE_HINTS = re.compile(
    r"\b(?:latest|current|aktuell|neueste|heute|today|release|changelog|"
    r"local[- ]?ai|lokale ki|llm|rag|vllm|ollama|llama\.cpp|mlx|open webui|huggingface)\b",
    re.IGNORECASE,
)
SUPPORT_HINTS = re.compile(
    r"\b(?:kunde|kunden|kundenfragen?|kundenantwort(?:en)?|customer|customer question|ticket|support|antwort|reply|frage|problem|bug|incident|faq)\b",
    re.IGNORECASE,
)
LIVE_ACTION_RE = re.compile(
    r"\b(?:publish|publishe|post live|poste live|schedule|plane live|send|sende|close ticket|"
    r"ticket schliessen|ticket schließen|export|auth|authenticate|connector|crm|cms|ads launch|"
    r"launch ads|budget|install|installiere|download model|pull model|expose|open port|"
    r"oeffne port|öffne port|deploy|public endpoint)\b",
    re.IGNORECASE,
)
LIVE_ACTION_CLEAN_RE = re.compile(
    r"\b(?:publish|publishe|post live|poste live|schedule|send|sende|close ticket|"
    r"ticket schliessen|ticket schließen|export|auth|authenticate|connector|crm|cms|ads|"
    r"budget|install|installiere|download model|pull model|expose|open port|deploy|public endpoint)\b",
    re.IGNORECASE,
)


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    if not lowered:
        lowered = "solo-operator-workday"
    return lowered[:MAX_SLUG_CHARS].strip("-") or "solo-operator-workday"


def _safe_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def _source_urls(sources: list[str]) -> list[str]:
    urls: list[str] = []
    for source in sources:
        cleaned = source.strip()
        if cleaned.startswith(("http://", "https://")) and cleaned not in urls:
            urls.append(cleaned)
    return urls


def _safe_input_errors(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        if len(value) > MAX_BRIEF_CHARS:
            errors.append(f"{label} exceeds {MAX_BRIEF_CHARS} characters")
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINTS.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "live_publish_attempted": False,
        "customer_reply_sent": False,
        "ticket_closed": False,
        "customer_data_exported": False,
        "model_installed": False,
        "service_exposed": False,
        "connector_authenticated": False,
        "customer_system_mutated": False,
    }


def _held_live_actions(brief: str, ticket_summary: str) -> list[str]:
    found: list[str] = []
    for match in LIVE_ACTION_RE.finditer(f"{brief} {ticket_summary}"):
        action = match.group(0).lower()
        if action not in found:
            found.append(action)
    return sorted(found)


def _safe_draft_text(value: str) -> str:
    cleaned = LIVE_ACTION_CLEAN_RE.sub("held live action", value)
    return _safe_text(cleaned)


def _frontmatter(date: str, sources: list[str]) -> str:
    source_text = "[" + ", ".join(json.dumps(source, ensure_ascii=False) for source in sources[:20]) + "]"
    return "\n".join(
        [
            "---",
            "type: ops-report",
            f"date: {date}",
            f"sources: {source_text}",
            "tags: [operator-os, workday, draft-only, ops-report]",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _step_summary_lines(steps: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for step in steps:
        artifacts = step.get("artifacts") if isinstance(step.get("artifacts"), list) else []
        lines.append(
            "- {name}: {status}; artifacts={count}; errors={errors}".format(
                name=step.get("name", "step"),
                status=step.get("status", "UNKNOWN"),
                count=len(artifacts),
                errors=len(step.get("errors") or []),
            )
        )
    return "\n".join(lines) if lines else "- No steps executed."


def _artifact_lines(artifacts: list[dict[str, str]]) -> str:
    if not artifacts:
        return "- No artifacts written."
    return "\n".join(
        f"- `{artifact.get('relative_path')}` ({artifact.get('type') or artifact.get('role') or 'artifact'})"
        for artifact in artifacts[:40]
    )


def _report_markdown(payload: dict[str, Any], *, date: str, sources: list[str]) -> str:
    held = payload.get("held_live_actions") if isinstance(payload.get("held_live_actions"), list) else []
    errors = payload.get("errors") if isinstance(payload.get("errors"), list) else []
    artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), list) else []
    return (
        _frontmatter(date, sources)
        + "# Solo Operator Workday Pack\n\n"
        + "## Summary\n\n"
        + f"Draft-only workday execution pack for {date}. "
        + f"Status: {payload.get('status')}; external URL sources: {payload.get('external_source_count')}; "
        + f"artifacts written: {len(artifacts)}.\n\n"
        + "## Checks\n\n"
        + f"- Workbench validator: {payload.get('validator', {}).get('status')}\n"
        + "- Source-backed mode: required and satisfied.\n"
        + "- Live publish, send, schedule, export, auth, install, expose, connector, CRM, CMS, ads, and budget actions are held.\n"
        + "- Secret policy: env/auth/raw customer files were not read.\n\n"
        + "## Findings\n\n"
        + "Executed steps:\n"
        + _step_summary_lines(payload.get("steps") if isinstance(payload.get("steps"), list) else [])
        + "\n\nArtifacts:\n"
        + _artifact_lines(artifacts)
        + "\n\nHeld live-action phrases:\n"
        + ("\n".join(f"- {item}" for item in held) if held else "- No explicit live-action phrase detected; approval gates still apply.")
        + "\n\nErrors:\n"
        + ("\n".join(f"- {item}" for item in errors) if errors else "- No errors.")
        + "\n\n## Decisions\n\n"
        + "- Keep this workday pack local and draft-only.\n"
        + "- Use source-backed research before social, short-video, repurposing, podcast, newsletter, or customer-facing drafts.\n"
        + "- Treat campaign, content, and support outputs as review material, not live approvals.\n\n"
        + "## Open Questions\n\n"
        + "- Which single draft should the operator polish first?\n"
        + "- Which claim needs a better official source before public use?\n"
        + "- Which customer-safe support question should become a KB entry?\n\n"
        + "## Follow-ups\n\n"
        + "- Review the campaign sprint team review before publishing anything.\n"
        + "- Pick one LinkedIn, Toilet Talk, or newsletter draft and request explicit live approval separately.\n"
        + "- Run operator_workbench_validate.py --json after manual edits.\n"
    )


def _append_step(steps: list[dict[str, Any]], name: str, payload: dict[str, Any]) -> None:
    steps.append(
        {
            "name": name,
            "status": payload.get("status", "UNKNOWN"),
            "artifacts": payload.get("artifacts", []),
            "errors": payload.get("errors", []),
            "report": payload.get("report", {}),
            "source_count": payload.get("source_count", 0),
            "external_source_count": payload.get("external_source_count", 0),
        }
    )


def _collect_artifacts(payload: dict[str, Any]) -> list[dict[str, str]]:
    artifacts: list[dict[str, str]] = []
    for artifact in payload.get("artifacts", []) or []:
        if isinstance(artifact, dict) and artifact.get("relative_path"):
            artifacts.append({str(key): str(value) for key, value in artifact.items()})
    report = payload.get("report")
    if isinstance(report, dict) and report.get("relative_path"):
        artifacts.append({"type": "ops-report", "relative_path": str(report["relative_path"]), "path": str(report.get("path", ""))})
    return artifacts


def build_workday(
    *,
    workbench: Path,
    brief: str,
    sources: list[str] | None = None,
    ticket_summary: str = "",
    customer_slug: str = "",
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_brief = _safe_text(brief)
    clean_ticket = _safe_text(ticket_summary)
    clean_sources = [_safe_text(source) for source in sources or [] if source.strip()]
    source_urls = _source_urls(clean_sources)
    run_slug = _slugify(slug or clean_brief)
    errors: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    if not clean_brief:
        errors.append("brief is required")
    errors.extend(
        _safe_input_errors(
            [
                ("brief", clean_brief),
                ("ticket_summary", clean_ticket),
                ("customer_slug", customer_slug),
                ("slug", slug),
                *[(f"source[{index}]", item) for index, item in enumerate(clean_sources)],
            ]
        )
    )
    if errors:
        return {
            "status": "REVISE",
            "errors": errors,
            "artifacts": [],
            "steps": [],
            "external_source_count": len(source_urls),
            "live_actions_held": True,
            "held_live_actions": _held_live_actions(clean_brief, clean_ticket),
            "secret_policy": _secret_policy(),
        }

    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        return {
            "status": "REVISE",
            "errors": ["workbench validation is not PASS"],
            "artifacts": [],
            "steps": [],
            "external_source_count": len(source_urls),
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "live_actions_held": True,
            "held_live_actions": _held_live_actions(clean_brief, clean_ticket),
            "secret_policy": _secret_policy(),
        }

    if not source_urls:
        return {
            "status": "REVISE",
            "errors": ["workday runs require at least one URL source"],
            "clarification_question": "Welche eine URL-Quelle soll ich fuer diesen Workday als aktuelle Basis verwenden?",
            "artifacts": [],
            "steps": [],
            "external_source_count": 0,
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "live_actions_held": True,
            "held_live_actions": _held_live_actions(clean_brief, clean_ticket),
            "secret_policy": _secret_policy(),
        }

    artifacts: list[dict[str, str]] = []
    steps: list[dict[str, Any]] = []
    step_errors: list[str] = []
    held_actions = _held_live_actions(clean_brief, clean_ticket)
    local_ai_topic = _safe_draft_text(clean_brief)

    if LOCAL_AI_HINTS.search(clean_brief):
        research_payload = local_ai.build_local_ai_research_brief(
            workbench=workbench,
            topic=local_ai_topic,
            summary=f"Source-backed workday research for: {local_ai_topic}",
            source=source_urls,
            note=[_safe_draft_text(clean_brief)],
            tag=["workday", "operator-os"],
            date=date,
            slug=f"{run_slug}-research",
            overwrite=overwrite,
        )
    else:
        research_payload = capture.build_capture(
            workbench=workbench,
            title=f"Workday Source Capture - {local_ai_topic[:90]}",
            summary=f"Source-backed operator workday note for: {local_ai_topic}",
            artifact_type="research-brief",
            area="local-ai",
            slug=f"{run_slug}-capture",
            date=date,
            sources=source_urls,
            tags=["workday", "operator-os", "source-backed"],
            notes=_safe_draft_text(clean_brief),
            questions=["Which claim needs verification before public or customer-facing use?"],
            overwrite=overwrite,
        )
    _append_step(steps, "source_research", research_payload)
    artifacts.extend(_collect_artifacts(research_payload))
    step_errors.extend(f"source_research: {error}" for error in research_payload.get("errors", []) or [])

    marketing_payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief=_safe_draft_text(clean_brief),
        slug=f"{run_slug}-campaign",
        date=date,
        sources=source_urls,
        customer_slug=customer_slug,
        overwrite=overwrite,
        require_sources=True,
    )
    _append_step(steps, "marketing_team_campaign", marketing_payload)
    artifacts.extend(_collect_artifacts(marketing_payload))
    step_errors.extend(f"marketing_team_campaign: {error}" for error in marketing_payload.get("errors", []) or [])

    content_payload = content_pack.build_content_draft_pack(
        workbench=workbench,
        topic=_safe_draft_text(clean_brief),
        limit=12,
        require_sources=True,
        date=date,
        slug=f"{run_slug}-content",
        overwrite=overwrite,
    )
    _append_step(steps, "content_draft_pack", content_payload)
    artifacts.extend(_collect_artifacts(content_payload))
    step_errors.extend(f"content_draft_pack: {error}" for error in content_payload.get("errors", []) or [])

    if clean_ticket or SUPPORT_HINTS.search(clean_brief):
        issue = _safe_draft_text(clean_ticket or clean_brief)
        support_payload = support_draft.build_support_draft(
            workbench=workbench,
            ticket_summary=issue,
            issue=issue,
            evidence=[f"Operator workday source: {source_urls[0]}"],
            source=source_urls,
            customer_slug=customer_slug,
            limit=8,
            date=date,
            slug=f"{run_slug}-support",
            overwrite=overwrite,
        )
        _append_step(steps, "support_draft", support_payload)
        artifacts.extend(_collect_artifacts(support_payload))
        step_errors.extend(f"support_draft: {error}" for error in support_payload.get("errors", []) or [])
    else:
        steps.append({"name": "support_draft", "status": "SKIPPED", "artifacts": [], "errors": []})

    daily_payload = daily.build_daily_brief(
        workbench=workbench,
        limit=12,
        require_sources=True,
        write_report=True,
        date=date,
        report_slug=run_slug,
        overwrite=overwrite,
    )
    _append_step(steps, "daily_brief", daily_payload)
    artifacts.extend(_collect_artifacts(daily_payload))
    step_errors.extend(f"daily_brief: {error}" for error in daily_payload.get("errors", []) or [])

    status = "PASS" if all(step.get("status") in {"PASS", "SKIPPED"} for step in steps) else "REVISE"
    payload: dict[str, Any] = {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "slug": run_slug,
        "errors": step_errors,
        "steps": steps,
        "artifacts": artifacts,
        "external_source_count": len(source_urls),
        "source_urls": source_urls,
        "live_actions_held": True,
        "held_live_actions": held_actions,
        "secret_policy": _secret_policy(),
        "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
    }

    report_path = workbench / "ops" / "reports" / f"{date}-{run_slug}-workday-pack.md"
    rel = report_path.relative_to(workbench).as_posix()
    if report_path.exists() and not overwrite:
        payload["status"] = "REVISE"
        payload.setdefault("errors", []).append(f"report already exists: {rel}")
    else:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(_report_markdown(payload, date=date, sources=source_urls), encoding="utf-8")
        report_artifact = {"type": "ops-report", "relative_path": rel, "path": str(report_path)}
        payload["report"] = report_artifact
        payload["artifacts"].append(report_artifact)
        report_errors = validator.validate_markdown_file(report_path, workbench, template=False)
        if report_errors:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).extend(report_errors)

    final_validation = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    payload["validator"] = {"status": final_validation.get("status"), "checks": final_validation.get("checks", [])}
    if final_validation.get("status") != "PASS":
        payload["status"] = "REVISE"
        payload.setdefault("errors", []).append("workbench validation failed after workday pack")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--brief", required=True)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--ticket-summary", default="")
    parser.add_argument("--customer-slug", default="")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_workday(
        workbench=Path(args.workbench),
        brief=str(args.brief or ""),
        sources=list(args.source or []),
        ticket_summary=str(args.ticket_summary or ""),
        customer_slug=str(args.customer_slug or ""),
        date=str(args.date),
        slug=str(args.slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        report = payload.get("report") or {}
        if report:
            print(report.get("relative_path", ""))
        if payload.get("clarification_question"):
            print(payload["clarification_question"])
        for error in payload.get("errors", []):
            print(f"error: {error}", file=sys.stderr)
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
