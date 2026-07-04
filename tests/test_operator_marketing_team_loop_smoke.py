import asyncio
from pathlib import Path

from scripts import operator_marketing_team_loop_smoke as loop_smoke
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


def test_marketing_team_loop_smoke_runs_discord_facing_agentic_loop(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = asyncio.run(loop_smoke.run_smoke(source_workbench=workbench))

    assert payload["status"] == "PASS"
    assert payload["delegate"]["calls"] == 3
    assert payload["delegate"]["simulated_codex_cli"] is True
    assert payload["delegate"]["scripts"] == [
        "operator_marketing_team_run.py",
        "operator_marketing_team_iteration.py",
        "operator_marketing_approval_pack.py",
    ]
    assert [step["id"] for step in payload["steps"]] == ["campaign", "iteration", "approval"]
    assert all(step["status"] == "PASS" for step in payload["steps"])
    assert all(step["orchestrator_validation"]["status"] == "PASS" for step in payload["steps"])
    assert all(step["delegate"]["simulated_codex_cli"] is True for step in payload["steps"])
    assert payload["causal_chain"]["status"] == "PASS"
    assert payload["causal_chain"]["campaign_run_path"].startswith("marketing/team-runs/")
    assert payload["causal_chain"]["iteration_path"].startswith("marketing/team-runs/")
    assert payload["causal_chain"]["approval_path"].startswith("marketing/approvals/")
    assert payload["causal_chain"]["selected_asset_in_campaign_manifest"] is True
    assert payload["secret_policy"]["auth_files_read"] is False
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["network_required"] is False
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Discord fallback routing and local draft loop passed with simulated Codex; no live agentic marketing team is proven."
    )
    assert "non_simulated_codex_gateway_smoke" in payload["claim_boundary"]["blocked_gates"]


def test_marketing_team_loop_smoke_cli_prints_claim_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)

    rc = loop_smoke.main(["--source-workbench", str(workbench)])

    output = capsys.readouterr().out
    assert rc == 0
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=Discord fallback routing and local draft loop passed with simulated Codex; no live agentic marketing team is proven." in output


def test_marketing_team_loop_smoke_fails_missing_source_workbench(tmp_path: Path) -> None:
    payload = asyncio.run(loop_smoke.run_smoke(source_workbench=tmp_path / "missing"))

    assert payload["status"] == "FAIL"
    assert "source workbench missing" in payload["reason"]
    assert payload["secret_policy"]["auth_files_read"] is False
