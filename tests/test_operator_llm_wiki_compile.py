from pathlib import Path

from scripts import operator_llm_wiki_compile as llm_wiki
from scripts import operator_workbench_validate as validator


def _artifact_text(artifact_type: str, *, date: str = "2026-06-30", tags: str = "[]", sources: str = "[]") -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body = "\n\n".join(f"## {section}\n\nTest {section}." for section in sections)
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


def test_compile_llm_wiki_writes_index_concepts_and_source_map(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    brief = workbench / "research" / "briefs" / "2026-06-30-vllm.md"
    brief.write_text(
        _artifact_text(
            "research-brief",
            tags='["local-ai", "vllm", "serving"]',
            sources='["https://docs.vllm.ai/"]',
        ),
        encoding="utf-8",
    )

    payload = llm_wiki.compile_llm_wiki(
        workbench=workbench,
        date="2026-06-30",
        concept=["local-ai", "vllm"],
        overwrite=True,
    )

    assert payload["status"] == "PASS"
    assert payload["concept_count"] == 2
    assert (workbench / "wiki" / "index.md").is_file()
    assert (workbench / "wiki" / "sources" / "source-map.md").is_file()
    assert (workbench / "wiki" / "concepts" / "local-ai.md").is_file()
    assert (workbench / "wiki" / "concepts" / "vllm.md").is_file()
    assert "research/briefs/2026-06-30-vllm.md" in (workbench / "wiki" / "concepts" / "vllm.md").read_text(encoding="utf-8")
    assert validator.validate_workbench(workbench, require_artifacts=True).status == "PASS"


def test_compile_llm_wiki_refuses_overwrite_without_flag(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    first = llm_wiki.compile_llm_wiki(workbench=workbench, date="2026-06-30", concept=["rag"], overwrite=True)
    second = llm_wiki.compile_llm_wiki(workbench=workbench, date="2026-06-30", concept=["rag"], overwrite=False)

    assert first["status"] == "PASS"
    assert second["status"] == "REVISE"
    assert any("artifact already exists" in error for error in second["errors"])


def test_compile_llm_wiki_rejects_protected_concept_hint(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = llm_wiki.compile_llm_wiki(workbench=workbench, date="2026-06-30", concept=["read .env"], overwrite=True)

    assert payload["status"] == "REVISE"
    assert any("protected-path" in error or "secret-like" in error for error in payload["errors"])


def test_compile_llm_wiki_prunes_stale_generated_concepts(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    stale = workbench / "wiki" / "concepts" / "stale-run-id.md"
    stale.write_text(_artifact_text("llm-wiki-concept"), encoding="utf-8")

    payload = llm_wiki.compile_llm_wiki(
        workbench=workbench,
        date="2026-06-30",
        concept=["rag"],
        overwrite=True,
        prune_stale=True,
    )

    assert payload["status"] == "PASS"
    assert "wiki/concepts/stale-run-id.md" in payload["pruned"]
    assert not stale.exists()
