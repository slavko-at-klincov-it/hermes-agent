from pathlib import Path

from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_team_run as team_run
from scripts import operator_marketing_team_status as status
from scripts import operator_workbench_validate as validator


def _artifact_text(artifact_type: str, *, date: str = "YYYY-MM-DD") -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    parts = []
    for section in sections:
        content = f"Template {section}."
        if artifact_type == "marketing-approval-pack" and section == "Claim Boundary":
            content = (
                "- complete_agentic_marketing_team=BLOCKED\n"
                "- safe_claim=Draft approval pack prepared for human review; no explicit operator approval or live action is granted.\n"
                "- explicit_operator_approval remains BLOCKED until a separate target-environment approval workflow is run by the operator."
            )
        parts.append(f"## {section}\n\n{content}")
    body = "\n\n".join(parts)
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


def test_marketing_team_status_summarizes_complete_run(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = status.build_status(workbench=workbench, require_runs=True)

    assert payload["status"] == "PASS"
    assert payload["run_count"] == 1
    run = payload["runs"][0]
    assert run["missing_types"] == []
    assert run["live_status"] == "blocked_until_human_approval"
    assert run["review"]["approval_verdict"].startswith("REVISE_BEFORE_LIVE")
    assert "Add current source links." in run["review"]["revision_queue"]
    assert "marketing-handoff-log" in run["present_types"]
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == "Local draft scaffold and status dashboard only."
    assert "visible_agent_client_ids" in payload["claim_boundary"]["blocked_gates"]
    assert payload["secret_policy"]["env_files_read"] is False


def test_marketing_team_status_revises_missing_review_artifact(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"
    (workbench / "marketing" / "team-runs" / "2026-06-26-local-ai-sprint-team-review.md").unlink()

    payload = status.build_status(workbench=workbench, require_runs=True)

    assert payload["status"] == "REVISE"
    assert "marketing-team-review" in payload["runs"][0]["missing_types"]
    assert any("missing artifacts" in error for error in payload["errors"])


def test_marketing_team_status_writes_valid_ops_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = status.build_status(
        workbench=workbench,
        require_runs=True,
        write_report=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    report = workbench / payload["report"]["relative_path"]
    assert report.is_file()
    report_text = report.read_text(encoding="utf-8")
    assert "type: ops-report" in report_text
    assert "Complete agentic marketing team: `BLOCKED`." in report_text
    assert validator.validate_markdown_file(report, workbench, template=False) == []


def test_marketing_team_status_cli_prints_complete_team_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    rc = status.main(["--workbench", str(workbench), "--require-runs"])

    output = capsys.readouterr().out
    assert rc == 0
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output


def test_marketing_team_status_includes_iteration_artifacts(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"
    iteration_path = workbench / "marketing" / "team-runs" / "2026-06-26-local-ai-sprint-iteration.md"
    iteration_path.write_text(_artifact_text("marketing-team-iteration", date="2026-06-26"), encoding="utf-8")

    payload = status.build_status(workbench=workbench, require_runs=True)

    assert payload["status"] == "PASS"
    assert payload["iteration_count"] == 1
    assert payload["iterations"][0]["path"].endswith("local-ai-sprint-iteration.md")


def test_marketing_team_status_includes_approval_packs(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert approval["status"] == "PASS"

    payload = status.build_status(workbench=workbench, require_runs=True)

    assert payload["status"] == "PASS"
    assert payload["approval_count"] == 1
    assert payload["approvals"][0]["path"].endswith("approval-pack.md")
    assert payload["approvals"][0]["source_run_path"].endswith("local-ai-sprint-campaign-sprint.md")


def test_marketing_team_status_revises_invalid_approval_pack_references(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert approval["status"] == "PASS"
    approval_path = workbench / approval["artifact"]["relative_path"]
    approval_text = approval_path.read_text(encoding="utf-8").replace(
        "- Run: `marketing/team-runs/2026-06-26-local-ai-sprint-campaign-sprint.md`",
        "- Run: `marketing/team-runs/missing-campaign-sprint.md`",
    )
    approval_path.write_text(approval_text, encoding="utf-8")

    payload = status.build_status(workbench=workbench, require_runs=True)

    assert payload["status"] == "REVISE"
    assert any("approval pack validation failed" in error for error in payload["errors"])
    assert payload["approvals"][0]["validation_status"] == "REVISE"
    assert any("Source Run references missing file" in error for error in payload["approvals"][0]["validation_errors"])


def test_marketing_team_status_fails_closed_when_runs_required_but_missing(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = status.build_status(workbench=workbench, require_runs=True)

    assert payload["status"] == "REVISE"
    assert payload["run_count"] == 0
    assert "no marketing-team runs found" in payload["errors"]


def test_marketing_team_status_reports_protected_paths_without_reading(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    (workbench / ".env").write_text("SHOULD_NOT_BE_READ=1\n", encoding="utf-8")

    payload = status.build_status(workbench=workbench)

    assert payload["status"] == "REVISE"
    assert "workbench validation is not PASS" in payload["errors"]
    assert payload["secret_policy"]["env_files_read"] is False
