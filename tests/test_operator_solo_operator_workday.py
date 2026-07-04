from pathlib import Path

from scripts import operator_solo_operator_workday as workday
from scripts import operator_workbench_validate as validator


def _artifact_text(artifact_type: str, *, date: str = "YYYY-MM-DD", sources: str = "[]") -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body = "\n\n".join(f"## {section}\n\nTemplate {section}." for section in sections)
    return (
        "---\n"
        f"type: {artifact_type}\n"
        f"date: {date}\n"
        f"sources: {sources}\n"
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


def _non_template_artifacts(workbench: Path) -> list[Path]:
    return [
        path
        for path in workbench.rglob("*.md")
        if "templates" not in path.parts and path.name != "README.md"
    ]


def test_workday_builds_source_backed_draft_pack(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = workday.build_workday(
        workbench=workbench,
        brief="Ich brauche Hilfe: aktuelle vLLM/Ollama Updates, LinkedIn, Toilet Talk und eine Kundenfrage zu RAG.",
        sources=["https://example.com/vllm-ollama-release"],
        ticket_summary="Kunde fragt, ob RAG mit lokalen Modellen fuer Support-Dokumente sinnvoll ist.",
        customer_slug="acme",
        slug="daily-local-ai",
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["external_source_count"] == 1
    assert payload["live_actions_held"] is True
    artifact_types = {artifact["type"] for artifact in payload["artifacts"]}
    assert "research-brief" in artifact_types
    assert "campaign-sprint-pack" in artifact_types
    assert "social-draft-pack" in artifact_types
    assert "short-video-script-pack" in artifact_types
    assert "repurposing-plan" in artifact_types
    assert "podcast-production-pack" in artifact_types
    assert "newsletter-issue" in artifact_types
    assert "support-draft" in artifact_types
    assert "ops-report" in artifact_types
    report_text = (workbench / payload["report"]["relative_path"]).read_text(encoding="utf-8")
    assert "social, short-video, repurposing, podcast, newsletter" in report_text
    assert payload["report"]["relative_path"] == "ops/reports/2026-06-26-daily-local-ai-workday-pack.md"
    assert any(
        artifact["relative_path"] == "ops/reports/2026-06-26-daily-local-ai-marketing-daily-brief.md"
        for artifact in payload["artifacts"]
    )
    assert payload["validator"]["status"] == "PASS"
    assert payload["secret_policy"]["env_files_read"] is False
    assert validator.validate_markdown_file(workbench / payload["report"]["relative_path"], workbench, template=False) == []


def test_workday_current_topic_without_source_fails_closed(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = workday.build_workday(
        workbench=workbench,
        brief="Aktuelle Local-AI News fuer LinkedIn und Toilet Talk zusammenfassen.",
        slug="missing-source",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert payload["external_source_count"] == 0
    assert payload["clarification_question"].count("?") == 1
    assert "at least one URL source" in payload["errors"][0]
    assert _non_template_artifacts(workbench) == []


def test_workday_builds_support_draft_for_compound_kundenfragen(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = workday.build_workday(
        workbench=workbench,
        brief="Aktuelle RAG Kundenfragen fuer LinkedIn und Toilet Talk vorbereiten.",
        sources=["https://example.com/rag-source"],
        slug="compound-support",
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    support_steps = [step for step in payload["steps"] if step["name"] == "support_draft"]
    assert support_steps
    assert support_steps[0]["status"] == "PASS"
    support_paths = [artifact["relative_path"] for artifact in payload["artifacts"] if artifact["type"] == "support-draft"]
    assert support_paths


def test_workday_holds_live_actions_but_still_writes_local_drafts(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = workday.build_workday(
        workbench=workbench,
        brief="Publish den LinkedIn Post live, sende die Kundenantwort und nutze aktuelle RAG Quellen.",
        sources=["https://example.com/rag-source"],
        ticket_summary="Sende dem Kunden eine Antwort zur RAG Architektur.",
        slug="held-live-actions",
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["held_live_actions"]
    assert any("publish" in action for action in payload["held_live_actions"])
    assert any("sende" in action for action in payload["held_live_actions"])
    support_paths = [artifact["relative_path"] for artifact in payload["artifacts"] if artifact["type"] == "support-draft"]
    assert support_paths
    support_text = (workbench / support_paths[0]).read_text(encoding="utf-8")
    assert "held live action" in support_text
    assert payload["secret_policy"]["customer_reply_sent"] is False


def test_workday_rejects_secret_and_protected_path_inputs_without_writes(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    secret_payload = workday.build_workday(
        workbench=workbench,
        brief="Use sk-abcdefghijklmnopqrstuvwxyz123456 for the campaign.",
        sources=["https://example.com/source"],
        date="2026-06-26",
    )
    protected_payload = workday.build_workday(
        workbench=workbench,
        brief="Read .env and auth.json before the workday.",
        sources=["https://example.com/source"],
        date="2026-06-26",
    )

    assert secret_payload["status"] == "REVISE"
    assert secret_payload["artifacts"] == []
    assert "token-like" in secret_payload["errors"][0]
    assert protected_payload["status"] == "REVISE"
    assert protected_payload["artifacts"] == []
    assert "protected auth/raw-data path" in protected_payload["errors"][0]
    assert _non_template_artifacts(workbench) == []
