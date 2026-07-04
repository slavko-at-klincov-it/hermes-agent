from pathlib import Path

from scripts import operator_content_draft_pack as content_pack
from scripts import operator_workbench_validate as validator


def _artifact_text(
    artifact_type: str,
    *,
    date: str = "2026-06-26",
    sources: str = "[]",
    tags: str = "[]",
    summary: str = "Test Summary.",
    source_notes: str = "- Test source note.",
) -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body_parts: list[str] = []
    for section in sections:
        value = f"Test {section}."
        if section == "Summary":
            value = summary
        if section in {"Source Notes", "Evidence", "Links / Sources"}:
            value = source_notes
        body_parts.append(f"## {section}\n\n{value}")
    return (
        "---\n"
        f"type: {artifact_type}\n"
        f"date: {date}\n"
        f"sources: {sources}\n"
        f"tags: {tags}\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
        "# Test\n\n"
        + "\n\n".join(body_parts)
        + "\n"
    )


def _create_valid_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "HermesOperatorWorkbench"
    for artifact_type, spec in validator.ARTIFACT_TYPES.items():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
        template = workbench / "templates" / f"{artifact_type}.md"
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(
            _artifact_text(artifact_type, date="YYYY-MM-DD", summary="Template Summary."),
            encoding="utf-8",
        )
    return workbench


def _write_research_brief(workbench: Path) -> None:
    path = workbench / "research" / "briefs" / "2026-06-26-vllm-ollama.md"
    path.write_text(
        _artifact_text(
            "research-brief",
            sources='["https://example.com/vllm-release"]',
            tags="[local-ai, vllm, ollama]",
            summary="vLLM and Ollama serving tradeoffs for local AI customers.",
            source_notes="- https://example.com/vllm-release\n- Compare serving choices before publishing.",
        ),
        encoding="utf-8",
    )


def test_content_draft_pack_filters_candidates_by_explicit_sources(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_research_brief(workbench)
    current = workbench / "research" / "briefs" / "2026-06-29-current-local-ai-stack.md"
    current.write_text(
        _artifact_text(
            "research-brief",
            date="2026-06-29",
            sources='["https://official.example/current-local-ai"]',
            tags="[local-ai, rag]",
            summary="Current Local-AI/RAG stack decision matrix.",
            source_notes="- https://official.example/current-local-ai\n- Use current primary sources.",
        ),
        encoding="utf-8",
    )

    payload = content_pack.build_content_draft_pack(
        workbench=workbench,
        topic="Current Local-AI/RAG stack",
        source=["https://official.example/current-local-ai"],
        require_sources=True,
        date="2026-06-29",
        slug="current-local-ai-stack",
    )

    assert payload["status"] == "PASS"
    assert payload["source_paths"] == ["research/briefs/2026-06-29-current-local-ai-stack.md"]
    social = workbench / "content" / "social" / "2026-06-29-current-local-ai-stack-social-draft-pack.md"
    social_text = social.read_text(encoding="utf-8")
    assert "https://official.example/current-local-ai" in social_text
    assert "https://example.com/vllm-release" not in social_text


def test_content_draft_pack_writes_social_shorts_repurposing_podcast_and_newsletter_artifacts(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_research_brief(workbench)

    payload = content_pack.build_content_draft_pack(
        workbench=workbench,
        topic="Local AI serving proof loop",
        require_sources=True,
        date="2026-06-26",
        slug="local-ai-proof-loop",
    )

    assert payload["status"] == "PASS"
    assert payload["source_count"] >= 1
    assert payload["external_source_count"] >= 1
    assert payload["live_actions_held"] is True
    assert {artifact["type"] for artifact in payload["artifacts"]} == {
        "social-draft-pack",
        "short-video-script-pack",
        "repurposing-plan",
        "podcast-production-pack",
        "newsletter-issue",
    }
    for artifact in payload["artifacts"]:
        path = workbench / artifact["relative_path"]
        assert path.is_file()
        assert validator.validate_markdown_file(path, workbench, template=False) == []
    assert payload["validator"]["status"] == "PASS"
    assert payload["secret_policy"]["live_publish_attempted"] is False
    shorts = workbench / "content" / "shorts" / "2026-06-26-local-ai-proof-loop-short-video-script-pack.md"
    shorts_text = shorts.read_text(encoding="utf-8")
    assert "Daily Short Scripts" in shorts_text
    assert "Toilet Talk Cutdown" in shorts_text
    assert "No upload" in shorts_text
    repurposing = workbench / "content" / "repurposing" / "2026-06-26-local-ai-proof-loop-repurposing-plan.md"
    repurposing_text = repurposing.read_text(encoding="utf-8")
    assert "Asset Matrix" in repurposing_text
    assert "Reuse Schedule" in repurposing_text
    assert "No publish, schedule, export, connector auth, or asset upload" in repurposing_text


def test_content_draft_pack_requires_sources_when_requested(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = content_pack.build_content_draft_pack(
        workbench=workbench,
        topic="Unsourced content",
        require_sources=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "no source-backed Workbench artifacts found" in payload["errors"]


def test_content_draft_pack_refuses_existing_without_overwrite(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_research_brief(workbench)

    first = content_pack.build_content_draft_pack(
        workbench=workbench,
        topic="Local AI serving proof loop",
        require_sources=True,
        date="2026-06-26",
        slug="local-ai-proof-loop",
    )
    second = content_pack.build_content_draft_pack(
        workbench=workbench,
        topic="Local AI serving proof loop",
        require_sources=True,
        date="2026-06-26",
        slug="local-ai-proof-loop",
    )

    assert first["status"] == "PASS"
    assert second["status"] == "REVISE"
    assert second["artifacts"] == []
    assert any("artifact already exists" in error for error in second["errors"])


def test_content_draft_pack_reports_protected_paths_without_reading(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    (workbench / ".env").write_text("SHOULD_NOT_BE_READ=1\n", encoding="utf-8")

    payload = content_pack.build_content_draft_pack(
        workbench=workbench,
        topic="Local AI serving",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "workbench validation is not PASS" in payload["errors"]
    assert payload["secret_policy"]["env_files_read"] is False
