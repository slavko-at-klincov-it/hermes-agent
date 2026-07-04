import re
from pathlib import Path

from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_team_run as team_run
from scripts import operator_workbench_validate as validator


def _artifact_text(artifact_type: str, *, date: str = "2026-06-26") -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    parts = []
    for section in sections:
        content = f"Test {section}."
        if artifact_type == "marketing-approval-pack" and section == "Claim Boundary":
            content = (
                "- complete_agentic_marketing_team=BLOCKED\n"
                "- safe_claim=Draft approval pack prepared for human review; no explicit operator approval or live action is granted.\n"
                "- explicit_operator_approval remains BLOCKED until a separate target-environment approval workflow is run by the operator."
            )
        parts.append(f"## {section}\n\n{content}")
    body = "\n".join(parts)
    return (
        "---\n"
        f"type: {artifact_type}\n"
        f"date: {date}\n"
        "sources: []\n"
        "tags: []\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
        "# Test\n\n"
        f"{body}\n"
    )


def _create_valid_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "HermesOperatorWorkbench"
    (workbench / "templates").mkdir(parents=True)
    for artifact_type, spec in validator.ARTIFACT_TYPES.items():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
        (workbench / "templates" / f"{artifact_type}.md").write_text(
            _artifact_text(artifact_type, date="YYYY-MM-DD"),
            encoding="utf-8",
        )
    return workbench


def _live_acceptance_pass_text(
    evidence_reference: str = "runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json",
) -> str:
    text = _artifact_text("ops-report").replace(
        "tags: []",
        "tags: [marketing-team, live-acceptance, ops-report]",
    )
    text = text.replace(
        "Test Summary.",
        "Complete marketing-team acceptance status: `PASS`. Complete agentic marketing team: `PASS`.",
    )
    text = text.replace(
        "Test Checks.",
        "\n".join(
            [
                "- `draft_scaffold`: `PASS` - operator_marketing_team_readiness.py tier",
                "- `local_agentic_loop`: `PASS` - campaign run, iteration, approval, provenance, and draft-only safety tier",
                "- `internal_specialist_route_preflight`: `PASS` - internal specialist aliases route through the single gateway",
                "- `single_gateway_discord_roundtrip`: `PASS` - signed evidence proved one real Hermes Gateway bot Discord -> Codex -> Workbench roundtrip",
                "- `no_live_mutation_approval`: `PASS` - V1 remains draft-only for live mutation",
            ]
        ),
    )
    text = text.replace(
        "Test Findings.",
        f"- Live evidence bundle: `{evidence_reference}`.\n- Payload errors: none.",
    )
    text += (
        "\n## Claim Boundary\n\n"
        "- complete_agentic_marketing_team=PASS\n"
        "- safe_claim=Single-Gateway-Bot V1 live proof passed with one gateway bot, internal specialist profiles, signed evidence, and no live mutation.\n"
        "- blocked_gates=[]\n"
        "- status_pass_meaning=status=PASS means technical Single-Gateway-Bot V1 final live acceptance passed; 15 visible sidecar bots are not required.\n\n"
        "## Operator Approval\n\n"
        "- technical_live_acceptance=PASS\n"
        "- explicit_operator_approval=not_required\n"
        "- operator_approval_id=\n"
        "- evidence_session_id=marketing-live-test-session\n"
        "- evidence_public_key_sha256=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\n"
        "- required_statement=Single-Gateway-Bot V1 technical acceptance is bound to the signed target evidence.\n"
        "- live_action_scope=No publish, schedule, send, export, connector auth, ads, CRM, support, customer-data, model-install, or model-exposure mutation is authorized by this approval.\n"
    )
    return text


