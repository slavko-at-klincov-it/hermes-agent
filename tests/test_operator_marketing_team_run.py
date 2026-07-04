from pathlib import Path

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


def test_marketing_team_run_builder_creates_valid_campaign_sprint_package(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Lokale KI Beratung fuer kleine Unternehmen als 7-Tage Content Sprint",
        slug="local-ai-sprint",
        date="2026-06-26",
        sources=["https://example.com/source"],
    )

    assert payload["status"] == "PASS"
    assert len(payload["artifacts"]) == len(team_run.SUPPORTING_ARTIFACTS) + 1
    relative_paths = {artifact["relative_path"] for artifact in payload["artifacts"]}
    assert "marketing/team-runs/2026-06-26-local-ai-sprint-campaign-sprint.md" in relative_paths
    assert "marketing/team-runs/2026-06-26-local-ai-sprint-handoff-log.md" in relative_paths
    assert "marketing/team-runs/2026-06-26-local-ai-sprint-team-review.md" in relative_paths
    assert "marketing/calendar/2026-06-26-local-ai-sprint-editorial-calendar.md" in relative_paths
    assert "marketing/voice/2026-06-26-local-ai-sprint-brand-voice.md" in relative_paths
    assert "marketing/distribution/2026-06-26-local-ai-sprint-distribution.md" in relative_paths
    assert "content/shorts/2026-06-26-local-ai-sprint-short-video-scripts.md" in relative_paths
    assert "content/repurposing/2026-06-26-local-ai-sprint-repurposing-plan.md" in relative_paths
    assert "content/podcast/2026-06-26-local-ai-sprint-podcast-pack.md" in relative_paths
    assert "content/newsletter/2026-06-26-local-ai-sprint-newsletter.md" in relative_paths
    assert "marketing/customer-insights/2026-06-26-local-ai-sprint-customer-insights.md" in relative_paths
    assert "marketing/seo/2026-06-26-local-ai-sprint-seo-brief.md" in relative_paths
    assert "marketing/ads/2026-06-26-local-ai-sprint-ads-plan.md" in relative_paths
    assert "marketing/email/2026-06-26-local-ai-sprint-email-lifecycle.md" in relative_paths
    assert "marketing/experiments/2026-06-26-local-ai-sprint-experiment-plan.md" in relative_paths
    assert "marketing/community-pr/2026-06-26-local-ai-sprint-community-pr.md" in relative_paths
    assert "marketing/revops/2026-06-26-local-ai-sprint-revops-workflow.md" in relative_paths
    main = workbench / "marketing" / "team-runs" / "2026-06-26-local-ai-sprint-campaign-sprint.md"
    text = main.read_text(encoding="utf-8")
    assert "strategy, audience, campaign, editorial calendar, brand voice, social content" in text
    assert "short-video scripts" in text
    assert "repurposing plan" in text
    assert "customer insights, SEO, ads, email lifecycle, community/PR, RevOps" in text
    assert "experiment planning" in text
    assert "marketing/distribution/2026-06-26-local-ai-sprint-distribution.md" in text
    assert "Human approval hold" in text
    social = (workbench / "content" / "social" / "2026-06-26-local-ai-sprint-social-drafts.md").read_text(encoding="utf-8")
    assert "LinkedIn Draft 1" in social
    assert "TikTok / Shorts Concepts" in social
    assert 'DM me "LOCAL"' in social
    shorts = (workbench / "content" / "shorts" / "2026-06-26-local-ai-sprint-short-video-scripts.md").read_text(encoding="utf-8")
    assert "Daily Short Scripts" in shorts
    assert "Toilet Talk Cutdown" in shorts
    assert "No upload, publish, schedule, boost, or platform connector auth" in shorts
    repurposing = (workbench / "content" / "repurposing" / "2026-06-26-local-ai-sprint-repurposing-plan.md").read_text(encoding="utf-8")
    assert "Cross-channel repurposing plan" in repurposing
    assert "Asset Matrix" in repurposing
    assert "No publish, schedule, export, connector auth, or asset upload" in repurposing
    distribution = (workbench / "marketing" / "distribution" / "2026-06-26-local-ai-sprint-distribution.md").read_text(encoding="utf-8")
    assert "No scheduling or publishing is performed" in distribution
    calendar = (workbench / "marketing" / "calendar" / "2026-06-26-local-ai-sprint-editorial-calendar.md").read_text(encoding="utf-8")
    assert "Draft editorial calendar" in calendar
    voice = (workbench / "marketing" / "voice" / "2026-06-26-local-ai-sprint-brand-voice.md").read_text(encoding="utf-8")
    assert "pragmatic solo IT operator" in voice
    analytics = (workbench / "marketing" / "analytics" / "2026-06-26-local-ai-sprint-measurement.md").read_text(encoding="utf-8")
    assert "Practical architecture posts will outperform generic AI news" in analytics
    experiment = (workbench / "marketing" / "experiments" / "2026-06-26-local-ai-sprint-experiment-plan.md").read_text(encoding="utf-8")
    assert "Draft experiment plan" in experiment
    podcast = (workbench / "content" / "podcast" / "2026-06-26-local-ai-sprint-podcast-pack.md").read_text(encoding="utf-8")
    assert "Podcast / Toilet Talk production pack" in podcast
    newsletter = (workbench / "content" / "newsletter" / "2026-06-26-local-ai-sprint-newsletter.md").read_text(encoding="utf-8")
    assert "Newsletter issue draft" in newsletter
    revops = (workbench / "marketing" / "revops" / "2026-06-26-local-ai-sprint-revops-workflow.md").read_text(encoding="utf-8")
    assert "No CRM activation" in revops or "No CRM" in revops
    handoff = (workbench / "marketing" / "team-runs" / "2026-06-26-local-ai-sprint-handoff-log.md").read_text(encoding="utf-8")
    assert "Phase Handoffs" in handoff
    assert "| Phase | Owner | Status | Input Artifact | Output Artifact | Next Owner | Live Gate |" in handoff
    assert "marketing/strategy/2026-06-26-local-ai-sprint-strategy.md" in handoff
    assert "marketing/team-runs/2026-06-26-local-ai-sprint-team-review.md" in handoff
    assert "hold_live_actions" in handoff
    assert "draft_ready" in handoff
    assert "podcast-producer" in handoff
    assert "content/shorts/2026-06-26-local-ai-sprint-short-video-scripts.md" in handoff
    assert "content/repurposing/2026-06-26-local-ai-sprint-repurposing-plan.md" in handoff
    assert "revops-automation" in handoff
    review = (workbench / "marketing" / "team-runs" / "2026-06-26-local-ai-sprint-team-review.md").read_text(encoding="utf-8")
    assert "PASS_DRAFT" in review
    assert "REVISE_BEFORE_LIVE" in review
    assert "HOLD: publish, send, schedule, export, auth, connector, CRM, CMS, analytics mutation, ads, install, expose, and budget" in review
    assert payload["validator"]["status"] == "PASS"
    assert payload["secret_policy"]["token_printed"] is False


