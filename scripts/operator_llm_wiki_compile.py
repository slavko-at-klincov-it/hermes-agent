#!/usr/bin/env python3
"""Compile Operator Workbench Markdown artifacts into an interlinked LLM wiki.

This is the local, draft-only Hermes implementation of the LLM-Wiki pattern:
raw/source-backed workbench artifacts stay where they are, while `wiki/`
contains lightweight index, concept, and source-map pages that compound over
time. It does not call external APIs, mutate connectors, read env/auth files, or
read raw customer exports.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

try:
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_llm_wiki_compile in tests
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_SUMMARY_CHARS = 260
MAX_CONCEPTS = 16
MAX_ARTIFACTS_PER_CONCEPT = 12
MAX_SOURCES = 60
AUTO_CONCEPT_MIN_COUNT = 2
PROTECTED_VALUE_HINT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)
GENERIC_TAGS = {
    "draft-only",
    "source-backed",
    "operator-os",
    "research-brief",
    "ops-report",
    "content",
    "marketing",
}
NOISY_AUTO_CONCEPT_RE = re.compile(r"(?:\d{4}-\d{2}-\d{2}|\d{8}|sgbv\d|codex-slice|probe-workday)")


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "connector_auth_attempted": False,
        "live_mutation_attempted": False,
    }


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    return lowered[:80].strip("-") or "llm-wiki"


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _frontmatter(artifact_type: str, *, date: str, sources: list[str], tags: list[str]) -> str:
    return "\n".join(
        [
            "---",
            f"type: {artifact_type}",
            f"date: {date}",
            f"sources: {_json_list(sources[:MAX_SOURCES])}",
            f"tags: {_json_list(tags)}",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _list_values(raw: str) -> list[str]:
    text = str(raw or "").strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    values: list[str] = []
    for item in text.split(","):
        cleaned = item.strip().strip("\"'")
        if cleaned and cleaned not in values:
            values.append(cleaned)
    return values


def _section_content(body: str, section: str) -> str:
    sections = validator._section_content(body)  # type: ignore[attr-defined]
    return str(sections.get(section) or "").strip()


def _short_summary(body: str, fallback: str) -> str:
    summary = _section_content(body, "Summary") or fallback
    summary = re.sub(r"\s+", " ", summary).strip()
    if len(summary) > MAX_SUMMARY_CHARS:
        summary = summary[:MAX_SUMMARY_CHARS].rstrip() + "..."
    return summary or fallback


def _safe_markdown_artifacts(workbench: Path) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    for path in validator._safe_markdown_paths(workbench):  # type: ignore[attr-defined]
        rel = path.relative_to(workbench).as_posix()
        if rel.startswith(("templates/", "wiki/")) or rel == "README.md":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if validator.SECRET_VALUE_RE.search(text) or PROTECTED_VALUE_HINT_RE.search(text):
            continue
        frontmatter, body = validator._parse_frontmatter(text)  # type: ignore[attr-defined]
        artifact_type = str(frontmatter.get("type") or "").strip()
        if artifact_type not in validator.ARTIFACT_TYPES:
            continue
        title = ""
        for line in body.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        title = title or Path(rel).stem.replace("-", " ")
        tags = [_slugify(tag) for tag in _list_values(frontmatter.get("tags", ""))]
        sources = [source for source in _list_values(frontmatter.get("sources", "")) if source.startswith(("http://", "https://"))]
        artifacts.append(
            {
                "relative_path": rel,
                "title": title,
                "type": artifact_type,
                "date": str(frontmatter.get("date") or ""),
                "tags": [tag for tag in tags if tag],
                "sources": sources,
                "summary": _short_summary(body, title),
            }
        )
    return artifacts


def _concepts(artifacts: list[dict[str, Any]], explicit: list[str]) -> list[str]:
    if explicit:
        return [_slugify(item) for item in explicit if _slugify(item)]
    counts: Counter[str] = Counter()
    for artifact in artifacts:
        for tag in artifact["tags"]:
            if tag not in GENERIC_TAGS:
                counts[tag] += 1
        artifact_type = _slugify(str(artifact["type"]))
        if artifact_type not in GENERIC_TAGS:
            counts[artifact_type] += 1
    concepts: list[str] = []
    for tag, count in counts.most_common():
        if count < AUTO_CONCEPT_MIN_COUNT:
            continue
        if len(tag) > 42 or NOISY_AUTO_CONCEPT_RE.search(tag):
            continue
        concepts.append(tag)
        if len(concepts) >= MAX_CONCEPTS:
            break
    return concepts


def _artifact_line(artifact: dict[str, Any]) -> str:
    rel = artifact["relative_path"]
    return f"- `{rel}` ({artifact['type']}, {artifact['date']}): {artifact['summary']}"


def _source_inventory(artifacts: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for artifact in artifacts:
        for source in artifact["sources"]:
            by_source[source].append(artifact)
    return dict(sorted(by_source.items(), key=lambda item: item[0]))


def _write(path: Path, text: str, *, overwrite: bool) -> str:
    if path.exists() and not overwrite:
        return f"artifact already exists: {path}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return ""


def _prune_stale_concepts(workbench: Path, keep: set[Path]) -> list[str]:
    removed: list[str] = []
    concepts_dir = workbench / "wiki" / "concepts"
    if not concepts_dir.is_dir():
        return removed
    for path in concepts_dir.glob("*.md"):
        resolved = path.resolve(strict=False)
        if resolved in keep:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        frontmatter, _body = validator._parse_frontmatter(text)  # type: ignore[attr-defined]
        if frontmatter.get("type") != "llm-wiki-concept":
            continue
        path.unlink()
        removed.append(path.relative_to(workbench).as_posix())
    return removed


def _index_markdown(*, date: str, artifacts: list[dict[str, Any]], concepts: list[str], sources: list[str]) -> str:
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for artifact in artifacts:
        by_type[str(artifact["type"])].append(artifact)
    inventory_lines: list[str] = []
    for artifact_type in sorted(by_type):
        inventory_lines.append(f"- {artifact_type}: {len(by_type[artifact_type])} artifact(s)")
    concept_lines = [f"- [[{concept}]]: compiled page from workbench tags/types" for concept in concepts] or ["- No concepts compiled yet."]
    source_lines = [f"- {source}" for source in sources[:MAX_SOURCES]] or ["- No URL sources found yet."]
    return (
        _frontmatter(
            "llm-wiki-index",
            date=date,
            sources=sources,
            tags=["llm-wiki", "knowledge-base", "operator-os"],
        )
        + "# Hermes LLM Wiki Index\n\n"
        + "## Summary\n\n"
        + f"Compiled index for the Hermes Operator Workbench. It covers {len(artifacts)} source-backed Markdown artifact(s), {len(concepts)} concept page(s), and {len(sources)} URL source(s). This is draft-only operator memory, not a public claim.\n\n"
        + "## Schema\n\n"
        + "- `kb/`, `research/briefs/`, `content/`, `marketing/`, `support/`, and `ops/` remain the source-backed workbench.\n"
        + "- `wiki/` is the compiled navigation layer for Hermes and the operator.\n"
        + "- Source pages are not raw customer exports; no env/auth/token files belong here.\n"
        + "- Update this index by running `operator_llm_wiki_compile.py --overwrite --json`.\n\n"
        + "## Source Inventory\n\n"
        + "\n".join(inventory_lines or ["- No artifacts found."])
        + "\n\n## Concept Map\n\n"
        + "\n".join(concept_lines)
        + "\n\n## Query Starters\n\n"
        + "- What do we already know about local AI serving decisions?\n"
        + "- Which claims are ready for content, and which need source refresh?\n"
        + "- Which customer/support questions repeat often enough to become KB pages?\n"
        + "- Which video ideas already have proof assets?\n\n"
        + "## Maintenance Log\n\n"
        + f"- {date}: Compiled by Hermes operator LLM-Wiki compiler.\n\n"
        + "## Open Questions\n\n"
        + "\n".join(source_lines[:12])
        + "\n\n## Follow-ups\n\n"
        + "- Add high-value brain dumps with `/agent capture ...`.\n"
        + "- Re-run the compiler after research/content/support work.\n"
        + "- Review low-source concepts before using them in customer advice or public videos.\n"
    )


def _concept_markdown(*, date: str, concept: str, artifacts: list[dict[str, Any]], sources: list[str]) -> str:
    relevant = [
        artifact
        for artifact in artifacts
        if concept in artifact["tags"] or concept == _slugify(str(artifact["type"]))
    ][:MAX_ARTIFACTS_PER_CONCEPT]
    lines = [_artifact_line(artifact) for artifact in relevant] or ["- No matching source-backed artifacts yet."]
    related = sorted({tag for artifact in relevant for tag in artifact["tags"] if tag != concept and tag not in GENERIC_TAGS})[:12]
    related_lines = "\n".join(f"- [[{item}]]" for item in related) if related else "- No related concepts yet."
    return (
        _frontmatter(
            "llm-wiki-concept",
            date=date,
            sources=sources,
            tags=["llm-wiki", "concept", concept],
        )
        + f"# Concept - {concept}\n\n"
        + "## Summary\n\n"
        + f"Compiled Hermes wiki page for `{concept}` from {len(relevant)} source-backed workbench artifact(s).\n\n"
        + "## Source Notes\n\n"
        + "\n".join(lines)
        + "\n\n## What Hermes Knows\n\n"
        + "- Treat this page as a navigation and synthesis layer over the linked workbench artifacts.\n"
        + "- Reuse it before asking the same question again.\n"
        + "- Keep claims source-backed when this concept becomes content or customer advice.\n\n"
        + "## Related Pages\n\n"
        + related_lines
    ) + "\n\n## Conflicts / Staleness\n\n- No contradiction scan has been reviewed by a human yet.\n- Current/latest claims require source refresh before public use.\n\n## Open Questions\n\n- What is still missing for this concept to become reliable advice?\n\n## Follow-ups\n\n- Add better sources or convert repeated insights into `kb/` entries.\n"


def _source_map_markdown(*, date: str, source_map: dict[str, list[dict[str, Any]]]) -> str:
    sources = sorted(source_map)
    lines: list[str] = []
    for source in sources[:MAX_SOURCES]:
        lines.append(f"- {source}")
        for artifact in source_map[source][:8]:
            lines.append(f"  - `{artifact['relative_path']}`")
    return (
        _frontmatter(
            "llm-wiki-source-map",
            date=date,
            sources=sources,
            tags=["llm-wiki", "sources", "provenance"],
        )
        + "# Hermes LLM Wiki Source Map\n\n"
        + "## Summary\n\n"
        + f"URL provenance map for {len(sources)} source(s) referenced by the Operator Workbench.\n\n"
        + "## Source Notes\n\n"
        + "\n".join(lines or ["- No URL sources captured yet."])
        + "\n\n## Artifact Backlinks\n\n"
        + "- Backlinks are listed under each URL above.\n"
        + "- Source-free claims should be treated as operator notes until verified.\n\n"
        + "## Freshness\n\n"
        + "- Current/latest/local-AI/model/benchmark claims need a fresh source check before reuse.\n"
        + "- Re-run this compiler after any source-backed research brief.\n\n"
        + "## Open Questions\n\n"
        + "- Which URLs are stale, redirected, or superseded?\n\n"
        + "## Follow-ups\n\n"
        + "- Promote stable source-backed conclusions into `kb/` entries.\n"
    )


def compile_llm_wiki(
    *,
    workbench: Path,
    date: str = DEFAULT_DATE,
    concept: list[str] | None = None,
    overwrite: bool = False,
    prune_stale: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    errors: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    for item in concept or []:
        if validator.SECRET_VALUE_RE.search(item) or PROTECTED_VALUE_HINT_RE.search(item):
            errors.append("concept contains secret-like or protected-path content")
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench preflight failed")
    if errors:
        return {"status": "REVISE", "errors": errors, "artifacts": [], "validator": validation, "secret_policy": _secret_policy()}

    artifacts = _safe_markdown_artifacts(workbench)
    concepts = _concepts(artifacts, concept or [])
    source_map = _source_inventory(artifacts)
    sources = sorted(source_map)
    writes: list[tuple[Path, str, str]] = [
        (workbench / "wiki" / "index.md", "llm-wiki-index", _index_markdown(date=date, artifacts=artifacts, concepts=concepts, sources=sources)),
        (workbench / "wiki" / "sources" / "source-map.md", "llm-wiki-source-map", _source_map_markdown(date=date, source_map=source_map)),
    ]
    for concept_name in concepts:
        concept_sources = sorted({source for artifact in artifacts if concept_name in artifact["tags"] or concept_name == _slugify(str(artifact["type"])) for source in artifact["sources"]})
        writes.append(
            (
                workbench / "wiki" / "concepts" / f"{concept_name}.md",
                "llm-wiki-concept",
                _concept_markdown(date=date, concept=concept_name, artifacts=artifacts, sources=concept_sources),
            )
        )

    pruned: list[str] = []
    if prune_stale and overwrite:
        pruned = _prune_stale_concepts(workbench, {path.resolve(strict=False) for path, _artifact_type, _text in writes})

    written: list[dict[str, str]] = []
    for path, artifact_type, text in writes:
        error = _write(path, text, overwrite=overwrite)
        if error:
            errors.append(error)
            continue
        written.append({"type": artifact_type, "relative_path": path.relative_to(workbench).as_posix(), "path": str(path)})

    report = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    if report.get("status") != "PASS":
        errors.append("workbench validation failed after llm-wiki compile")
    status = "PASS" if not errors else "REVISE"
    return {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "errors": errors,
        "artifacts": written,
        "artifact_count": len(written),
        "source_artifact_count": len(artifacts),
        "concept_count": len(concepts),
        "source_count": len(sources),
        "concepts": concepts,
        "pruned": pruned,
        "validator": report,
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", type=Path, default=DEFAULT_WORKBENCH)
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--concept", action="append", default=[])
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--prune-stale", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = compile_llm_wiki(
        workbench=args.workbench,
        date=str(args.date),
        concept=list(args.concept or []),
        overwrite=bool(args.overwrite),
        prune_stale=bool(args.prune_stale),
    )
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"status={payload['status']}")
        for artifact in payload.get("artifacts", []):
            print(f"{artifact['type']} {artifact['relative_path']}")
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
