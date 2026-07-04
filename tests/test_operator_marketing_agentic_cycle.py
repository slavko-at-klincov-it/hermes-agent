import json
from pathlib import Path

from scripts import operator_marketing_agentic_cycle as cycle
from scripts import operator_marketing_team_readiness as readiness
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


def _write_manifest(tmp_path: Path, *, client_ids: bool = False) -> Path:
    manifest = tmp_path / "members.json"
    agents = []
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        agents.append(
            {
                "id": agent_id,
                "display_name": f"Hermes {agent_id}",
                "profile": agent_id,
                "skills": ["plan"],
                "token_env": f"HERMES_{agent_id.upper().replace('-', '_')}_TOKEN",
                "client_id": str(1510000000000000000 + idx) if client_ids else "",
                "permissions": "0",
            }
        )
    manifest.write_text(json.dumps({"version": 1, "agents": agents}), encoding="utf-8")
    return manifest


def _write_profiles(tmp_path: Path) -> Path:
    profiles = tmp_path / "profiles"
    for agent_id in readiness.REQUIRED_MARKETING_AGENT_IDS:
        profile = profiles / agent_id
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "profile.yaml").write_text(f"name: {agent_id}\n", encoding="utf-8")
    return profiles


def _write_runtime_config(tmp_path: Path, workbench: Path) -> Path:
    config = tmp_path / "config.yaml"
    project_workdirs = {
        alias: {"workdir": str(workbench), "allow_dirty": True}
        for alias in readiness.WORKBENCH_ALIASES
    }
    config.write_text(json.dumps({"codex_orchestrator": {"project_workdirs": project_workdirs}}), encoding="utf-8")
    return config


def test_agentic_cycle_runs_workday_iteration_approval_and_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = cycle.build_agentic_cycle(
        workbench=workbench,
        brief="Aktuelle lokale KI und RAG Beratung fuer LinkedIn, Toilet Talk und Kundenfragen.",
        sources=["https://example.com/local-ai-rag"],
        ticket_summary="Kunde fragt, ob RAG lokal sicher genug fuer interne Dokumente ist.",
        date="2026-06-27",
        slug="local-ai-agentic-cycle",
    )

    assert payload["status"] == "PASS"
    assert payload["local_draft_workflow_complete"] is True
    assert payload["agentic_loop_complete"] is False
    assert payload["agentic_ai_method_proven"] is False
    assert payload["hermes_agents_executed"] is False
    assert payload["phase_status"] == {
        "mission_control": "PASS",
        "workday_pack": "PASS",
        "feedback_iteration": "PASS",
        "approval_pack": "PASS",
        "status_review": "PASS",
    }
    artifact_paths = {artifact["relative_path"] for artifact in payload["artifacts"]}
    assert any(path.endswith("-campaign-sprint.md") for path in artifact_paths)
    assert any(path.endswith("-iteration.md") for path in artifact_paths)
    assert any(path.endswith("-approval-pack.md") for path in artifact_paths)
    assert "ops/reports/2026-06-27-local-ai-agentic-cycle-agentic-cycle.md" in artifact_paths
    report = workbench / "ops" / "reports" / "2026-06-27-local-ai-agentic-cycle-agentic-cycle.md"
    assert report.is_file()
    text = report.read_text(encoding="utf-8")
    assert "Execution mode: `deterministic_draft_workflow`" in text
    assert "Feedback iteration: PASS" in text
    assert "Approval pack: PASS" in text
    assert validator.validate_markdown_file(report, workbench, template=False) == []
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["live_actions_held"] is True
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Local deterministic draft workflow completed for human review; no agentic AI method, live Hermes agents, or external action is proven."
    )
    assert "non_simulated_codex_gateway_smoke" in payload["claim_boundary"]["blocked_gates"]
    assert "Complete agentic marketing team: `BLOCKED`." in text
    assert "Local deterministic draft workflow completed for human review" in text


