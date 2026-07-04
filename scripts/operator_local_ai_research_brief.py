#!/usr/bin/env python3
"""Build a source-backed Local-AI research brief in the Operator Workbench.

The helper writes one validated `research-brief` Markdown artifact for current
local-AI, LLM serving, RAG, model, and eval topics. It requires URL sources and
does not install models, expose services, authenticate connectors, read env/auth
files, or read raw customer data.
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
except ModuleNotFoundError:  # imported as scripts.operator_local_ai_research_brief in tests
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_TOPIC_CHARS = 240
MAX_TEXT_CHARS = 4000
MAX_SLUG_CHARS = 80
PROTECTED_VALUE_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)
LOCAL_AI_LIVE_ACTION_RE = re.compile(
    r"\b(?:installiere|install|starte|start service|serve live|expose|oeffne port|öffne port|"
    r"open port|deploy|public endpoint|internet freigeben|download model|pull model)\b",
    re.IGNORECASE,
)
KEYWORD_ALIASES = {
    "vllm": ("vllm",),
    "ollama": ("ollama",),
    "llama-cpp": ("llama.cpp", "llama-cpp"),
    "mlx": ("mlx",),
    "rag": ("rag", "retrieval"),
    "open-webui": ("open webui", "open-webui"),
    "huggingface": ("huggingface", "hugging face"),
    "eval": ("eval", "benchmark", "harness"),
    "quantization": ("quant", "quantization", "gguf"),
    "embeddings": ("embedding", "embeddings"),
}


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    if not lowered:
        lowered = "local-ai-research"
    return lowered[:MAX_SLUG_CHARS].strip("-") or "local-ai-research"


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _frontmatter(*, date: str, sources: list[str], tags: list[str]) -> str:
    return "\n".join(
        [
            "---",
            "type: research-brief",
            f"date: {date}",
            f"sources: {_json_list(sources[:30])}",
            f"tags: {_json_list(tags[:16])}",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _safe_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def _safe_input_errors(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        if len(value) > MAX_TEXT_CHARS:
            errors.append(f"{label} exceeds {MAX_TEXT_CHARS} characters")
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value) or PROTECTED_VALUE_HINT_RE.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _source_urls(sources: list[str]) -> list[str]:
    urls: list[str] = []
    for source in sources:
        cleaned = source.strip()
        if cleaned.startswith(("http://", "https://")) and cleaned not in urls:
            urls.append(cleaned)
    return urls


def _tags(topic: str, summary: str, notes: list[str], explicit_tags: list[str]) -> list[str]:
    text = f"{topic} {summary} {' '.join(notes)}".lower()
    tags = ["local-ai", "research-brief", "source-backed"]
    for tag in explicit_tags:
        cleaned = _slugify(tag)
        if cleaned and cleaned not in tags:
            tags.append(cleaned)
    for tag, aliases in KEYWORD_ALIASES.items():
        if any(alias in text for alias in aliases) and tag not in tags:
            tags.append(tag)
    return tags


def _source_note_lines(sources: list[str], notes: list[str]) -> str:
    lines = [f"- Source: {source}" for source in sources]
    for note in notes:
        lines.append(f"- Operator note: {note}")
    if not lines:
        return "- No URL source supplied; this brief is not acceptable."
    return "\n".join(lines)


def _research_markdown(
    *,
    topic: str,
    summary: str,
    sources: list[str],
    notes: list[str],
    tags: list[str],
    date: str,
) -> str:
    clean_summary = summary or f"Current Local-AI research brief for `{topic}`."
    return (
        _frontmatter(date=date, sources=sources, tags=tags)
        + f"# Local-AI Research Brief - {topic}\n\n"
        + "## Summary\n\n"
        + clean_summary
        + "\n\n## Source Notes\n\n"
        + _source_note_lines(sources, notes)
        + "\n\n## Tradeoffs\n\n"
        + "- Separate what the source says from operator interpretation.\n"
        + "- Compare serving/runtime impact across vLLM, Ollama, llama.cpp, MLX, Open WebUI, Hugging Face, and RAG/eval tooling where relevant.\n"
        + "- Verify freshness before public content or customer recommendations.\n"
        + "- Treat benchmark, quantization, GPU/VRAM, Apple Silicon, licensing, and deployment claims as decision risks until confirmed.\n\n"
        + "## Decisions\n\n"
        + "- Store as draft-only Workbench research.\n"
        + "- Do not install models, expose services, open ports, authenticate connectors, publish content, or mutate customer systems from this brief.\n"
        + "- Feed source-backed conclusions into content/support helpers only after human review.\n\n"
        + "## Open Questions\n\n"
        + "- Which claim needs an official changelog, release note, paper, or benchmark before reuse?\n"
        + "- Does this affect customer architecture, content positioning, support FAQ, or internal tooling first?\n"
        + "- What should be tested locally before this becomes advice?\n\n"
        + "## Follow-ups\n\n"
        + "- Run operator_workbench_validate.py --json.\n"
        + "- Convert approved insights into a content draft pack or customer-safe support draft.\n"
        + "- If implementation is requested, create a separate plan and keep install/expose actions behind approval gates.\n"
    )


def build_local_ai_research_brief(
    *,
    workbench: Path,
    topic: str,
    summary: str = "",
    source: list[str] | None = None,
    note: list[str] | None = None,
    tag: list[str] | None = None,
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_topic = _safe_text(topic)
    clean_summary = _safe_text(summary)
    clean_sources = [_safe_text(item) for item in source or [] if item.strip()]
    clean_notes = [_safe_text(item) for item in note or [] if item.strip()]
    clean_tags = [_safe_text(item) for item in tag or [] if item.strip()]
    errors: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    if not clean_topic:
        errors.append("topic is required")
    if len(clean_topic) > MAX_TOPIC_CHARS:
        errors.append(f"topic exceeds {MAX_TOPIC_CHARS} characters")
    if LOCAL_AI_LIVE_ACTION_RE.search(f"{clean_topic} {clean_summary}"):
        errors.append("local-ai research helper refuses live install/service/expose instructions")
    url_sources = _source_urls(clean_sources)
    if not url_sources:
        errors.append("local-ai research briefs require at least one URL source")
    errors.extend(
        _safe_input_errors(
            [
                ("topic", clean_topic),
                ("summary", clean_summary),
                ("slug", slug),
                *[(f"source[{index}]", item) for index, item in enumerate(clean_sources)],
                *[(f"note[{index}]", item) for index, item in enumerate(clean_notes)],
                *[(f"tag[{index}]", item) for index, item in enumerate(clean_tags)],
            ]
        )
    )
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
        return _revise_payload(workbench=workbench, errors=errors, validation=validation)
    if errors:
        return _revise_payload(workbench=workbench, errors=errors, validation=validation)

    brief_slug = _slugify(slug or clean_topic)
    path = workbench / "research" / "briefs" / f"{date}-{brief_slug}.md"
    rel = path.relative_to(workbench).as_posix()
    if path.exists() and not overwrite:
        return _revise_payload(
            workbench=workbench,
            errors=[f"artifact already exists: {rel}"],
            validation=validation,
            external_source_count=len(url_sources),
        )

    tags = _tags(clean_topic, clean_summary, clean_notes, clean_tags)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        _research_markdown(
            topic=clean_topic,
            summary=clean_summary,
            sources=url_sources,
            notes=clean_notes,
            tags=tags,
            date=date,
        ),
        encoding="utf-8",
    )
    artifact_errors = validator.validate_markdown_file(path, workbench, template=False)
    report = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    if report.get("status") != "PASS":
        artifact_errors.append("workbench validation failed after local-ai research brief")
    status = "PASS" if not artifact_errors else "REVISE"
    artifact = {"type": "research-brief", "relative_path": rel, "path": str(path)}
    return {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "topic": clean_topic,
        "errors": artifact_errors,
        "artifact": artifact,
        "artifacts": [artifact],
        "source_count": len(url_sources),
        "external_source_count": len(url_sources),
        "source_urls": url_sources,
        "validator": report,
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }


def _revise_payload(
    *,
    workbench: Path,
    errors: list[str],
    validation: dict[str, Any],
    external_source_count: int = 0,
) -> dict[str, Any]:
    return {
        "status": "REVISE",
        "workbench": str(workbench),
        "errors": errors,
        "artifact": {},
        "artifacts": [],
        "source_count": external_source_count,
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
        "model_installed": False,
        "service_exposed": False,
        "connector_authenticated": False,
        "customer_system_mutated": False,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--topic", required=True)
    parser.add_argument("--summary", default="")
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--note", action="append", default=[])
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_local_ai_research_brief(
        workbench=Path(args.workbench),
        topic=str(args.topic or ""),
        summary=str(args.summary or ""),
        source=list(args.source or []),
        note=list(args.note or []),
        tag=list(args.tag or []),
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
