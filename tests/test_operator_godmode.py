from pathlib import Path

from scripts import operator_godmode as godmode
from scripts import operator_workbench_validate as validator


def _artifact_text(
    artifact_type: str,
    *,
    date: str = "2026-06-30",
    tags: str = "[]",
    sources: str = "[]",
    summary: str = "Test Summary.",
) -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body = "\n\n".join(
        f"## {section}\n\n{summary if section == 'Summary' else 'Test ' + section + '.'}"
        for section in sections
    )
    return (
        "---\n"
        f"type: {artifact_type}\n"
        f"date: {date}\n"
        f"sources: {sources}\n"
        f"tags: {tags}\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
        "# Test Artifact\n\n"
        f"{body}\n"
    )


def _create_valid_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "HermesOperatorWorkbench"
    (workbench / "templates").mkdir(parents=True)
    for artifact_type, spec in validator.ARTIFACT_TYPES.items():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
        (workbench / "templates" / f"{artifact_type}.md").write_text(
            _artifact_text(artifact_type, date="YYYY-MM-DD"),
            encoding="utf-8",
        )
    return workbench


def test_godmode_runs_memory_wiki_rag_and_marketing_drafts(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = godmode.build_godmode(
        workbench=workbench,
        brief="Mach Gottmodus fuer lokale KI, RAG, YouTube, Riverside und Social Media Marketing.",
        sources=["https://example.com/local-ai-rag-source"],
        date="2026-06-30",
        slug="godmode-local-ai",
    )

    assert payload["status"] == "PASS"
    assert payload["autonomy_level"] == "MAX_DRAFT_AUTONOMY"
    assert payload["learns_over_time"] is True
    assert payload["live_actions_held"] is True
    artifact_types = {artifact["type"] for artifact in payload["artifacts"]}
    assert "godmode-control-report" in artifact_types
    assert "knowledge-entry" in artifact_types
    assert "llm-wiki-index" in artifact_types
    assert "llm-wiki-source-map" in artifact_types
    assert "rag-index-report" in artifact_types
    assert "rag-query-report" in artifact_types
    assert "social-draft-pack" in artifact_types
    assert "youtube-video-package" in artifact_types
    assert (workbench / ".hermes" / "rag" / "hermes_operator_knowledge.sqlite").is_file()
    assert validator.validate_workbench(workbench, require_artifacts=True).status == "PASS"
    assert payload["secret_policy"]["external_mutation_attempted"] is False


def test_godmode_keeps_current_video_claims_source_gated_without_url(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = godmode.build_godmode(
        workbench=workbench,
        brief="Mach Gottmodus: gestern Google AI News als YouTube Video und Shorts vorbereiten.",
        date="2026-06-30",
        slug="google-ai-no-source",
    )

    assert payload["status"] == "PASS"
    assert any("Video/current/benchmark package skipped" in item for item in payload["gated_items"])
    assert any(step["name"] == "video_content_autopilot" and step["status"] == "BLOCKED_SOURCE" for step in payload["steps"])
    assert validator.validate_workbench(workbench, require_artifacts=True).status == "PASS"