def test_validator_passes_complete_template_contract(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    report = validator.validate_workbench(workbench)

    assert report.status == "PASS"
    assert validator.ARTIFACT_TYPES["repurposing-plan"]["folder"] == "content/repurposing"
    assert any(check.name == "workbench.templates" and check.status == "PASS" for check in report.checks)
    assert report.data["artifact_count"] == 0


def test_validator_accepts_valid_marketing_artifact(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "marketing" / "seo" / "rag-local-ai-brief.md"
    artifact.write_text(_artifact_text("seo-content-brief"), encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "PASS"
    assert report.data["artifact_count"] == 1
    assert report.data["artifact_errors"] == []


def test_validator_accepts_marketing_team_iteration_artifact(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "marketing" / "team-runs" / "iteration.md"
    artifact.write_text(_artifact_text("marketing-team-iteration"), encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "PASS"
    assert report.data["artifact_errors"] == []


def test_validator_requires_team_run_package_completeness(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "marketing" / "team-runs" / "incomplete.md"
    artifact.write_text(_artifact_text("marketing-team-run"), encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("team run missing phase terms" in error for error in report.data["artifact_errors"])
    assert any("Artifact Manifest must reference" in error for error in report.data["artifact_errors"])
    assert any("Artifact Manifest missing strategy artifact type marketing-strategy" in error for error in report.data["artifact_errors"])
    assert any("Approval Gates must name" in error for error in report.data["artifact_errors"])


def test_validator_accepts_complete_team_run_package(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert payload["status"] == "PASS"

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "PASS"
    assert report.data["artifact_errors"] == []


def test_validator_rejects_handoff_log_without_semantic_run_state(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert payload["status"] == "PASS"
    handoff = workbench / "marketing" / "team-runs" / "2026-06-26-local-ai-sprint-handoff-log.md"
    text = handoff.read_text(encoding="utf-8")
    text = text.replace(
        "| Phase | Owner | Status | Input Artifact | Output Artifact | Next Owner | Live Gate |",
        "| Phase | Owner | Status | Output |",
    )
    text = text.replace(
        "|---|---|---|---|---|---|---|",
        "|---|---|---|---|",
    )
    handoff.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("Run State missing columns" in error for error in report.data["artifact_errors"])


def test_validator_rejects_handoff_log_live_approval_status(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert payload["status"] == "PASS"
    handoff = workbench / "marketing" / "team-runs" / "2026-06-26-local-ai-sprint-handoff-log.md"
    text = handoff.read_text(encoding="utf-8").replace("draft_ready", "approved_for_live", 1)
    handoff.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("must not approve live actions" in error for error in report.data["artifact_errors"])


def test_validator_rejects_team_review_live_approval_verdict(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert payload["status"] == "PASS"
    review = workbench / "marketing" / "team-runs" / "2026-06-26-local-ai-sprint-team-review.md"
    text = review.read_text(encoding="utf-8")
    text = text.replace("status: draft", "status: approved")
    text = text.replace(
        "REVISE_BEFORE_LIVE: local draft package can be reviewed by the operator, but no external action is approved.",
        "APPROVED_FOR_LIVE: publish, schedule, export, and connector auth are approved.",
    )
    review.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("status must stay draft or review" in error for error in report.data["artifact_errors"])
    assert any("must not approve live actions" in error for error in report.data["artifact_errors"])


def test_validator_rejects_team_review_missing_safety_holds(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/local-ai-sprint"],
    )
    assert payload["status"] == "PASS"
    review = workbench / "marketing" / "team-runs" / "2026-06-26-local-ai-sprint-team-review.md"
    text = review.read_text(encoding="utf-8").replace(
        "- HOLD: publish, send, schedule, export, auth, connector, CRM, CMS, analytics mutation, ads, install, expose, and budget actions until explicit approval.",
        "- PASS_DRAFT: Review looks structurally complete.",
    )
    review.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("Safety Review must explicitly HOLD" in error for error in report.data["artifact_errors"])
    assert any("Safety Review missing live-action holds" in error for error in report.data["artifact_errors"])


def test_validator_rejects_team_run_manifest_missing_phase_artifacts(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    strategy = workbench / "marketing" / "strategy" / "strategy.md"
    audience = workbench / "marketing" / "audience" / "audience.md"
    strategy.write_text(_artifact_text("marketing-strategy"), encoding="utf-8")
    audience.write_text(_artifact_text("audience-profile"), encoding="utf-8")
    artifact = workbench / "marketing" / "team-runs" / "partial.md"
    text = _artifact_text("marketing-team-run")
    text = text.replace("Test Workflow Phases.", "Strategy -> audience -> campaign -> content -> distribution -> analytics.")
    text = text.replace("Test Artifact Manifest.", "- marketing/strategy/strategy.md\n- marketing/audience/audience.md")
    text = text.replace("Test Approval Gates.", "Hold all live publish/send/export steps for human approval.")
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("missing campaign artifact type campaign-plan" in error for error in report.data["artifact_errors"])
    assert any("missing distribution artifact type distribution-plan" in error for error in report.data["artifact_errors"])
    assert any("missing repurposing artifact type repurposing-plan" in error for error in report.data["artifact_errors"])
    assert any("missing handoff artifact type marketing-handoff-log" in error for error in report.data["artifact_errors"])
    assert any("missing review artifact type marketing-team-review" in error for error in report.data["artifact_errors"])


def test_validator_revises_artifact_in_wrong_folder(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "content" / "social" / "wrong-folder.md"
    artifact.write_text(_artifact_text("seo-content-brief"), encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("must live under marketing/seo" in error for error in report.data["artifact_errors"])


def test_validator_rejects_approval_pack_without_claim_boundary(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "marketing" / "approvals" / "approval.md"
    text = _artifact_text("marketing-approval-pack")
    text = re.sub(r"\n## Claim Boundary\n\n.*?(?=\n## )", "\n", text, flags=re.S)
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("missing sections: Claim Boundary" in error for error in report.data["artifact_errors"])


def test_validator_rejects_approval_pack_with_live_claim_boundary(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "marketing" / "approvals" / "approval.md"
    text = _artifact_text("marketing-approval-pack").replace(
        "- complete_agentic_marketing_team=BLOCKED",
        "- complete_agentic_marketing_team=PASS",
    )
    text = text.replace(
        "- explicit_operator_approval remains BLOCKED until a separate target-environment approval workflow is run by the operator.",
        "- explicit_operator_approval=PASS",
    )
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("Claim Boundary must keep complete_agentic_marketing_team=BLOCKED" in error for error in report.data["artifact_errors"])
    assert any("Claim Boundary must keep explicit_operator_approval BLOCKED" in error for error in report.data["artifact_errors"])


def test_validator_rejects_approval_pack_with_missing_source_or_asset_reference(tmp_path: Path) -> None:
    cases = {
        "missing-source-run": (
            "- Run: `marketing/team-runs/2026-06-26-local-ai-sprint-campaign-sprint.md`",
            "- Run: `marketing/team-runs/missing-campaign-sprint.md`",
            "Source Run references missing file",
        ),
        "missing-selected-asset": (
            "- Path: `content/shorts/2026-06-26-local-ai-sprint-short-video-scripts.md`",
            "- Path: `content/shorts/missing-short-video-scripts.md`",
            "Selected Asset references missing file",
        ),
    }
    for case_name, (needle, replacement, expected_error) in cases.items():
        workbench = _create_valid_workbench(tmp_path / case_name)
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
        artifact = workbench / approval["artifact"]["relative_path"]
        text = artifact.read_text(encoding="utf-8").replace(needle, replacement)
        artifact.write_text(text, encoding="utf-8")

        report = validator.validate_workbench(workbench, require_artifacts=True)

        assert report.status == "REVISE", case_name
        assert any(expected_error in error for error in report.data["artifact_errors"]), case_name


def test_validator_rejects_live_acceptance_report_without_auditable_operator_approval(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
    text = _artifact_text("ops-report").replace(
        "tags: []",
        "tags: [marketing-team, live-acceptance, ops-report]",
    )
    text = text.replace(
        "Test Summary.",
        "Complete marketing-team acceptance status: `PASS`. Complete agentic marketing team: `PASS`.",
    )
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("live acceptance report missing sections: Claim Boundary, Operator Approval" in error for error in report.data["artifact_errors"])


def test_validator_rejects_complete_team_pass_claim_outside_live_acceptance_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-status.md"
    text = _artifact_text("ops-report").replace(
        "Test Summary.",
        "Complete agentic marketing team: `PASS`.",
    )
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("complete-team PASS claims are only allowed in live-acceptance reports" in error for error in report.data["artifact_errors"])


def test_validator_rejects_complete_team_pass_claim_variants_outside_live_acceptance_report(tmp_path: Path) -> None:
    cases = {
        "summary-no-backticks": _artifact_text("ops-report").replace(
            "Test Summary.",
            "Complete agentic marketing team: PASS.",
        ),
        "frontmatter-key": _artifact_text("ops-report").replace(
            "customer_slug:\n---",
            "customer_slug:\ncomplete_agentic_marketing_team: PASS\n---",
        ),
        "claim-boundary-prefix": _artifact_text("ops-report").replace(
            "Test Findings.",
            "- claim_boundary.complete_agentic_marketing_team=PASS",
        ),
    }
    for case_name, text in cases.items():
        workbench = _create_valid_workbench(tmp_path / case_name)
        artifact = workbench / "ops" / "reports" / f"2026-06-26-{case_name}.md"
        artifact.write_text(text, encoding="utf-8")

        report = validator.validate_workbench(workbench, require_artifacts=True)

        assert report.status == "REVISE", case_name
        assert any(
            "complete-team PASS claims are only allowed in live-acceptance reports" in error
            for error in report.data["artifact_errors"]
        ), case_name


def test_validator_accepts_live_acceptance_report_with_auditable_operator_approval(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
    text = _live_acceptance_pass_text()
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "PASS"
    assert report.data["artifact_errors"] == []


def test_validator_rejects_live_acceptance_pass_report_without_evidence_session_binding(tmp_path: Path) -> None:
    cases = {
        "missing-session": _live_acceptance_pass_text().replace(
            "- evidence_session_id=marketing-live-test-session\n",
            "",
        ),
        "bad-session": _live_acceptance_pass_text().replace(
            "- evidence_session_id=marketing-live-test-session",
            "- evidence_session_id=short",
        ),
        "missing-fingerprint": _live_acceptance_pass_text().replace(
            "- evidence_public_key_sha256=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\n",
            "",
        ),
        "bad-fingerprint": _live_acceptance_pass_text().replace(
            "- evidence_public_key_sha256=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
            "- evidence_public_key_sha256=not-a-sha",
        ),
    }
    for case_name, text in cases.items():
        workbench = _create_valid_workbench(tmp_path / case_name)
        artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
        artifact.write_text(text, encoding="utf-8")

        report = validator.validate_workbench(workbench, require_artifacts=True)

        assert report.status == "REVISE", case_name
        assert any(
            "Operator Approval must bind PASS to evidence_session_id" in error
            or "Operator Approval must bind PASS to evidence_public_key_sha256" in error
            for error in report.data["artifact_errors"]
        ), case_name


def test_validator_rejects_live_acceptance_pass_report_without_required_statement(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
    text = _live_acceptance_pass_text().replace(
        "- required_statement=Single-Gateway-Bot V1 technical acceptance is bound to the signed target evidence.\n",
        "",
    )
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any(
        "Operator Approval must name required_statement" in error
        for error in report.data["artifact_errors"]
    )


def test_validator_rejects_live_acceptance_pass_report_with_unsafe_operator_approval_id(tmp_path: Path) -> None:
    cases = {
        "protected-path": _live_acceptance_pass_text().replace(
            "- operator_approval_id=",
            "- operator_approval_id=secrets/hermes/approval-token",
        ),
        "too-long": _live_acceptance_pass_text().replace(
            "- operator_approval_id=",
            f"- operator_approval_id={'x' * 81}",
        ),
    }
    for case_name, text in cases.items():
        workbench = _create_valid_workbench(tmp_path / case_name)
        artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
        artifact.write_text(text, encoding="utf-8")

        report = validator.validate_workbench(workbench, require_artifacts=True)

        assert report.status == "REVISE", case_name
        assert any(
            "Operator Approval operator_approval_id must be a safe non-secret identifier" in error
            for error in report.data["artifact_errors"]
        ), case_name


def test_validator_rejects_live_acceptance_tag_on_noncanonical_report_path(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-status.md"
    artifact.write_text(_live_acceptance_pass_text(), encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any(
        "live acceptance reports require both a canonical marketing-live-acceptance path and exact live-acceptance tag"
        in error
        for error in report.data["artifact_errors"]
    )


def test_validator_rejects_live_acceptance_filename_without_tag(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
    text = _live_acceptance_pass_text().replace(
        "tags: [marketing-team, live-acceptance, ops-report]",
        "tags: [marketing-team, ops-report]",
    )
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any(
        "live acceptance reports require both a canonical marketing-live-acceptance path and exact live-acceptance tag"
        in error
        for error in report.data["artifact_errors"]
    )


def test_validator_rejects_spoofed_live_acceptance_filename(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-status-marketing-live-acceptance-pass.md"
    artifact.write_text(_live_acceptance_pass_text(), encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any(
        "live acceptance reports require canonical ops/reports/YYYY-MM-DD-marketing-live-acceptance-{pass|blocked|revise}.md path"
        in error
        for error in report.data["artifact_errors"]
    )


def test_validator_rejects_live_acceptance_tag_substring_spoof(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
    text = _live_acceptance_pass_text().replace(
        "tags: [marketing-team, live-acceptance, ops-report]",
        "tags: [marketing-team, not-live-acceptance, ops-report]",
    )
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any(
        "live acceptance reports require both a canonical marketing-live-acceptance path and exact live-acceptance tag"
        in error
        for error in report.data["artifact_errors"]
    )


def test_validator_rejects_approved_live_acceptance_markdown_status(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
    text = _live_acceptance_pass_text().replace("status: draft", "status: approved")
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any(
        "live acceptance report frontmatter status must remain draft" in error
        for error in report.data["artifact_errors"]
    )


def test_validator_rejects_blocked_live_acceptance_filename_with_complete_pass(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-blocked.md"
    artifact.write_text(_live_acceptance_pass_text(), encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any(
        "live acceptance blocked/revise report must not claim complete_agentic_marketing_team=PASS" in error
        for error in report.data["artifact_errors"]
    )


def test_validator_rejects_live_acceptance_pass_report_with_unsafe_evidence_reference(tmp_path: Path) -> None:
    unsafe_references = [
        "/Users/slavko/runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json",
        "runtime/state/hermes-marketing-live-evidence/../marketing-live-evidence-bundle.json",
        "secrets/hermes/marketing-live-evidence-ed25519-signing-key.pem",
        "runtime/state/hermes-marketing-live-evidence/auth.json",
        "runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.md",
        "ops/reports/marketing-live-acceptance.md",
    ]
    for idx, evidence_reference in enumerate(unsafe_references):
        workbench = _create_valid_workbench(tmp_path / f"case-{idx}")
        artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
        artifact.write_text(_live_acceptance_pass_text(evidence_reference), encoding="utf-8")

        report = validator.validate_workbench(workbench, require_artifacts=True)

        assert report.status == "REVISE", evidence_reference
        assert any(
            "live evidence bundle reference must be a safe relative JSON path" in error
            or "live evidence bundle reference must not reference protected path" in error
            for error in report.data["artifact_errors"]
        ), evidence_reference


def test_validator_rejects_live_acceptance_pass_report_without_evidence_gates(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
    text = _artifact_text("ops-report").replace(
        "tags: []",
        "tags: [marketing-team, live-acceptance, ops-report]",
    )
    text = text.replace(
        "Test Summary.",
        "Complete marketing-team acceptance status: `PASS`. Complete agentic marketing team: `PASS`.",
    )
    text += (
        "\n## Claim Boundary\n\n"
        "- complete_agentic_marketing_team=PASS\n"
        "- safe_claim=Single-Gateway-Bot V1 live proof passed with signed target evidence review.\n"
        "- blocked_gates=[]\n\n"
        "## Operator Approval\n\n"
        "- technical_live_acceptance=PASS\n"
        "- explicit_operator_approval=not_required\n"
        "- operator_approval_id=slavko\n"
        "- required_statement=Single-Gateway-Bot V1 technical acceptance is bound to the signed target evidence.\n"
        "- live_action_scope=No publish, schedule, send, export, connector auth, ads, CRM, support, customer-data, model-install, or model-exposure mutation is authorized by this approval.\n"
    )
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("live acceptance PASS report must reference a live evidence bundle" in error for error in report.data["artifact_errors"])
    assert any("live acceptance PASS report must include PASS hard gate single_gateway_discord_roundtrip" in error for error in report.data["artifact_errors"])


def test_validator_rejects_live_acceptance_report_without_single_gateway_gate(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
    text = _artifact_text("ops-report").replace(
        "tags: []",
        "tags: [marketing-team, live-acceptance, ops-report]",
    )
    text += (
        "\n## Claim Boundary\n\n"
        "- complete_agentic_marketing_team=PASS\n"
        "- safe_claim=Single-Gateway-Bot V1 live proof passed with signed target evidence review.\n"
        "- blocked_gates=[]\n\n"
        "## Operator Approval\n\n"
        "- technical_live_acceptance=PASS\n"
        "- explicit_operator_approval=not_required\n"
        "- operator_approval_id=slavko\n"
        "- evidence_session_id=marketing-live-test-session\n"
        "- evidence_public_key_sha256=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\n"
        "- required_statement=Single-Gateway-Bot V1 technical acceptance is bound to the signed target evidence.\n"
        "- live_action_scope=No publish, schedule, send, export, connector auth, ads, CRM, support, customer-data, model-install, or model-exposure mutation is authorized by this approval.\n"
    )
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("live acceptance PASS report must include PASS hard gate single_gateway_discord_roundtrip" in error for error in report.data["artifact_errors"])


def test_validator_rejects_live_acceptance_report_that_approves_mutation_scope(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    artifact = workbench / "ops" / "reports" / "2026-06-26-marketing-live-acceptance-pass.md"
    text = _artifact_text("ops-report").replace(
        "tags: []",
        "tags: [marketing-team, live-acceptance, ops-report]",
    )
    text += (
        "\n## Claim Boundary\n\n"
        "- complete_agentic_marketing_team=PASS\n"
        "- safe_claim=Single-Gateway-Bot V1 live proof passed with signed target evidence review.\n"
        "- blocked_gates=[]\n\n"
        "## Operator Approval\n\n"
        "- technical_live_acceptance=PASS\n"
        "- explicit_operator_approval=not_required\n"
        "- operator_approval_id=slavko\n"
        "- required_statement=Single-Gateway-Bot V1 technical acceptance is bound to the signed target evidence.\n"
        "- live_action_scope=Publish, schedule, send, export, connector auth, ads, CRM, support, customer-data, model-install, and model-exposure actions are approved.\n"
    )
    artifact.write_text(text, encoding="utf-8")

    report = validator.validate_workbench(workbench, require_artifacts=True)

    assert report.status == "REVISE"
    assert any("Operator Approval live_action_scope must not approve live mutation" in error for error in report.data["artifact_errors"])


def test_validator_revises_protected_paths_without_reading_them(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    protected = workbench / ".env"
    protected.write_text("SHOULD_NOT_BE_READ=1\n", encoding="utf-8")

    report = validator.validate_workbench(workbench)

    assert report.status == "REVISE"
    assert ".env" in report.data["protected_paths"]
    assert report.as_dict()["secret_policy"]["env_files_read"] is False
