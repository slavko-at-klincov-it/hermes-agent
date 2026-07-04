#!/usr/bin/env python3
"""Build a customer-safe support reply draft in the Operator Workbench.

The helper writes one validated `support-draft` Markdown artifact from a
redacted ticket summary and optional source-backed Workbench notes. It does not
send replies, close tickets, change ticket status, export customer data, read
env/auth files, or read raw customer attachments.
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
    import operator_marketing_daily_brief as daily
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_support_draft in tests
    from scripts import operator_marketing_daily_brief as daily  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_SUMMARY_CHARS = 2400
MAX_SLUG_CHARS = 80
SUPPORT_LIVE_ACTION_RE = re.compile(
    r"\b(?:send|sende|versende|schicke|reply live|antworte live|close|schliesse|schließe|"
    r"resolve|loese|löse|delete|loesche|lösche|export|exportiere|assign|weise zu|"
    r"change status|status aendern|status ändern)\b",
    re.IGNORECASE,
)
PROTECTED_VALUE_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    if not lowered:
        lowered = "support-draft"
    return lowered[:MAX_SLUG_CHARS].strip("-") or "support-draft"


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _frontmatter(*, date: str, sources: list[str], tags: list[str], customer_slug: str) -> str:
    return "\n".join(
        [
            "---",
            "type: support-draft",
            f"date: {date}",
            f"sources: {_json_list(sources[:30])}",
            f"tags: {_json_list(tags[:12])}",
            "status: draft",
            f"customer_slug: {customer_slug}",
            "---",
            "",
        ]
    )


def _safe_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def _safe_input_errors(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        if len(value) > MAX_SUMMARY_CHARS:
            errors.append(f"{label} exceeds {MAX_SUMMARY_CHARS} characters")
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINT_RE.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _candidate_sources(candidates: list[dict[str, Any]], explicit_sources: list[str]) -> list[str]:
    values: list[str] = []
    for source in explicit_sources:
        source_text = source.strip()
        if source_text and source_text not in values:
            values.append(source_text)
    for candidate in candidates:
        rel = str(candidate.get("path") or "").strip()
        if rel and rel not in values:
            values.append(rel)
        for source in candidate.get("external_sources") or []:
            source_text = str(source).strip()
            if source_text and source_text not in values:
                values.append(source_text)
    if not values:
        values.append("operator-provided-redacted-ticket-summary")
    return values


def _candidate_filter_values(explicit_sources: list[str], evidence: list[str]) -> list[str]:
    values = [source.strip() for source in explicit_sources if source.strip()]
    for item in evidence:
        cleaned = item.strip()
        if cleaned:
            values.append(cleaned)
    return values


def _candidate_matches_source_filter(candidate: dict[str, Any], source_filter: list[str]) -> bool:
    if not source_filter:
        return True
    rel = str(candidate.get("path") or "").strip()
    path_filters = [
        item.strip()
        for item in source_filter
        if item.strip() and not item.strip().startswith(("http://", "https://"))
    ]
    if path_filters:
        return any(cleaned == rel or rel in cleaned or cleaned in rel for cleaned in path_filters)
    candidate_sources = [str(item).strip() for item in candidate.get("sources") or []]
    candidate_sources.extend(str(item).strip() for item in candidate.get("external_sources") or [])
    values = [rel, *candidate_sources]
    for wanted in source_filter:
        cleaned = wanted.strip()
        if not cleaned:
            continue
        is_url_filter = cleaned.startswith(("http://", "https://"))
        if cleaned == rel or (not is_url_filter and rel in cleaned) or (not is_url_filter and cleaned in rel):
            return True
        if not is_url_filter:
            continue
        if any(cleaned == value for value in values):
            return True
    return False


def _filter_candidates(candidates: list[dict[str, Any]], source_filter: list[str], *, limit: int) -> list[dict[str, Any]]:
    filtered = [candidate for candidate in candidates if _candidate_matches_source_filter(candidate, source_filter)]
    return filtered[: max(1, limit)]


def _evidence_lines(
    *,
    ticket_summary: str,
    issue: str,
    evidence: list[str],
    candidates: list[dict[str, Any]],
) -> list[str]:
    lines: list[str] = []
    if ticket_summary:
        lines.append(f"- Redacted ticket summary: {ticket_summary}")
    if issue:
        lines.append(f"- Issue / request: {issue}")
    for item in evidence:
        cleaned = item.strip()
        if cleaned:
            lines.append(f"- Operator evidence: {cleaned}")
    for candidate in candidates[:6]:
        rel = str(candidate.get("path") or "").strip()
        summary = str(candidate.get("summary") or rel or "source artifact").strip()
        lines.append(f"- Workbench context `{rel}`: {summary}")
        for note in candidate.get("source_notes") or []:
            note_text = str(note).strip()
            if note_text:
                lines.append(f"  - {note_text}")
    if not lines:
        lines.append("- No ticket evidence supplied; ask for a redacted ticket summary before replying.")
    return lines


def _hypothesis_lines(issue: str, candidates: list[dict[str, Any]]) -> list[str]:
    base = issue or (str(candidates[0].get("summary") or "") if candidates else "")
    lowered = base.lower()
    lines: list[str] = []
    if any(term in lowered for term in ("rag", "retrieval", "quelle", "source", "citation")):
        lines.append("- Retrieval/source mismatch, stale index, or missing citation guard.")
    if any(term in lowered for term in ("vllm", "ollama", "model", "llm", "latency", "gpu")):
        lines.append("- Local model serving, resource pressure, model selection, or queue latency issue.")
    if any(term in lowered for term in ("login", "auth", "token", "permission", "zugriff")):
        lines.append("- Permission, session, or tenant-scoped access issue.")
    if not lines:
        lines.append("- Needs triage: reproduce from the customer's described steps before naming a root cause.")
    lines.append("- Keep hypotheses internal until evidence confirms them.")
    return lines


def _customer_safe_draft(*, issue: str, ticket_summary: str) -> str:
    subject = issue or ticket_summary or "your request"
    lowered = f"{issue} {ticket_summary}".lower()
    is_local_ai_architecture = any(
        term in lowered
        for term in (
            "local ai",
            "local-ai",
            "lokale ki",
            "rag",
            "vllm",
            "ollama",
            "llama.cpp",
            "open webui",
            "tgi",
            "internal documents",
            "provider",
        )
    )
    if is_local_ai_architecture:
        return (
            "Hi,\n\n"
            "thanks for the context. I would not choose a single tool from the name alone yet. "
            "For a local AI/RAG setup, the safer next step is to separate the architecture layers and prove the constraints before we recommend a stack.\n\n"
            "Current draft view:\n"
            "- If the priority is local developer/operator ergonomics, Ollama can be a practical runtime candidate.\n"
            "- If the priority is API serving, concurrency, and throughput, vLLM or Hugging Face TGI should be evaluated as serving layers.\n"
            "- If the priority is broad hardware support, GGUF models, CPU paths, or constrained machines, llama.cpp should stay in the comparison.\n"
            "- If the priority is a usable chat/RAG operator surface, Open WebUI can be evaluated as the UI/workflow layer, but it does not replace retrieval quality checks.\n"
            "- For RAG, the deciding gate is not the UI. We need a small evaluation set with expected sources, citation checks, freshness checks, and failure cases before calling the setup reliable.\n\n"
            "Before making a recommendation, I would confirm: target hardware, expected concurrency, document sensitivity, allowed model licenses, latency/throughput goals, required offline behavior, and the evaluation questions we will use to judge retrieval quality.\n\n"
            "I will not change production settings, close the ticket, or send external updates without approval. "
            "No customer data flows, ticket status, or external services should be changed from this draft. "
            "My proposed next step is a short discovery plus a contained proof-of-concept plan with redacted test documents and explicit pass/fail gates.\n\n"
            "Best,\n"
            "Slavko"
        )
    return (
        "Hi,\n\n"
        f"thanks for the details about {subject}. I have captured the issue and will treat this as an investigation item rather than guessing from the first symptom.\n\n"
        "Current understanding:\n"
        "- I will verify the reported behavior against the available evidence.\n"
        "- I will separate confirmed facts from assumptions before recommending a change.\n"
        "- I will not change production settings, close the ticket, or send external updates without approval.\n\n"
        "Next step from my side: I will check the relevant logs/configuration or reproduce the described path, then come back with either a concrete fix plan or the exact missing detail needed to continue.\n\n"
        "Best,\n"
        "Slavko"
    )


def _support_markdown(
    *,
    title: str,
    issue: str,
    ticket_summary: str,
    evidence: list[str],
    candidates: list[dict[str, Any]],
    sources: list[str],
    tags: list[str],
    customer_slug: str,
    date: str,
) -> str:
    summary = ticket_summary or issue or "Customer-safe support reply draft."
    return (
        _frontmatter(date=date, sources=sources, tags=tags, customer_slug=customer_slug)
        + f"# {title}\n\n"
        + "## Summary\n\n"
        + f"{summary}\n\n"
        + "## Evidence\n\n"
        + "\n".join(_evidence_lines(ticket_summary=ticket_summary, issue=issue, evidence=evidence, candidates=candidates))
        + "\n\n## Root-Cause Hypotheses\n\n"
        + "\n".join(_hypothesis_lines(issue or ticket_summary, candidates))
        + "\n\n## Customer-Safe Draft\n\n"
        + _customer_safe_draft(issue=issue, ticket_summary=ticket_summary)
        + "\n\n## Open Questions\n\n"
        + "- What exact customer-visible behavior can be reproduced safely?\n"
        + "- Which logs/configuration can be inspected without exposing secrets or raw customer data?\n"
        + "- Does the customer need a workaround before the root cause is confirmed?\n\n"
        + "## Follow-ups\n\n"
        + "- Run operator_workbench_validate.py --json.\n"
        + "- Ask for human approval before sending any reply or closing any ticket.\n"
        + "- If the issue becomes repeated, capture a redacted knowledge-entry or customer-insight-brief.\n"
    )


def build_support_draft(
    *,
    workbench: Path,
    ticket_summary: str = "",
    issue: str = "",
    evidence: list[str] | None = None,
    source: list[str] | None = None,
    customer_slug: str = "",
    limit: int = 6,
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_summary = _safe_text(ticket_summary)
    clean_issue = _safe_text(issue)
    clean_customer_slug = _slugify(customer_slug) if customer_slug.strip() else ""
    clean_evidence = [_safe_text(item) for item in evidence or [] if item.strip()]
    clean_sources = [_safe_text(item) for item in source or [] if item.strip()]
    errors: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    if not clean_summary and not clean_issue:
        errors.append("ticket summary or issue is required")
    if SUPPORT_LIVE_ACTION_RE.search(f"{clean_summary} {clean_issue}"):
        errors.append("support draft helper refuses live send/close/status/export instructions")
    errors.extend(
        _safe_input_errors(
            [
                ("ticket_summary", clean_summary),
                ("issue", clean_issue),
                ("customer_slug", customer_slug),
                *[(f"evidence[{index}]", item) for index, item in enumerate(clean_evidence)],
                *[(f"source[{index}]", item) for index, item in enumerate(clean_sources)],
            ]
        )
    )
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
        return _revise_payload(
            workbench=workbench,
            errors=errors,
            validation=validation,
        )
    if errors:
        return _revise_payload(
            workbench=workbench,
            errors=errors,
            validation=validation,
        )

    source_filter = _candidate_filter_values(clean_sources, clean_evidence)
    candidate_limit = 500 if source_filter else max(1, limit)
    candidates = daily._source_candidates(workbench, limit=candidate_limit)
    candidates = _filter_candidates(candidates, source_filter, limit=max(1, limit))
    title_source = clean_issue or clean_summary
    support_slug = _slugify(slug or title_source)
    path = workbench / "support" / "drafts" / f"{date}-{support_slug}.md"
    rel = path.relative_to(workbench).as_posix()
    if path.exists() and not overwrite:
        return _revise_payload(
            workbench=workbench,
            errors=[f"artifact already exists: {rel}"],
            validation=validation,
            source_count=len(candidates),
            external_source_count=sum(len(candidate.get("external_sources", [])) for candidate in candidates),
        )

    sources = _candidate_sources(candidates, clean_sources)
    tags = ["support", "draft-only", "customer-safe"]
    for candidate in candidates:
        for tag in candidate.get("tags") or []:
            tag_text = str(tag).strip()
            if tag_text and tag_text not in tags:
                tags.append(tag_text)
            if len(tags) >= 10:
                break
    title = f"Support Draft - {title_source[:80].strip() or support_slug}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        _support_markdown(
            title=title,
            issue=clean_issue,
            ticket_summary=clean_summary,
            evidence=clean_evidence,
            candidates=candidates,
            sources=sources,
            tags=tags,
            customer_slug=clean_customer_slug,
            date=date,
        ),
        encoding="utf-8",
    )
    artifact_errors = validator.validate_markdown_file(path, workbench, template=False)
    report = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    if report.get("status") != "PASS":
        artifact_errors.append("workbench validation failed after support draft")
    status = "PASS" if not artifact_errors else "REVISE"
    return {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "errors": artifact_errors,
        "artifact": {"type": "support-draft", "relative_path": rel, "path": str(path)},
        "artifacts": [{"type": "support-draft", "relative_path": rel, "path": str(path)}],
        "source_count": len(candidates),
        "external_source_count": sum(len(candidate.get("external_sources", [])) for candidate in candidates),
        "source_paths": [str(candidate.get("path") or "") for candidate in candidates],
        "source_filter": source_filter,
        "validator": report,
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }


def _revise_payload(
    *,
    workbench: Path,
    errors: list[str],
    validation: dict[str, Any],
    source_count: int = 0,
    external_source_count: int = 0,
) -> dict[str, Any]:
    return {
        "status": "REVISE",
        "workbench": str(workbench),
        "errors": errors,
        "artifact": {},
        "artifacts": [],
        "source_count": source_count,
        "external_source_count": external_source_count,
        "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "customer_reply_sent": False,
        "ticket_closed": False,
        "customer_data_exported": False,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--ticket-summary", default="")
    parser.add_argument("--issue", default="")
    parser.add_argument("--evidence", action="append", default=[])
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--customer-slug", default="")
    parser.add_argument("--limit", type=int, default=6)
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_support_draft(
        workbench=Path(args.workbench),
        ticket_summary=str(args.ticket_summary or ""),
        issue=str(args.issue or ""),
        evidence=list(args.evidence or []),
        source=list(args.source or []),
        customer_slug=str(args.customer_slug or ""),
        limit=max(1, int(args.limit)),
        date=str(args.date),
        slug=str(args.slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        artifact = payload.get("artifact") or {}
        if artifact:
            print(artifact.get("relative_path", ""))
        for error in payload.get("errors", []):
            print(f"error: {error}", file=sys.stderr)
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
