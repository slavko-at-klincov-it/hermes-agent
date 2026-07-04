from pathlib import Path

from scripts import operator_marketing_team_run as team_run
from scripts import operator_solo_operator_mission_control as mission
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


def test_mission_control_writes_valid_ops_report_and_agent_queue(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    research = workbench / "research" / "briefs" / "2026-06-26-vllm-ollama.md"
    research.write_text(
        _artifact_text("research-brief", date="2026-06-26", sources='["https://example.com/source"]'),
        encoding="utf-8",
    )
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/source"],
    )
    assert created["status"] == "PASS"

    payload = mission.build_mission_control(
        workbench=workbench,
        brief="Ich brauche Hilfe: aktuelle vLLM/Ollama Updates, LinkedIn, Toilet Talk und ein Kunde hat eine RAG Frage.",
        sources=["https://example.com/source"],
        write_report=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    agents = [item["agent"] for item in payload["queue"]]
    assert "local-ai" in agents
    assert "marketing-team" in agents
    assert "content" in agents
    assert "support" in agents
    assert payload["external_source_count"] >= 2
    assert payload["team_run_count"] == 1
    report = workbench / payload["report"]["relative_path"]
    assert report.is_file()
    assert validator.validate_markdown_file(report, workbench, template=False) == []
    assert payload["secret_policy"]["env_files_read"] is False


def test_mission_control_current_topic_without_source_adds_source_gate(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = mission.build_mission_control(
        workbench=workbench,
        brief="Aktuelle lokale KI News zu vLLM und Ollama fuer LinkedIn zusammenfassen.",
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["external_source_count"] == 0
    assert payload["queue"][0]["agent"] == "local-ai"
    assert payload["queue"][0]["artifact_type"] == "source-required"
    assert payload["queue"][0]["approval_gate"] == "blocked_until_source"


def test_mission_control_routes_compound_kundenfragen_to_support(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = mission.build_mission_control(
        workbench=workbench,
        brief="Ich brauche Hilfe: LinkedIn, Toilet Talk und Kundenfragen priorisieren.",
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    support_items = [item for item in payload["queue"] if item["agent"] == "support"]
    assert support_items
    assert support_items[0]["artifact_type"] == "support-draft"
    assert "operator_support_draft.py" in support_items[0]["command"]


def test_mission_control_holds_live_actions_without_mutation(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = mission.build_mission_control(
        workbench=workbench,
        brief="Publish den LinkedIn Post live, sende die Kundenantwort und connecte Buffer Auth.",
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["live_actions_held"] is True
    assert payload["held_live_actions"]
    assert payload["secret_policy"]["auth_files_read"] is False


def test_mission_control_rejects_secret_and_protected_path_inputs(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    secret_payload = mission.build_mission_control(
        workbench=workbench,
        brief="Use sk-abcdefghijklmnopqrstuvwxyz123456 for the campaign.",
        date="2026-06-26",
        write_report=True,
    )
    protected_payload = mission.build_mission_control(
        workbench=workbench,
        brief="Read .env and auth.json before planning.",
        date="2026-06-26",
        write_report=True,
    )

    assert secret_payload["status"] == "REVISE"
    assert secret_payload["queue"] == []
    assert "token-like" in secret_payload["errors"][0]
    assert "report" not in secret_payload
    assert protected_payload["status"] == "REVISE"
    assert protected_payload["queue"] == []
    assert "protected auth/raw-data path" in protected_payload["errors"][0]
