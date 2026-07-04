import json
from pathlib import Path

from scripts import operator_marketing_team_iteration as iteration
from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_team_run as team_run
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


def _valid_performance_snapshot() -> dict:
    payload = connectors.performance_snapshot_template_payload()
    payload["sample"] = False
    payload["snapshot_date"] = "2026-06-26"
    for item in payload["channels"]:
        item["window"] = "2026-W26"
        item["metrics"] = {"impressions": 120, "engagements": 18, "clicks": 6, "leads": 1}
        item["decisions"] = [f"Double down on {item['channel']} proof angle."]
        item["followups"] = [f"Create one safer {item['channel']} draft from the feedback."]
    return payload


def test_marketing_team_iteration_creates_valid_revision_artifact(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = iteration.build_iteration(
        workbench=workbench,
        operator_note="Bitte Review Queue ueberarbeiten und zuerst aktuelle Quellen klaeren.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["run_count"] == 1
    assert any("Add current source links." in signal for signal in payload["revision_signals"])
    assert payload["agent_assignments"][0]["agent"] == "local-ai"
    artifact = workbench / payload["artifact"]["relative_path"]
    assert artifact.is_file()
    assert "type: marketing-team-iteration" in artifact.read_text(encoding="utf-8")
    assert validator.validate_markdown_file(artifact, workbench, template=False) == []


def test_marketing_team_iteration_requires_runs_when_requested(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = iteration.build_iteration(workbench=workbench, require_runs=True, write_artifact=True)

    assert payload["status"] == "REVISE"
    assert "no marketing-team runs found" in payload["errors"]
    assert "artifact" not in payload


def test_marketing_team_iteration_holds_live_actions_without_mutation(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = iteration.build_iteration(
        workbench=workbench,
        operator_note="Polish und poste den LinkedIn Draft live.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert "poste" in [item.lower() for item in payload["held_live_actions"]]
    artifact = workbench / payload["artifact"]["relative_path"]
    text = artifact.read_text(encoding="utf-8")
    assert "Human approval required before publish" in text
    assert payload["secret_policy"]["env_files_read"] is False


def test_marketing_team_iteration_uses_redacted_performance_feedback_as_causal_input(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"
    snapshot = tmp_path / "marketing-performance-snapshot.json"
    snapshot.write_text(json.dumps(_valid_performance_snapshot()), encoding="utf-8")

    payload = iteration.build_iteration(
        workbench=workbench,
        operator_note="Nutze nur redacted performance feedback fuer die naechste Revision.",
        performance_snapshot=snapshot,
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["performance_feedback"]["status"] == "PASS"
    assert payload["performance_feedback"]["snapshot_date"] == "2026-06-26"
    assert any("Performance feedback linkedin" in signal for signal in payload["revision_signals"])
    assert any(item["agent"] in {"growth-analytics", "social-distribution", "newsletter-editor"} for item in payload["agent_assignments"])
    artifact = workbench / payload["artifact"]["relative_path"]
    text = artifact.read_text(encoding="utf-8")
    assert "marketing-performance-snapshot.json" in text
    assert "2026-06-26" in text
    assert "Redacted performance feedback is a causal input" in text
    assert validator.validate_markdown_file(artifact, workbench, template=False) == []


def test_marketing_team_iteration_can_write_performance_analysis_artifact(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"
    snapshot = tmp_path / "marketing-performance-snapshot.json"
    snapshot.write_text(json.dumps(_valid_performance_snapshot()), encoding="utf-8")

    payload = iteration.build_iteration(
        workbench=workbench,
        operator_note="Nutze Performance Feedback und plane die naechste sichere Revision.",
        performance_snapshot=snapshot,
        require_runs=True,
        write_artifact=True,
        write_performance_analysis=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["analytics_report"]["status"] == "PASS"
    analytics = payload["analytics_report"]["artifact"]
    analytics_path = workbench / analytics["relative_path"]
    assert analytics["type"] == "analytics-report"
    assert analytics_path.is_file()
    assert validator.validate_markdown_file(analytics_path, workbench, template=False) == []
    assert any(item["type"] == "analytics-report" for item in payload["artifacts"])
    assert any(item["type"] == "marketing-team-iteration" for item in payload["artifacts"])
    iteration_path = workbench / payload["artifact"]["relative_path"]
    iteration_text = iteration_path.read_text(encoding="utf-8")
    assert analytics["relative_path"] in iteration_text
    assert "Redacted performance feedback is a causal input" in iteration_text


def test_marketing_team_iteration_write_performance_analysis_requires_snapshot(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = iteration.build_iteration(
        workbench=workbench,
        require_runs=True,
        write_artifact=True,
        write_performance_analysis=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert "write_performance_analysis requires performance_snapshot" in payload["errors"]
    assert payload["analytics_report"]["status"] == "REVISE"
    assert "artifact" not in payload


def test_marketing_team_iteration_rejects_sample_or_pii_performance_feedback(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"
    snapshot = tmp_path / "marketing-performance-snapshot.json"
    data = _valid_performance_snapshot()
    data["sample"] = True
    data["channels"][0]["top_assets"] = ["customer@example.com"]
    snapshot.write_text(json.dumps(data), encoding="utf-8")

    payload = iteration.build_iteration(
        workbench=workbench,
        performance_snapshot=snapshot,
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert any("email" in error or "phone-like" in error for error in payload["errors"])
    assert "artifact" not in payload


def test_marketing_team_iteration_rejects_secret_like_operator_note(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = iteration.build_iteration(
        workbench=workbench,
        operator_note="Nutze sk-1234567890abcdefghijklmnop aus .env",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert any("token-like" in error for error in payload["errors"])
    assert any("protected auth/raw-data path" in error for error in payload["errors"])
    assert "artifact" not in payload
