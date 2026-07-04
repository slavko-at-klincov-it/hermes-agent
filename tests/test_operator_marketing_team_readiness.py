import json
import re
from pathlib import Path

from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_team_iteration as team_iteration
from scripts import operator_marketing_team_readiness as readiness
from scripts import operator_marketing_team_run as team_run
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


def _build_readiness(tmp_path: Path, workbench: Path, *, client_ids: bool = False) -> dict:
    return readiness.build_readiness(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=client_ids),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
    )


def test_readiness_revises_complete_claim_when_only_scaffold_exists(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = _build_readiness(tmp_path, workbench)

    assert payload["status"] == "REVISE"
    assert payload["tiers"]["draft_scaffold"] == "PASS"
    assert payload["tiers"]["local_agentic_loop"] == "REVISE"
    assert payload["tiers"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert any(check["name"] == "local_agentic_loop.campaign_package" for check in payload["checks"])
    assert "unsafe_claim" in payload["claim_boundary"]


def test_builder_outputs_machine_checkable_agentic_provenance(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )

    assert created["status"] == "PASS"
    for artifact in created["artifacts"]:
        text = (workbench / artifact["relative_path"]).read_text(encoding="utf-8")
        assert "## Agentic Provenance" in text
        assert "generation_mode: deterministic_builder" in text
        assert "live_codex_worker: false" in text

    payload = _build_readiness(tmp_path, workbench)
    provenance = [check for check in payload["checks"] if check["name"] == "local_agentic_loop.provenance"]
    assert provenance and provenance[0]["status"] == "PASS"
    assert payload["tiers"]["local_agentic_loop"] == "REVISE"


def test_readiness_blocks_complete_claim_even_after_local_loop_artifacts(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert iteration["status"] == "PASS"
    assert approval["status"] == "PASS"

    payload = _build_readiness(tmp_path, workbench, client_ids=True)

    assert payload["status"] == "BLOCKED"
    assert payload["tiers"]["draft_scaffold"] == "PASS"
    assert payload["tiers"]["local_agentic_loop"] == "PASS"
    assert payload["tiers"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert any(check["name"] == "complete_team.live_discord_worker" for check in payload["checks"])
    assert any(check["name"] == "complete_team.connector_mutations" for check in payload["checks"])
    assert any("operator_marketing_live_acceptance_pack.py" in action for action in payload["next_actions"])
    assert any("operator_marketing_live_activation_runbook.py" in action for action in payload["next_actions"])
    assert any("operator_marketing_live_activation_runner.py" in action for action in payload["next_actions"])
    assert any("operator_marketing_live_handoff_pack.py" in action for action in payload["next_actions"])
    assert any("operator_marketing_live_input_doctor.py" in action for action in payload["next_actions"])
    assert any("operator_marketing_live_target_bootstrap.py" in action for action in payload["next_actions"])
    assert any("operator_marketing_live_evidence_bundle.py" in action for action in payload["next_actions"])
    assert any("operator_marketing_live_target_runner.py" in action for action in payload["next_actions"])
    assert any("operator_marketing_live_evidence_signature.py --create-keypair" in action for action in payload["next_actions"])
    assert any(action.startswith("Run runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py") for action in payload["next_actions"])
    assert any("--evidence-signing-key" in action and "--evidence-public-key" in action for action in payload["next_actions"])
    assert any("operator_marketing_live_evidence_bundle.py" in action and "--require-signature" in action for action in payload["next_actions"])
    assert any("Single-Gateway Discord smoke" in action for action in payload["next_actions"])
    assert not any("--require-loop" in action for action in payload["next_actions"])


def test_readiness_local_loop_pass_keeps_complete_team_claim_blocked(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert iteration["status"] == "PASS"
    assert approval["status"] == "PASS"

    payload = readiness.build_readiness(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        target="local-agentic-loop",
    )

    assert payload["status"] == "PASS"
    assert payload["tiers"]["local_agentic_loop"] == "PASS"
    assert payload["tiers"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["local_draft_loop_complete"] is True
    assert payload["claim_boundary"]["agentic_ai_method_proven"] is False
    assert payload["claim_boundary"]["hermes_agents_executed"] is False
    assert payload["claim_boundary"]["safe_claim"] == (
        "Local source-backed draft loop is ready for human review; no agentic AI method, live Hermes agents, or external action is proven."
    )
    assert "non_simulated_codex_gateway_smoke" in payload["claim_boundary"]["blocked_gates"]


def test_readiness_local_loop_pass_does_not_claim_agentic_ai_or_hermes_agents(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert iteration["status"] == "PASS"
    assert approval["status"] == "PASS"

    payload = readiness.build_readiness(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        target="local-agentic-loop",
    )

    assert payload["status"] == "PASS"
    assert payload["claim_boundary"]["local_draft_loop_complete"] is True
    assert payload["claim_boundary"]["agentic_ai_method_proven"] is False
    assert payload["claim_boundary"]["hermes_agents_executed"] is False
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["safe_claim"] == (
        "Local source-backed draft loop is ready for human review; no agentic AI method, live Hermes agents, or external action is proven."
    )


def test_readiness_cli_prints_safe_claim_for_local_loop_pass(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert iteration["status"] == "PASS"
    assert approval["status"] == "PASS"

    rc = readiness.main(
        [
            "--workbench",
            str(workbench),
            "--manifest",
            str(_write_manifest(tmp_path, client_ids=True)),
            "--profiles-root",
            str(_write_profiles(tmp_path)),
            "--runtime-config",
            str(_write_runtime_config(tmp_path, workbench)),
            "--target",
            "local-agentic-loop",
        ]
    )

    output = capsys.readouterr().out
    assert rc == 0
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=BLOCKED" in output
    assert "safe_claim=Local source-backed draft loop is ready for human review; no agentic AI method, live Hermes agents, or external action is proven." in output


def test_readiness_revises_local_loop_when_iteration_is_orphaned(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    (workbench / "marketing" / "team-runs" / "2026-06-26-orphan-iteration.md").write_text(
        _artifact_text("marketing-team-iteration", date="2026-06-26"),
        encoding="utf-8",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert approval["status"] == "PASS"

    payload = _build_readiness(tmp_path, workbench)

    assert payload["tiers"]["local_agentic_loop"] == "REVISE"
    assert any(
        check["name"] == "local_agentic_loop.feedback_iteration" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_readiness_revises_local_loop_when_approval_asset_is_orphaned(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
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
    (workbench / "marketing" / "approvals" / "2026-06-26-orphan-approval.md").write_text(
        _artifact_text("marketing-approval-pack", date="2026-06-26"),
        encoding="utf-8",
    )

    payload = _build_readiness(tmp_path, workbench)

    assert payload["tiers"]["local_agentic_loop"] == "REVISE"
    assert any(
        check["name"] == "local_agentic_loop.human_approval_bridge" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_readiness_revises_local_loop_when_approval_lacks_iteration_link(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert iteration["status"] == "PASS"
    assert approval["status"] == "PASS"
    approval_path = workbench / approval["artifact"]["relative_path"]
    text = approval_path.read_text(encoding="utf-8")
    text = text.replace(f"- Iteration: `{iteration['artifact']['relative_path']}`\n", "")
    approval_path.write_text(text, encoding="utf-8")

    payload = _build_readiness(tmp_path, workbench)

    assert payload["tiers"]["local_agentic_loop"] == "REVISE"
    assert any(
        check["name"] == "local_agentic_loop.causal_chain"
        and check["status"] == "REVISE"
        and "approval" in check["message"].lower()
        and "iteration" in check["message"].lower()
        for check in payload["checks"]
    )


def test_readiness_revises_local_loop_when_approval_links_wrong_iteration(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    older = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Older local AI consulting sprint",
        slug="older-local-ai-sprint",
        date="2026-06-25",
        sources=["https://example.com/older-local-ai"],
        require_sources=True,
    )
    newer = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Newer local AI consulting sprint",
        slug="newer-local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/newer-local-ai"],
        require_sources=True,
    )
    assert older["status"] == "PASS"
    assert newer["status"] == "PASS"
    older_iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the older source-backed campaign sprint.",
        source_run="marketing/team-runs/2026-06-25-older-local-ai-sprint-campaign-sprint.md",
        require_runs=True,
        write_artifact=True,
        date="2026-06-25",
    )
    newer_iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the newer source-backed campaign sprint.",
        source_run="marketing/team-runs/2026-06-26-newer-local-ai-sprint-campaign-sprint.md",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare newer human approval pack.",
        source_run="marketing/team-runs/2026-06-26-newer-local-ai-sprint-campaign-sprint.md",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert older_iteration["status"] == "PASS"
    assert newer_iteration["status"] == "PASS"
    assert approval["status"] == "PASS"
    approval_path = workbench / approval["artifact"]["relative_path"]
    text = approval_path.read_text(encoding="utf-8")
    text = text.replace(
        f"- Iteration: `{newer_iteration['artifact']['relative_path']}`",
        f"- Iteration: `{older_iteration['artifact']['relative_path']}`",
    )
    approval_path.write_text(text, encoding="utf-8")

    payload = _build_readiness(tmp_path, workbench)

    assert payload["tiers"]["local_agentic_loop"] == "REVISE"
    assert payload["data"]["team_status"]["approval_iteration_link_errors"]
    assert any(
        check["name"] == "local_agentic_loop.causal_chain" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_readiness_revises_local_loop_when_iteration_or_approval_predates_source_run(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-27",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert iteration["status"] == "PASS"
    assert approval["status"] == "PASS"

    payload = _build_readiness(tmp_path, workbench)

    assert payload["tiers"]["local_agentic_loop"] == "REVISE"
    assert payload["data"]["team_status"]["chronology_errors"]
    assert any(
        check["name"] == "local_agentic_loop.causal_chain" and check["status"] == "REVISE"
        for check in payload["checks"]
    )


def test_readiness_revises_local_loop_when_approval_pack_lacks_claim_boundary(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert iteration["status"] == "PASS"
    assert approval["status"] == "PASS"
    approval_path = workbench / approval["artifact"]["relative_path"]
    text = approval_path.read_text(encoding="utf-8")
    text = re.sub(r"\n## Claim Boundary\n\n.*?(?=\n## )", "\n", text, flags=re.S)
    approval_path.write_text(text, encoding="utf-8")

    payload = _build_readiness(tmp_path, workbench)

    assert payload["tiers"]["local_agentic_loop"] == "REVISE"
    assert any(
        check["name"] == "local_agentic_loop.human_approval_bridge"
        and check["status"] == "REVISE"
        and "claim boundary" in check["message"].lower()
        for check in payload["checks"]
    )


def test_readiness_revises_local_loop_when_team_status_has_invalid_approval_pack(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with current source evidence",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai"],
        require_sources=True,
    )
    assert created["status"] == "PASS"
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the source-backed campaign sprint.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    primary_approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare human approval pack.",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    invalid_approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare repurposing approval pack.",
        asset="repurposing",
        require_runs=True,
        write_artifact=True,
        date="2026-06-26",
    )
    assert iteration["status"] == "PASS"
    assert primary_approval["status"] == "PASS"
    assert invalid_approval["status"] == "PASS"

    invalid_path = workbench / invalid_approval["artifact"]["relative_path"]
    text = invalid_path.read_text(encoding="utf-8")
    text = text.replace(
        "- Run: `marketing/team-runs/2026-06-26-local-ai-sprint-campaign-sprint.md`",
        "- Run: `marketing/team-runs/missing-campaign-sprint.md`",
    )
    invalid_path.write_text(text, encoding="utf-8")

    payload = readiness.build_readiness(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        target="local-agentic-loop",
    )

    assert payload["status"] == "REVISE"
    assert payload["tiers"]["local_agentic_loop"] == "REVISE"
    assert "approval pack validation failed" in " ".join(payload["data"]["team_status"]["errors"])
    assert any(
        check["name"] == "local_agentic_loop.team_status" and check["status"] == "REVISE"
        for check in payload["checks"]
    )
