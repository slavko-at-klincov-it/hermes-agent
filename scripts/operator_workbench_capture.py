#!/usr/bin/env python3
"""Capture a source-backed note into the Hermes Operator Workbench.

This helper writes only validated Markdown artifacts. It does not read env
files, auth files, raw attachments, raw customer exports, or token files.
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
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_workbench_capture in tests
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_TITLE_CHARS = 140
MAX_TEXT_CHARS = 4000
MAX_SLUG_CHARS = 80
CAPTURE_TYPES = ("knowledge-entry", "research-brief", "customer-insight-brief")
KNOWLEDGE_AREAS = ("local-ai", "rag", "tools")
CURRENT_RESEARCH_HINTS = re.compile(
    r"\b(?:latest|current|aktuell|neueste|heute|today|"
    r"local[- ]?ai|lokale ki|llm|rag|vllm|ollama|llama\.cpp|mlx|open webui|huggingface)\b",
    re.IGNORECASE,
)
PROTECTED_VALUE_HINTS = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    if not lowered:
        lowered = "captured-note"
    return lowered[:MAX_SLUG_CHARS].strip("-") or "captured-note"


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _frontmatter(
    artifact_type: str,
    *,
    date: str,
    sources: list[str],
    tags: list[str],
    customer_slug: str = "",
) -> str:
    return "\n".join(
        [
            "---",
            f"type: {artifact_type}",
            f"date: {date}",
            f"sources: {_json_list(sources)}",
            f"tags: {_json_list(tags)}",
            "status: draft",
            f"customer_slug: {customer_slug}",
            "---",
            "",
        ]
    )


def _bullets(values: list[str], *, empty: str) -> str:
    cleaned = [value.strip() for value in values if value.strip()]
    if not cleaned:
        return f"- {empty}"
    return "\n".join(f"- {value}" for value in cleaned)


def _safe_inputs(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        if len(value) > MAX_TEXT_CHARS:
            errors.append(f"{label} exceeds {MAX_TEXT_CHARS} characters")
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINTS.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _relative_path(
    *,
    artifact_type: str,
    date: str,
    slug: str,
    area: str,
) -> str:
    if artifact_type == "knowledge-entry":
        return f"kb/{area}/{date}-{slug}.md"
    if artifact_type == "research-brief":
        return f"research/briefs/{date}-{slug}.md"
    if artifact_type == "customer-insight-brief":
        return f"marketing/customer-insights/{date}-{slug}.md"
    raise ValueError(f"unsupported capture type: {artifact_type}")


def _section_text(
    section: str,
    *,
    artifact_type: str,
    title: str,
    summary: str,
    notes: str,
    sources: list[str],
    questions: list[str],
) -> str:
    source_lines = _bullets(sources, empty="No external source URL provided yet; treat this as an unverified operator note.")
    question_lines = _bullets(questions, empty="What needs verification before this becomes public or customer-facing?")
    if section == "Summary":
        return summary
    if section in {"Source Notes", "Evidence"}:
        note_lines = _bullets([notes], empty="No extra source notes captured.")
        return f"{source_lines}\n{note_lines}"
    if section == "Tradeoffs":
        return "- Keep factual claims source-backed.\n- Separate operator assumptions from verified facts.\n- Recheck current tool/model details before public content."
    if section == "Signal":
        return summary
    if section == "Customer Context":
        return "- Redacted operator note; no raw customer export stored."
    if section == "Repeated Questions":
        return question_lines
    if section == "Product / Offer Implications":
        return "- Potential content, support, or consulting offer signal; validate with more evidence."
    if section == "Content Opportunities":
        return f"- Turn `{title}` into a LinkedIn, newsletter, or Podcast / Toilet Talk draft after verification."
    if section == "Support Follow-ups":
        return "- If this came from support, create a separate customer-safe support draft before replying."
    if section == "Decisions":
        return "- Store as draft-only Workbench knowledge.\n- Do not publish, send, export, or mutate external systems from this capture."
    if section == "Open Questions":
        return question_lines
    if section == "Follow-ups":
        return "- Run operator_workbench_validate.py --json.\n- Use the Daily-Brief helper after sources are captured."
    return f"Captured note for `{artifact_type}`; review and refine before use."


def _artifact_markdown(
    *,
    artifact_type: str,
    title: str,
    summary: str,
    notes: str,
    sources: list[str],
    tags: list[str],
    questions: list[str],
    date: str,
    customer_slug: str,
) -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body = "\n\n".join(
        f"## {section}\n\n{_section_text(section, artifact_type=artifact_type, title=title, summary=summary, notes=notes, sources=sources, questions=questions)}"
        for section in sections
    )
    return (
        _frontmatter(artifact_type, date=date, sources=sources, tags=tags, customer_slug=customer_slug)
        + f"# {title}\n\n"
        + body
        + "\n"
    )


def build_capture(
    *,
    workbench: Path,
    title: str,
    summary: str,
    artifact_type: str = "knowledge-entry",
    area: str = "local-ai",
    slug: str = "",
    date: str = DEFAULT_DATE,
    sources: list[str] | None = None,
    tags: list[str] | None = None,
    notes: str = "",
    questions: list[str] | None = None,
    customer_slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_title = re.sub(r"\s+", " ", title.strip())
    clean_summary = re.sub(r"\s+", " ", summary.strip())
    clean_sources = [source.strip() for source in sources or [] if source.strip()]
    clean_tags = [tag.strip() for tag in tags or [] if tag.strip()]
    clean_questions = [question.strip() for question in questions or [] if question.strip()]
    clean_notes = notes.strip()
    errors: list[str] = []
    if artifact_type not in CAPTURE_TYPES:
        errors.append(f"artifact_type must be one of: {', '.join(CAPTURE_TYPES)}")
    if area not in KNOWLEDGE_AREAS:
        errors.append(f"area must be one of: {', '.join(KNOWLEDGE_AREAS)}")
    if not clean_title:
        errors.append("title is required")
    if len(clean_title) > MAX_TITLE_CHARS:
        errors.append(f"title exceeds {MAX_TITLE_CHARS} characters")
    if not clean_summary:
        errors.append("summary is required")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    safety_values = [
        ("title", clean_title),
        ("summary", clean_summary),
        ("notes", clean_notes),
        ("customer_slug", customer_slug),
        *[(f"source[{index}]", source) for index, source in enumerate(clean_sources)],
        *[(f"tag[{index}]", tag) for index, tag in enumerate(clean_tags)],
        *[(f"question[{index}]", question) for index, question in enumerate(clean_questions)],
    ]
    errors.extend(_safe_inputs(safety_values))
    current_sensitive = bool(CURRENT_RESEARCH_HINTS.search(f"{clean_title} {clean_summary} {clean_notes}"))
    if artifact_type == "research-brief" and current_sensitive and not any(
        source.startswith(("http://", "https://")) for source in clean_sources
    ):
        errors.append("current research briefs require at least one URL source")
    if errors:
        return {"status": "REVISE", "errors": errors, "artifacts": [], "secret_policy": _secret_policy()}

    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        return {
            "status": "REVISE",
            "errors": ["workbench preflight failed"],
            "artifacts": [],
            "validator": validation,
            "secret_policy": _secret_policy(),
        }

    artifact_slug = _slugify(slug or clean_title)
    rel = _relative_path(artifact_type=artifact_type, date=date, slug=artifact_slug, area=area)
    path = workbench / rel
    if path.exists() and not overwrite:
        return {
            "status": "REVISE",
            "errors": [f"artifact already exists: {rel}"],
            "artifacts": [],
            "secret_policy": _secret_policy(),
        }

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        _artifact_markdown(
            artifact_type=artifact_type,
            title=clean_title,
            summary=clean_summary,
            notes=clean_notes,
            sources=clean_sources,
            tags=clean_tags or [artifact_slug],
            questions=clean_questions,
            date=date,
            customer_slug=customer_slug,
        ),
        encoding="utf-8",
    )
    artifact = {"type": artifact_type, "relative_path": rel, "path": str(path)}
    report = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    status = "PASS" if report.get("status") == "PASS" else "REVISE"
    errors = [] if status == "PASS" else ["workbench validation failed after capture"]
    return {
        "status": status,
        "workbench": str(workbench),
        "artifact": artifact,
        "artifacts": [artifact],
        "validator": report,
        "errors": errors,
        "secret_policy": _secret_policy(),
    }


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
    parser.add_argument("--title", required=True)
    parser.add_argument("--summary", required=True)
    parser.add_argument("--artifact-type", choices=CAPTURE_TYPES, default="knowledge-entry")
    parser.add_argument("--area", choices=KNOWLEDGE_AREAS, default="local-ai")
    parser.add_argument("--slug", default="")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--notes", default="")
    parser.add_argument("--question", action="append", default=[])
    parser.add_argument("--customer-slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_capture(
        workbench=Path(args.workbench),
        title=str(args.title),
        summary=str(args.summary),
        artifact_type=str(args.artifact_type),
        area=str(args.area),
        slug=str(args.slug),
        date=str(args.date),
        sources=list(args.source or []),
        tags=list(args.tag or []),
        notes=str(args.notes or ""),
        questions=list(args.question or []),
        customer_slug=str(args.customer_slug or ""),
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
