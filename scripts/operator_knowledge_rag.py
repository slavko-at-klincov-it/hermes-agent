#!/usr/bin/env python3
"""Build and query a local RAG index for the Hermes Operator Workbench.

V1 uses SQLite FTS5 over validator-approved Markdown artifacts. It is local,
source-linked, deterministic, and deliberately does not call external APIs,
read env/auth files, read raw customer exports, or mutate connectors.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

try:
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_knowledge_rag in tests
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
DEFAULT_DB_RELATIVE = Path(".hermes") / "rag" / "hermes_operator_knowledge.sqlite"
MAX_CHUNK_CHARS = 1200
MAX_QUERY_TERMS = 12
PROTECTED_VALUE_HINT_RE = re.compile(r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])", re.IGNORECASE)
TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{1,60}")


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "external_api_called": False,
        "external_mutation_attempted": False,
    }


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _slugify(value: str) -> str:
    lowered = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return (lowered or "rag-query")[:90].strip("-") or "rag-query"


def _safe_input_errors(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        text = str(value or "")
        if validator.SECRET_VALUE_RE.search(text):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(text) or PROTECTED_VALUE_HINT_RE.search(text):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _parse_frontmatter_list(value: str) -> list[str]:
    value = (value or "").strip()
    if not value or value == "[]":
        return []
    if value.startswith("[") and value.endswith("]"):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    return [item.strip().strip("\"'") for item in value.strip("[]").split(",") if item.strip()]


def _title_from_markdown(path: Path, body: str) -> str:
    for raw in body.splitlines():
        line = raw.strip()
        if line.startswith("# "):
            return line[2:].strip()[:180]
    return path.stem.replace("-", " ")[:180]


def _normalise_body(body: str) -> str:
    lines: list[str] = []
    for raw in body.splitlines():
        line = raw.rstrip()
        if line.startswith("```"):
            continue
        if line.strip():
            lines.append(line)
        elif lines and lines[-1] != "":
            lines.append("")
    return "\n".join(lines).strip()


def _chunks(text: str, *, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if not paragraphs:
        return []
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current:
                chunks.append(current.strip())
                current = ""
            for start in range(0, len(paragraph), max_chars):
                piece = paragraph[start : start + max_chars].strip()
                if piece:
                    chunks.append(piece)
            continue
        candidate = f"{current}\n\n{paragraph}".strip() if current else paragraph
        if len(candidate) > max_chars and current:
            chunks.append(current.strip())
            current = paragraph
        else:
            current = candidate
    if current:
        chunks.append(current.strip())
    return chunks


def _safe_artifacts(workbench: Path) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    for path in validator._safe_markdown_paths(workbench):
        rel = _rel(path, workbench)
        if rel.startswith("templates/"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if validator.SECRET_VALUE_RE.search(text):
            continue
        frontmatter, body = validator._parse_frontmatter(text)
        artifact_type = frontmatter.get("type", "")
        if artifact_type not in validator.ARTIFACT_TYPES:
            continue
        safe_body = _normalise_body(body)
        if not safe_body:
            continue
        artifacts.append(
            {
                "path": rel,
                "type": artifact_type,
                "date": frontmatter.get("date", ""),
                "title": _title_from_markdown(path, body),
                "tags": _parse_frontmatter_list(frontmatter.get("tags", "")),
                "sources": _parse_frontmatter_list(frontmatter.get("sources", "")),
                "body": safe_body,
            }
        )
    artifacts.sort(key=lambda item: (str(item.get("date") or ""), str(item.get("path") or "")), reverse=True)
    return artifacts


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS rag_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS rag_chunks USING fts5("
        "rel_path UNINDEXED, artifact_type UNINDEXED, title UNINDEXED, date UNINDEXED, "
        "sources UNINDEXED, tags UNINDEXED, chunk)"
    )
    return conn


def _rebuild_index(conn: sqlite3.Connection, artifacts: list[dict[str, Any]], *, date: str) -> dict[str, int]:
    conn.execute("DELETE FROM rag_chunks")
    chunk_count = 0
    for artifact in artifacts:
        for chunk in _chunks(str(artifact.get("body") or "")):
            conn.execute(
                "INSERT INTO rag_chunks(rel_path, artifact_type, title, date, sources, tags, chunk) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    artifact.get("path", ""),
                    artifact.get("type", ""),
                    artifact.get("title", ""),
                    artifact.get("date", ""),
                    json.dumps(artifact.get("sources") or [], ensure_ascii=False),
                    json.dumps(artifact.get("tags") or [], ensure_ascii=False),
                    chunk,
                ),
            )
            chunk_count += 1
    conn.execute("INSERT OR REPLACE INTO rag_meta(key, value) VALUES ('last_indexed_date', ?)", (date,))
    conn.execute("INSERT OR REPLACE INTO rag_meta(key, value) VALUES ('artifact_count', ?)", (str(len(artifacts)),))
    conn.execute("INSERT OR REPLACE INTO rag_meta(key, value) VALUES ('chunk_count', ?)", (str(chunk_count),))
    conn.commit()
    return {"artifact_count": len(artifacts), "chunk_count": chunk_count}


def _fts_query(query: str) -> str:
    terms: list[str] = []
    for match in TOKEN_RE.finditer(query.lower()):
        term = match.group(0).strip("._+-")
        if len(term) < 2 or term in terms:
            continue
        terms.append(term)
        if len(terms) >= MAX_QUERY_TERMS:
            break
    return " OR ".join(f'"{term.replace(chr(34), chr(34) + chr(34))}"' for term in terms)


def _query(conn: sqlite3.Connection, query: str, *, limit: int) -> list[dict[str, Any]]:
    match_query = _fts_query(query)
    if not match_query:
        return []
    rows = conn.execute(
        "SELECT rel_path, artifact_type, title, date, sources, tags, snippet(rag_chunks, 6, '[', ']', ' ... ', 18) "
        "FROM rag_chunks WHERE rag_chunks MATCH ? ORDER BY bm25(rag_chunks) LIMIT ?",
        (match_query, max(1, limit)),
    ).fetchall()
    results: list[dict[str, Any]] = []
    for rel_path, artifact_type, title, date, sources, tags, snippet in rows:
        try:
            parsed_sources = json.loads(sources or "[]")
        except json.JSONDecodeError:
            parsed_sources = []
        try:
            parsed_tags = json.loads(tags or "[]")
        except json.JSONDecodeError:
            parsed_tags = []
        results.append(
            {
                "relative_path": rel_path,
                "type": artifact_type,
                "title": title,
                "date": date,
                "sources": parsed_sources if isinstance(parsed_sources, list) else [],
                "tags": parsed_tags if isinstance(parsed_tags, list) else [],
                "snippet": snippet,
            }
        )
    return results


def _result_lines(results: list[dict[str, Any]]) -> str:
    if not results:
        return "- No matching local context found."
    lines: list[str] = []
    for index, item in enumerate(results, start=1):
        sources = [str(source) for source in item.get("sources") or [] if str(source).strip()]
        source_text = f" Sources: {', '.join(sources[:3])}" if sources else " Sources: local Workbench artifact only"
        lines.append(
            f"- {index}. `{item.get('relative_path')}` ({item.get('type')}): {item.get('snippet')}{source_text}"
        )
    return "\n".join(lines)


def _index_report_markdown(
    *,
    date: str,
    db_relative: str,
    artifact_count: int,
    chunk_count: int,
    query: str,
    results: list[dict[str, Any]],
) -> str:
    return (
        "---\n"
        "type: rag-index-report\n"
        f"date: {date}\n"
        "sources: []\n"
        "tags: [rag, llm-wiki, operator-memory, local-retrieval]\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
        "# Hermes Local RAG Index\n\n"
        "## Summary\n\n"
        f"Local SQLite FTS5 RAG index built for the Hermes Operator Workbench. Indexed artifacts: {artifact_count}. Chunks: {chunk_count}. Database: `{db_relative}`. This is local retrieval memory, not a public claim generator.\n\n"
        "## Corpus\n\n"
        "- Corpus source: validator-approved Markdown artifacts in the Operator Workbench.\n"
        "- Includes curated KB, research briefs, content drafts, support drafts, ops reports, marketing artifacts, and `wiki/` pages.\n"
        "- Excludes templates, `.git`, protected auth/env/raw-data paths, and token-like content.\n\n"
        "## Retrieval\n\n"
        "- Retrieval engine: SQLite FTS5 lexical search over Markdown chunks.\n"
        "- Ranking: SQLite `bm25` over local chunks.\n"
        "- Answering policy: retrieved snippets must be cited back to Workbench artifacts; current/public claims still need fresh URL sources.\n\n"
        "## Query Examples\n\n"
        + (f"Smoke query: `{query}`\n\n" if query else "Smoke query: `local ai rag video`\n\n")
        + _result_lines(results)
        + "\n\n## Decisions\n\n"
        + "- V1 uses a dependency-light local index before adding embeddings or a model server.\n"
        + "- LLM Wiki stays the navigation/synthesis layer; RAG indexes both wiki pages and source artifacts.\n"
        + "- External publishing, sending, connector auth, exports, and customer mutations remain outside this local retrieval layer.\n\n"
        + "## Open Questions\n\n"
        + "- Which embedding model should V2 use on Apple Silicon if semantic retrieval is needed?\n"
        + "- Which private/customer folders should stay permanently excluded from RAG?\n\n"
        + "## Follow-ups\n\n"
        + "- Run this index after capture/wiki updates.\n"
        + "- Use `--query` to create source-linked answer drafts from the local memory.\n"
    )


def _query_report_markdown(*, date: str, query: str, results: list[dict[str, Any]]) -> str:
    source_values: list[str] = []
    for result in results:
        for source in result.get("sources") or []:
            source_text = str(source).strip()
            if source_text and source_text not in source_values:
                source_values.append(source_text)
    return (
        "---\n"
        "type: rag-query-report\n"
        f"date: {date}\n"
        f"sources: {_json_list(source_values[:40])}\n"
        "tags: [rag, query, operator-memory, draft]\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
        "# Hermes RAG Query\n\n"
        "## Summary\n\n"
        "Draft local retrieval result over the Hermes Operator Workbench. Use it as context for Hermes, not as final public/customer text without review.\n\n"
        "## Query\n\n"
        f"{query}\n\n"
        "## Retrieved Context\n\n"
        + _result_lines(results)
        + "\n\n## Answer Draft\n\n"
        + "- Start from the retrieved Workbench snippets above.\n"
        + "- Prefer artifacts with URL sources for public claims.\n"
        + "- If retrieved context conflicts or is stale, ask for current research instead of guessing.\n\n"
        + "## Source Notes\n\n"
        + ("\n".join(f"- {source}" for source in source_values) if source_values else "- No external URL sources attached to retrieved context.")
        + "\n\n## Open Questions\n\n"
        + "- Is this query for private operator planning, public content, or customer support?\n"
        + "- Does the answer need fresh current-web verification?\n\n"
        + "## Follow-ups\n\n"
        + "- Feed this report into content/support/local-ai drafting only after source freshness is clear.\n"
    )


def build_rag_index(
    *,
    workbench: Path,
    query: str = "",
    db_path: Path | None = None,
    limit: int = 8,
    write_report: bool = False,
    write_query_report: bool = False,
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    db_path = db_path.expanduser() if db_path else workbench / DEFAULT_DB_RELATIVE
    errors: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    errors.extend(_safe_input_errors([("query", query), ("db_path", str(db_path))]))
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
    try:
        db_path.relative_to(workbench)
    except ValueError:
        errors.append("db_path must stay inside the Operator Workbench")
    if errors:
        return {"status": "REVISE", "errors": errors, "artifacts": [], "secret_policy": _secret_policy()}

    artifacts = _safe_artifacts(workbench)
    conn = _connect(db_path)
    stats = _rebuild_index(conn, artifacts, date=date)
    results = _query(conn, query or "local ai rag video", limit=max(1, limit))
    conn.close()

    written: list[dict[str, str]] = []
    artifact_errors: list[str] = []
    db_relative = _rel(db_path, workbench)
    if write_report:
        report_path = workbench / "ops" / "reports" / f"{date}-{_slugify(slug or 'rag-index')}-rag-index.md"
        if report_path.exists() and not overwrite:
            artifact_errors.append(f"artifact already exists: {_rel(report_path, workbench)}")
        else:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(
                _index_report_markdown(
                    date=date,
                    db_relative=db_relative,
                    artifact_count=stats["artifact_count"],
                    chunk_count=stats["chunk_count"],
                    query=query or "local ai rag video",
                    results=results,
                ),
                encoding="utf-8",
            )
            written.append({"type": "rag-index-report", "relative_path": _rel(report_path, workbench), "path": str(report_path)})
            artifact_errors.extend(validator.validate_markdown_file(report_path, workbench, template=False))
    if write_query_report and query.strip():
        report_path = workbench / "ops" / "reports" / f"{date}-{_slugify(slug or query)}-rag-query.md"
        if report_path.exists() and not overwrite:
            artifact_errors.append(f"artifact already exists: {_rel(report_path, workbench)}")
        else:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(_query_report_markdown(date=date, query=query.strip(), results=results), encoding="utf-8")
            written.append({"type": "rag-query-report", "relative_path": _rel(report_path, workbench), "path": str(report_path)})
            artifact_errors.extend(validator.validate_markdown_file(report_path, workbench, template=False))

    final_validation = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    if final_validation.get("status") != "PASS":
        artifact_errors.append("workbench validation failed after RAG index build")
    status = "PASS" if not artifact_errors else "REVISE"
    return {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "errors": artifact_errors,
        "artifacts": written,
        "db_path": str(db_path),
        "db_relative_path": db_relative,
        "artifact_count": stats["artifact_count"],
        "chunk_count": stats["chunk_count"],
        "query": query,
        "results": results,
        "validator": final_validation,
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--query", default="")
    parser.add_argument("--db-path", default="")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--write-report", action="store_true")
    parser.add_argument("--write-query-report", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_rag_index(
        workbench=Path(args.workbench),
        query=str(args.query or ""),
        db_path=Path(args.db_path) if str(args.db_path or "").strip() else None,
        limit=max(1, int(args.limit)),
        write_report=bool(args.write_report),
        write_query_report=bool(args.write_query_report),
        date=str(args.date),
        slug=str(args.slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        print(f"db={payload.get('db_relative_path', '')}")
        print(f"artifacts={payload.get('artifact_count', 0)} chunks={payload.get('chunk_count', 0)}")
        for result in payload.get("results", []):
            print(f"- {result.get('relative_path')}: {result.get('snippet')}")
        for error in payload.get("errors", []):
            print(f"error: {error}")
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
