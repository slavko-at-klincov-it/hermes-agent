import json
from pathlib import Path

from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_performance_analysis as analysis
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


def _valid_snapshot() -> dict:
    payload = connectors.performance_snapshot_template_payload()
    payload["sample"] = False
    payload["snapshot_date"] = "2026-06-29"
    payload["source"] = "redacted_read_only_export"
    for index, item in enumerate(payload["channels"], start=1):
        channel = item["channel"]
        item["window"] = "2026-W27"
        item["metrics"] = {
            "impressions": 1000 + index * 10,
            "engagements": 100 + index,
            "clicks": 20 + index,
            "leads": index % 3,
        }
        item["top_assets"] = [f"redacted-{channel}-asset-a"]
        item["decisions"] = [f"Use the redacted {channel} signal for the next draft iteration."]
        item["followups"] = [f"Create one {channel} experiment draft."]
    return payload


def test_performance_analysis_writes_valid_analytics_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    snapshot = tmp_path / "marketing-performance-snapshot.json"
    snapshot.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")

    payload = analysis.build_performance_analysis(
        workbench=workbench,
        performance_snapshot=snapshot,
        topic="Read-only platform feedback",
        date="2026-06-29",
        slug="readonly-platform-feedback",
    )

    assert payload["status"] == "PASS"
    assert payload["artifact"]["type"] == "analytics-report"
    assert payload["channel_count"] == len(connectors.REQUIRED_FEEDBACK_CHANNELS)
    assert payload["live_actions_held"] is True
    assert payload["secret_policy"]["connector_auth_attempted"] is False
    assert payload["secret_policy"]["connector_http_attempted"] is False
    assert payload["secret_policy"]["live_mutation_attempted"] is False
    path = workbench / payload["artifact"]["relative_path"]
    text = path.read_text(encoding="utf-8")
    assert "type: analytics-report" in text
    assert "Channel Performance" in text
    assert "redacted_read_only_export" in text
    assert "publish, schedule, send, export" in text
    assert validator.validate_markdown_file(path, workbench, template=False) == []
    assert payload["validator"]["status"] == "PASS"


def test_performance_analysis_blocks_sample_snapshot(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    snapshot = tmp_path / "marketing-performance-snapshot.json"
    sample = _valid_snapshot()
    sample["sample"] = True
    snapshot.write_text(json.dumps(sample), encoding="utf-8")

    payload = analysis.build_performance_analysis(
        workbench=workbench,
        performance_snapshot=snapshot,
        date="2026-06-29",
    )

    assert payload["status"] == "BLOCKED"
    assert "performance_snapshot is still sample/template data" in payload["blocked"]
    assert payload["artifacts"] == []
    assert payload["secret_policy"]["env_files_read"] is False


def test_performance_analysis_revises_pii_snapshot(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    snapshot = tmp_path / "marketing-performance-snapshot.json"
    data = _valid_snapshot()
    data["channels"][0]["top_assets"] = ["customer@example.com"]
    snapshot.write_text(json.dumps(data), encoding="utf-8")

    payload = analysis.build_performance_analysis(
        workbench=workbench,
        performance_snapshot=snapshot,
        date="2026-06-29",
    )

    assert payload["status"] == "REVISE"
    assert any("email" in error or "phone-like" in error for error in payload["errors"])
    assert payload["artifacts"] == []


def test_performance_analysis_refuses_existing_without_overwrite(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    snapshot = tmp_path / "marketing-performance-snapshot.json"
    snapshot.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")
    kwargs = {
        "workbench": workbench,
        "performance_snapshot": snapshot,
        "topic": "Read-only platform feedback",
        "date": "2026-06-29",
        "slug": "readonly-platform-feedback",
    }

    first = analysis.build_performance_analysis(**kwargs)
    second = analysis.build_performance_analysis(**kwargs)

    assert first["status"] == "PASS"
    assert second["status"] == "REVISE"
    assert "artifact already exists" in second["errors"][0]


def test_performance_analysis_refuses_protected_snapshot_path(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    protected = tmp_path / "secrets" / "auth.json"
    protected.parent.mkdir(parents=True)
    protected.write_text("{}", encoding="utf-8")

    payload = analysis.build_performance_analysis(
        workbench=workbench,
        performance_snapshot=protected,
        date="2026-06-29",
    )

    assert payload["status"] == "REVISE"
    assert any("protected path" in error for error in payload["errors"])
    assert payload["secret_policy"]["auth_files_read"] is False
