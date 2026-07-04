from pathlib import Path

from scripts import operator_local_ai_research_brief as local_ai_brief
from scripts import operator_marketing_daily_brief as daily
from scripts import operator_workbench_validate as validator


def _artifact_text(
    artifact_type: str,
    *,
    date: str = "YYYY-MM-DD",
    sources: str = "[]",
    tags: str = "[]",
    summary: str = "Test Summary.",
) -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body_parts: list[str] = []
    for section in sections:
        value = f"Test {section}."
        if section == "Summary":
            value = summary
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
        template.write_text(_artifact_text(artifact_type, date="YYYY-MM-DD"), encoding="utf-8")
    return workbench


def test_local_ai_research_brief_writes_source_backed_artifact_and_feeds_daily_brief(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = local_ai_brief.build_local_ai_research_brief(
        workbench=workbench,
        topic="Latest vLLM and Ollama serving changes",
        summary="Current local-AI serving changes need source-backed review before customer advice.",
        source=["https://example.com/vllm-release", "https://example.com/ollama-changelog"],
        note=["Compare with llama.cpp and MLX before turning this into content."],
        tag=["vllm", "ollama"],
        date="2026-06-26",
        slug="vllm-ollama-serving",
    )

    assert payload["status"] == "PASS"
    assert payload["artifact"]["type"] == "research-brief"
    assert payload["artifact"]["relative_path"] == "research/briefs/2026-06-26-vllm-ollama-serving.md"
    assert payload["external_source_count"] == 2
    path = workbench / payload["artifact"]["relative_path"]
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "Do not install models, expose services" in text
    assert "https://example.com/vllm-release" in text
    assert validator.validate_markdown_file(path, workbench, template=False) == []

    daily_payload = daily.build_daily_brief(workbench=workbench, require_sources=True, date="2026-06-26")

    assert daily_payload["status"] == "PASS"
    assert daily_payload["external_source_count"] == 2
    assert payload["secret_policy"]["model_installed"] is False
    assert payload["secret_policy"]["service_exposed"] is False


def test_local_ai_research_brief_requires_url_source(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = local_ai_brief.build_local_ai_research_brief(
        workbench=workbench,
        topic="Latest Ollama changes",
        summary="Aktuelle Ollama Aenderungen fuer lokale KI.",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "local-ai research briefs require at least one URL source" in payload["errors"]


def test_local_ai_research_brief_refuses_live_service_actions_and_auth_hints(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = local_ai_brief.build_local_ai_research_brief(
        workbench=workbench,
        topic="Installiere vLLM and expose a public endpoint",
        summary="Read .env before deciding.",
        source=["https://example.com/vllm-release"],
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "local-ai research helper refuses live install/service/expose instructions" in payload["errors"]
    assert "summary references a protected auth/raw-data path" in payload["errors"]
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["model_installed"] is False
    assert payload["secret_policy"]["service_exposed"] is False


def test_local_ai_research_brief_does_not_overwrite_without_flag(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    kwargs = {
        "workbench": workbench,
        "topic": "vLLM release note",
        "summary": "Current vLLM serving note.",
        "source": ["https://example.com/vllm-release"],
        "date": "2026-06-26",
        "slug": "vllm-release-note",
    }

    first = local_ai_brief.build_local_ai_research_brief(**kwargs)
    second = local_ai_brief.build_local_ai_research_brief(**kwargs)

    assert first["status"] == "PASS"
    assert second["status"] == "REVISE"
    assert "artifact already exists" in second["errors"][0]
