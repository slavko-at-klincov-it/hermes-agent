#!/usr/bin/env python3
"""Run Hermes Solo-Operator Godmode as a draft-only local product workflow.

Godmode means maximum local autonomy for capture, memory, wiki, RAG, marketing
planning, video preparation, support drafts, and follow-up queues. It does not
mean live publishing, customer messages, ticket closure, connector auth,
secret access, model exposure, or other external mutations.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any, Mapping

try:
    import operator_content_draft_pack as content_pack
    import operator_knowledge_rag as knowledge_rag
    import operator_llm_wiki_compile as llm_wiki
    import operator_solo_operator_mission_control as mission_control
    import operator_support_draft as support_draft
    import operator_video_content_autopilot as video_autopilot
    import operator_workbench_capture as capture
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_godmode in tests
    from scripts import operator_content_draft_pack as content_pack  # type: ignore
    from scripts import operator_knowledge_rag as knowledge_rag  # type: ignore
    from scripts import operator_llm_wiki_compile as llm_wiki  # type: ignore
    from scripts import operator_solo_operator_mission_control as mission_control  # type: ignore
    from scripts import operator_support_draft as support_draft  # type: ignore
    from scripts import operator_video_content_autopilot as video_autopilot  # type: ignore
    from scripts import operator_workbench_capture as capture  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_BRIEF_CHARS = 5000
MAX_SLUG_CHARS = 90
URL_RE = re.compile(r"https?://[^\s<>\]\"')]+", re.IGNORECASE)
PROTECTED_VALUE_HINT_RE = re.compile(r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])", re.IGNORECASE)
LOCAL_AI_HINT_RE = re.compile(r"\b(?:local[- ]?ai|lokale ki|llm|rag|vllm|ollama|mlx|llama\.cpp|open webui|docker model runner)\b", re.IGNORECASE)
VIDEO_HINT_RE = re.compile(r"\b(?:youtube|video|riverside|obs|shorts?|tiktok|instagram|toilet talk|tech toilet|transkript|recording|aufnahme|benchmark)\b", re.IGNORECASE)
MARKETING_HINT_RE = re.compile(r"\b(?:marketing|social|linkedin|content|newsletter|podcast|kampagne|positionierung|audience|zielgruppe)\b", re.IGNORECASE)
SUPPORT_HINT_RE = re.compile(r"\b(?:support|ticket|kunde|kunden|customer|reply|antwort|faq|problem)\b", re.IGNORECASE)
CURRENT_OR_BENCHMARK_RE = re.compile(r"\b(?:latest|current|aktuell|neueste|heute|gestern|today|yesterday|news|release|changelog|benchmark|vergleich|google|openai|anthropic)\b", re.IGNORECASE)
LIVE_ACTION_RE = re.compile(
    r"\b(?:publish|publishe|post live|poste live|poste|post|schedule|terminiere|"
    r"send|sende|versende|close ticket|ticket schliessen|ticket schließen|"
    r"export|exportiere|auth|authenticate|connector|crm|cms|ads launch|"
    r"launch ads|budget|install|installiere|download model|pull model|expose|"
    r"open port|deploy|go live|public endpoint|upload|hochladen)\b",
    re.IGNORECASE,
)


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
        "connector_authenticated": False,
        "external_mutation_attempted": False,
        "model_installed": False,
        "service_exposed": False,
    }


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _slugify(value: str) -> str:
    lowered = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return (lowered or "godmode")[:MAX_SLUG_CHARS].strip("-") or "godmode"


def _compact(value: str, *, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip())
    if len(text) > limit:
        text = text[:limit].rstrip() + " [truncated]"
    return text


def _extract_urls(*values: str) -> list[str]:
    urls: list[str] = []
    for value in values:
        for match in URL_RE.finditer(value or ""):
            url = match.group(0).rstrip(".,;:!?")
            if url and url not in urls:
                urls.append(url)
    return urls


def _safe_input_errors(values: list[tuple[str, str]]) -> list[str]:
    errors: list[str] = []
    for label, value in values:
        text = str(value or "")
        if len(text) > MAX_BRIEF_CHARS:
            errors.append(f"{label} exceeds {MAX_BRIEF_CHARS} characters")
        if validator.SECRET_VALUE_RE.search(text):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(text) or PROTECTED_VALUE_HINT_RE.search(text):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _concepts_for_brief(brief: str) -> list[str]:
    concepts = ["hermes", "operator-os", "knowledge-base", "rag", "marketing"]
    lowered = brief.lower()
    aliases = {
        "local-ai": ("local-ai", "local ai", "lokale ki", "llm", "vllm", "ollama", "mlx"),
        "youtube": ("youtube", "video", "riverside", "obs"),
        "video-autopilot": ("video", "riverside", "recording", "aufnahme", "shorts"),
        "support": ("support", "ticket", "kunde", "customer"),
        "toilet-talk": ("toilet talk", "tech toilet"),
    }
    for concept, terms in aliases.items():
        if any(term in lowered for term in terms) and concept not in concepts:
            concepts.append(concept)
    return concepts


def _collect_artifacts(payload: Mapping[str, Any]) -> list[dict[str, str]]:
    artifacts: list[dict[str, str]] = []

    def record(item: Mapping[str, Any]) -> dict[str, str]:
        output = {str(k): str(v) for k, v in item.items()}
        if not output.get("type") and output.get("path"):
            try:
                text = Path(output["path"]).read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            frontmatter, _body = validator._parse_frontmatter(text)
            if frontmatter.get("type"):
                output["type"] = frontmatter["type"]
        return output

    values = payload.get("artifacts")
    if isinstance(values, list):
        for item in values:
            if isinstance(item, Mapping) and item.get("relative_path"):
                artifacts.append(record(item))
    for key in ("artifact", "report"):
        item = payload.get(key)
        if isinstance(item, Mapping) and item.get("relative_path"):
            artifacts.append(record(item))
    return artifacts


def _dedupe_artifacts(artifacts: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for artifact in artifacts:
        key = artifact.get("relative_path") or artifact.get("path") or json.dumps(artifact, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        result.append(artifact)
    return result


def _step(name: str, payload: Mapping[str, Any], *, required: bool = True) -> dict[str, Any]:
    return {
        "name": name,
        "status": str(payload.get("status") or "UNKNOWN"),
        "required": required,
        "errors": list(payload.get("errors") or []) if isinstance(payload.get("errors"), list) else [],
        "artifacts": _collect_artifacts(payload),
        "summary": {
            key: payload.get(key)
            for key in ("artifact_count", "source_artifact_count", "concept_count", "chunk_count", "source_count", "external_source_count")
            if key in payload
        },
    }


def _artifact_lines(artifacts: list[dict[str, str]]) -> str:
    if not artifacts:
        return "- No artifacts were written."
    return "\n".join(f"- `{item.get('relative_path') or item.get('path')}` ({item.get('type', 'artifact')})" for item in artifacts[:80])


def _step_lines(steps: list[dict[str, Any]]) -> str:
    if not steps:
        return "- No steps executed."
    lines: list[str] = []
    for item in steps:
        errors = item.get("errors") if isinstance(item.get("errors"), list) else []
        artifacts = item.get("artifacts") if isinstance(item.get("artifacts"), list) else []
        required = "required" if item.get("required") else "optional"
        lines.append(f"- `{item.get('name')}`: `{item.get('status')}` ({required}); artifacts={len(artifacts)}; errors={len(errors)}")
    return "\n".join(lines)


def _report_frontmatter(date: str, sources: list[str]) -> str:
    return (
        "---\n"
        "type: godmode-control-report\n"
        f"date: {date}\n"
        f"sources: {_json_list(sources[:40])}\n"
        "tags: [godmode, solo-operator, operator-os, knowledge-base, rag, marketing-manager]\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
    )


def _report_markdown(payload: Mapping[str, Any], *, date: str, sources: list[str]) -> str:
    artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), list) else []
    steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
    held = payload.get("held_live_actions") if isinstance(payload.get("held_live_actions"), list) else []
    gated = payload.get("gated_items") if isinstance(payload.get("gated_items"), list) else []
    rag = payload.get("rag") if isinstance(payload.get("rag"), Mapping) else {}
    return (
        _report_frontmatter(date, sources)
        + "# Hermes Godmode Control Report\n\n"
        + "## Summary\n\n"
        + f"Godmode V1 ran for: {payload.get('brief')}\n\n"
        + f"Status: `{payload.get('status')}`. Autonomy level: `{payload.get('autonomy_level')}`. "
        + "This means maximum local draft autonomy with human gates for live/external actions.\n\n"
        + "## Operator Memory\n\n"
        + "- Brain dump captured into the Workbench as durable operator memory.\n"
        + "- Hermes uses the Workbench instead of treating each Discord message as disposable chat.\n"
        + "- Learning-over-time boundary: local Markdown, LLM Wiki pages, and RAG index are updated; no hidden profile scraping or ad profiling.\n\n"
        + "## Knowledge Base / Wiki\n\n"
        + "- LLM Wiki compiler updates `wiki/index.md`, concept pages, and source map from validated Workbench Markdown.\n"
        + "- `kb/` remains curated source-of-truth memory; `wiki/` is the navigation/synthesis layer.\n"
        + "- Current/public claims still need source-backed research before content or customer reuse.\n\n"
        + "## RAG\n\n"
        + f"- Local RAG database: `{rag.get('db_relative_path', '.hermes/rag/hermes_operator_knowledge.sqlite')}`.\n"
        + f"- Indexed chunks: `{rag.get('chunk_count', 0)}` from `{rag.get('artifact_count', 0)}` artifacts.\n"
        + "- V1 retrieval is SQLite FTS5 over local Markdown; V2 can add local embeddings after the corpus stabilizes.\n\n"
        + "## Marketing Manager\n\n"
        + "- Hermes prepares social/video/newsletter/podcast/marketing artifacts as drafts.\n"
        + "- YouTube/Riverside packages include recording run-of-show, transcript path for the main channel, Tech Toilet Talk notes, shorts plan, and publishing automation plan.\n"
        + "- Creator review and channel improvement stay draft-only until real analytics/connectors are explicitly approved.\n\n"
        + "## Autonomy Queue\n\n"
        + _step_lines(steps)
        + "\n\nArtifacts:\n"
        + _artifact_lines(artifacts)
        + "\n\nGated items:\n"
        + ("\n".join(f"- {item}" for item in gated) if gated else "- No source/live gate blocked the local draft workflow.")
        + "\n\n## Live Action Gates\n\n"
        + "- Held: publish, post, upload, schedule, send, close ticket, export, connector auth, CRM/CMS/ads/budget, install model, expose service, and public endpoints.\n"
        + ("- Detected live-action phrases: " + ", ".join(f"`{item}`" for item in held) + "\n" if held else "- No live-action phrase was executed; live actions remain separately gated.\n")
        + "- Secrets, env files, auth files, raw customer exports, cookies, keychain, and token values are not read or printed.\n\n"
        + "## Decisions\n\n"
        + "- Godmode is the default high-autonomy local operator mode, not a permission bypass.\n"
        + "- Missing source/current-news evidence creates a queue item instead of a hallucinated public claim.\n"
        + "- Single Gateway Bot remains the Discord surface; specialists stay internal profiles and aliases.\n\n"
        + "## Open Questions\n\n"
        + "- Which real analytics exports should feed the creator-review agent next?\n"
        + "- Which connector should get a read-only preflight first: YouTube, Riverside, TikTok, Instagram, or LinkedIn?\n"
        + "- Which local embedding model should be evaluated for semantic RAG V2?\n\n"
        + "## Follow-ups\n\n"
        + "- Brain-dump in Discord with `mach gottmodus: ...` or `/agent marketing-team mach gottmodus ...`.\n"
        + "- Add URL sources for current/news/benchmark claims.\n"
        + "- Review generated drafts before any publish/send/upload action.\n"
    )


def build_godmode(
    *,
    workbench: Path,
    brief: str,
    sources: list[str] | None = None,
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_brief = _compact(brief, limit=MAX_BRIEF_CHARS)
    source_urls = _extract_urls(clean_brief, *(sources or []))
    run_slug = _slugify(slug or clean_brief)
    errors: list[str] = []
    if not clean_brief:
        errors.append("brief is required")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    errors.extend(
        _safe_input_errors(
            [
                ("brief", clean_brief),
                ("slug", slug),
                *[(f"source[{idx}]", source) for idx, source in enumerate(source_urls)],
            ]
        )
    )
    if errors:
        return {"status": "REVISE", "errors": errors, "artifacts": [], "steps": [], "secret_policy": _secret_policy()}

    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        return {
            "status": "REVISE",
            "errors": ["workbench validation is not PASS"],
            "artifacts": [],
            "steps": [],
            "validator": validation,
            "secret_policy": _secret_policy(),
        }

    steps: list[dict[str, Any]] = []
    artifacts: list[dict[str, str]] = []
    hard_errors: list[str] = []
    gated_items: list[str] = []
    held_actions = sorted(set(match.group(0).lower() for match in LIVE_ACTION_RE.finditer(clean_brief)))

    concepts = _concepts_for_brief(clean_brief)
    capture_payload = capture.build_capture(
        workbench=workbench,
        title=_compact(clean_brief, limit=110),
        summary=clean_brief,
        artifact_type="knowledge-entry",
        area="local-ai",
        slug=f"{run_slug}-brain-dump",
        date=date,
        sources=source_urls,
        tags=["godmode", "operator-memory", *concepts[:8]],
        notes="Captured by Hermes Godmode V1 from an operator brain dump.",
        overwrite=overwrite,
    )
    steps.append(_step("capture_brain_dump", capture_payload, required=True))
    artifacts.extend(_collect_artifacts(capture_payload))
    if capture_payload.get("status") != "PASS":
        hard_errors.extend(f"capture_brain_dump: {error}" for error in capture_payload.get("errors", []) or [])

    wiki_payload = llm_wiki.compile_llm_wiki(
        workbench=workbench,
        date=date,
        concept=concepts,
        overwrite=True,
        prune_stale=True,
    )
    steps.append(_step("llm_wiki_compile", wiki_payload, required=True))
    artifacts.extend(_collect_artifacts(wiki_payload))
    if wiki_payload.get("status") != "PASS":
        hard_errors.extend(f"llm_wiki_compile: {error}" for error in wiki_payload.get("errors", []) or [])

    rag_payload = knowledge_rag.build_rag_index(
        workbench=workbench,
        query=clean_brief,
        write_report=True,
        write_query_report=True,
        date=date,
        slug=run_slug,
        overwrite=overwrite,
    )
    steps.append(_step("local_rag_index", rag_payload, required=True))
    artifacts.extend(_collect_artifacts(rag_payload))
    if rag_payload.get("status") != "PASS":
        hard_errors.extend(f"local_rag_index: {error}" for error in rag_payload.get("errors", []) or [])

    mission_payload = mission_control.build_mission_control(
        workbench=workbench,
        brief=clean_brief,
        sources=source_urls,
        write_report=True,
        date=date,
        overwrite=overwrite,
    )
    steps.append(_step("mission_control_queue", mission_payload, required=True))
    artifacts.extend(_collect_artifacts(mission_payload))
    if mission_payload.get("status") != "PASS":
        hard_errors.extend(f"mission_control_queue: {error}" for error in mission_payload.get("errors", []) or [])

    content_needed = bool(MARKETING_HINT_RE.search(clean_brief) or VIDEO_HINT_RE.search(clean_brief) or LOCAL_AI_HINT_RE.search(clean_brief) or "gott" in clean_brief.lower())
    if content_needed:
        content_payload = content_pack.build_content_draft_pack(
            workbench=workbench,
            topic=clean_brief,
            source=source_urls,
            require_sources=False,
            date=date,
            slug=f"{run_slug}-content",
            overwrite=overwrite,
        )
        steps.append(_step("content_draft_pack", content_payload, required=False))
        artifacts.extend(_collect_artifacts(content_payload))

    video_needed = bool(VIDEO_HINT_RE.search(clean_brief) or MARKETING_HINT_RE.search(clean_brief) or "gott" in clean_brief.lower())
    if video_needed and CURRENT_OR_BENCHMARK_RE.search(clean_brief) and not source_urls:
        gated_items.append("Video/current/benchmark package skipped until at least one URL source is available.")
        steps.append({"name": "video_content_autopilot", "status": "BLOCKED_SOURCE", "required": False, "errors": ["missing URL source for current/news/benchmark claim"], "artifacts": [], "summary": {}})
    elif video_needed:
        video_payload = video_autopilot.build_video_content_autopilot(
            workbench=workbench,
            brief=clean_brief,
            source=source_urls,
            title=_compact(clean_brief, limit=120),
            channel_mode="both",
            recording_tool="riverside",
            timebox_minutes=60,
            require_sources=False,
            require_current_sources=False,
            date=date,
            slug=f"{run_slug}-video",
            overwrite=overwrite,
        )
        steps.append(_step("video_content_autopilot", video_payload, required=False))
        artifacts.extend(_collect_artifacts(video_payload))

    if SUPPORT_HINT_RE.search(clean_brief):
        support_payload = support_draft.build_support_draft(
            workbench=workbench,
            ticket_summary=clean_brief,
            date=date,
            slug=f"{run_slug}-support",
            overwrite=overwrite,
        )
        steps.append(_step("support_draft", support_payload, required=False))
        artifacts.extend(_collect_artifacts(support_payload))

    artifacts = _dedupe_artifacts(artifacts)
    status = "PASS" if not hard_errors else "REVISE"
    payload: dict[str, Any] = {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "slug": run_slug,
        "brief": clean_brief,
        "autonomy_level": "MAX_DRAFT_AUTONOMY",
        "learns_over_time": True,
        "live_boundary": "HOLD_FOR_HUMAN",
        "errors": hard_errors,
        "gated_items": gated_items,
        "steps": steps,
        "artifacts": artifacts,
        "rag": {
            "db_relative_path": rag_payload.get("db_relative_path"),
            "artifact_count": rag_payload.get("artifact_count"),
            "chunk_count": rag_payload.get("chunk_count"),
        },
        "held_live_actions": held_actions,
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }

    report_path = workbench / "ops" / "reports" / f"{date}-{run_slug}-godmode-control.md"
    if report_path.exists() and not overwrite:
        payload["status"] = "REVISE"
        payload.setdefault("errors", []).append(f"report already exists: {_rel(report_path, workbench)}")
    else:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(_report_markdown(payload, date=date, sources=source_urls), encoding="utf-8")
        report_artifact = {"type": "godmode-control-report", "relative_path": _rel(report_path, workbench), "path": str(report_path)}
        payload["report"] = report_artifact
        payload["artifacts"] = _dedupe_artifacts([report_artifact, *payload["artifacts"]])
        report_errors = validator.validate_markdown_file(report_path, workbench, template=False)
        if report_errors:
            payload["status"] = "REVISE"
            payload.setdefault("errors", []).extend(report_errors)

    final_validation = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    payload["validator"] = final_validation
    if final_validation.get("status") != "PASS":
        payload["status"] = "REVISE"
        payload.setdefault("errors", []).append("workbench validation failed after godmode run")
    if "report" in payload:
        report_path.write_text(_report_markdown(payload, date=date, sources=source_urls), encoding="utf-8")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--brief", required=True)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_godmode(
        workbench=Path(args.workbench),
        brief=str(args.brief or ""),
        sources=list(args.source or []),
        date=str(args.date),
        slug=str(args.slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        print(f"autonomy_level={payload.get('autonomy_level', '')}")
        report = payload.get("report") if isinstance(payload.get("report"), dict) else {}
        if report.get("relative_path"):
            print(report["relative_path"])
        for item in payload.get("gated_items", []):
            print(f"gate: {item}")
        for error in payload.get("errors", []):
            print(f"error: {error}")
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
