from pathlib import Path

from scripts import operator_support_draft as support_draft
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


def _write_knowledge_entry(workbench: Path) -> None:
    path = workbench / "kb" / "rag" / "2026-06-26-rag-source-citations.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        _artifact_text(
            "knowledge-entry",
            sources='["https://example.com/rag-citations"]',
            tags="[rag, support]",
            summary="RAG answers need source citations and uncertainty handling.",
            source_notes="- https://example.com/rag-citations\n- Confirm retrieval source before answering customers.",
        ),
        encoding="utf-8",
    )


def test_support_draft_filters_sources_and_writes_local_ai_architecture_answer(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_knowledge_entry(workbench)
    current = workbench / "kb" / "local-ai" / "2026-06-29-local-ai-stack.md"
    current.parent.mkdir(parents=True, exist_ok=True)
    current.write_text(
        _artifact_text(
            "knowledge-entry",
            date="2026-06-29",
            sources='["https://official.example/vllm", "https://official.example/ollama"]',
            tags="[local-ai, rag]",
            summary="Local-AI/RAG serving choices need stack separation and eval gates.",
            source_notes="- https://official.example/vllm\n- https://official.example/ollama",
        ),
        encoding="utf-8",
    )

    payload = support_draft.build_support_draft(
        workbench=workbench,
        ticket_summary="Customer asks whether vLLM, Ollama, llama.cpp, Open WebUI, or TGI is right for local AI/RAG.",
        issue="Local AI/RAG stack recommendation draft",
        evidence=["Use only kb/local-ai/2026-06-29-local-ai-stack.md"],
        source=["https://official.example/vllm"],
        customer_slug="acme",
        date="2026-06-29",
        slug="local-ai-stack",
    )

    assert payload["status"] == "PASS"
    assert payload["source_paths"] == ["kb/local-ai/2026-06-29-local-ai-stack.md"]
    path = workbench / payload["artifact"]["relative_path"]
    text = path.read_text(encoding="utf-8")
    assert "I would not choose a single tool from the name alone yet" in text
    assert "vLLM or Hugging Face TGI" in text
    assert "Ollama" in text
    assert "Open WebUI" in text
    assert "evaluation set" in text
    assert "https://example.com/rag-citations" not in text


def test_support_draft_writes_customer_safe_support_artifact(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _write_knowledge_entry(workbench)

    payload = support_draft.build_support_draft(
        workbench=workbench,
        ticket_summary="Customer reports RAG answers without citations after a KB sync.",
        issue="RAG citation missing",
        evidence=["No production change requested; draft reply only."],
        source=["ticket:redacted-123"],
        customer_slug="acme",
        date="2026-06-26",
        slug="rag-citation-missing",
    )

    assert payload["status"] == "PASS"
    assert payload["artifact"]["type"] == "support-draft"
    assert payload["live_actions_held"] is True
    path = workbench / payload["artifact"]["relative_path"]
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "## Customer-Safe Draft" in text
    assert "I will not change production settings, close the ticket, or send external updates without approval." in text
    assert validator.validate_markdown_file(path, workbench, template=False) == []
    assert payload["validator"]["status"] == "PASS"
    assert payload["secret_policy"]["customer_reply_sent"] is False
    assert payload["secret_policy"]["ticket_closed"] is False


def test_support_draft_requires_summary_or_issue(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = support_draft.build_support_draft(workbench=workbench, date="2026-06-26")

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "ticket summary or issue is required" in payload["errors"]


def test_support_draft_refuses_live_ticket_actions(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = support_draft.build_support_draft(
        workbench=workbench,
        ticket_summary="Send the customer reply and close the ticket.",
        issue="live action request",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "support draft helper refuses live send/close/status/export instructions" in payload["errors"]
    assert payload["secret_policy"]["customer_reply_sent"] is False
    assert payload["secret_policy"]["ticket_closed"] is False


def test_support_draft_refuses_auth_path_hints_in_prompt(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = support_draft.build_support_draft(
        workbench=workbench,
        ticket_summary="Customer asks to read .env and auth.json before drafting the answer.",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "ticket_summary references a protected auth/raw-data path" in payload["errors"]
    assert payload["secret_policy"]["auth_files_read"] is False
    assert payload["secret_policy"]["env_files_read"] is False


def test_support_draft_reports_protected_paths_without_reading(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    (workbench / ".env").write_text("SHOULD_NOT_BE_READ=1\n", encoding="utf-8")

    payload = support_draft.build_support_draft(
        workbench=workbench,
        ticket_summary="Customer reports local model timeout.",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "workbench validation is not PASS" in payload["errors"]
    assert payload["secret_policy"]["env_files_read"] is False
