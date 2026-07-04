import asyncio
from pathlib import Path

from scripts import operator_marketing_team_live_codex_smoke as live_smoke


ROLE_BY_ARTIFACT_TYPE = {
    "marketing-strategy": "marketing-strategy",
    "audience-profile": "audience-research",
    "campaign-plan": "campaign-planner",
    "editorial-calendar": "campaign-planner",
    "brand-voice-guide": "copywriter",
    "social-draft-pack": "copywriter",
    "short-video-script-pack": "social-distribution",
    "repurposing-plan": "social-distribution",
    "distribution-plan": "social-distribution",
    "podcast-production-pack": "podcast-producer",
    "newsletter-issue": "newsletter-editor",
    "analytics-report": "growth-analytics",
    "experiment-plan": "growth-analytics",
    "customer-insight-brief": "customer-insights",
    "seo-content-brief": "seo-content",
    "ads-campaign-plan": "ads-planner",
    "email-lifecycle-plan": "email-lifecycle",
    "community-pr-plan": "community-pr",
    "revops-workflow-draft": "revops-automation",
    "marketing-handoff-log": "marketing-team",
    "campaign-sprint-pack": "marketing-team",
    "marketing-team-review": "marketing-reviewer",
    "marketing-team-iteration": "marketing-team",
    "marketing-approval-pack": "marketing-team",
    "ops-report": "marketing-team",
}


def _artifact(path: Path, artifact_type: str) -> dict:
    role_id = ROLE_BY_ARTIFACT_TYPE.get(artifact_type, "marketing-team")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        f"type: {artifact_type}\n"
        "date: 2026-06-26\n"
        "sources: []\n"
        "tags: []\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
        "# Artifact\n\n"
        "## Summary\n\n"
        "Test artifact.\n\n"
        "## Agentic Provenance\n\n"
        "- run_id: `live-smoke-test`\n"
        f"- role_id: `{role_id}`\n"
        f"- artifact_type: `{artifact_type}`\n"
        f"- output_artifact: `artifacts/{path.name}`\n"
        "- generation_mode: deterministic_builder\n"
        "- live_codex_worker: false\n",
        encoding="utf-8",
    )
    return {
        "path": str(path),
        "relative_path": f"artifacts/{path.name}",
        "file_name": path.name,
        "workdir": str(path.parents[1]),
        "size": path.stat().st_size,
    }


def _delegate_result(
    tmp_path: Path,
    *,
    simulated: bool,
    expected_marker_found: bool = True,
    artifact_types: set[str] | None = None,
) -> dict:
    artifacts = [
        _artifact(tmp_path / "artifacts" / f"{idx:02d}-{artifact_type}.md", artifact_type)
        for idx, artifact_type in enumerate(sorted(artifact_types or live_smoke.EXPECTED_ARTIFACT_TYPES), start=1)
    ]
    return {
        "tools": [
            {
                "name": "codex_delegate",
                "result": {
                    "codex_delegate": {
                        "expected_marker_found": expected_marker_found,
                        "simulated_codex_cli": simulated,
                    },
                    "operator_workbench_validation": {"status": "PASS"},
                    "artifacts": artifacts,
                },
            }
        ]
    }


