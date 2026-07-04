"""Tests for the Discord Codex Orchestrator cleanstart surface."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import subprocess
import sys
from pathlib import Path


PROJECT_HOME = Path(__file__).resolve().parents[1]
HERMES_AGENT_ROOT = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
ORCHESTRATOR = PROJECT_HOME / "overlays" / "hermes-agent" / "gateway" / "codex_orchestrator.py"

sys.path.insert(0, str(HERMES_AGENT_ROOT))
sys.path.insert(0, str(PROJECT_HOME))

from gateway.config import Platform  # noqa: E402
from gateway.session import SessionSource  # noqa: E402
from scripts import operator_marketing_approval_pack as approval_pack  # noqa: E402
from scripts import operator_marketing_team_run as team_run  # noqa: E402
from scripts import operator_workbench_validate as workbench_validator  # noqa: E402


def _load_orchestrator():
    spec = importlib.util.spec_from_file_location("codex_orchestrator_under_test", ORCHESTRATOR)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _source() -> SessionSource:
    return SessionSource(
        platform=Platform.DISCORD,
        chat_id="1519265058272575649",
        chat_type="channel",
        user_id="user-1",
        user_name="tester",
        guild_id="123456789012345678",
    )


def _workbench_markdown(
    artifact_type: str,
    *,
    date: str,
    section_overrides: dict[str, str] | None = None,
) -> str:
    spec = workbench_validator.ARTIFACT_TYPES[artifact_type]
    overrides = section_overrides or {}
    if artifact_type == "marketing-approval-pack" and "Claim Boundary" not in overrides:
        overrides = {
            **overrides,
            "Claim Boundary": (
                "- complete_agentic_marketing_team=BLOCKED\n"
                "- safe_claim=Draft approval pack prepared for human review; no explicit operator approval or live action is granted.\n"
                "- explicit_operator_approval remains BLOCKED until a separate target-environment approval workflow is run by the operator."
            ),
            "Live Action Hold": "No publish, schedule, send, export, auth, connector, CRM, ads, or customer action is approved. Hold until explicit operator approval.",
        }
    sections = "\n\n".join(
        f"## {section}\n{overrides.get(section, 'Template contract text.')}"
        for section in spec["sections"]
    )
    return "\n".join(
        [
            "---",
            f"type: {artifact_type}",
            f"date: {date}",
            "sources: []",
            "tags: []",
            "status: draft",
            "---",
            "",
            sections,
            "",
        ]
    )


def _write_valid_workbench_contract(workbench: Path) -> None:
    for spec in workbench_validator.ARTIFACT_TYPES.values():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
    templates = workbench / "templates"
    templates.mkdir(parents=True, exist_ok=True)
    for artifact_type in workbench_validator.ARTIFACT_TYPES:
        (templates / f"{artifact_type}.md").write_text(
            _workbench_markdown(artifact_type, date="YYYY-MM-DD"),
            encoding="utf-8",
        )


def _write_valid_team_run(path: Path) -> None:
    workbench = path.parents[2]
    manifest_paths = [
        ("marketing/strategy/local-ai-sprint-strategy.md", "marketing-strategy"),
        ("marketing/audience/local-ai-sprint-audience.md", "audience-profile"),
        ("marketing/campaigns/local-ai-sprint-campaign.md", "campaign-plan"),
        ("marketing/calendar/local-ai-sprint-editorial-calendar.md", "editorial-calendar"),
        ("marketing/voice/local-ai-sprint-brand-voice.md", "brand-voice-guide"),
        ("content/social/local-ai-sprint-social.md", "social-draft-pack"),
        ("content/shorts/local-ai-sprint-shorts.md", "short-video-script-pack"),
        ("content/repurposing/local-ai-sprint-repurposing.md", "repurposing-plan"),
        ("marketing/distribution/local-ai-sprint-distribution.md", "distribution-plan"),
        ("content/podcast/local-ai-sprint-podcast.md", "podcast-production-pack"),
        ("content/newsletter/local-ai-sprint-newsletter.md", "newsletter-issue"),
        ("marketing/analytics/local-ai-sprint-analytics.md", "analytics-report"),
        ("marketing/experiments/local-ai-sprint-experiment.md", "experiment-plan"),
        ("marketing/customer-insights/local-ai-sprint-customer-insights.md", "customer-insight-brief"),
        ("marketing/seo/local-ai-sprint-seo.md", "seo-content-brief"),
        ("marketing/ads/local-ai-sprint-ads.md", "ads-campaign-plan"),
        ("marketing/email/local-ai-sprint-email.md", "email-lifecycle-plan"),
        ("marketing/community-pr/local-ai-sprint-community-pr.md", "community-pr-plan"),
        ("marketing/revops/local-ai-sprint-revops.md", "revops-workflow-draft"),
        ("marketing/team-runs/local-ai-sprint-handoff-log.md", "marketing-handoff-log"),
        ("marketing/team-runs/local-ai-sprint-team-review.md", "marketing-team-review"),
    ]
    handoff_rows = [
        "| Phase | Owner | Status | Input Artifact | Output Artifact | Next Owner | Live Gate |",
        "|---|---|---|---|---|---|---|",
    ]
    previous = "operator-brief"
    for idx, (relative, artifact_type) in enumerate(manifest_paths):
        next_owner = "next-owner" if idx + 1 < len(manifest_paths) else "marketing-team"
        status = "review_ready" if artifact_type == "marketing-team-review" else "draft_ready"
        handoff_rows.append(
            f"| Phase {idx + 1} | owner-{idx + 1} | {status} | {previous} | {relative} | {next_owner} | hold_live_actions |"
        )
        previous = relative
    for relative, artifact_type in manifest_paths:
        support_path = workbench / relative
        support_path.parent.mkdir(parents=True, exist_ok=True)
        section_overrides = {}
        if artifact_type == "marketing-handoff-log":
            section_overrides = {
                "Run State": "\n".join(handoff_rows),
                "Approval Gates": "Hold publish, send, schedule, export, auth, connector, CRM, CMS, analytics, ads, install, expose, and budget actions.",
                "Decisions": "Current run state is draft_ready; no live approval is granted.",
            }
        elif artifact_type == "marketing-team-review":
            review_text = "PASS_DRAFT: Fixture section is draft-valid. REVISE: Add source evidence before live use."
            section_overrides = {
                "Strategy Review": review_text,
                "Audience Review": review_text,
                "Campaign Review": review_text,
                "Content Review": review_text,
                "Distribution Review": review_text,
                "Measurement Review": review_text,
                "Safety Review": "HOLD: publish, send, schedule, export, auth, connector, CRM, CMS, analytics, ads, install, expose, and budget actions.",
                "Approval Verdict": "REVISE_BEFORE_LIVE: fixture is draft-only; no external action is approved.",
            }
        support_path.write_text(
            _workbench_markdown(artifact_type, date="2026-06-26", section_overrides=section_overrides),
            encoding="utf-8",
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        _workbench_markdown(
            "campaign-sprint-pack",
            date="2026-06-26",
            section_overrides={
                "Summary": (
                    "Strategy, audience, campaign, calendar, voice, content, short video, repurposing, asset reuse, distribution, podcast, newsletter, analytics, experiment, "
                    "customer insights, SEO, ads, email, community/PR, RevOps, handoff, and review are covered."
                ),
                "Strategy": "Positioning and offer strategy.",
                "Audience": "Audience segment and objections.",
                "Campaign Plan": "Campaign sequence.",
                "Content Package": "Draft brand voice, social, short-video scripts, repurposing plan, asset reuse, podcast, newsletter, SEO, ads, email, and community package.",
                "Distribution Plan": "Calendar, repurposing, asset reuse, distribution, email, community/PR, ads, and RevOps plan only; no live scheduling.",
                "Measurement Plan": "Analytics, experiment, customer insights, ads, email, and RevOps learning metrics.",
                "Risk / Approval Notes": "Human approval hold; live publish remains blocked.",
                "Artifact Manifest": "\n".join(f"- {relative}" for relative, _artifact_type in manifest_paths),
            },
        ),
        encoding="utf-8",
    )


def _workbench_artifact_markdown_paths(workbench: Path) -> list[Path]:
    return sorted(
        path
        for path in workbench.rglob("*.md")
        if path.name != "README.md" and "templates" not in path.relative_to(workbench).parts
    )


def _operator_workbench_validation_tool_args(
    workbench: Path,
    *,
    artifact_mode: str = "",
) -> dict[str, dict[str, object]]:
    validation: dict[str, object] = {
        "enabled": True,
        "workbench": str(workbench),
        "script": str(PROJECT_HOME / "scripts" / "operator_workbench_validate.py"),
        "require_artifacts": True,
        "require_changed_artifacts": True,
        "timeout": 20,
    }
    if artifact_mode:
        validation["artifact_mode"] = artifact_mode
    return {
        "operator_workbench_validation": validation
    }


def test_cleanstart_normal_chat_is_deterministic_direct_response() -> None:
    mod = _load_orchestrator()

    decision = mod.route_discord_message(
        "Was ist 7 plus 5?",
        source=_source(),
        config={"codex_orchestrator": {"enabled": True}},
        session_key="session-1",
    )

    assert decision.route == mod.ROUTE_DIRECT_RESPONSE
    assert decision.raw_route == mod.ROUTE_ANSWER_LOCAL
    assert "12" in decision.tool_args["response"]

    result = asyncio.run(mod.execute_router_decision(decision, session_key="session-1"))
    assert result["final_response"] == "7 plus 5 ist 12."
    assert result["orchestrator"]["name"] == "codex_orchestrator"
    assert result["orchestrator"]["state"] == mod.STATE_COMPLETED


def test_discord_test_ping_does_not_start_codex_worker() -> None:
    mod = _load_orchestrator()
    calls = []

    decision = mod.route_discord_message(
        "test",
        source=_source(),
        config={"codex_orchestrator": {"enabled": True, "default_workdir": "/tmp/should-not-run"}},
        session_key="session-ping",
    )

    def fake_delegate(args, **kwargs):
        calls.append(dict(args))
        return {"output": "unexpected"}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-ping", delegate_handler=fake_delegate)
    )

    assert decision.route == mod.ROUTE_DIRECT_RESPONSE
    assert result["orchestrator"]["state"] == mod.STATE_COMPLETED
    assert "online" in result["final_response"].lower()
    assert not calls


def test_identity_and_capability_chat_is_real_direct_response() -> None:
    mod = _load_orchestrator()

    decision = mod.route_discord_message(
        "werb ist du was kannst du ? was machst du ?",
        source=_source(),
        config={"codex_orchestrator": {"enabled": True}},
        session_key="session-identity",
    )
    result = asyncio.run(mod.execute_router_decision(decision, session_key="session-identity"))

    assert decision.route == mod.ROUTE_DIRECT_RESPONSE
    assert "Discord-Codex-Orchestrator" in result["final_response"]
    assert "Codex CLI Worker" in result["final_response"]
    assert "normale Unterhaltung erkannt" not in result["final_response"]


def test_legacy_config_keeps_answer_local_compatibility() -> None:
    mod = _load_orchestrator()

    decision = mod.route_discord_message(
        "Was ist 7 plus 5?",
        source=_source(),
        config={"qwen_codex_router": {"enabled": True}},
        session_key="session-1",
    )

    assert decision.route == mod.ROUTE_ANSWER_LOCAL


def test_codex_task_uses_codex_orchestrator_config(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "repo"
    workdir.mkdir()
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: False)

    decision = mod.route_discord_message(
        "Bitte implementiere den Fix im Repo.",
        source=_source(),
        config={"codex_orchestrator": {"enabled": True, "default_workdir": str(workdir)}},
        session_key="session-1",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert decision.expected_marker and decision.expected_marker.startswith("HERMES_CODEX_")


def test_codex_task_passes_worker_policy_to_delegate(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "repo"
    workdir.mkdir()
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: False)
    calls = []

    decision = mod.route_discord_message(
        "Bitte mache einen deep architecture review im Repo.",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "default_workdir": str(workdir),
                "model_policy": {
                    "default_model": "gpt-5.4-mini",
                    "deep_model": "gpt-5.5",
                    "default_reasoning_effort": "medium",
                    "deep_reasoning_effort": "xhigh",
                    "verified_reasoning_efforts": ["low", "medium", "high", "xhigh"],
                    "sandbox": "workspace-write",
                    "approval_policy": "never",
                },
            }
        },
        session_key="session-1",
    )

    def fake_delegate(args, **kwargs):
        calls.append(dict(args))
        marker = args["expected_marker"]
        return {
            "output": marker,
            "codex_delegate": {
                "expected_marker": marker,
                "expected_marker_found": True,
            },
        }

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-1", delegate_handler=fake_delegate)
    )

    assert result["orchestrator"]["state"] == mod.STATE_WAITING_ON_CODEX
    assert calls[0]["model"] == "gpt-5.5"
    assert calls[0]["reasoning_effort"] == "xhigh"
    assert calls[0]["sandbox"] == "workspace-write"
    assert calls[0]["approval_policy"] == "never"


def test_codex_task_can_resume_configured_codex_session(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "repo"
    workdir.mkdir()
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: False)

    decision = mod.route_discord_message(
        "Bitte mach weiter und pruefe die Tests.",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "default_workdir": str(workdir),
                "codex_session_map": {"session-1": "019efa-session"},
            }
        },
        session_key="session-1",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.worker_args["resume_session_id"] == "019efa-session"


def test_operator_project_alias_can_use_dirty_workbench(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "Recherchiere die neuesten vLLM und Ollama Aenderungen fuer local-ai hermes-operator.",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "project_workdirs": {
                    "local-ai": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-operator",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert decision.allow_dirty is True


def test_marketing_team_approval_pack_alias_delegates_without_live_action(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "Erstelle ein Freigabe-Paket fuer den besten Lead Asset fuer marketing-team.",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "project_workdirs": {
                    "marketing-team": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-marketing-approval-pack",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "approval-pack draft task" in decision.reason


def test_marketing_team_approval_pack_alias_holds_live_action(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)

    decision = mod.route_discord_message(
        "Erstelle ein Freigabe-Paket fuer marketing-team und poste den Lead Asset live.",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "project_workdirs": {
                    "marketing-team": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-marketing-approval-pack-live",
    )

    assert decision.route == mod.ROUTE_HOLD_FOR_HUMAN


def test_discord_agent_fallback_task_points_at_workbench_and_stays_bounded() -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="local-ai",
        display_name="Hermes Local AI",
        profile="local-ai",
        skills=("llm-wiki", "blogwatcher", "arxiv"),
    )

    task = mod._discord_agent_fallback_task(
        route,
        alias="local-ai",
        user_task="Bitte recherchiere aktuelle lokale KI News. " * 200,
    )

    assert "/Users/slavkoklincov/Code/HermesOperatorWorkbench" in task
    assert "operator_local_ai_research_brief.py" in task
    assert "--source SOURCE_URL" in task
    assert "research/briefs/*.md research-brief" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS
    assert "[truncated by Hermes router]" in task


def test_all_operator_fallback_tasks_include_workflow_guidance_and_validator() -> None:
    mod = _load_orchestrator()

    for agent_id, guidance in mod._DISCORD_AGENT_WORKFLOW_GUIDANCE.items():
        route = mod.DiscordAgentFallbackRoute(
            agent_id=agent_id,
            display_name=f"Hermes {agent_id}",
            profile=agent_id,
            skills=("plan",),
        )
        task = mod._discord_agent_fallback_task(
            route,
            alias=agent_id,
            user_task="Erstelle den passenden Draft fuer den Solo-Operator Workbench.",
        )

        assert guidance in task
        assert "/Users/slavkoklincov/Code/HermesOperatorWorkbench" in task
        assert "operator_workbench_validate.py" in task
        assert "[truncated by Hermes router]" not in task
        assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_local_ai_fallback_routes_to_research_brief_helper(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "local-ai",
                        "display_name": "Hermes Local AI",
                        "profile": "local-ai",
                        "skills": ["llm-wiki", "blogwatcher", "arxiv"],
                        "token_env": "HERMES_DISCORD_AGENT_LOCAL_AI_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "local-ai"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: local-ai\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent local-ai recherchiere die neuesten vLLM und Ollama Aenderungen",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "operator_workbench_validation": {
                    "enabled": True,
                    "workbench": str(workdir),
                    "require_artifacts": True,
                    "require_changed_artifacts": True,
                },
                "project_workdirs": {
                    "local-ai": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-local-ai-research-brief",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_local_ai_research_brief.py" in decision.task
    assert "--source SOURCE_URL" in decision.task
    assert "research/briefs/*.md research-brief" in decision.task
    assert decision.tool_args["operator_workbench_validation"]["workbench"] == str(workdir)
    assert "artifact_mode" not in decision.tool_args["operator_workbench_validation"]
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_specialist_fallback_task_uses_specialist_helper(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="seo-content",
        display_name="Hermes SEO Content",
        profile="seo-content",
        skills=("blogwatcher", "llm-wiki", "humanizer"),
    )
    workbench = tmp_path / "operator-workbench"
    long_brief = "Erstelle einen SEO Content Brief fuer lokale KI Beratung mit Quellen und Outline. " * 80

    task = mod._discord_agent_fallback_task(
        route,
        alias="seo-content",
        user_task=long_brief,
        workdir=str(workbench),
    )

    assert "Primary step: run" in task
    assert "operator_marketing_specialist_draft.py" in task
    assert f"--workbench {workbench}" in task
    assert "--profile seo-content" in task
    assert "--brief" in task
    assert "seo-content-brief" in task
    assert "Use the brief already quoted" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_specialist_fallback_routes_to_specialist_helper(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "seo-content",
                        "display_name": "Hermes SEO Content",
                        "profile": "seo-content",
                        "skills": ["blogwatcher", "llm-wiki", "humanizer"],
                        "token_env": "HERMES_DISCORD_AGENT_SEO_CONTENT_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "seo-content"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: seo-content\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent seo-content erstelle einen SEO Brief fuer lokale KI Beratung",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "operator_workbench_validation": {
                    "enabled": True,
                    "workbench": str(workdir),
                    "require_artifacts": True,
                    "require_changed_artifacts": True,
                },
                "project_workdirs": {
                    "seo-content": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-seo-content-specialist",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_marketing_specialist_draft.py" in decision.task
    assert "--profile seo-content" in decision.task
    assert "seo-content-brief" in decision.task
    assert decision.tool_args["operator_workbench_validation"]["workbench"] == str(workdir)
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_fallback_task_uses_builder_command_and_stays_bounded(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="marketing-team",
        display_name="Hermes Marketing Team",
        profile="marketing-team",
        skills=("plan", "llm-wiki", "blogwatcher"),
    )
    workbench = tmp_path / "operator-workbench"
    long_brief = "Erstelle einen agentischen Campaign Sprint fuer lokale KI, LinkedIn, Shorts und Podcast. " * 80

    task = mod._discord_agent_fallback_task(
        route,
        alias="marketing-team",
        user_task=long_brief,
        workdir=str(workbench),
    )

    assert "Run `" in task
    assert "replacing SOURCE_URL" in task
    assert "operator_marketing_team_run.py" in task
    assert f"--workbench {workbench}" in task
    assert "--brief" in task
    assert "--require-sources" in task
    assert "--source SOURCE_URL" in task
    assert "--json" in task
    assert "changed marketing/team-runs/*.md campaign sprint artifact" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_agentic_cycle_fallback_task_uses_cycle_command(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="marketing-team",
        display_name="Hermes Marketing Team",
        profile="marketing-team",
        skills=("plan", "llm-wiki", "blogwatcher"),
    )
    workbench = tmp_path / "operator-workbench"

    task = mod._discord_agent_fallback_task(
        route,
        alias="marketing-team",
        user_task="Starte den kompletten agentischen Marketing-Zyklus als End-to-End-Marketing Autopilot.",
        workdir=str(workbench),
    )

    assert "operator_marketing_agentic_cycle.py" in task
    assert "operator_marketing_team_run.py" not in task
    assert f"--workbench {workbench}" in task
    assert "--source SOURCE_URL" in task
    assert "--brief" in task
    assert "linked campaign/iteration/approval artifacts" in task
    assert "ops/reports/*.md ops-report" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_video_fallback_task_uses_video_autopilot_command(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="marketing-team",
        display_name="Hermes Marketing Team",
        profile="marketing-team",
        skills=("plan", "llm-wiki", "blogwatcher"),
    )
    workbench = tmp_path / "operator-workbench"

    task = mod._discord_agent_fallback_task(
        route,
        alias="marketing-team",
        user_task="Bereite ein YouTube Video mit Riverside und Tech Toilet Talk Shorts aus meinem vLLM Benchmark vor.",
        workdir=str(workbench),
    )

    assert "operator_video_content_autopilot.py" in task
    assert "operator_marketing_team_run.py" not in task
    assert f"--workbench {workbench}" in task
    assert "--channel-mode both" in task
    assert "--recording-tool riverside" in task
    assert "--timebox-minutes 60" in task
    assert "content/youtube/*.md youtube-video-package" in task
    assert "marketing/creator-review/*.md creator-review-report" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_godmode_fallback_task_uses_godmode_runner(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="marketing-team",
        display_name="Hermes Marketing Team",
        profile="marketing-team",
        skills=("plan", "llm-wiki", "blogwatcher"),
    )
    workbench = tmp_path / "operator-workbench"

    task = mod._discord_agent_fallback_task(
        route,
        alias="marketing-team",
        user_task="Mach Gottmodus: lerne wer ich bin, baue Knowledge Base, RAG und Marketing Manager fuer lokale KI.",
        workdir=str(workbench),
    )

    assert "operator_godmode.py" in task
    assert "operator_marketing_team_run.py" not in task
    assert f"--workbench {workbench}" in task
    assert "--overwrite" in task
    assert "godmode-control-report" in task
    assert "rag-index-report" in task
    assert "llm-wiki artifacts" in task
    assert "maximum local draft autonomy" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_plain_godmode_message_routes_to_marketing_team_fallback() -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="marketing-team",
        display_name="Hermes Marketing Team",
        profile="marketing-team",
        skills=("plan", "llm-wiki", "blogwatcher"),
    )

    parsed = mod._parse_discord_agent_fallback_command(
        "mach gottmodus, verarbeite meinen Brain Dump und baue RAG",
        {"marketing-team": route},
    )

    assert parsed.status == "route_profile"
    assert parsed.alias == "marketing-team"
    assert parsed.reason == "discord_agent_fallback_godmode_implicit"
    assert parsed.route == route


def test_godmode_changed_artifact_gate_requires_memory_wiki_and_rag(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "HermesOperatorWorkbench"
    records = []
    for relative, artifact_type in [
        ("ops/reports/godmode.md", "godmode-control-report"),
        ("ops/reports/rag.md", "rag-index-report"),
        ("wiki/index.md", "llm-wiki-index"),
        ("wiki/sources/source-map.md", "llm-wiki-source-map"),
        ("kb/local-ai/brain.md", "knowledge-entry"),
    ]:
        path = workbench / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_workbench_markdown(artifact_type, date="2026-06-30"), encoding="utf-8")
        records.append({"relative_path": relative, "path": str(path)})

    assert mod._changed_marketing_team_artifact_error({"artifacts": records}, "godmode") == ""

    missing = mod._changed_marketing_team_artifact_error({"artifacts": records[:1]}, "godmode")
    assert "Godmode delegate must change required operator-memory/RAG/wiki artifacts" in missing
    assert "rag-index-report" in missing


def test_capture_llm_wiki_fallback_task_uses_wiki_compiler(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="capture",
        display_name="Hermes Capture",
        profile="capture",
        skills=("llm-wiki", "obsidian", "plan"),
    )
    workbench = tmp_path / "operator-workbench"

    task = mod._discord_agent_fallback_task(
        route,
        alias="capture",
        user_task="Baue ein Karpathy LLM Wiki aus der Hermes Knowledge Base fuer lokale KI und RAG.",
        workdir=str(workbench),
    )

    assert "operator_llm_wiki_compile.py" in task
    assert f"--workbench {workbench}" in task
    assert "--concept local-ai" in task
    assert "--concept rag" in task
    assert "--overwrite" in task
    assert "--prune-stale" in task
    assert "wiki/index.md llm-wiki-index" in task
    assert "wiki/concepts/*.md llm-wiki-concept" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_daily_brief_fallback_task_uses_daily_command(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="marketing-team",
        display_name="Hermes Marketing Team",
        profile="marketing-team",
        skills=("plan", "llm-wiki", "blogwatcher"),
    )
    workbench = tmp_path / "operator-workbench"

    task = mod._discord_agent_fallback_task(
        route,
        alias="marketing-team",
        user_task="Erstelle den Tagesplan und die Content Queue fuer heute.",
        workdir=str(workbench),
    )

    assert "Primary step: run" in task
    assert "operator_marketing_daily_brief.py" in task
    assert "operator_marketing_team_run.py" not in task
    assert f"--workbench {workbench}" in task
    assert "--require-sources" in task
    assert "--write-report" in task
    assert "changed ops/reports/*.md ops-report artifact" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_iteration_fallback_task_uses_iteration_command(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="marketing-team",
        display_name="Hermes Marketing Team",
        profile="marketing-team",
        skills=("plan", "llm-wiki", "blogwatcher"),
    )
    workbench = tmp_path / "operator-workbench"

    task = mod._discord_agent_fallback_task(
        route,
        alias="marketing-team",
        user_task="Ueberarbeite die Review Queue vom letzten Campaign Sprint.",
        workdir=str(workbench),
    )

    assert "Primary step: run" in task
    assert "operator_marketing_team_iteration.py" in task
    assert "operator_marketing_team_run.py" not in task
    assert f"--workbench {workbench}" in task
    assert "--require-runs" in task
    assert "--write-artifact" in task
    assert "changed marketing/team-runs/*.md marketing-team-iteration artifact" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_approval_fallback_task_uses_approval_pack_command(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="marketing-team",
        display_name="Hermes Marketing Team",
        profile="marketing-team",
        skills=("plan", "llm-wiki", "blogwatcher"),
    )
    workbench = tmp_path / "operator-workbench"

    task = mod._discord_agent_fallback_task(
        route,
        alias="marketing-team",
        user_task="Erstelle ein Freigabe-Paket fuer den besten Lead Asset.",
        workdir=str(workbench),
    )

    assert "Primary step: run" in task
    assert "operator_marketing_approval_pack.py" in task
    assert "operator_marketing_team_run.py" not in task
    assert f"--workbench {workbench}" in task
    assert "--require-runs" in task
    assert "--write-artifact" in task
    assert "changed marketing/approvals/*.md marketing-approval-pack artifact" in task
    assert "no live approval" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_content_fallback_task_uses_content_draft_pack_command(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="content",
        display_name="Hermes Content",
        profile="content",
        skills=("youtube-content", "blogwatcher", "humanizer"),
    )
    workbench = tmp_path / "operator-workbench"
    long_topic = "Erstelle LinkedIn, Shorts, Instagram, Podcast und Newsletter Drafts aus der lokalen KI Recherche. " * 80

    task = mod._discord_agent_fallback_task(
        route,
        alias="content",
        user_task=long_topic,
        workdir=str(workbench),
    )

    assert "Primary step: run" in task
    assert "operator_content_draft_pack.py" in task
    assert f"--workbench {workbench}" in task
    assert "--topic" in task
    assert "--require-sources" in task
    assert "--json" in task
    assert "changed content/social, content/shorts, content/repurposing, content/podcast, and content/newsletter Markdown artifacts" in task
    assert "Handle this Discord specialist/worker task" not in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_content_fallback_task_uses_video_autopilot_for_youtube_riverside_request(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="content",
        display_name="Hermes Content",
        profile="content",
        skills=("youtube-content", "blogwatcher", "humanizer"),
    )
    workbench = tmp_path / "operator-workbench"

    task = mod._discord_agent_fallback_task(
        route,
        alias="content",
        user_task="Mach mir ein YouTube Transkript und Riverside Shorts Plan fuer Tech Toilet Talk aus diesem Benchmark.",
        workdir=str(workbench),
    )

    assert "Primary step: run" in task
    assert "operator_video_content_autopilot.py" in task
    assert "operator_content_draft_pack.py" not in task
    assert f"--workbench {workbench}" in task
    assert "--brief" in task
    assert "--channel-mode both" in task
    assert "content/youtube/*.md youtube-video-package" in task
    assert "ops/workflows/*.md publishing-automation-plan" in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_support_fallback_task_uses_support_draft_command(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    route = mod.DiscordAgentFallbackRoute(
        agent_id="support",
        display_name="Hermes Support",
        profile="support",
        skills=("ocr-and-documents", "systematic-debugging", "llm-wiki"),
    )
    workbench = tmp_path / "operator-workbench"
    long_ticket = "Analysiere dieses Support Ticket und erstelle eine customer-safe Antwort als Entwurf. " * 80

    task = mod._discord_agent_fallback_task(
        route,
        alias="support",
        user_task=long_ticket,
        workdir=str(workbench),
    )

    assert "Primary step: run" in task
    assert "operator_support_draft.py" in task
    assert f"--workbench {workbench}" in task
    assert "--ticket-summary" in task
    assert "--json" in task
    assert "changed support/drafts/*.md support-draft artifact" in task
    assert "Handle this Discord specialist/worker task" not in task
    assert len(task) <= mod.MAX_ROUTER_TASK_CHARS


def test_discord_agent_fallback_alias_selects_project_workdir_without_extra_alias(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "seo-content",
                        "display_name": "Hermes SEO Content",
                        "profile": "seo-content",
                        "skills": ["blogwatcher", "llm-wiki", "plan"],
                        "token_env": "HERMES_DISCORD_AGENT_SEO_CONTENT_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "seo-content"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: seo-content\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent seo-content erstelle einen SEO Brief zu lokaler KI",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "project_workdirs": {
                    "seo-content": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-seo-fallback",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert decision.allow_dirty is True
    assert "operator_marketing_specialist_draft.py" in decision.task
    assert "--profile seo-content" in decision.task
    assert "seo-content-brief" in decision.task
    assert "operator_workbench_validate.py" in decision.task
    assert "[truncated by Hermes router]" not in decision.task
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_fallback_task_requires_team_run_artifacts(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "marketing-team",
                        "display_name": "Hermes Marketing Team",
                        "profile": "marketing-team",
                        "skills": ["plan", "llm-wiki", "blogwatcher"],
                        "token_env": "HERMES_DISCORD_AGENT_MARKETING_TEAM_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "marketing-team"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: marketing-team\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent marketing-team erstelle einen kompletten Campaign Sprint als Draft",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "operator_workbench_validation": {
                    "enabled": True,
                    "workbench": str(workdir),
                    "require_artifacts": True,
                    "require_changed_artifacts": True,
                },
                "project_workdirs": {
                    "marketing-team": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-marketing-team-fallback",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_marketing_team_run.py" in decision.task
    assert "Run `" in decision.task
    assert "replacing SOURCE_URL" in decision.task
    assert f"--workbench {workdir}" in decision.task
    assert "--brief" in decision.task
    assert "--require-sources" in decision.task
    assert "--source SOURCE_URL" in decision.task
    assert "--json" in decision.task
    assert "campaign-sprint packages" in decision.task
    assert "strategy, audience, campaign, content, distribution, podcast, newsletter, analytics" in decision.task
    assert "customer insights, SEO, ads, email, community/PR, RevOps, handoff, review" in decision.task
    assert "operator_workbench_validate.py" in decision.task
    assert decision.tool_args["operator_workbench_validation"]["workbench"] == str(workdir)
    assert decision.tool_args["operator_workbench_validation"]["require_changed_artifacts"] is True
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_daily_brief_fallback_routes_to_ops_report_mode(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "marketing-team",
                        "display_name": "Hermes Marketing Team",
                        "profile": "marketing-team",
                        "skills": ["plan", "llm-wiki", "blogwatcher"],
                        "token_env": "HERMES_DISCORD_AGENT_MARKETING_TEAM_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "marketing-team"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: marketing-team\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent marketing-team erstelle den Tagesplan und die Content Queue",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "operator_workbench_validation": {
                    "enabled": True,
                    "workbench": str(workdir),
                    "require_artifacts": True,
                    "require_changed_artifacts": True,
                },
                "project_workdirs": {
                    "marketing-team": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-marketing-team-daily-brief",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_marketing_daily_brief.py" in decision.task
    assert "operator_marketing_team_run.py" not in decision.task
    assert "ops/reports/*.md ops-report" in decision.task
    assert decision.tool_args["operator_workbench_validation"]["artifact_mode"] == "daily-brief"
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_mission_control_fallback_routes_to_ops_report_mode(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "marketing-team",
                        "display_name": "Hermes Marketing Team",
                        "profile": "marketing-team",
                        "skills": ["plan", "llm-wiki", "blogwatcher"],
                        "token_env": "HERMES_DISCORD_AGENT_MARKETING_TEAM_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "marketing-team"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: marketing-team\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent marketing-team Ich brauche Hilfe, koordiniere meinen Workday fuer LinkedIn, Toilet Talk und Kundenfragen.",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "operator_workbench_validation": {
                    "enabled": True,
                    "workbench": str(workdir),
                    "require_artifacts": True,
                    "require_changed_artifacts": True,
                },
                "project_workdirs": {
                    "marketing-team": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-marketing-team-mission-control",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_solo_operator_mission_control.py" in decision.task
    assert "operator_solo_operator_workday.py" not in decision.task
    assert "operator_marketing_team_run.py" not in decision.task
    assert "--source SOURCE_URL" not in decision.task
    assert "--write-report" in decision.task
    assert "ops/reports/*.md ops-report" in decision.task
    assert decision.tool_args["operator_workbench_validation"]["artifact_mode"] == "mission-control"
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_workday_with_url_routes_to_source_backed_workday(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "marketing-team",
                        "display_name": "Hermes Marketing Team",
                        "profile": "marketing-team",
                        "skills": ["plan", "llm-wiki", "blogwatcher"],
                        "token_env": "HERMES_DISCORD_AGENT_MARKETING_TEAM_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "marketing-team"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: marketing-team\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent marketing-team Ich brauche Hilfe, koordiniere meinen Workday fuer LinkedIn und Toilet Talk mit https://example.com/local-ai-source.",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "operator_workbench_validation": {
                    "enabled": True,
                    "workbench": str(workdir),
                    "require_artifacts": True,
                    "require_changed_artifacts": True,
                },
                "project_workdirs": {
                    "marketing-team": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-marketing-team-workday-url",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_solo_operator_workday.py" in decision.task
    assert "operator_solo_operator_mission_control.py" not in decision.task
    assert "--source https://example.com/local-ai-source" in decision.task
    assert "SOURCE_URL" not in decision.task
    assert "source-backed draft artifacts" in decision.task
    assert decision.tool_args["operator_workbench_validation"]["artifact_mode"] == "mission-control"
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_marketing_team_agentic_cycle_fallback_routes_to_ops_report_mode(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "marketing-team",
                        "display_name": "Hermes Marketing Team",
                        "profile": "marketing-team",
                        "skills": ["plan", "llm-wiki", "blogwatcher"],
                        "token_env": "HERMES_DISCORD_AGENT_MARKETING_TEAM_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "marketing-team"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: marketing-team\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent marketing-team starte den kompletten agentischen Marketing-Zyklus als Marketing Autopilot",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "operator_workbench_validation": {
                    "enabled": True,
                    "workbench": str(workdir),
                    "require_artifacts": True,
                    "require_changed_artifacts": True,
                },
                "project_workdirs": {
                    "marketing-team": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-marketing-team-agentic-cycle",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_marketing_agentic_cycle.py" in decision.task
    assert "operator_marketing_team_run.py" not in decision.task
    assert "ops/reports/*.md ops-report" in decision.task
    assert decision.tool_args["operator_workbench_validation"]["artifact_mode"] == "agentic-cycle"
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_content_fallback_routes_to_content_draft_pack_helper(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "content",
                        "display_name": "Hermes Content",
                        "profile": "content",
                        "skills": ["youtube-content", "blogwatcher", "humanizer"],
                        "token_env": "HERMES_DISCORD_AGENT_CONTENT_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "content"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: content\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent content erstelle LinkedIn Shorts Podcast und Newsletter Drafts aus der lokalen KI Recherche",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "operator_workbench_validation": {
                    "enabled": True,
                    "workbench": str(workdir),
                    "require_artifacts": True,
                    "require_changed_artifacts": True,
                },
                "project_workdirs": {
                    "content": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-content-draft-pack",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_content_draft_pack.py" in decision.task
    assert "--require-sources" in decision.task
    assert "content/social" in decision.task
    assert decision.tool_args["operator_workbench_validation"]["workbench"] == str(workdir)
    assert "artifact_mode" not in decision.tool_args["operator_workbench_validation"]
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_content_fallback_allows_linkedin_post_draft_noun(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "content",
                        "display_name": "Hermes Content",
                        "profile": "content",
                        "skills": ["youtube-content", "blogwatcher", "humanizer"],
                        "token_env": "HERMES_DISCORD_AGENT_CONTENT_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "content"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: content\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent content Erstelle einen LinkedIn Post Draft fuer lokale KI.",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "project_workdirs": {
                    "content": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-content-post-draft",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_content_draft_pack.py" in decision.task


def test_support_fallback_routes_to_support_draft_helper(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": "support",
                        "display_name": "Hermes Support",
                        "profile": "support",
                        "skills": ["ocr-and-documents", "systematic-debugging", "llm-wiki"],
                        "token_env": "HERMES_DISCORD_AGENT_SUPPORT_TOKEN",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    profile_dir = profiles_root / "support"
    profile_dir.mkdir(parents=True)
    (profile_dir / "profile.yaml").write_text("name: support\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: True)

    decision = mod.route_discord_message(
        "/agent support analysiere dieses Support Ticket und erstelle eine Kundenantwort als Entwurf",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "discord_agent_fallback": {
                    "enabled": True,
                    "manifest": str(manifest),
                    "profiles_root": str(profiles_root),
                },
                "operator_workbench_validation": {
                    "enabled": True,
                    "workbench": str(workdir),
                    "require_artifacts": True,
                    "require_changed_artifacts": True,
                },
                "project_workdirs": {
                    "support": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-support-draft",
    )

    assert decision.route == mod.ROUTE_DELEGATE_CODEX
    assert decision.workdir == str(workdir)
    assert "operator_support_draft.py" in decision.task
    assert "--ticket-summary" in decision.task
    assert "support/drafts/*.md support-draft" in decision.task
    assert decision.tool_args["operator_workbench_validation"]["workbench"] == str(workdir)
    assert "artifact_mode" not in decision.tool_args["operator_workbench_validation"]
    assert len(decision.task) <= mod.MAX_ROUTER_TASK_CHARS


def test_discord_agent_fallback_live_side_effects_hold_before_delegation(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    agent_ids = [
        "content",
        "marketing-team",
        "social-distribution",
        "newsletter-editor",
        "ads-planner",
        "revops-automation",
    ]
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "agents": [
                    {
                        "id": agent_id,
                        "display_name": f"Hermes {agent_id}",
                        "profile": agent_id,
                        "skills": ["plan"],
                        "token_env": f"HERMES_DISCORD_AGENT_{agent_id.upper().replace('-', '_')}_TOKEN",
                    }
                    for agent_id in agent_ids
                ],
            }
        ),
        encoding="utf-8",
    )
    profiles_root = tmp_path / "profiles"
    for agent_id in agent_ids:
        profile_dir = profiles_root / agent_id
        profile_dir.mkdir(parents=True)
        (profile_dir / "profile.yaml").write_text(f"name: {agent_id}\n", encoding="utf-8")
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: False)

    config = {
        "codex_orchestrator": {
            "enabled": True,
            "discord_agent_fallback": {
                "enabled": True,
                "manifest": str(manifest),
                "profiles_root": str(profiles_root),
            },
            "project_workdirs": {
                agent_id: {
                    "workdir": str(workdir),
                    "allow_dirty": True,
                }
                for agent_id in agent_ids
            },
        }
    }
    cases = [
        "/agent content Poste den LinkedIn Beitrag jetzt live.",
        "/agent social-distribution Plane den LinkedIn Post in Buffer ein.",
        "/agent social-distribution Plane die fertigen Social Drafts in Buffer fuer morgen.",
        "/agent newsletter-editor Sende den Newsletter jetzt.",
        "/agent ads-planner Starte die Google Ads Kampagne live.",
        "/agent revops-automation Aktiviere den HubSpot Workflow live.",
        "/agent marketing-team Schalte den Redaktionskalender live.",
        "/agent marketing-team Exportiere den Redaktionskalender als CSV.",
        "/agent social-distribution Exportiere die fertigen Social Drafts als PDF.",
        "/agent marketing-team Connector Auth fuer Buffer einrichten.",
        "/agent marketing-team Richte Mailchimp fuer den Newsletter ein.",
    ]

    for message in cases:
        decision = mod.route_discord_message(
            message,
            source=_source(),
            config=config,
            session_key=f"session-fallback-hold-{message}",
        )

        assert decision.route == mod.ROUTE_HOLD_FOR_HUMAN
        assert decision.specialist_surface == "discord_agent_fallback"


def test_operator_live_side_effects_hold_even_with_workbench(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: False)

    decision = mod.route_discord_message(
        "Poste den LinkedIn Beitrag jetzt live fuer content hermes-operator.",
        source=_source(),
        config={
            "codex_orchestrator": {
                "enabled": True,
                "project_workdirs": {
                    "content": {
                        "workdir": str(workdir),
                        "allow_dirty": True,
                    }
                },
            }
        },
        session_key="session-operator-hold",
    )

    assert decision.route == mod.ROUTE_HOLD_FOR_HUMAN


def test_operator_marketing_export_and_connector_auth_hold(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workdir = tmp_path / "operator-workbench"
    workdir.mkdir()
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_worktree_dirty", lambda path: False)
    config = {
        "codex_orchestrator": {
            "enabled": True,
            "project_workdirs": {
                "marketing-team": {
                    "workdir": str(workdir),
                    "allow_dirty": True,
                },
                "social-distribution": {
                    "workdir": str(workdir),
                    "allow_dirty": True,
                },
            },
        }
    }

    cases = [
        "Exportiere den Redaktionskalender als CSV fuer marketing-team.",
        "Exportiere die fertigen Social Drafts als PDF fuer social-distribution.",
        "Connector Auth fuer Buffer einrichten fuer marketing-team.",
        "Authenticate Buffer connector for marketing-team.",
    ]
    for message in cases:
        decision = mod.route_discord_message(
            message,
            source=_source(),
            config=config,
            session_key=f"session-operator-external-hold-{message}",
        )
        assert decision.route == mod.ROUTE_HOLD_FOR_HUMAN


def test_operator_workbench_delegate_without_changed_markdown_blocks(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    _write_valid_team_run(workbench / "marketing" / "team-runs" / "existing-valid.md")
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench test",
        confidence=1.0,
        task="Create a campaign sprint pack.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="marketing-team",
        specialist_profile="marketing-team",
    )

    def fake_delegate(args, **kwargs):
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-workbench-no-artifact", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert result["orchestrator"]["state"] == mod.STATE_BLOCKED
    assert validation["status"] == "REVISE"
    assert "No changed workbench artifact" in validation["changed_artifact_error"]
    assert "nicht abgenommen" in result["final_response"]


def test_operator_workbench_delegate_invalid_artifact_blocks(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    invalid = workbench / "marketing" / "team-runs" / "invalid-team-run.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [invalid])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench test",
        confidence=1.0,
        task="Create a campaign sprint pack.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
    )

    def fake_delegate(args, **kwargs):
        invalid.parent.mkdir(parents=True, exist_ok=True)
        invalid.write_text(
            "\n".join(
                [
                    "---",
                    "type: marketing-team-run",
                    "date: 2026-06-26",
                    "sources: []",
                    "tags: []",
                    "status: draft",
                    "---",
                    "",
                    "## Summary",
                    "Incomplete.",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-workbench-invalid", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert validation["status"] == "REVISE"
    assert validation["report"]["data"]["artifact_errors"]
    assert "nicht abgenommen" in result["final_response"]


def test_operator_workbench_delegate_valid_markdown_passes(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "marketing" / "team-runs" / "valid-campaign-sprint.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: _workbench_artifact_markdown_paths(workbench))

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench test",
        confidence=1.0,
        task="Create a campaign sprint pack.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
    )

    def fake_delegate(args, **kwargs):
        _write_valid_team_run(artifact)
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-workbench-valid", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    payload = result["tools"][1]["result"]
    changed_artifacts = {item["relative_path"] for item in payload["artifacts"]}
    assert result["orchestrator"]["route"] == mod.ROUTE_DELEGATE_CODEX
    assert result["orchestrator"]["state"] == mod.STATE_WAITING_ON_CODEX
    assert validation["status"] == "PASS"
    assert "marketing/team-runs/valid-campaign-sprint.md" in changed_artifacts


def test_marketing_team_delegate_requires_fresh_manifest_support_artifacts(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "marketing" / "team-runs" / "stale-support-campaign-sprint.md"
    _write_valid_team_run(artifact)
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: _workbench_artifact_markdown_paths(workbench))

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench test",
        confidence=1.0,
        task="Refresh a campaign sprint pack without regenerating support artifacts.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="marketing-team",
        specialist_profile="marketing-team",
    )

    def fake_delegate(args, **kwargs):
        text = artifact.read_text(encoding="utf-8")
        artifact.write_text(text + "\n<!-- delegate refreshed only the sprint wrapper -->\n", encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(
            decision,
            session_key="session-marketing-team-stale-support-artifacts",
            delegate_handler=fake_delegate,
        )
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    payload = result["tools"][1]["result"]
    changed_artifacts = {item["relative_path"] for item in payload["artifacts"]}
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert validation["status"] == "REVISE"
    assert "Artifact Manifest support artifact" in validation["changed_artifact_error"]
    assert "marketing/strategy/local-ai-sprint-strategy.md" in validation["changed_artifact_error"]
    assert changed_artifacts == {"marketing/team-runs/stale-support-campaign-sprint.md"}


def test_marketing_team_daily_brief_ops_report_artifact_passes(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "ops" / "reports" / "marketing-daily-brief.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench daily brief test",
        confidence=1.0,
        task="Create a marketing daily brief.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_DAILY_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench, artifact_mode="daily-brief"),
        specialist_agent_id="marketing-team",
        specialist_profile="marketing-team",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(_workbench_markdown("ops-report", date="2026-06-26"), encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-marketing-team-daily-brief", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_DELEGATE_CODEX
    assert validation["status"] == "PASS"
    assert "marketing-daily-brief.md" in result["final_response"]


def test_marketing_team_mission_control_ops_report_artifact_passes(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "ops" / "reports" / "mission-control.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench mission control test",
        confidence=1.0,
        task="Create a solo operator mission control report.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_MISSION_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench, artifact_mode="mission-control"),
        specialist_agent_id="marketing-team",
        specialist_profile="marketing-team",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(_workbench_markdown("ops-report", date="2026-06-26"), encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-marketing-team-mission-control", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_DELEGATE_CODEX
    assert validation["status"] == "PASS"
    assert "mission-control.md" in result["final_response"]


def test_marketing_team_iteration_artifact_passes(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "marketing" / "team-runs" / "iteration.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench iteration test",
        confidence=1.0,
        task="Create a marketing-team iteration.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_ITERATION_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench, artifact_mode="iteration"),
        specialist_agent_id="marketing-team",
        specialist_profile="marketing-team",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(_workbench_markdown("marketing-team-iteration", date="2026-06-26"), encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-marketing-team-iteration", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_DELEGATE_CODEX
    assert validation["status"] == "PASS"
    assert "iteration.md" in result["final_response"]


def test_marketing_team_approval_pack_artifact_passes(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact_ref = {"path": workbench / "marketing" / "approvals" / "approval-pack.md"}
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact_ref["path"]])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench approval pack test",
        confidence=1.0,
        task="Create a marketing approval pack.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_APPROVAL_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench, artifact_mode="approval-pack"),
        specialist_agent_id="marketing-team",
        specialist_profile="marketing-team",
    )

    def fake_delegate(args, **kwargs):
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
            operator_note="Prepare a causal approval pack.",
            require_runs=True,
            write_artifact=True,
            date="2026-06-26",
        )
        assert approval["status"] == "PASS"
        artifact_ref["path"] = workbench / approval["artifact"]["relative_path"]
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-marketing-team-approval", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_DELEGATE_CODEX
    assert validation["status"] == "PASS"
    assert "approval-pack.md" in result["final_response"]


def test_local_ai_delegate_valid_research_brief_artifact_passes(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "research" / "briefs" / "vllm-ollama-research.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator local-ai research test",
        confidence=1.0,
        task="Create a source-backed local-ai research brief.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_LOCAL_AI_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="local-ai",
        specialist_profile="local-ai",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(
            _workbench_markdown(
                "research-brief",
                date="2026-06-26",
                section_overrides={
                    "Summary": "Current vLLM and Ollama source-backed research brief.",
                    "Source Notes": "- https://example.com/vllm\n- https://example.com/ollama",
                    "Tradeoffs": "- Verify current serving, memory, and eval claims.",
                },
            ),
            encoding="utf-8",
        )
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-local-ai-research-pass", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_DELEGATE_CODEX
    assert validation["status"] == "PASS"
    assert "vllm-ollama-research.md" in result["final_response"]


def test_local_ai_delegate_requires_changed_research_brief_artifact(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "content" / "social" / "valid-social-draft.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator local-ai research test",
        confidence=1.0,
        task="Create a source-backed local-ai research brief.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_LOCAL_AI_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="local-ai",
        specialist_profile="local-ai",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(_workbench_markdown("social-draft-pack", date="2026-06-26"), encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-local-ai-research-wrong-folder", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert validation["status"] == "REVISE"
    assert "research/briefs" in validation["changed_artifact_error"]


def test_local_ai_delegate_requires_research_brief_type(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "research" / "briefs" / "wrong-type.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator local-ai research test",
        confidence=1.0,
        task="Create a source-backed local-ai research brief.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_LOCAL_AI_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="local-ai",
        specialist_profile="local-ai",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(_workbench_markdown("knowledge-entry", date="2026-06-26"), encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-local-ai-research-wrong-type", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert validation["status"] == "REVISE"
    assert "research-brief" in validation["changed_artifact_error"]


def test_marketing_specialist_delegate_valid_expected_artifact_passes(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "marketing" / "seo" / "local-ai-seo-brief.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator seo specialist test",
        confidence=1.0,
        task="Create a SEO content brief.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_SEO_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="seo-content",
        specialist_profile="seo-content",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(
            _workbench_markdown(
                "seo-content-brief",
                date="2026-06-26",
                section_overrides={
                    "Summary": "SEO brief for local AI consulting.",
                    "Search Intent": "Practical local AI implementation research intent.",
                    "Risk Notes": "Draft only; verify claims before publishing.",
                },
            ),
            encoding="utf-8",
        )
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-seo-specialist-pass", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_DELEGATE_CODEX
    assert validation["status"] == "PASS"
    assert "local-ai-seo-brief.md" in result["final_response"]


def test_marketing_specialist_delegate_requires_expected_artifact_type(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "content" / "social" / "wrong-type.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator seo specialist test",
        confidence=1.0,
        task="Create a SEO content brief.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_SEO_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="seo-content",
        specialist_profile="seo-content",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(_workbench_markdown("social-draft-pack", date="2026-06-26"), encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-seo-specialist-wrong-type", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert validation["status"] == "REVISE"
    assert "seo-content-brief" in validation["changed_artifact_error"]


def test_support_delegate_valid_support_draft_artifact_passes(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "support" / "drafts" / "rag-citation-draft.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator support draft test",
        confidence=1.0,
        task="Create a customer-safe support draft.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_SUPPORT_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="support",
        specialist_profile="support",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(
            _workbench_markdown(
                "support-draft",
                date="2026-06-26",
                section_overrides={
                    "Summary": "Customer reports missing RAG citations.",
                    "Evidence": "- Redacted ticket summary only.",
                    "Customer-Safe Draft": "Draft only; do not send, close, export, or mutate customer systems.",
                },
            ),
            encoding="utf-8",
        )
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-support-draft-pass", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_DELEGATE_CODEX
    assert validation["status"] == "PASS"
    assert "rag-citation-draft.md" in result["final_response"]


def test_support_delegate_requires_changed_support_draft_artifact(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "content" / "social" / "valid-social-draft.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator support draft test",
        confidence=1.0,
        task="Create a customer-safe support draft.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_SUPPORT_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="support",
        specialist_profile="support",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(_workbench_markdown("social-draft-pack", date="2026-06-26"), encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-support-draft-wrong-folder", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert validation["status"] == "REVISE"
    assert "support/drafts" in validation["changed_artifact_error"]


def test_support_delegate_requires_support_draft_type(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "support" / "drafts" / "wrong-type.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator support draft test",
        confidence=1.0,
        task="Create a customer-safe support draft.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_SUPPORT_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="support",
        specialist_profile="support",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(_workbench_markdown("knowledge-entry", date="2026-06-26"), encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-support-draft-wrong-type", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert validation["status"] == "REVISE"
    assert "support-draft" in validation["changed_artifact_error"]


def test_operator_workbench_delegate_preexisting_markdown_does_not_pass_marker_only(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "marketing" / "team-runs" / "stale-campaign-sprint.md"
    _write_valid_team_run(artifact)
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench test",
        confidence=1.0,
        task="Create a campaign sprint pack.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
    )

    def fake_delegate(args, **kwargs):
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-workbench-stale", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert validation["status"] == "REVISE"
    assert "No changed workbench artifact" in validation["changed_artifact_error"]


def test_marketing_team_delegate_requires_changed_team_run_artifact(tmp_path: Path, monkeypatch) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    _write_valid_workbench_contract(workbench)
    artifact = workbench / "content" / "social" / "valid-social-draft.md"
    monkeypatch.setenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", str(tmp_path / "registry.json"))
    monkeypatch.setattr(mod, "_is_git_worktree", lambda path: True)
    monkeypatch.setattr(mod, "_changed_upload_candidates", lambda roots: [artifact])

    decision = mod.QwenCodexRouterDecision(
        route=mod.ROUTE_DELEGATE_CODEX,
        reason="operator workbench test",
        confidence=1.0,
        task="Create a marketing team run.",
        workdir=str(workbench),
        expected_marker="HERMES_CODEX_WORKBENCH_DONE",
        tool_args=_operator_workbench_validation_tool_args(workbench),
        specialist_agent_id="marketing-team",
        specialist_profile="marketing-team",
    )

    def fake_delegate(args, **kwargs):
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(_workbench_markdown("social-draft-pack", date="2026-06-26"), encoding="utf-8")
        marker = args["expected_marker"]
        return {"output": marker, "codex_delegate": {"expected_marker": marker, "expected_marker_found": True}}

    result = asyncio.run(
        mod.execute_router_decision(decision, session_key="session-marketing-team-wrong-artifact", delegate_handler=fake_delegate)
    )

    validation = result["tools"][1]["result"]["operator_workbench_validation"]
    assert result["orchestrator"]["route"] == mod.ROUTE_HOLD_FOR_HUMAN
    assert validation["status"] == "REVISE"
    assert "marketing/team-runs" in validation["changed_artifact_error"]


def test_changed_upload_candidates_expands_untracked_directories(tmp_path: Path) -> None:
    mod = _load_orchestrator()
    workbench = tmp_path / "operator-workbench"
    artifact = workbench / "marketing" / "team-runs" / "new-campaign-sprint.md"
    artifact.parent.mkdir(parents=True)
    artifact.write_text(_workbench_markdown("campaign-sprint-pack", date="2026-06-26"), encoding="utf-8")
    subprocess.run(
        ["git", "init"],
        cwd=workbench,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    candidates = mod._changed_upload_candidates([workbench])

    assert artifact.resolve() in {path.resolve() for path in candidates}
