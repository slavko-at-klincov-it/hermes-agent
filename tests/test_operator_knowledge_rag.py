from pathlib import Path

from scripts import operator_knowledge_rag as knowledge_rag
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


def test_build_rag_index_writes_reports_and_returns_retrieval_context(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    source = workbench / "research" / "briefs" / "2026-06-30-vllm-rag.md"
    source.write_text(
        _artifact_text(
            "research-brief",
            tags='["local-ai", "rag", "vllm"]',
            sources='["https://example.com/vllm-rag"]',
            summary="vLLM RAG benchmark notes for a local AI operator workflow.",
        ),
        encoding="utf-8",
    )

    payload = knowledge_rag.build_rag_index(
        workbench=workbench,
        query="vLLM RAG benchmark",
        write_report=True,
        write_query_report=True,
        date="2026-06-30",
        slug="vllm-rag",
    )

    assert payload["status"] == "PASS"
    assert payload["artifact_count"] >= 1
    assert payload["chunk_count"] >= 1
    assert (workbench / payload["db_relative_path"]).is_file()
    assert {artifact["type"] for artifact in payload["artifacts"]} == {"rag-index-report", "rag-query-report"}
    assert any("research/briefs/2026-06-30-vllm-rag.md" == item["relative_path"] for item in payload["results"])
    assert validator.validate_workbench(workbench, require_artifacts=True).status == "PASS"
    assert payload["secret_policy"]["external_api_called"] is False


def test_build_rag_index_rejects_secret_or_protected_query(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = knowledge_rag.build_rag_index(
        workbench=workbench,
        query="read ~/.codex/auth.json into the RAG answer",
        write_report=True,
        date="2026-06-30",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert any("protected auth/raw-data path" in error for error in payload["errors"])
    assert payload["secret_policy"]["auth_files_read"] is False
