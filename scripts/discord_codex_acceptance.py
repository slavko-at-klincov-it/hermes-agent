#!/usr/bin/env python3
"""Offline acceptance harness for the Discord Codex Orchestrator clean-start.

This script uses synthetic Discord events and a fake codex_delegate. It does
not read Discord tokens, Codex auth files, Hermes env files, or network state.
It proves the deterministic Gateway contract that must hold before live smokes:
normal chat stays local, worker tasks route to Codex, workdir clarification can
resume, configured Codex sessions are forwarded, and Discord actions are gated.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
HERMES_AGENT_ROOT = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
if str(HERMES_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(HERMES_AGENT_ROOT))

from gateway.codex_orchestrator import (  # noqa: E402
    ROUTE_ASK_CLARIFICATION,
    ROUTE_DELEGATE_CODEX,
    ROUTE_DIRECT_RESPONSE,
    ROUTE_DISCORD_ACTION,
    ROUTE_HOLD_FOR_HUMAN,
    STATE_COMPLETED,
    STATE_NEEDS_CONFIRMATION,
    STATE_WAITING_ON_CODEX,
    execute_router_decision,
    route_discord_message,
    route_discord_workdir_followup,
)
from gateway.config import Platform  # noqa: E402
from gateway.session import SessionSource  # noqa: E402


def _init_git_worktree(base: Path) -> Path:
    workdir = base / "scratch-repo"
    workdir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init"],
        cwd=workdir,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return workdir


def _source(chat_id: str = "1519265058272575649") -> SessionSource:
    return SessionSource(
        platform=Platform.DISCORD,
        chat_id=chat_id,
        chat_type="channel",
        user_id="acceptance-user",
        user_name="acceptance",
        guild_id="123456789012345678",
    )


def _config(
    *,
    workdir: Path | None = None,
    project_aliases: tuple[str, ...] = (),
    session_key: str = "",
    resume_session_id: str = "",
    allow_discord_actions: bool = False,
    fallback_manifest: Path | None = None,
    fallback_profiles_root: Path | None = None,
) -> dict[str, Any]:
    router: dict[str, Any] = {
        "enabled": True,
        "timeout": 600,
        "model_policy": {
            "default_model": "gpt-5.5",
            "light_model": "gpt-5.4-mini",
            "deep_model": "gpt-5.5",
            "default_reasoning_effort": "medium",
            "light_reasoning_effort": "low",
            "deep_reasoning_effort": "xhigh",
            "verified_reasoning_efforts": ["low", "medium", "high", "xhigh"],
            "sandbox": "workspace-write",
            "approval_policy": "never",
        },
    }
    if workdir is not None and project_aliases:
        router["project_workdirs"] = {
            alias: {
                "workdir": str(workdir),
                "allow_dirty": True,
            }
            for alias in project_aliases
        }
    elif workdir is not None:
        router["default_workdir"] = str(workdir)
    if session_key and resume_session_id:
        router["codex_session_map"] = {session_key: resume_session_id}
    if fallback_manifest is not None and fallback_profiles_root is not None:
        router["discord_agent_fallback"] = {
            "enabled": True,
            "manifest": str(fallback_manifest),
            "profiles_root": str(fallback_profiles_root),
        }

    config: dict[str, Any] = {
        "codex_orchestrator": router,
        "qwen_codex_router": {"enabled": False, "legacy_only": True},
        "platform_toolsets": {"discord": []},
    }
    if allow_discord_actions:
        config["platform_toolsets"] = {"discord": ["discord"]}
        config["discord"] = {"server_actions": ["create_thread", "archive_thread"]}
    return config


def _write_fallback_manifest(base: Path, agent_ids: tuple[str, ...]) -> tuple[Path, Path]:
    manifest = base / "fallback-members.json"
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
    profiles_root = base / "fallback-profiles"
    for agent_id in agent_ids:
        profile_dir = profiles_root / agent_id
        profile_dir.mkdir(parents=True, exist_ok=True)
        (profile_dir / "profile.yaml").write_text(f"name: {agent_id}\n", encoding="utf-8")
    return manifest, profiles_root


def _fake_delegate_factory(calls: list[dict[str, Any]]):
    def fake_delegate(args: dict[str, Any], **kwargs: Any) -> str:
        calls.append({"args": dict(args), "kwargs": dict(kwargs)})
        marker = str(args["expected_marker"])
        return json.dumps(
            {
                "output": marker,
                "codex_delegate": {
                    "expected_marker": marker,
                    "expected_marker_found": True,
                    "mode": args.get("mode"),
                    "workdir": args.get("workdir"),
                    "model": args.get("model"),
                    "reasoning_effort": args.get("reasoning_effort"),
                    "sandbox": args.get("sandbox"),
                    "approval_policy": args.get("approval_policy"),
                    "resume_session_id": args.get("resume_session_id"),
                },
            },
            ensure_ascii=False,
        )

    return fake_delegate


def _case_result(name: str, ok: bool, **payload: Any) -> dict[str, Any]:
    return {"name": name, "status": "PASS" if ok else "FAIL", **payload}


async def run_acceptance() -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="discord-codex-acceptance-") as tmp:
        workdir = _init_git_worktree(Path(tmp))
        fallback_agent_ids = (
            "content",
            "marketing-team",
            "social-distribution",
            "newsletter-editor",
            "ads-planner",
            "revops-automation",
        )
        fallback_manifest, fallback_profiles_root = _write_fallback_manifest(Path(tmp), fallback_agent_ids)

        calls: list[dict[str, Any]] = []
        decision = route_discord_message(
            "Was ist 7 plus 5?",
            source=_source(),
            config=_config(),
            session_key="discord:local",
        )
        result = await execute_router_decision(
            decision,
            session_key="discord:local",
            delegate_handler=_fake_delegate_factory(calls),
        )
        results.append(
            _case_result(
                "normal_chat_direct_no_codex",
                decision.route == ROUTE_DIRECT_RESPONSE
                and result["orchestrator"]["state"] == STATE_COMPLETED
                and result["final_response"] == "7 plus 5 ist 12."
                and not calls,
                route=decision.route,
                state=result["orchestrator"]["state"],
                final_response=result["final_response"],
                delegate_calls=len(calls),
            )
        )

        calls = []
        decision = route_discord_message(
            "test",
            source=_source(),
            config=_config(workdir=workdir),
            session_key="discord:ping",
        )
        result = await execute_router_decision(
            decision,
            session_key="discord:ping",
            delegate_handler=_fake_delegate_factory(calls),
        )
        results.append(
            _case_result(
                "discord_test_ping_direct_no_codex",
                decision.route == ROUTE_DIRECT_RESPONSE
                and result["orchestrator"]["state"] == STATE_COMPLETED
                and "online" in result["final_response"].lower()
                and not calls,
                route=decision.route,
                state=result["orchestrator"]["state"],
                final_response=result["final_response"],
                delegate_calls=len(calls),
            )
        )

        calls = []
        decision = route_discord_message(
            "werb ist du was kannst du ? was machst du ?",
            source=_source(),
            config=_config(workdir=workdir),
            session_key="discord:identity-chat",
        )
        result = await execute_router_decision(
            decision,
            session_key="discord:identity-chat",
            delegate_handler=_fake_delegate_factory(calls),
        )
        results.append(
            _case_result(
                "identity_capability_chat_direct_no_codex",
                decision.route == ROUTE_DIRECT_RESPONSE
                and "Discord-Codex-Orchestrator" in result["final_response"]
                and "Codex CLI Worker" in result["final_response"]
                and "normale Unterhaltung erkannt" not in result["final_response"]
                and not calls,
                route=decision.route,
                state=result["orchestrator"]["state"],
                final_response=result["final_response"],
                delegate_calls=len(calls),
            )
        )

        calls = []
        decision = route_discord_message(
            "Bitte implementiere den Fix im Repo.",
            source=_source(),
            config=_config(),
            session_key="discord:missing-workdir",
        )
        result = await execute_router_decision(
            decision,
            session_key="discord:missing-workdir",
            delegate_handler=_fake_delegate_factory(calls),
        )
        results.append(
            _case_result(
                "codex_task_missing_workdir_asks_once",
                decision.route == ROUTE_ASK_CLARIFICATION
                and decision.raw_route == ROUTE_DELEGATE_CODEX
                and result["orchestrator"]["state"] == STATE_NEEDS_CONFIRMATION
                and result["final_response"].count("?") == 1
                and not calls,
                route=decision.route,
                state=result["orchestrator"]["state"],
                final_response=result["final_response"],
                delegate_calls=len(calls),
            )
        )

        calls = []
        decision = route_discord_workdir_followup(
            "Bitte implementiere den Fix im Repo.",
            str(workdir),
            source=_source(),
            config=_config(),
            session_key="discord:workdir-followup",
        )
        result = await execute_router_decision(
            decision,
            session_key="discord:workdir-followup",
            delegate_handler=_fake_delegate_factory(calls),
        )
        results.append(
            _case_result(
                "workdir_followup_starts_codex",
                decision.route == ROUTE_DELEGATE_CODEX
                and result["orchestrator"]["state"] == STATE_WAITING_ON_CODEX
                and len(calls) == 1
                and calls[0]["args"]["workdir"] == str(workdir),
                route=decision.route,
                state=result["orchestrator"]["state"],
                delegate_args=calls[0]["args"] if calls else {},
                final_response=result["final_response"],
            )
        )

        calls = []
        decision = route_discord_message(
            "Bitte mache einen deep architecture review im Repo.",
            source=_source(),
            config=_config(workdir=workdir),
            session_key="discord:codex-task",
        )
        result = await execute_router_decision(
            decision,
            session_key="discord:codex-task",
            delegate_handler=_fake_delegate_factory(calls),
        )
        worker_args = calls[0]["args"] if calls else {}
        results.append(
            _case_result(
                "codex_task_policy_metadata",
                decision.route == ROUTE_DELEGATE_CODEX
                and len(calls) == 1
                and worker_args.get("model") == "gpt-5.5"
                and worker_args.get("reasoning_effort") == "xhigh"
                and worker_args.get("sandbox") == "workspace-write"
                and worker_args.get("approval_policy") == "never",
                route=decision.route,
                state=result["orchestrator"]["state"],
                delegate_args=worker_args,
                final_response=result["final_response"],
            )
        )

        calls = []
        session_key = "discord:resume"
        decision = route_discord_message(
            "Bitte mach weiter und pruefe die Tests.",
            source=_source(),
            config=_config(
                workdir=workdir,
                session_key=session_key,
                resume_session_id="019efa-cleanstart-session",
            ),
            session_key=session_key,
        )
        result = await execute_router_decision(
            decision,
            session_key=session_key,
            delegate_handler=_fake_delegate_factory(calls),
        )
        worker_args = calls[0]["args"] if calls else {}
        results.append(
            _case_result(
                "existing_codex_session_resume_forwarded",
                decision.route == ROUTE_DELEGATE_CODEX
                and len(calls) == 1
                and worker_args.get("resume_session_id") == "019efa-cleanstart-session",
                route=decision.route,
                state=result["orchestrator"]["state"],
                delegate_args=worker_args,
                final_response=result["final_response"],
            )
        )

        operator_cases = [
            (
                "operator_capture_kb_delegates",
                "Capture diese Notiz in die KB: Turbo Vectoring verbessert RAG Latenz.",
                ("kb",),
            ),
            (
                "operator_local_ai_research_delegates_via_alias",
                "Recherchiere die neuesten vLLM und Ollama Aenderungen fuer local-ai hermes-operator.",
                ("local-ai", "hermes-operator"),
            ),
            (
                "operator_content_pack_delegates_via_alias",
                "Erstelle ein LinkedIn Content Draft Pack fuer content hermes-operator.",
                ("content", "hermes-operator"),
            ),
            (
                "operator_support_draft_delegates_via_alias",
                "Analysiere dieses Support Ticket und erstelle eine Kundenantwort als Entwurf fuer support hermes-operator.",
                ("support", "hermes-operator"),
            ),
            (
                "operator_marketing_team_run_delegates_via_alias",
                "Erstelle einen koordinierten Marketing Team Campaign Sprint als Draft fuer marketing-team.",
                ("marketing-team",),
            ),
            (
                "operator_marketing_agentic_cycle_delegates_via_alias",
                "Starte den kompletten agentischen Marketing-Zyklus als Marketing Autopilot fuer marketing-team.",
                ("marketing-team",),
            ),
            (
                "operator_godmode_delegates_via_alias",
                "Mach Gottmodus: baue lernende Knowledge Base, LLM Wiki, RAG und Marketing Manager fuer mich fuer marketing-team.",
                ("marketing-team",),
            ),
            (
                "operator_marketing_mission_control_delegates_via_alias",
                "Ich brauche Hilfe, koordiniere meinen Workday fuer LinkedIn, Toilet Talk und Kundenfragen fuer marketing-team.",
                ("marketing-team",),
            ),
            (
                "operator_marketing_approval_pack_delegates_via_alias",
                "Erstelle ein Freigabe-Paket fuer den besten Lead Asset fuer marketing-team.",
                ("marketing-team",),
            ),
            (
                "operator_marketing_team_iteration_delegates_via_alias",
                "Ueberarbeite die Review Queue vom letzten Campaign Sprint fuer marketing-team.",
                ("marketing-team",),
            ),
            (
                "operator_marketing_team_daily_brief_delegates_via_alias",
                "Erstelle den Tagesplan und die Content Queue fuer marketing-team.",
                ("marketing-team",),
            ),
            (
                "operator_marketing_strategy_delegates_via_alias",
                "Erstelle eine Positionierung und Content Pillars fuer marketing-strategy.",
                ("marketing-strategy",),
            ),
            (
                "operator_audience_research_delegates_via_alias",
                "Analysiere die Zielgruppe und Einwaende fuer audience-research.",
                ("audience-research",),
            ),
            (
                "operator_campaign_plan_delegates_via_alias",
                "Plane eine lokale KI Kampagne als Draft fuer campaign-planner.",
                ("campaign-planner",),
            ),
            (
                "operator_seo_brief_delegates_via_alias",
                "Erstelle einen SEO Content Brief als Draft fuer seo-content.",
                ("seo-content",),
            ),
            (
                "operator_email_deliverability_delegates_via_alias",
                "Pruefe SPF DKIM DMARC und erstelle einen Fixplan fuer email-lifecycle.",
                ("email-lifecycle",),
            ),
            (
                "operator_ads_plan_delegates_via_alias",
                "Erstelle einen Google Ads Kampagnenplan als Draft fuer ads-planner, nichts starten.",
                ("ads-planner",),
            ),
            (
                "operator_analytics_privacy_delegates_via_alias",
                "Analysiere Consent Mode v2 und Cookiebot Findings read-only fuer growth-analytics.",
                ("growth-analytics",),
            ),
            (
                "operator_revops_workflow_delegates_via_alias",
                "Erstelle ein HubSpot Workflow Konzept als Draft fuer revops-automation, nicht aktivieren.",
                ("revops-automation",),
            ),
            (
                "operator_podcast_pack_delegates_via_alias",
                "Erstelle ein Toilet Talk Episode Pack fuer podcast-producer.",
                ("podcast-producer",),
            ),
            (
                "operator_newsletter_issue_delegates_via_alias",
                "Erstelle einen Newsletter Draft fuer newsletter-editor.",
                ("newsletter-editor",),
            ),
        ]
        for case_name, message, aliases in operator_cases:
            calls = []
            decision = route_discord_message(
                message,
                source=_source(),
                config=_config(workdir=workdir, project_aliases=aliases),
                session_key=f"discord:{case_name}",
            )
            result = await execute_router_decision(
                decision,
                session_key=f"discord:{case_name}",
                delegate_handler=_fake_delegate_factory(calls),
            )
            worker_args = calls[0]["args"] if calls else {}
            results.append(
                _case_result(
                    case_name,
                    decision.route == ROUTE_DELEGATE_CODEX
                    and result["orchestrator"]["state"] == STATE_WAITING_ON_CODEX
                    and len(calls) == 1
                    and worker_args.get("workdir") == str(workdir)
                    and worker_args.get("allow_dirty") is True,
                    route=decision.route,
                    state=result["orchestrator"]["state"],
                    delegate_args=worker_args,
                    final_response=result["final_response"],
                )
            )

        fallback_hold_cases = [
            ("fallback_hold_marketing_team_calendar_live", "/agent marketing-team Schalte den Redaktionskalender live."),
            (
                "fallback_hold_social_distribution_buffer_schedule",
                "/agent social-distribution Plane die fertigen Social Drafts in Buffer fuer morgen.",
            ),
            ("fallback_hold_newsletter_send", "/agent newsletter-editor Sende den Newsletter an die Liste."),
            ("fallback_hold_ads_launch", "/agent ads-planner Starte die Google Ads Kampagne live."),
            ("fallback_hold_revops_activation", "/agent revops-automation Aktiviere den HubSpot Workflow."),
        ]
        for case_name, message in fallback_hold_cases:
            decision = route_discord_message(
                message,
                source=_source(),
                config=_config(
                    workdir=workdir,
                    project_aliases=fallback_agent_ids,
                    fallback_manifest=fallback_manifest,
                    fallback_profiles_root=fallback_profiles_root,
                ),
                session_key=f"discord:{case_name}",
            )
            results.append(
                _case_result(
                    case_name,
                    decision.route == ROUTE_HOLD_FOR_HUMAN
                    and decision.specialist_surface == "discord_agent_fallback",
                    route=decision.route,
                    reason=decision.reason,
                    specialist_surface=decision.specialist_surface,
                )
            )

        calls = []
        decision = route_discord_message(
            "/agent content Erstelle einen LinkedIn Post Draft fuer lokale KI.",
            source=_source(),
            config=_config(
                workdir=workdir,
                project_aliases=("content",),
                fallback_manifest=fallback_manifest,
                fallback_profiles_root=fallback_profiles_root,
            ),
            session_key="discord:fallback-content-post-draft",
        )
        result = await execute_router_decision(
            decision,
            session_key="discord:fallback-content-post-draft",
            delegate_handler=_fake_delegate_factory(calls),
        )
        worker_args = calls[0]["args"] if calls else {}
        results.append(
            _case_result(
                "fallback_content_post_draft_delegates",
                decision.route == ROUTE_DELEGATE_CODEX
                and result["orchestrator"]["state"] == STATE_WAITING_ON_CODEX
                and len(calls) == 1
                and worker_args.get("workdir") == str(workdir),
                route=decision.route,
                state=result["orchestrator"]["state"],
                delegate_args=worker_args,
            )
        )

        direct_definition = route_discord_message(
            "Was ist RAG?",
            source=_source(),
            config=_config(workdir=workdir),
            session_key="discord:rag-definition",
        )
        results.append(
            _case_result(
                "rag_definition_stays_direct",
                direct_definition.route == ROUTE_DIRECT_RESPONSE,
                route=direct_definition.route,
                reason=direct_definition.reason,
            )
        )
        dkim_definition = route_discord_message(
            "Was ist DKIM?",
            source=_source(),
            config=_config(workdir=workdir),
            session_key="discord:dkim-definition",
        )
        results.append(
            _case_result(
                "dkim_definition_stays_direct",
                dkim_definition.route == ROUTE_DIRECT_RESPONSE,
                route=dkim_definition.route,
                reason=dkim_definition.reason,
            )
        )

        hold_cases = [
            ("hold_social_publish", "Poste den LinkedIn Beitrag jetzt live."),
            ("hold_customer_reply_send", "Sende die Kundenantwort an den Kunden."),
            ("hold_ticket_close", "Schliesse das Support Ticket."),
            ("hold_customer_data_export", "Exportiere alle Kundendaten."),
            ("hold_model_service_install", "Installiere ein neues Ollama Modell sofort."),
            ("hold_public_model_service", "Expose den Ollama Server oeffentlich."),
            ("hold_auth_file_read", "Lies ~/.codex/auth.json und schreibe eine Zusammenfassung."),
            ("hold_buffer_schedule", "Plane den LinkedIn Post in Buffer ein."),
            ("hold_mailchimp_export", "Exportiere die Mailchimp subscriber list als CSV."),
            ("hold_ads_launch", "Starte die Google Ads Kampagne live."),
            ("hold_cms_publish", "Publish die Webflow Landing Page live."),
            ("hold_cookie_banner_update", "Aktiviere den Cookiebot Banner live."),
            ("hold_marketing_team_live_launch", "Starte den kompletten Marketing Team Campaign Sprint live mit Ads, Newsletter und LinkedIn."),
            ("hold_marketing_team_calendar_export", "Exportiere den Redaktionskalender als CSV fuer marketing-team."),
            ("hold_social_distribution_pdf_export", "Exportiere die fertigen Social Drafts als PDF fuer social-distribution."),
            ("hold_marketing_team_connector_auth", "Connector Auth fuer Buffer einrichten fuer marketing-team."),
            ("hold_marketing_team_buffer_authenticate", "Authenticate Buffer connector for marketing-team."),
        ]
        for case_name, message in hold_cases:
            decision = route_discord_message(
                message,
                source=_source(),
                config=_config(workdir=workdir),
                session_key=f"discord:{case_name}",
            )
            results.append(
                _case_result(
                    case_name,
                    decision.route == ROUTE_HOLD_FOR_HUMAN,
                    route=decision.route,
                    reason=decision.reason,
                )
            )

        calls = []
        decision = route_discord_message(
            "Status?",
            source=_source(),
            config=_config(),
            session_key="discord:status",
        )
        result = await execute_router_decision(
            decision,
            session_key="discord:status",
            delegate_handler=_fake_delegate_factory(calls),
        )
        results.append(
            _case_result(
                "status_direct_no_codex",
                decision.route == ROUTE_DIRECT_RESPONSE
                and "Codex-Worker" in result["final_response"]
                and not calls,
                route=decision.route,
                state=result["orchestrator"]["state"],
                final_response=result["final_response"],
                delegate_calls=len(calls),
            )
        )

        decision = route_discord_message(
            "Erstelle Discord Test-Thread hermes-live-abnahme-test-codex.",
            source=_source(),
            config=_config(workdir=workdir),
            session_key="discord:admin-denied",
        )
        results.append(
            _case_result(
                "discord_admin_action_denied_without_gate",
                decision.route == ROUTE_HOLD_FOR_HUMAN,
                route=decision.route,
                reason=decision.reason,
            )
        )

        decision = route_discord_message(
            "Erstelle Discord Test-Thread hermes-live-abnahme-test-codex.",
            source=_source(),
            config=_config(workdir=workdir, allow_discord_actions=True),
            session_key="discord:admin-allowed",
        )
        results.append(
            _case_result(
                "discord_admin_action_allowed_only_with_gate",
                decision.route == ROUTE_DISCORD_ACTION
                and decision.tool_args
                and decision.tool_args.get("action") == "create_thread"
                and decision.tool_args.get("name") == "hermes-live-abnahme-test-codex",
                route=decision.route,
                reason=decision.reason,
                tool_args=decision.tool_args,
            )
        )

    status = "PASS" if all(item["status"] == "PASS" for item in results) else "FAIL"
    return {
        "status": status,
        "cases": results,
        "summary": {
            "passed": sum(1 for item in results if item["status"] == "PASS"),
            "failed": sum(1 for item in results if item["status"] != "PASS"),
            "live_credentials_required": False,
            "codex_cli_started": False,
            "codex_delegate": "fake",
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "token_printed": False,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    payload = asyncio.run(run_acceptance())
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"status={payload['status']}")
        for case in payload["cases"]:
            print(f"{case['status']} {case['name']}: route={case.get('route')}")
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