def test_live_codex_smoke_blocks_by_default(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv(live_smoke.ENABLE_ENV, raising=False)

    payload = asyncio.run(live_smoke.run_smoke(source_workbench=tmp_path / "missing"))

    assert payload["status"] == "BLOCKED"
    assert "--enable-live" in payload["reason"]
    assert payload["secret_policy"]["auth_files_read"] is False
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["codex_auth_required"] is False
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert "non_simulated_codex_gateway_smoke" in payload["claim_boundary"]["blocked_gates"]


def test_live_codex_smoke_cli_prints_claim_boundary_by_default(monkeypatch, tmp_path: Path, capsys) -> None:
    monkeypatch.delenv(live_smoke.ENABLE_ENV, raising=False)

    rc = live_smoke.main(["--source-workbench", str(tmp_path / "missing")])

    output = capsys.readouterr().out
    assert rc == 2
    assert "status=BLOCKED" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=No safe live-Codex marketing-team claim yet." in output


def test_live_codex_smoke_blocks_missing_workbench_when_enabled(tmp_path: Path) -> None:
    payload = asyncio.run(
        live_smoke.run_smoke(
            source_workbench=tmp_path / "missing",
            enable_live=True,
        )
    )

    assert payload["status"] == "BLOCKED"
    assert "source workbench missing" in payload["reason"]
    assert payload["secret_policy"]["codex_auth_required"] is True
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"


def test_live_delegate_evaluation_rejects_simulated_codex_payload(tmp_path: Path) -> None:
    evaluation = live_smoke.evaluate_live_delegate_result(
        _delegate_result(tmp_path, simulated=True)
    )

    assert evaluation["status"] == "REVISE"
    assert evaluation["delegate"]["expected_marker_found"] is True
    assert evaluation["delegate"]["simulated_codex_cli"] is True
    assert any(
        check["name"] == "live_delegate.not_simulated" and check["status"] == "REVISE"
        for check in evaluation["checks"]
    )


def test_live_delegate_evaluation_accepts_non_simulated_full_artifact_set(tmp_path: Path) -> None:
    evaluation = live_smoke.evaluate_live_delegate_result(
        _delegate_result(tmp_path, simulated=False)
    )

    assert evaluation["status"] == "PASS"
    assert evaluation["delegate"]["expected_marker_found"] is True
    assert evaluation["delegate"]["simulated_codex_cli"] is False
    assert evaluation["orchestrator_validation"]["missing_types"] == []
    assert evaluation["orchestrator_validation"]["changed_artifacts"]
    first_identity = evaluation["orchestrator_validation"]["changed_artifacts"][0]
    assert "sha256" in first_identity
    assert "role_id" in first_identity
    assert "generation_mode" in first_identity
    assert evaluation["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert evaluation["claim_boundary"]["safe_claim"] == (
        "Live Codex delegate artifact smoke passed; no visible Discord team, connector preflight, signed final "
        "evidence, or external action is proven."
    )


def test_live_delegate_evaluation_requires_loop_artifacts_when_requested(tmp_path: Path) -> None:
    evaluation = live_smoke.evaluate_live_delegate_result(
        _delegate_result(tmp_path, simulated=False),
        require_loop=True,
    )

    assert evaluation["status"] == "REVISE"
    assert evaluation["orchestrator_validation"]["require_loop"] is True
    assert set(evaluation["orchestrator_validation"]["missing_types"]) == {
        "marketing-team-iteration",
        "marketing-approval-pack",
        "ops-report",
    }


def test_live_delegate_evaluation_accepts_non_simulated_full_loop_artifact_set(tmp_path: Path) -> None:
    evaluation = live_smoke.evaluate_live_delegate_result(
        _delegate_result(
            tmp_path,
            simulated=False,
            artifact_types=live_smoke.REQUIRED_LOOP_ARTIFACT_TYPES,
        ),
        require_loop=True,
    )

    assert evaluation["status"] == "PASS"
    assert evaluation["orchestrator_validation"]["require_loop"] is True
    assert evaluation["orchestrator_validation"]["missing_types"] == []
    assert {
        artifact["type"] for artifact in evaluation["orchestrator_validation"]["changed_artifacts"]
    }.issuperset(live_smoke.REQUIRED_LOOP_ARTIFACT_TYPES)
    assert evaluation["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"


def test_live_delegate_evaluation_extracts_missing_provenance_as_empty_identity(tmp_path: Path) -> None:
    artifact_path = tmp_path / "artifacts" / "seo.md"
    record = _artifact(artifact_path, "seo-content-brief")
    text = artifact_path.read_text(encoding="utf-8")
    artifact_path.write_text(text.split("## Agentic Provenance", 1)[0], encoding="utf-8")

    result = {
        "tools": [
            {
                "name": "codex_delegate",
                "result": {
                    "codex_delegate": {"expected_marker_found": True, "simulated_codex_cli": False},
                    "operator_workbench_validation": {"status": "PASS"},
                    "artifacts": [record],
                },
            }
        ]
    }
    evaluation = live_smoke.evaluate_live_delegate_result(result)

    assert evaluation["status"] == "REVISE"
    assert evaluation["orchestrator_validation"]["changed_artifacts"][0]["role_id"] == ""