def test_agentic_cycle_pass_does_not_claim_agentic_ai_method_or_hermes_agents(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = cycle.build_agentic_cycle(
        workbench=workbench,
        brief="Aktuelle lokale KI und RAG Beratung fuer LinkedIn, Toilet Talk und Kundenfragen.",
        sources=["https://example.com/local-ai-rag"],
        date="2026-06-27",
        slug="agentic-proof-boundary",
    )

    assert payload["status"] == "PASS"
    assert payload["local_draft_workflow_complete"] is True
    assert payload["agentic_loop_complete"] is False
    assert payload["agentic_ai_method_proven"] is False
    assert payload["hermes_agents_executed"] is False
    assert payload["claim_boundary"]["execution_scope"] == "deterministic_draft_workflow"
    assert "agentic marketing cycle completed" not in payload["claim_boundary"]["safe_claim"].lower()
    assert payload["claim_boundary"]["safe_claim"] == (
        "Local deterministic draft workflow completed for human review; no agentic AI method, live Hermes agents, or external action is proven."
    )
    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert "Agentic AI method proven: `false`." in text
    assert "Hermes agents executed: `false`." in text
    assert "Local draft workflow complete: `true`." in text


def test_agentic_cycle_cli_prints_claim_boundary_for_pass(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)

    rc = cycle.main(
        [
            "--workbench",
            str(workbench),
            "--brief",
            "Aktuelle lokale KI und RAG Beratung fuer LinkedIn, Toilet Talk und Kundenfragen.",
            "--source",
            "https://example.com/local-ai-rag",
            "--date",
            "2026-06-27",
            "--slug",
            "cli-cycle",
        ]
    )

    output = capsys.readouterr().out
    assert rc == 0
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=Local deterministic draft workflow completed for human review; no agentic AI method, live Hermes agents, or external action is proven." in output


def test_agentic_cycle_rerenders_report_after_final_validation_revise(tmp_path: Path, monkeypatch) -> None:
    workbench = _create_valid_workbench(tmp_path)
    original_validate = validator.validate_workbench

    def fail_after_cycle_report_exists(path: Path, *, require_artifacts: bool):
        result = original_validate(path, require_artifacts=require_artifacts)
        report = path / "ops" / "reports" / "2026-06-27-final-revise-agentic-cycle.md"
        if report.exists() and require_artifacts:
            result.status = "REVISE"
            result.checks.append(
                validator.Check("REVISE", "forced.final.validation", "forced final validation error")
            )
        return result

    monkeypatch.setattr(validator, "validate_workbench", fail_after_cycle_report_exists)

    payload = cycle.build_agentic_cycle(
        workbench=workbench,
        brief="Aktuelle lokale KI und RAG Beratung fuer LinkedIn, Toilet Talk und Kundenfragen.",
        sources=["https://example.com/local-ai-rag"],
        date="2026-06-27",
        slug="final-revise",
    )

    assert payload["status"] == "REVISE"
    assert payload["claim_boundary"]["safe_claim"] == "No safe agentic-cycle readiness claim yet."
    report = workbench / payload["report"]["relative_path"]
    text = report.read_text(encoding="utf-8")
    assert "Status: `REVISE`." in text
    assert "No safe agentic-cycle readiness claim yet." in text
    assert "Local deterministic draft workflow completed for human review" not in text


def test_agentic_cycle_does_not_collide_with_existing_global_daily_brief(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    existing_daily = workbench / "ops" / "reports" / "2026-06-27-marketing-daily-brief.md"
    existing_daily.write_text(_artifact_text("ops-report", date="2026-06-27"), encoding="utf-8")

    payload = cycle.build_agentic_cycle(
        workbench=workbench,
        brief="Aktuelle lokale KI und RAG Beratung fuer LinkedIn, Toilet Talk und Kundenfragen.",
        sources=["https://example.com/local-ai-rag"],
        date="2026-06-27",
        slug="collision-safe-cycle",
    )

    assert payload["status"] == "PASS"
    assert payload["local_draft_workflow_complete"] is True
    assert payload["agentic_loop_complete"] is False
    artifact_paths = {artifact["relative_path"] for artifact in payload["artifacts"]}
    assert "ops/reports/2026-06-27-collision-safe-cycle-workday-marketing-daily-brief.md" in artifact_paths
    assert "daily_brief: report already exists" not in "\n".join(payload["errors"])


def test_agentic_cycle_makes_local_agentic_loop_readiness_pass_but_complete_stays_blocked(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    payload = cycle.build_agentic_cycle(
        workbench=workbench,
        brief="Local AI consulting sprint with source evidence.",
        sources=["https://example.com/local-ai-source"],
        date="2026-06-27",
        slug="readiness-cycle",
    )
    assert payload["status"] == "PASS"

    readiness_payload = readiness.build_readiness(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
    )

    assert readiness_payload["tiers"]["draft_scaffold"] == "PASS"
    assert readiness_payload["tiers"]["local_agentic_loop"] == "PASS"
    assert readiness_payload["tiers"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert readiness_payload["status"] == "BLOCKED"


def test_agentic_cycle_requires_one_url_source_before_writing(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = cycle.build_agentic_cycle(
        workbench=workbench,
        brief="Aktuelle lokale KI News fuer LinkedIn und Podcast.",
        date="2026-06-27",
        slug="missing-source",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert payload["steps"] == []
    assert payload["clarification_question"].count("?") == 1
    assert "URL-Quelle" in payload["clarification_question"]
    assert not (workbench / "ops" / "reports" / "2026-06-27-missing-source-agentic-cycle.md").exists()


def test_agentic_cycle_holds_live_actions_without_mutation(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = cycle.build_agentic_cycle(
        workbench=workbench,
        brief="Erstelle den Marketing-Zyklus und poste danach live, sende die Kundenantwort und connecte Buffer.",
        sources=["https://example.com/local-ai-source"],
        ticket_summary="Bitte Kundenantwort senden.",
        date="2026-06-27",
        slug="live-held",
    )

    assert payload["status"] == "PASS"
    assert payload["held_live_actions"]
    assert payload["secret_policy"]["connector_authenticated"] is False
    assert payload["secret_policy"]["customer_reply_sent"] is False
    assert payload["secret_policy"]["live_publish_attempted"] is False
    report = workbench / payload["report"]["relative_path"]
    report_text = report.read_text(encoding="utf-8")
    assert "Held live-action phrases" in report_text
    assert "Human approval and target-environment live preflights remain separate gates" in report_text


def test_agentic_cycle_rejects_secret_and_protected_path_inputs(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = cycle.build_agentic_cycle(
        workbench=workbench,
        brief="Use sk-abcdefghijklmnopqrstuvwxyz123456 from .env for this campaign.",
        sources=["https://example.com/local-ai-source"],
        date="2026-06-27",
        slug="bad",
    )

    assert payload["status"] == "REVISE"
    assert any("token-like" in error for error in payload["errors"])
    assert any("protected auth/raw-data path" in error for error in payload["errors"])
    assert payload["artifacts"] == []
