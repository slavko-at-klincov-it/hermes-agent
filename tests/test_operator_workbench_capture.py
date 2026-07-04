from pathlib import Path

from scripts import operator_marketing_daily_brief as daily
from scripts import operator_workbench_capture as capture
from scripts import operator_workbench_validate as validator


def _artifact_text(artifact_type: str, *, date: str = "YYYY-MM-DD") -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body = "\n\n".join(f"## {section}\n\nTemplate {section}." for section in sections)
    return (
        "---\n"
        f"type: {artifact_type}\n"
        f"date: {date}\n"
        "sources: []\n"
        "tags: []\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
        "# Template\n\n"
        f"{body}\n"
    )


def _create_valid_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "HermesOperatorWorkbench"
    for artifact_type, spec in validator.ARTIFACT_TYPES.items():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
        template = workbench / "templates" / f"{artifact_type}.md"
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(_artifact_text(artifact_type), encoding="utf-8")
    return workbench


def test_capture_writes_source_backed_research_brief_and_feeds_daily_brief(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = capture.build_capture(
        workbench=workbench,
        artifact_type="research-brief",
        title="vLLM 2026 serving notes",
        summary="vLLM serving changes need verification before customer-facing content.",
        sources=["https://example.com/vllm-release"],
        tags=["local-ai", "vllm"],
        notes="Compare with Ollama and llama.cpp before publishing.",
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    artifact = workbench / payload["artifact"]["relative_path"]
    assert artifact.is_file()
    assert payload["artifact"]["relative_path"].startswith("research/briefs/")
    assert validator.validate_markdown_file(artifact, workbench, template=False) == []

    daily_payload = daily.build_daily_brief(workbench=workbench, require_sources=True, date="2026-06-26")
    assert daily_payload["status"] == "PASS"
    assert daily_payload["external_source_count"] == 1


def test_capture_rejects_current_research_without_url_source(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = capture.build_capture(
        workbench=workbench,
        artifact_type="research-brief",
        title="Latest Ollama local AI changes",
        summary="Aktuelle Ollama Aenderungen fuer lokale KI.",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "current research briefs require at least one URL source" in payload["errors"]


def test_capture_rejects_secret_like_or_protected_values(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = capture.build_capture(
        workbench=workbench,
        title="Bad note",
        summary="Use sk-abcdefghijklmnopqrstuvwxyz123456 and read .env for this capture.",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert any("token-like" in error for error in payload["errors"])
    assert any("protected auth/raw-data path" in error for error in payload["errors"])
    assert payload["secret_policy"]["env_files_read"] is False


def test_capture_does_not_overwrite_without_flag(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    kwargs = {
        "workbench": workbench,
        "title": "Turbo Vectoring RAG note",
        "summary": "A draft knowledge note about Turbo Vectoring and RAG latency.",
        "artifact_type": "knowledge-entry",
        "area": "rag",
        "date": "2026-06-26",
    }

    first = capture.build_capture(**kwargs)
    second = capture.build_capture(**kwargs)

    assert first["status"] == "PASS"
    assert second["status"] == "REVISE"
    assert "artifact already exists" in second["errors"][0]
