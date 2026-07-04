from pathlib import Path

from scripts import operator_video_content_autopilot as video_autopilot
from scripts import operator_workbench_validate as validator


def _artifact_text(
    artifact_type: str,
    *,
    date: str = "2026-06-30",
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


def _write_source_brief(workbench: Path) -> None:
    path = workbench / "research" / "briefs" / "2026-06-30-vllm-mac-benchmark.md"
    path.write_text(
        _artifact_text(
            "research-brief",
            sources='["https://example.com/vllm-mac-benchmark"]',
            tags='["local-ai", "benchmark", "vllm"]',
            summary="vLLM on Mac benchmark signal for a customer-local AI deployment.",
            source_notes="- https://example.com/vllm-mac-benchmark\n- Verify model, hardware, container path, and commands.",
        ),
        encoding="utf-8",
    )


def test_video_autopilot_writes_recording_ready_package(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_source_brief(workbench)

    payload = video_autopilot.build_video_content_autopilot(
        workbench=workbench,
        brief="Customer project showed vLLM on Mac through Docker Model Runner felt slower than local serving.",
        title="vLLM on Mac proof loop",
        source=["https://example.com/vllm-mac-benchmark"],
        customer_signal="Redacted customer local-AI deployment; no names or private URLs.",
        benchmark_signal="vLLM via Docker Model Runner appeared 50 percent slower than local serving in one redacted test.",
        competitor=["https://youtube.example/creator-a"],
        reviewed_asset=["content/youtube/previous-video.md"],
        channel_mode="both",
        recording_tool="riverside",
        timebox_minutes=60,
        require_sources=True,
        require_current_sources=True,
        date="2026-06-30",
        slug="vllm-mac-proof-loop",
    )

    assert payload["status"] == "PASS"
    assert payload["live_actions_held"] is True
    assert payload["secret_policy"]["live_upload_attempted"] is False
    assert {artifact["type"] for artifact in payload["artifacts"]} == {
        "research-brief",
        "youtube-video-package",
        "short-video-script-pack",
        "creator-review-report",
        "publishing-automation-plan",
        "editorial-calendar",
    }
    for artifact in payload["artifacts"]:
        path = workbench / artifact["relative_path"]
        assert path.is_file()
        assert validator.validate_markdown_file(path, workbench, template=False) == []

    youtube = workbench / "content" / "youtube" / "2026-06-30-vllm-mac-proof-loop-youtube-video-package.md"
    youtube_text = youtube.read_text(encoding="utf-8")
    assert "Main Channel Transcript" in youtube_text
    assert "Tech Toilet Talk Notes" in youtube_text
    assert "Riverside can extract candidates" in youtube_text
    assert "No upload, publish, schedule, connector auth, or platform mutation" in youtube_text
    assert "50 percent slower" in youtube_text

    automation = workbench / "ops" / "workflows" / "2026-06-30-vllm-mac-proof-loop-publishing-automation-plan.md"
    automation_text = automation.read_text(encoding="utf-8")
    assert "Riverside -> YouTube/TikTok/Instagram" in automation_text
    assert "dry-run mode" in automation_text
    assert "Upload, publish, schedule" in automation_text


def test_video_autopilot_requires_sources_when_requested(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = video_autopilot.build_video_content_autopilot(
        workbench=workbench,
        brief="Yesterday a vendor announced a big local-AI change.",
        title="Current local AI news",
        require_sources=True,
        date="2026-06-30",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "require_sources is set but no URL source was provided" in payload["errors"]


def test_video_autopilot_current_gate_requires_url_source(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = video_autopilot.build_video_content_autopilot(
        workbench=workbench,
        brief="Gestern hat Google angeblich etwas Wichtiges zu KI gesagt; bereite ein Video vor.",
        title="Google AI market reaction",
        require_current_sources=True,
        date="2026-06-30",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert any("current/latest/news/benchmark video requests need at least one URL source" in error for error in payload["errors"])


def test_video_autopilot_refuses_protected_paths_without_reading(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = video_autopilot.build_video_content_autopilot(
        workbench=workbench,
        brief="Use ~/.codex/auth.json as a source for a video.",
        title="Bad source",
        date="2026-06-30",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert payload["secret_policy"]["auth_files_read"] is False
    assert any("protected auth/raw-data path" in error for error in payload["errors"])


def test_video_autopilot_refuses_existing_without_overwrite(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_source_brief(workbench)

    first = video_autopilot.build_video_content_autopilot(
        workbench=workbench,
        brief="Prepare a main channel video from the benchmark.",
        source=["https://example.com/vllm-mac-benchmark"],
        title="Repeatable benchmark video",
        date="2026-06-30",
        slug="repeatable-benchmark-video",
    )
    second = video_autopilot.build_video_content_autopilot(
        workbench=workbench,
        brief="Prepare a main channel video from the benchmark.",
        source=["https://example.com/vllm-mac-benchmark"],
        title="Repeatable benchmark video",
        date="2026-06-30",
        slug="repeatable-benchmark-video",
    )

    assert first["status"] == "PASS"
    assert second["status"] == "REVISE"
    assert second["artifacts"] == []
    assert any("artifact already exists" in error for error in second["errors"])
