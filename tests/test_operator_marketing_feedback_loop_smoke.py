import asyncio
from pathlib import Path

from scripts import operator_marketing_feedback_loop_smoke as feedback_smoke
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


def test_feedback_loop_smoke_feeds_redacted_metrics_into_iteration(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = asyncio.run(feedback_smoke.run_smoke(source_workbench=workbench))

    assert payload["status"] == "PASS"
    assert payload["campaign"]["status"] == "PASS"
    assert payload["campaign"]["campaign_run_path"].startswith("marketing/team-runs/")
    assert payload["connector_readiness"]["status"] == "BLOCKED"
    assert payload["connector_readiness"]["local_feedback_contract_status"] == "PASS"
    assert payload["connector_readiness"]["live_auth_check"] == "PASS"
    assert payload["connector_readiness"]["live_mutation_check"] == "PASS"
    assert payload["iteration"]["status"] == "PASS"
    assert payload["iteration"]["performance_feedback"]["status"] == "PASS"
    assert payload["iteration"]["selected_run_path"] == payload["campaign"]["campaign_run_path"]
    assert payload["iteration"]["performance_signal_count"] > 0
    assert "growth-analytics" in payload["iteration"]["top_agents"] or "social-distribution" in payload["iteration"]["top_agents"]
    assert payload["validator"]["status"] == "PASS"
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["connector_http_attempted"] is False
    assert payload["secret_policy"]["live_mutation_attempted"] is False
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Feedback-loop local smoke passed with redacted metrics and Workbench artifacts; no autonomous live "
        "marketing team, connector auth, or external action is proven."
    )
    assert "read_only_connector_live_preflight" in payload["claim_boundary"]["blocked_gates"]
    assert "non_simulated_codex_gateway_smoke" in payload["claim_boundary"]["blocked_gates"]


def test_feedback_loop_smoke_cli_prints_claim_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)

    rc = feedback_smoke.main(["--source-workbench", str(workbench)])

    output = capsys.readouterr().out
    assert rc == 0
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert (
        "safe_claim=Feedback-loop local smoke passed with redacted metrics and Workbench artifacts; no autonomous "
        "live marketing team, connector auth, or external action is proven."
    ) in output


def test_feedback_loop_smoke_fails_missing_workbench(tmp_path: Path) -> None:
    payload = asyncio.run(feedback_smoke.run_smoke(source_workbench=tmp_path / "missing"))

    assert payload["status"] == "FAIL"
    assert "source workbench missing" in payload["reason"]
    assert payload["secret_policy"]["auth_files_read"] is False
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
