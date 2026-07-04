import json
from pathlib import Path

from scripts import operator_marketing_approval_pack as approval
from scripts import operator_marketing_team_iteration as team_iteration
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


def test_marketing_approval_pack_creates_valid_pack_from_run(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = approval.build_approval_pack(
        workbench=workbench,
        operator_note="Erstelle ein Freigabe-Paket fuer den besten Lead Asset.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "human_approval_pack" not in payload["claim_boundary"]["blocked_gates"]
    assert "explicit_operator_approval" in payload["claim_boundary"]["blocked_gates"]
    assert payload["claim_boundary"]["safe_claim"].startswith("Draft approval pack prepared")
    assert payload["selected_asset"]["type"] == "short-video-script-pack"
    assert payload["selected_asset"]["section"] == "Daily Short Scripts"
    assert "Day 1 - Problem" in payload["selected_asset"]["excerpt"]
    artifact = workbench / payload["artifact"]["relative_path"]
    assert artifact.is_file()
    text = artifact.read_text(encoding="utf-8")
    assert "type: marketing-approval-pack" in text
    assert "## Claim Boundary" in text
    assert "complete_agentic_marketing_team=BLOCKED" in text
    assert "No publish, schedule, send, export" in text
    assert "## Agentic Provenance" in text
    assert "- role_id: `marketing-team`" in text
    assert "- artifact_type: `marketing-approval-pack`" in text
    assert validator.validate_markdown_file(artifact, workbench, template=False) == []


def test_marketing_approval_pack_records_linked_iteration_for_source_run(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert iteration["status"] == "PASS"

    payload = approval.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["source_iteration"]["relative_path"] == iteration["artifact"]["relative_path"]
    artifact = workbench / payload["artifact"]["relative_path"]
    text = artifact.read_text(encoding="utf-8")
    assert f"- Iteration: `{iteration['artifact']['relative_path']}`" in text
    assert validator.validate_markdown_file(artifact, workbench, template=False) == []


def test_marketing_approval_pack_can_select_repurposing_plan_asset(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = approval.build_approval_pack(
        workbench=workbench,
        operator_note="Erstelle ein Freigabe-Paket fuer den Repurposing Lead Asset.",
        asset="repurposing",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["selected_asset"]["type"] == "repurposing-plan"
    assert payload["selected_asset"]["section"] == "Asset Matrix"
    assert "Short script" in payload["selected_asset"]["excerpt"]
    artifact = workbench / payload["artifact"]["relative_path"]
    text = artifact.read_text(encoding="utf-8")
    assert "- Type: `repurposing-plan`" in text
    assert "## Claim Boundary" in text
    assert validator.validate_markdown_file(artifact, workbench, template=False) == []


def test_marketing_approval_pack_can_target_specific_source_run(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    older = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Older local AI sprint",
        slug="older-local-ai-sprint",
        date="2026-06-25",
        sources=["https://example.com/older-local-ai"],
    )
    newer = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Newer local AI sprint",
        slug="newer-local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/newer-local-ai"],
    )
    assert older["status"] == "PASS"
    assert newer["status"] == "PASS"
    older_run = "marketing/team-runs/2026-06-25-older-local-ai-sprint-campaign-sprint.md"

    payload = approval.build_approval_pack(
        workbench=workbench,
        operator_note="Erstelle ein Freigabe-Paket fuer den alten Sprint.",
        source_run=older_run,
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["selected_run"]["path"] == older_run
    assert payload["selected_asset"]["relative_path"] == "content/shorts/2026-06-25-older-local-ai-sprint-short-video-scripts.md"
    assert older_run in payload["sources"]
    artifact = workbench / payload["artifact"]["relative_path"]
    assert f"- Run: `{older_run}`" in artifact.read_text(encoding="utf-8")


def test_marketing_approval_pack_revises_unknown_source_run(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = approval.build_approval_pack(
        workbench=workbench,
        operator_note="Erstelle ein Freigabe-Paket.",
        source_run="marketing/team-runs/missing-campaign-sprint.md",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert "source_run did not match any marketing-team run" in payload["errors"]
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "artifact" not in payload


def test_marketing_approval_pack_requires_runs_when_requested(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = approval.build_approval_pack(workbench=workbench, require_runs=True, write_artifact=True)

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "human_approval_pack" in payload["claim_boundary"]["blocked_gates"]
    assert "no marketing-team runs found" in payload["errors"]
    assert "artifact" not in payload


def test_marketing_approval_pack_holds_live_action_requests(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = approval.build_approval_pack(
        workbench=workbench,
        operator_note="Erstelle Freigabe-Paket und poste danach live.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "explicit_operator_approval" in payload["claim_boundary"]["blocked_gates"]
    assert "poste" in [item.lower() for item in payload["held_live_actions"]]
    artifact = workbench / payload["artifact"]["relative_path"]
    assert "No live-action request approved" not in artifact.read_text(encoding="utf-8")


def test_marketing_approval_pack_rejects_secret_like_note(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    payload = approval.build_approval_pack(
        workbench=workbench,
        operator_note="Nutze sk-1234567890abcdefghijklmnop aus .env",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == "No safe approval-pack claim yet."
    assert any("token-like" in error for error in payload["errors"])
    assert any("protected auth/raw-data path" in error for error in payload["errors"])
    assert "artifact" not in payload


def test_marketing_approval_pack_cli_prints_claim_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    returncode = approval.main(
        [
            "--workbench",
            str(workbench),
            "--operator-note",
            "Erstelle ein Freigabe-Paket fuer den besten Lead Asset.",
            "--require-runs",
            "--date",
            "2026-06-26",
        ]
    )

    assert returncode == 0
    output = capsys.readouterr().out
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=Draft approval pack prepared" in output


def test_marketing_approval_pack_json_exposes_claim_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert created["status"] == "PASS"

    returncode = approval.main(
        [
            "--workbench",
            str(workbench),
            "--operator-note",
            "Erstelle ein Freigabe-Paket fuer den besten Lead Asset.",
            "--require-runs",
            "--date",
            "2026-06-26",
            "--json",
        ]
    )

    assert returncode == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "explicit_operator_approval" in payload["claim_boundary"]["blocked_gates"]
