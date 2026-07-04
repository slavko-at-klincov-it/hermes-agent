from pathlib import Path

from scripts import operator_marketing_daily_brief as daily
from scripts import operator_marketing_team_run as team_run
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


def test_daily_brief_builds_queue_from_sources_and_team_runs(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_research_brief(workbench)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/customer-safe-rag"],
    )
    assert created["status"] == "PASS"

    payload = daily.build_daily_brief(
        workbench=workbench,
        require_sources=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["source_count"] >= 1
    assert payload["external_source_count"] >= 1
    assert payload["team_status"]["run_count"] == 1
    assert payload["live_actions_held"] is True
    assert "LinkedIn" in payload["content_queue"]
    assert "TikTok / Shorts" in payload["content_queue"]
    assert "Short Video Scripts" in payload["content_queue"]
    assert "Podcast / Toilet Talk" in payload["content_queue"]
    assert "Newsletter" in payload["content_queue"]
    assert payload["secret_policy"]["env_files_read"] is False


def test_daily_brief_requires_sources_when_requested(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = daily.build_daily_brief(
        workbench=workbench,
        require_sources=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["source_count"] == 0
    assert "no source-backed Workbench artifacts found" in payload["errors"]


def test_daily_brief_writes_valid_ops_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_research_brief(workbench)

    payload = daily.build_daily_brief(
        workbench=workbench,
        write_report=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    report = workbench / payload["report"]["relative_path"]
    assert report.is_file()
    text = report.read_text(encoding="utf-8")
    assert "type: ops-report" in text
    assert "Marketing Daily Brief" in text
    assert validator.validate_markdown_file(report, workbench, template=False) == []


def test_daily_brief_can_write_run_specific_report_without_colliding_with_default(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_research_brief(workbench)

    default_payload = daily.build_daily_brief(
        workbench=workbench,
        write_report=True,
        date="2026-06-26",
    )
    run_payload = daily.build_daily_brief(
        workbench=workbench,
        write_report=True,
        date="2026-06-26",
        report_slug="Agentic Cycle / Local AI",
    )

    assert default_payload["status"] == "PASS"
    assert default_payload["report"]["relative_path"] == "ops/reports/2026-06-26-marketing-daily-brief.md"
    assert run_payload["status"] == "PASS"
    assert run_payload["report"]["relative_path"] == "ops/reports/2026-06-26-agentic-cycle-local-ai-marketing-daily-brief.md"
    assert (workbench / run_payload["report"]["relative_path"]).is_file()


def test_daily_brief_reports_protected_paths_without_reading(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    (workbench / ".env").write_text("SHOULD_NOT_BE_READ=1\n", encoding="utf-8")

    payload = daily.build_daily_brief(workbench=workbench, date="2026-06-26")

    assert payload["status"] == "REVISE"
    assert payload["source_count"] == 0
    assert "workbench validation is not PASS" in payload["errors"]
    assert payload["secret_policy"]["env_files_read"] is False