def test_marketing_team_run_builder_rejects_token_like_brief(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Use sk-abcdefghijklmnopqrstuvwxyz123456 in the campaign",
        slug="bad",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "token-like" in payload["errors"][0]


def test_marketing_team_run_builder_does_not_overwrite_without_flag(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    kwargs = {
        "workbench": workbench,
        "brief": "Local AI managed service launch",
        "slug": "service-launch",
        "date": "2026-06-26",
        "sources": ["https://example.com/service-launch"],
    }

    first = team_run.build_marketing_team_run(**kwargs)
    second = team_run.build_marketing_team_run(**kwargs)

    assert first["status"] == "PASS"
    assert second["status"] == "REVISE"
    assert "artifact already exists" in second["errors"][0]


def test_marketing_team_run_builder_preflights_workbench_before_writing(tmp_path: Path) -> None:
    workbench = tmp_path / "missing-contract"

    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI managed service launch",
        slug="service-launch",
        date="2026-06-26",
        sources=["https://example.com/service-launch"],
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert payload["errors"][0] == "workbench preflight failed"
    assert any("workbench.path" in error for error in payload["errors"])
    assert not workbench.exists()


def test_marketing_team_run_builder_can_repair_when_existing_artifacts_are_invalid(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    stale = workbench / "marketing" / "team-runs" / "stale.md"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text(_artifact_text("campaign-sprint-pack"), encoding="utf-8")

    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI managed service launch",
        slug="service-launch",
        date="2026-06-26",
        sources=["https://example.com/service-launch"],
    )

    assert payload["artifacts"]
    assert any(
        artifact["relative_path"] == "content/repurposing/2026-06-26-service-launch-repurposing-plan.md"
        for artifact in payload["artifacts"]
    )
    assert (workbench / "content" / "repurposing" / "2026-06-26-service-launch-repurposing-plan.md").is_file()
    assert payload["status"] == "REVISE"
    assert payload["validator"]["status"] == "REVISE"
    assert any("stale.md" in error for error in payload["validator"]["data"]["artifact_errors"])


def test_marketing_team_run_builder_requires_sources_for_source_sensitive_campaign(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Aktuelle vLLM und Ollama Updates als Campaign Sprint fuer LinkedIn",
        slug="latest-local-ai",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert payload["source_required"] is True
    assert "at least one URL source" in payload["errors"][0]
    assert not (workbench / "marketing" / "team-runs" / "2026-06-26-latest-local-ai-campaign-sprint.md").exists()


def test_marketing_team_run_builder_requires_sources_when_flagged(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Campaign Sprint fuer ein Beratungsangebot",
        slug="consulting-offer",
        date="2026-06-26",
        require_sources=True,
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert payload["source_required"] is True
    assert payload["external_source_count"] == 0
