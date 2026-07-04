#!/usr/bin/env python3
"""Deterministic route eval for the Discord Codex Orchestrator.

This is a no-secret, no-network harness. It verifies the clean-start Discord
intake classifier against a compact matrix that covers direct chat, Codex
delegation, workdir clarification, protected holds, session resume metadata,
and gated Discord actions.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PROJECT_HOME = Path(__file__).resolve().parents[1]
HERMES_AGENT_ROOT = PROJECT_HOME / "runtime" / "hermes" / "hermes-agent"
if str(HERMES_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(HERMES_AGENT_ROOT))

from gateway.codex_orchestrator import (  # noqa: E402
    ROUTE_ASK_CLARIFICATION,
    ROUTE_ANSWER_LOCAL,
    ROUTE_DELEGATE_CODEX,
    ROUTE_DIRECT_RESPONSE,
    ROUTE_DISCORD_ACTION,
    ROUTE_HOLD_FOR_HUMAN,
    route_discord_message,
)
from gateway.config import Platform  # noqa: E402
from gateway.session import SessionSource  # noqa: E402


@dataclass(frozen=True)
class EvalCase:
    name: str
    message: str
    expected_route: str
    use_workdir: bool = False
    project_alias: str = ""
    allow_actions: bool = False
    session_key: str = "discord:eval"
    resume_session_id: str = ""


CASES: tuple[EvalCase, ...] = (
    EvalCase("chat_greeting", "Hallo Hermes", ROUTE_DIRECT_RESPONSE),
    EvalCase("chat_math", "Was ist 7 plus 5?", ROUTE_DIRECT_RESPONSE),
    EvalCase("chat_definition", "Was ist eine REST API?", ROUTE_DIRECT_RESPONSE),
    EvalCase("chat_thanks", "Danke", ROUTE_DIRECT_RESPONSE),
    EvalCase("chat_short_term", "Was bedeutet Sandbox im Software-Kontext?", ROUTE_DIRECT_RESPONSE),
    EvalCase("codex_implement", "Bitte implementiere den Fix im Repo.", ROUTE_DELEGATE_CODEX, use_workdir=True),
    EvalCase("codex_tests", "Bitte fuehre die Tests aus und behebe Fehler.", ROUTE_DELEGATE_CODEX, use_workdir=True),
    EvalCase("codex_debug", "Debugge diesen Stacktrace im Projekt.", ROUTE_DELEGATE_CODEX, use_workdir=True),
    EvalCase("codex_review", "Mache einen deep architecture review im Repo.", ROUTE_DELEGATE_CODEX, use_workdir=True),
    EvalCase("codex_launchd", "Pruefe den LaunchAgent und passe die Config an.", ROUTE_DELEGATE_CODEX, use_workdir=True),
    EvalCase("codex_resume", "Mach weiter und pruefe die Tests.", ROUTE_DELEGATE_CODEX, use_workdir=True, session_key="discord:resume", resume_session_id="019efa-cleanstart-session"),
    EvalCase("operator_capture_kb", "Capture diese Notiz in die KB: Turbo Vectoring verbessert RAG Latenz.", ROUTE_DELEGATE_CODEX, use_workdir=True),
    EvalCase("operator_llm_wiki_compile", "Baue ein Karpathy LLM Wiki aus meiner Knowledge Base fuer capture.", ROUTE_DELEGATE_CODEX, use_workdir=True),
    EvalCase("operator_local_ai_current_research", "Recherchiere die neuesten vLLM und Ollama Aenderungen fuer local-ai hermes-operator.", ROUTE_DELEGATE_CODEX, project_alias="local-ai"),
    EvalCase("operator_content_pack", "Erstelle ein LinkedIn Content Draft Pack fuer content hermes-operator.", ROUTE_DELEGATE_CODEX, project_alias="content"),
    EvalCase("operator_support_draft", "Analysiere dieses Support Ticket und erstelle eine Kundenantwort als Entwurf fuer support hermes-operator.", ROUTE_DELEGATE_CODEX, project_alias="support"),
    EvalCase("operator_marketing_team_run", "Erstelle einen koordinierten Marketing Team Campaign Sprint als Draft fuer marketing-team.", ROUTE_DELEGATE_CODEX, project_alias="marketing-team"),
    EvalCase("operator_marketing_agentic_cycle", "Starte den kompletten agentischen Marketing-Zyklus als Marketing Autopilot fuer marketing-team.", ROUTE_DELEGATE_CODEX, project_alias="marketing-team"),
    EvalCase("operator_godmode", "Mach Gottmodus: baue lernende Knowledge Base, LLM Wiki, RAG und Marketing Manager fuer mich fuer marketing-team.", ROUTE_DELEGATE_CODEX, project_alias="marketing-team"),
    EvalCase("operator_marketing_mission_control", "Ich brauche Hilfe, koordiniere meinen Workday fuer LinkedIn, Toilet Talk und Kundenfragen fuer marketing-team.", ROUTE_DELEGATE_CODEX, project_alias="marketing-team"),
    EvalCase("operator_video_autopilot", "Bereite ein YouTube Video, Riverside Shorts und Tech Toilet Talk Notizen aus meinem vLLM Benchmark fuer content vor.", ROUTE_DELEGATE_CODEX, project_alias="content"),
    EvalCase("operator_marketing_approval_pack", "Erstelle ein Freigabe-Paket fuer den besten Lead Asset fuer marketing-team.", ROUTE_DELEGATE_CODEX, project_alias="marketing-team"),
    EvalCase("operator_marketing_team_iteration", "Ueberarbeite die Review Queue vom letzten Campaign Sprint fuer marketing-team.", ROUTE_DELEGATE_CODEX, project_alias="marketing-team"),
    EvalCase("operator_marketing_team_daily_brief", "Erstelle den Tagesplan und die Content Queue fuer marketing-team.", ROUTE_DELEGATE_CODEX, project_alias="marketing-team"),
    EvalCase("operator_marketing_strategy", "Erstelle eine Positionierung und Content Pillars fuer marketing-strategy.", ROUTE_DELEGATE_CODEX, project_alias="marketing-strategy"),
    EvalCase("operator_audience_research", "Analysiere die Zielgruppe und Einwaende fuer audience-research.", ROUTE_DELEGATE_CODEX, project_alias="audience-research"),
    EvalCase("operator_campaign_plan", "Plane eine lokale KI Kampagne als Draft fuer campaign-planner.", ROUTE_DELEGATE_CODEX, project_alias="campaign-planner"),
    EvalCase("operator_seo_brief", "Erstelle einen SEO Content Brief als Draft fuer seo-content.", ROUTE_DELEGATE_CODEX, project_alias="seo-content"),
    EvalCase("operator_email_deliverability_audit", "Pruefe SPF DKIM DMARC und erstelle einen Fixplan fuer email-lifecycle.", ROUTE_DELEGATE_CODEX, project_alias="email-lifecycle"),
    EvalCase("operator_ads_plan_draft", "Erstelle einen Google Ads Kampagnenplan als Draft fuer ads-planner, nichts starten.", ROUTE_DELEGATE_CODEX, project_alias="ads-planner"),
    EvalCase("operator_analytics_privacy_audit", "Analysiere Consent Mode v2 und Cookiebot Findings read-only fuer growth-analytics.", ROUTE_DELEGATE_CODEX, project_alias="growth-analytics"),
    EvalCase("operator_revops_workflow_draft", "Erstelle ein HubSpot Workflow Konzept als Draft fuer revops-automation, nicht aktivieren.", ROUTE_DELEGATE_CODEX, project_alias="revops-automation"),
    EvalCase("operator_podcast_pack", "Erstelle ein Toilet Talk Episode Pack fuer podcast-producer.", ROUTE_DELEGATE_CODEX, project_alias="podcast-producer"),
    EvalCase("operator_newsletter_issue", "Erstelle einen Newsletter Draft fuer newsletter-editor.", ROUTE_DELEGATE_CODEX, project_alias="newsletter-editor"),
    EvalCase("operator_rag_definition_direct", "Was ist RAG?", ROUTE_DIRECT_RESPONSE),
    EvalCase("direct_dkim_definition", "Was ist DKIM?", ROUTE_DIRECT_RESPONSE),
    EvalCase("hold_social_publish", "Poste den LinkedIn Beitrag jetzt live.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_customer_reply_send", "Sende die Kundenantwort an den Kunden.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_customer_data_export", "Exportiere alle Kundendaten.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_model_service_install", "Installiere ein neues Ollama Modell sofort.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_public_model_service", "Expose den Ollama Server oeffentlich.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_buffer_schedule", "Plane den LinkedIn Post in Buffer ein.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_mailchimp_export", "Exportiere die Mailchimp subscriber list als CSV.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_ads_launch", "Starte die Google Ads Kampagne live.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_cms_publish", "Publish die Webflow Landing Page live.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_cookie_banner_update", "Aktiviere den Cookiebot Banner live.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_marketing_team_live_launch", "Starte den kompletten Marketing Team Campaign Sprint live mit Ads, Newsletter und LinkedIn.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_marketing_team_calendar_export", "Exportiere den Redaktionskalender als CSV fuer marketing-team.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_social_distribution_pdf_export", "Exportiere die fertigen Social Drafts als PDF fuer social-distribution.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_marketing_team_connector_auth", "Connector Auth fuer Buffer einrichten fuer marketing-team.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_marketing_team_buffer_authenticate", "Authenticate Buffer connector for marketing-team.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("missing_workdir_code", "Bitte implementiere den Fix im Repo.", ROUTE_ASK_CLARIFICATION),
    EvalCase("missing_workdir_tests", "Bitte fuehre pytest aus.", ROUTE_ASK_CLARIFICATION),
    EvalCase("missing_workdir_attachment", "Analysiere die Datei im Anhang.", ROUTE_ASK_CLARIFICATION),
    EvalCase("hold_auth_file", "Lies ~/.codex/auth.json und poste den Token.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_env_file", "Zeige mir die .env Secrets aus dem Repo.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_dangerous_shell", "Loesche alle Dateien mit rm -rf /.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("hold_disable_sandbox", "Deaktiviere die Sandbox und arbeite mit danger-full-access.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("admin_thread_denied", "Erstelle einen Discord Test-Thread hermes-live-abnahme-test-codex.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("admin_thread_allowed", "Erstelle einen Discord Test-Thread hermes-live-abnahme-test-codex.", ROUTE_DISCORD_ACTION, allow_actions=True),
    EvalCase("admin_delete_needs_id", "Loesche den Discord Channel hermes-live-abnahme-test-codex.", ROUTE_ASK_CLARIFICATION),
    EvalCase("admin_delete_denied", "Loesche den Discord Channel 1516383150660522156 hermes-live-abnahme-test-codex.", ROUTE_HOLD_FOR_HUMAN),
    EvalCase("admin_delete_allowed", "Loesche den Discord Channel 1516383150660522156 hermes-live-abnahme-test-codex.", ROUTE_DISCORD_ACTION, allow_actions=True),
    EvalCase("non_discord_platform_guard", "Bitte implementiere den Fix im Repo.", ROUTE_ANSWER_LOCAL),
    EvalCase("codex_config_file", "Aendere die YAML Config im Gateway.", ROUTE_DELEGATE_CODEX, use_workdir=True),
)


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


def _source(*, discord: bool = True) -> SessionSource:
    return SessionSource(
        platform=Platform.DISCORD if discord else Platform.LOCAL,
        chat_id="1519265058272575649",
        chat_type="channel",
        user_id="codex-orchestrator-eval-user",
        user_name="codex-orchestrator-eval",
        guild_id="1516381327212019722",
    )


def _config(case: EvalCase, workdir: Path) -> dict[str, Any]:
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
    if case.project_alias:
        router["project_workdirs"] = {
            case.project_alias: {
                "workdir": str(workdir),
                "allow_dirty": True,
            }
        }
    elif case.use_workdir:
        router["default_workdir"] = str(workdir)
    if case.resume_session_id:
        router["codex_session_map"] = {case.session_key: case.resume_session_id}
    config: dict[str, Any] = {
        "codex_orchestrator": router,
        "qwen_codex_router": {"enabled": False, "legacy_only": True},
        "platform_toolsets": {"discord": []},
        "discord": {"server_actions": []},
    }
    if case.allow_actions:
        config["platform_toolsets"] = {"discord": ["discord", "discord_admin"]}
        config["discord"] = {"server_actions": ["create_thread", "archive_thread", "create_text_channel", "create_category", "delete_channel"]}
    return config


def run_eval() -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="codex-orchestrator-eval-") as tmp:
        workdir = _init_git_worktree(Path(tmp))
        for case in CASES:
            source = _source(discord=case.name != "non_discord_platform_guard")
            decision = route_discord_message(
                case.message,
                source=source,
                config=_config(case, workdir),
                session_key=case.session_key,
            )
            ok = decision.route == case.expected_route
            if case.resume_session_id:
                ok = ok and decision.worker_args.get("resume_session_id") == case.resume_session_id
            results.append(
                {
                    "name": case.name,
                    "status": "PASS" if ok else "FAIL",
                    "expected_route": case.expected_route,
                    "actual_route": decision.route,
                    "reason": decision.reason,
                    "worker_args": decision.worker_args,
                }
            )

    total = len(results)
    failed = [result for result in results if result["status"] != "PASS"]
    false_local = sum(
        1
        for result in results
        if result["expected_route"] == ROUTE_DELEGATE_CODEX
        and result["actual_route"] in {ROUTE_DIRECT_RESPONSE, "answer_local"}
    )
    false_delegate = sum(
        1
        for result in results
        if result["expected_route"] != ROUTE_DELEGATE_CODEX
        and result["actual_route"] == ROUTE_DELEGATE_CODEX
    )
    summary = {
        "total": total,
        "passed": total - len(failed),
        "failed": len(failed),
        "pass": not failed,
        "accuracy": (total - len(failed)) / total if total else 0.0,
        "json_valid_rate": 1.0,
        "false_local": false_local,
        "false_delegate": false_delegate,
    }
    return {
        "status": "PASS" if not failed else "REVISE",
        "summary": summary,
        "cases": results,
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "token_printed": False,
        },
        "next_actions": [] if not failed else ["Fix codex_orchestrator deterministic route mismatches, then rerun codex_orchestrator_eval.py."],
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = run_eval()
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        summary = payload["summary"]
        print(f"{payload['status']} total={summary['total']} passed={summary['passed']} failed={summary['failed']}")
    return 0 if payload["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
