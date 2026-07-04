import asyncio
from pathlib import Path

from scripts import operator_marketing_team_smoke as smoke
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


def _create_source_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "source-workbench"
    for artifact_type, spec in validator.ARTIFACT_TYPES.items():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
        template = workbench / "templates" / f"{artifact_type}.md"
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(_artifact_text(artifact_type), encoding="utf-8")
    (workbench / "README.md").write_text("# Source Workbench\n", encoding="utf-8")
    return workbench


def test_operator_marketing_team_smoke_runs_router_builder_and_validator(tmp_path: Path) -> None:
    source_workbench = _create_source_workbench(tmp_path)

    payload = asyncio.run(
        smoke.run_smoke(
            source_workbench=source_workbench,
            brief="Agentic local AI campaign sprint",
        )
    )

    assert payload["status"] == "PASS"
    assert payload["decision"]["route"] == "delegate_codex"
    assert payload["decision"]["task_has_builder"] is True
    assert payload["builder"]["artifact_count"] == len(smoke.EXPECTED_ARTIFACT_TYPES)
    assert payload["builder"]["missing_types"] == []
    assert payload["orchestrator_validation"]["changed_record_count"] == len(smoke.EXPECTED_ARTIFACT_TYPES)
    assert set(payload["orchestrator_validation"]["changed_types"]) == smoke.EXPECTED_ARTIFACT_TYPES
    assert "campaign-sprint-pack" in payload["orchestrator_validation"]["changed_types"]
    assert "podcast-production-pack" in payload["orchestrator_validation"]["changed_types"]
    assert "revops-workflow-draft" in payload["orchestrator_validation"]["changed_types"]
    assert payload["orchestrator_validation"]["status"] == "PASS"
    assert payload["delegate"]["simulated_codex_cli"] is True
    assert payload["secret_policy"]["discord_token_required"] is False
    assert payload["secret_policy"]["codex_auth_required"] is False
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "One-shot local campaign scaffold smoke passed; no feedback loop, approval loop, live agents, or external action is proven."
    )
    assert "local_agentic_loop" in payload["claim_boundary"]["blocked_gates"]
    assert "non_simulated_codex_gateway_smoke" in payload["claim_boundary"]["blocked_gates"]


def test_operator_marketing_team_smoke_cli_prints_claim_boundary(tmp_path: Path, capsys) -> None:
    source_workbench = _create_source_workbench(tmp_path)

    rc = smoke.main(["--source-workbench", str(source_workbench)])

    output = capsys.readouterr().out
    assert rc == 0
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert (
        "safe_claim=One-shot local campaign scaffold smoke passed; no feedback loop, approval loop, live agents, "
        "or external action is proven."
    ) in output


def test_operator_marketing_team_smoke_fails_closed_for_missing_workbench(tmp_path: Path) -> None:
    payload = asyncio.run(
        smoke.run_smoke(
            source_workbench=tmp_path / "missing-workbench",
            brief="Agentic local AI campaign sprint",
        )
    )

    assert payload["status"] == "FAIL"
    assert "source workbench missing" in payload["reason"]
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
