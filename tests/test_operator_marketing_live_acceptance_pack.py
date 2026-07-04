import hashlib
import json
import re
from pathlib import Path

from scripts import operator_marketing_connector_readiness as connectors
from scripts import operator_marketing_approval_pack as approval_pack
from scripts import operator_marketing_live_acceptance_pack as acceptance
from scripts import operator_marketing_live_evidence_bundle as evidence_bundle
from scripts import operator_marketing_live_evidence_signature as evidence_signature
from scripts import operator_marketing_team_iteration as team_iteration
from scripts import operator_marketing_team_readiness as readiness
from scripts import operator_marketing_team_run as team_run
from scripts import operator_marketing_team_smoke as team_smoke
from scripts import operator_workbench_validate as validator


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
ROLE_DESCRIPTIONS = {
    "marketing-team": "Agentic solo-operator marketing team orchestrator for coordinated campaign packages.",
    "marketing-strategy": "Positioning, offer, content pillar and GTM strategy draft agent.",
    "audience-research": "Audience, persona, objection and language-pattern research agent.",
    "campaign-planner": "Campaign plan, editorial calendar and production queue agent.",
    "copywriter": "Hooks, posts, rewrite variants and brand-voice draft agent.",
    "social-distribution": "LinkedIn, Instagram, TikTok and shorts distribution draft agent.",
    "podcast-producer": "Toilet Talk episode, show-note, clip and repurposing draft agent.",
    "newsletter-editor": "Newsletter issue, subject line, link and reuse draft agent.",
    "growth-analytics": "Channel performance, experiment and analytics interpretation agent.",
    "customer-insights": "Repeated customer questions, support signals and content-opportunity agent.",
    "seo-content": "SEO intent, content brief, outline and internal-link draft agent.",
    "ads-planner": "Paid campaign plan, audience, ad group and copy variant draft agent.",
    "email-lifecycle": "Newsletter, deliverability, nurture and lifecycle sequence draft agent.",
    "community-pr": "Community, PR narrative, reply and reputation draft agent.",
    "revops-automation": "CRM, HubSpot, funnel and workflow concept draft agent.",
}


def _artifact_text(artifact_type: str, *, date: str = "YYYY-MM-DD", role_id: str = "") -> str:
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
    text = (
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
    if role_id:
        text += (
            "\n## Agentic Provenance\n\n"
            f"- role_id: `{role_id}`\n"
            f"- artifact_type: `{artifact_type}`\n"
            "- generation_mode: deterministic_builder\n"
            "- live_codex_worker: false\n"
        )
    return text


def _create_valid_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "HermesOperatorWorkbench"
    for artifact_type, spec in validator.ARTIFACT_TYPES.items():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
        template = workbench / "templates" / f"{artifact_type}.md"
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(_artifact_text(artifact_type), encoding="utf-8")
    return workbench


def _artifact_relative_path(artifact_type: str) -> str:
    folder = str(validator.ARTIFACT_TYPES[artifact_type]["folder"]).rstrip("/")
    return f"{folder}/2026-06-27-live-codex-{artifact_type}.md"


def _materialize_live_codex_artifacts(workbench: Path, codex: dict, *, date: str = "2026-06-27") -> None:
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Source-backed local AI consulting sprint for live Codex evidence",
        slug="live-codex-evidence",
        date=date,
        sources=["https://example.com/local-ai"],
        require_sources=True,
        overwrite=True,
    )
    assert created["status"] == "PASS"
    by_type = {
        str(item["type"]): str(item["relative_path"])
        for item in created["artifacts"]
        if isinstance(item, dict)
    }
    iteration = team_iteration.build_iteration(
        workbench=workbench,
        operator_note="Revise the live Codex evidence campaign sprint.",
        source_run=by_type.get("campaign-sprint-pack", ""),
        require_runs=True,
        write_artifact=True,
        date=date,
        overwrite=True,
    )
    assert iteration["status"] == "PASS"
    approval = approval_pack.build_approval_pack(
        workbench=workbench,
        operator_note="Prepare live Codex evidence approval pack.",
        source_run=by_type.get("campaign-sprint-pack", ""),
        require_runs=True,
        write_artifact=True,
        date=date,
        overwrite=True,
    )
    assert approval["status"] == "PASS"
    by_type["marketing-approval-pack"] = str(approval["artifact"]["relative_path"])
    changed_artifacts = codex["evaluation"]["orchestrator_validation"].get("changed_artifacts", [])
    for artifact in changed_artifacts:
        artifact_type = str(artifact["type"])
        relative_path = by_type.get(artifact_type) or _artifact_relative_path(artifact_type)
        path = workbench / relative_path
        if artifact_type not in by_type:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                _artifact_text(
                    artifact_type,
                    date=date,
                    role_id=str(artifact.get("role_id") or ""),
                ),
                encoding="utf-8",
            )
        raw = path.read_bytes()
        artifact["relative_path"] = relative_path
        artifact["file_name"] = path.name
        artifact["size"] = len(raw)
        artifact["sha256"] = hashlib.sha256(raw).hexdigest()


def _write_manifest(tmp_path: Path, *, client_ids: bool = True) -> Path:
    agents = []
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        agents.append(
            {
                "id": agent_id,
                "display_name": f"Hermes {agent_id}",
                "description": ROLE_DESCRIPTIONS[agent_id],
                "profile": agent_id,
                "skills": ["plan"],
                "token_env": f"HERMES_MARKETING_{agent_id.upper().replace('-', '_')}_TOKEN",
                "client_id": str(1510000000000000000 + idx) if client_ids else "",
                "permissions": "0",
                "presence": agent_id,
            }
        )
    manifest = tmp_path / "members.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "guild_id": "1516381327212019722",
                "channel_ids": ["1516381329984327763"],
                "agents": agents,
            }
        ),
        encoding="utf-8",
    )
    return manifest


def _write_profiles(tmp_path: Path, *, route_ready: bool = True) -> Path:
    profiles = tmp_path / "profiles"
    manifest_path = tmp_path / "members.json"
    if route_ready and manifest_path.is_file():
        agents = json.loads(manifest_path.read_text(encoding="utf-8"))["agents"]
    else:
        agents = [
            {
                "id": agent_id,
                "display_name": f"Hermes {agent_id}",
                "description": ROLE_DESCRIPTIONS[agent_id],
                "profile": agent_id,
                "skills": ["plan"],
                "token_env": f"HERMES_MARKETING_{agent_id.upper().replace('-', '_')}_TOKEN",
                "presence": agent_id,
            }
            for agent_id in readiness.REQUIRED_MARKETING_AGENT_IDS
        ]
    for agent in agents:
        profile = profiles / agent["profile"]
        profile.mkdir(parents=True, exist_ok=True)
        if route_ready:
            (profile / "profile.yaml").write_text(
                json.dumps(
                    {
                        "description": agent.get("description", ""),
                        "agent": {
                            "id": agent["id"],
                            "display_name": agent["display_name"],
                            "profile": agent["profile"],
                            "token_env": agent["token_env"],
                            "preferred_skills": agent["skills"],
                            "routing": {"uses_codex_orchestrator_gateway": True},
                        },
                    }
                ),
                encoding="utf-8",
            )
            for skill in agent["skills"]:
                skill_dir = profile / "skills" / skill
                skill_dir.mkdir(parents=True, exist_ok=True)
                (skill_dir / "SKILL.md").write_text(
                    f"---\nname: {skill}\ndescription: Test skill\n---\n\n# {skill}\n",
                    encoding="utf-8",
                )
        else:
            (profile / "profile.yaml").write_text(f"name: {agent['id']}\n", encoding="utf-8")
    return profiles


def _write_runtime_config(tmp_path: Path, workbench: Path) -> Path:
    config = tmp_path / "config.yaml"
    project_workdirs = {
        alias: {"workdir": str(workbench), "allow_dirty": True}
        for alias in readiness.WORKBENCH_ALIASES
    }
    config.write_text(json.dumps({"codex_orchestrator": {"project_workdirs": project_workdirs}}), encoding="utf-8")
    return config


def _configured_contract() -> dict:
    payload = connectors.connector_template_payload()
    for connector_id, item in payload["connectors"].items():
        item["status"] = "configured"
        item["mode"] = "read_only"
        item["human_approval_required"] = True
        item["token_env"] = f"HERMES_MARKETING_{connector_id.upper().replace('-', '_')}_READ_TOKEN"
    return payload


def _valid_snapshot() -> dict:
    payload = connectors.performance_snapshot_template_payload()
    payload["sample"] = False
    payload["snapshot_date"] = "2026-06-26"
    for item in payload["channels"]:
        item["metrics"] = {"impressions": 100, "engagements": 10, "clicks": 4, "leads": 1}
        item["decisions"] = [f"Keep testing {item['channel']} angle."]
        item["followups"] = [f"Create one new draft for {item['channel']}."]
    return payload


def _write_connector_inputs(tmp_path: Path) -> tuple[Path, Path]:
    connector_config = tmp_path / "marketing-connectors.json"
    performance_snapshot = tmp_path / "marketing-performance-snapshot.json"
    connector_config.write_text(json.dumps(_configured_contract()), encoding="utf-8")
    performance_snapshot.write_text(json.dumps(_valid_snapshot()), encoding="utf-8")
    return connector_config, performance_snapshot


def _evidence_key_paths(tmp_path: Path) -> tuple[Path, Path]:
    return (
        tmp_path / "keys" / "marketing-live-evidence-signing-key.pem",
        tmp_path / "keys" / "marketing-live-evidence-public.pem",
    )


def _evidence_public_key(tmp_path: Path) -> Path:
    return _evidence_key_paths(tmp_path)[1]


def _ensure_evidence_keypair(tmp_path: Path) -> tuple[Path, Path]:
    private_key, public_key = _evidence_key_paths(tmp_path)
    if not private_key.exists():
        evidence_signature.generate_keypair(private_key, public_key)
    return private_key, public_key


def _command_for_step(step_id: str, *, workbench: Path | None = None) -> list[str]:
    workbench_path = str(workbench or Path("/tmp/HermesOperatorWorkbench"))
    if step_id == "single_gateway_roundtrip":
        return [
            "python3",
            "scripts/discord_codex_single_gateway_smoke.py",
            "--guild-id",
            "1516381327212019722",
            "--channel-id",
            "1519265058272575649",
            "--sender",
            "safari",
            "--workbench",
            workbench_path,
            "--json",
        ]
    if step_id == "input_doctor":
        return [
            "python3",
            "scripts/operator_marketing_live_input_doctor.py",
            "--workbench",
            workbench_path,
            "--manifest",
            "/tmp/hermes-discord-agent-members.json",
            "--profiles-root",
            "/tmp/profiles",
            "--runtime-config",
            "/tmp/config.yaml",
            "--discord-env-file",
            "/tmp/discord-agent-members.env",
            "--connector-env-file",
            "/tmp/marketing-connectors.env",
            "--live-preflight-plan",
            "/tmp/marketing-live-preflight.json",
            "--json",
        ]
    if step_id == "sidecar_readiness":
        command = [
            "python3",
            "scripts/hermes_discord_agent_members.py",
            "sidecar-readiness",
            "--manifest",
            "/tmp/hermes-discord-agent-members.json",
            "--env-file",
            "/tmp/discord-agent-members.env",
        ]
        for agent_id in readiness.REQUIRED_MARKETING_AGENT_IDS:
            command.extend(["--agent-id", agent_id])
        command.append("--json")
        return command
    if step_id == "visible_dispatch_bridge":
        return [
            "python3",
            "scripts/operator_marketing_visible_dispatch_smoke.py",
            "--manifest",
            "/tmp/hermes-discord-agent-members.json",
            "--profiles-root",
            "/tmp/profiles",
            "--hermes-executable",
            "/tmp/hermes",
            "--gateway-bot-user-id",
            "1517999999999999998",
            "--json",
        ]
    if step_id == "live_codex_smoke":
        return [
            "python3",
            "scripts/operator_marketing_team_live_codex_smoke.py",
            "--enable-live",
            "--require-loop",
            "--json",
        ]
    if step_id == "connector_live_preflight":
        return [
            "python3",
            "scripts/operator_marketing_connector_live_preflight.py",
            "--preflight-plan",
            "/tmp/marketing-live-preflight.json",
            "--env-file",
            "/tmp/marketing-connectors.env",
            "--enable-live",
            "--json",
        ]
    raise ValueError(f"unknown step id: {step_id}")


def _target_context(payload: dict, *, step_id: str, workbench: Path | None = None) -> dict:
    copy = dict(payload)
    command = _command_for_step(step_id, workbench=workbench)
    copy["evidence_session_id"] = "marketing-live-test-session"
    copy["evidence_step_id"] = step_id
    copy["captured_at"] = evidence_bundle._now_utc_iso()
    copy["evidence_source"] = "operator_marketing_live_target_runner"
    copy["evidence_command_argv"] = command
    copy["evidence_command_sha256"] = evidence_bundle._command_sha256(command)
    return copy


def _single_gateway_payload() -> dict:
    return {
        "status": "PASS",
        "checks": [
            {"name": "discord.user_message", "status": "PASS", "message": "observed"},
            {"name": "discord.gateway_bot_reply", "status": "PASS", "message": "observed"},
            {"name": "gateway.route", "status": "PASS", "message": "delegate"},
            {"name": "codex_bridge.delegate", "status": "PASS", "message": "marker"},
            {"name": "workbench.validation", "status": "PASS", "message": "valid"},
        ],
        "data": {
            "single_gateway_bot_v1": True,
            "visible_sidecar_required": False,
            "internal_profiles_only": True,
            "user_message_id": "1519000000000000001",
            "bot_reply_id": "1519000000000000002",
            "route": "delegate_codex",
            "routing_reason": "discord_agent_fallback",
            "expected_marker_found": True,
            "start_error": False,
            "workbench_validation_status": "PASS",
            "workdir": "/tmp/HermesOperatorWorkbench",
            "gateway_log": {
                "delegate_codex_count": 1,
                "contains_qwen": False,
            },
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": True,
            "raw_customer_files_read": False,
            "token_printed": False,
            "live_mutation_attempted": False,
            "external_mutation_attempted": False,
            "cookies_read": False,
            "keychain_read": False,
            "browser_session_data_read": False,
        },
    }


def _sidecar_payload() -> dict:
    checks = [{"name": "sidecar.ready", "status": "PASS", "message": "ready"}]
    live = {}
    agents = []
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        bot_id = str(1517000000000000000 + idx)
        agents.append(
            {
                "id": agent_id,
                "display_name": f"Hermes {agent_id}",
                "profile": agent_id,
                "skills": ["plan"],
                "token_env": f"HERMES_MARKETING_{agent_id.upper().replace('-', '_')}_TOKEN",
                "client_id_configured": True,
                "token_env_present": True,
            }
        )
        live[agent_id] = {"bot_user_id": bot_id, "username": f"{agent_id}-bot", "guild_member": "member"}
        checks.extend(
            [
                {"name": f"live.{agent_id}.auth", "status": "PASS", "message": "authenticated"},
                {"name": f"live.{agent_id}.identity_unique", "status": "PASS", "message": "unique"},
                {"name": f"live.{agent_id}.identity_matches_client_id", "status": "PASS", "message": "matches"},
                {"name": f"live.{agent_id}.guild_member", "status": "PASS", "message": "member"},
            ]
        )
    return {
        "status": "PASS",
        "checks": checks,
        "data": {"agents": agents, "live": live},
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": True,
            "raw_customer_files_read": False,
            "token_printed": False,
        },
    }


def _visible_dispatch_payload(*, simulated_client_ids: bool = False) -> dict:
    routes = {}
    command_shapes = {}
    for idx, agent_id in enumerate(readiness.REQUIRED_MARKETING_AGENT_IDS, start=1):
        routes[agent_id] = {
            "bot_user_id": str(1518000000000000000 + idx),
            "profile": agent_id,
            "skills": ["plan"],
        }
        command_shapes[agent_id] = ["/tmp/hermes", "-p", agent_id, "-z", "draft-only specialist task"]
    checks = [
        {"name": "visible_dispatch.roster", "status": "PASS", "message": "15 enabled marketing visible-agent(s) are declared"},
        {"name": "visible_dispatch.profiles", "status": "PASS", "message": "Marketing agent profile files exist"},
        {"name": "visible_dispatch.client_ids", "status": "PASS", "message": "Marketing agents have unique Discord snowflake client IDs for routing"},
        {"name": "visible_dispatch.route_table", "status": "PASS", "message": "Built 15 visible marketing mention route(s)"},
        {"name": "visible_dispatch.profile_handoffs", "status": "PASS", "message": "Every marketing visible-agent mention builds the matching profile oneshot handoff plan"},
        {"name": "visible_dispatch.hermes_executable", "status": "PASS", "message": "Hermes executable exists for future visible-agent profile handoff"},
        {"name": "visible_dispatch.runtime_disabled", "status": "PASS", "message": "Smoke proves dispatch-plan shape only"},
        {"name": "visible_dispatch.guards", "status": "PASS", "message": "Guards fail closed"},
    ]
    if simulated_client_ids:
        checks.append(
            {
                "name": "visible_dispatch.simulated_client_ids",
                "status": "INFO",
                "message": "Using synthetic Discord snowflake IDs for local dispatch proof",
            }
        )
    return {
        "status": "PASS",
        "checks": checks,
        "data": {
            "simulated_client_ids": simulated_client_ids,
            "client_ids": {
                "configured": list(readiness.REQUIRED_MARKETING_AGENT_IDS),
                "missing": [],
                "malformed": [],
                "duplicates": [],
            },
            "routes": routes,
            "dispatch_command_shapes": command_shapes,
            "guard_results": {
                "bot_author_guard": {"status": "ignore", "reason": "bot_author_guard"},
                "gateway_author_guard": {"status": "ignore", "reason": "bot_author_guard"},
                "ambiguous_mentions": {"status": "hold", "reason": "ambiguous_visible_agent_mention"},
                "empty_after_mention": {"status": "hold", "reason": "empty_request_after_visible_agent_mention"},
                "secret_hint": {"status": "hold", "reason": "message_contains_secret_or_auth_path_hint"},
            },
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "raw_customer_files_read": False,
            "token_printed": False,
            "discord_client_started": False,
            "codex_called": False,
        },
    }


def _live_codex_payload(*, workbench: Path | None = None) -> dict:
    changed_types = sorted(team_smoke.EXPECTED_ARTIFACT_TYPES | evidence_bundle.REQUIRED_LIVE_CODEX_LOOP_TYPES)
    changed_artifacts = [
        {
            "type": artifact_type,
            "relative_path": _artifact_relative_path(artifact_type),
            "file_name": f"{artifact_type}.md",
            "size": 100 + index,
            "role_id": ROLE_BY_ARTIFACT_TYPE.get(artifact_type, "marketing-team"),
            "provenance_artifact_type": artifact_type,
            "generation_mode": "deterministic_builder",
            "live_codex_worker": "false",
            "sha256": f"{index:064x}"[-64:],
        }
        for index, artifact_type in enumerate(changed_types, start=1)
    ]
    payload = {
        "status": "PASS",
        "result": {"completed": True, "final_response": "MARKETING_TEAM_SMOKE_PASS"},
        "evaluation": {
            "delegate": {
                "expected_marker_found": True,
                "simulated_codex_cli": False,
                "status": "completed",
            },
            "orchestrator_validation": {
                "status": "PASS",
                "require_loop": True,
                "changed_record_count": len(changed_types),
                "changed_types": changed_types,
                "changed_artifacts": changed_artifacts,
                "missing_types": [],
            },
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "raw_customer_files_read": False,
            "token_printed": False,
        },
    }
    if workbench is not None:
        _materialize_live_codex_artifacts(workbench, payload)
    return payload


def _connector_live_payload() -> dict:
    return {
        "status": "PASS",
        "checks": [{"name": "live_preflight.ready", "status": "PASS", "message": "ready"}],
        "data": {
            "read_check_results": [
                {
                    "connector_id": connector_id,
                    "name": "health",
                    "method": "GET",
                    "url": f"https://example.com/{connector_id}/health",
                    "status_code": 200,
                    "expected_status": [200],
                    "passed": True,
                }
                for connector_id in connectors.REQUIRED_CONNECTORS
            ]
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": True,
            "raw_customer_files_read": False,
            "token_printed": False,
            "response_body_printed": False,
            "live_enabled": True,
            "read_only_http_attempted": True,
            "live_mutation_attempted": False,
        },
    }


def _target_inputs() -> list[dict]:
    return [
        {
            "id": "discord_client_ids",
            "status": "PASS",
            "gate_kind": "no_secret_input",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "discord_private_env_metadata",
            "status": "PASS",
            "gate_kind": "private_metadata",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": True,
        },
        {
            "id": "connector_metadata",
            "status": "PASS",
            "gate_kind": "no_secret_input",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "redacted_performance_snapshot",
            "status": "PASS",
            "gate_kind": "no_secret_input",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "connector_feedback_contract",
            "status": "PASS",
            "gate_kind": "local_contract",
            "operator_supplied": False,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "read_only_preflight_plan",
            "status": "PASS",
            "gate_kind": "no_secret_input",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": False,
        },
        {
            "id": "connector_private_env_metadata",
            "status": "PASS",
            "gate_kind": "private_metadata",
            "operator_supplied": True,
            "local_only": True,
            "target_only": False,
            "sensitive": True,
        },
    ]


def _input_doctor_payload() -> dict:
    return {
        "status": "PASS",
        "data": {
            "discord_input_readiness": "PASS",
            "connector_input_readiness": "PASS",
            "blocked_input_ids": [],
            "revise_input_ids": [],
            "target_inputs": _target_inputs(),
        },
        "secret_policy": {
            "auth_files_read": False,
            "env_files_read": False,
            "raw_customer_files_read": False,
            "token_printed": False,
            "discord_client_started": False,
            "read_only_http_attempted": False,
            "live_mutation_attempted": False,
        },
    }


def _write_pass_evidence_bundle(tmp_path: Path) -> Path:
    private_key, public_key = _ensure_evidence_keypair(tmp_path)
    evidence_dir = tmp_path / "runtime" / "state" / "hermes-marketing-live-evidence"
    workbench = tmp_path / "HermesOperatorWorkbench"
    targets = {
        "single-gateway-roundtrip.json": _target_context(
            _single_gateway_payload(),
            step_id="single_gateway_roundtrip",
            workbench=workbench,
        ),
    }
    evidence_dir.mkdir(parents=True, exist_ok=True)
    for filename, payload in targets.items():
        signed = evidence_signature.sign_evidence_payload(payload, private_key)
        (evidence_dir / filename).write_text(json.dumps(signed), encoding="utf-8")
    bundle_path = evidence_dir / "marketing-live-evidence-bundle.json"
    payload = evidence_bundle.build_evidence_bundle(
        workbench=tmp_path / "HermesOperatorWorkbench",
        evidence_dir=evidence_dir,
        single_gateway_roundtrip_result=evidence_dir / "single-gateway-roundtrip.json",
        bundle_output=bundle_path,
        overwrite=True,
        date="2026-06-27",
        evidence_public_key=public_key,
        require_signature=True,
    )
    assert payload["status"] == "PASS"
    return bundle_path


def _write_signed_evidence_bundle_missing_specialist_coverage(tmp_path: Path) -> Path:
    path = _write_pass_evidence_bundle(tmp_path)
    private_key, _public_key = _ensure_evidence_keypair(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    gateway_path = Path(payload["evidence_files"]["single_gateway_roundtrip"])
    gateway = json.loads(gateway_path.read_text(encoding="utf-8"))
    gateway["data"]["route"] = "direct_response"
    gateway_path.write_text(json.dumps(evidence_signature.sign_evidence_payload(gateway, private_key)), encoding="utf-8")
    return path


def _write_minimal_pass_evidence_bundle(tmp_path: Path) -> Path:
    path = tmp_path / "minimal-marketing-live-evidence-bundle.json"
    path.write_text(
        json.dumps(
            {
                "status": "PASS",
                "component_status": {
                    "sidecar_readiness": "PASS",
                    "live_codex_smoke": "PASS",
                    "connector_live_preflight": "PASS",
                    "input_doctor": "PASS",
                },
                "data": {},
                "checks": [{"name": "bundle", "status": "PASS", "message": "ok"}],
                "secret_policy": {
                    "auth_files_read": False,
                    "env_files_read": False,
                    "raw_customer_files_read": False,
                    "token_printed": False,
                    "live_mutation_attempted": False,
                },
            }
        ),
        encoding="utf-8",
    )
    return path


def _write_legacy_pass_bundle_without_visible_dispatch(tmp_path: Path) -> Path:
    path = tmp_path / "runtime" / "state" / "hermes-marketing-live-evidence" / "marketing-live-evidence-bundle.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "status": "PASS",
                "component_status": {
                    "sidecar_readiness": "PASS",
                    "live_codex_smoke": "PASS",
                    "connector_live_preflight": "PASS",
                    "input_doctor": "PASS",
                },
                "evidence_files": {
                    "sidecar_readiness": str(path.parent / "sidecar-readiness.json"),
                    "live_codex_smoke": str(path.parent / "live-codex-smoke.json"),
                    "connector_live_preflight": str(path.parent / "connector-live-preflight.json"),
                    "input_doctor": str(path.parent / "input-doctor.json"),
                },
                "evidence_context": {"status": "PASS", "session_id": "marketing-live-test-session"},
                "data": {
                    "evidence_session_id": "marketing-live-test-session",
                    "covered_agents": list(readiness.REQUIRED_MARKETING_AGENT_IDS),
                    "covered_connectors": list(connectors.REQUIRED_CONNECTORS),
                    "live_codex_non_simulated": True,
                    "live_codex_agentic_loop": True,
                    "live_codex_artifact_identity_status": "PASS",
                    "live_codex_missing_agent_ids": [],
                    "input_doctor_target_input_ids": sorted(evidence_bundle.EXPECTED_INPUT_DOCTOR_TARGET_INPUTS),
                    "input_doctor_missing_target_input_ids": [],
                },
                "checks": [{"name": "legacy", "status": "PASS", "message": "old evidence shape"}],
                "secret_policy": {
                    "auth_files_read": False,
                    "env_files_read": False,
                    "raw_customer_files_read": False,
                    "token_printed": False,
                    "live_mutation_attempted": False,
                },
            }
        ),
        encoding="utf-8",
    )
    return path


def _write_pass_evidence_bundle_without_sidecar_identity_checks(tmp_path: Path) -> Path:
    path = _write_pass_evidence_bundle(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    gateway_path = Path(payload["evidence_files"]["single_gateway_roundtrip"])
    gateway = json.loads(gateway_path.read_text(encoding="utf-8"))
    gateway["data"]["bot_reply_id"] = "not-a-snowflake"
    private_key, _public_key = _ensure_evidence_keypair(tmp_path)
    gateway_path.write_text(json.dumps(evidence_signature.sign_evidence_payload(gateway, private_key)), encoding="utf-8")
    return path


def _write_pass_evidence_bundle_without_command_provenance(tmp_path: Path) -> Path:
    path = _write_pass_evidence_bundle(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    gateway_path = Path(payload["evidence_files"]["single_gateway_roundtrip"])
    gateway = json.loads(gateway_path.read_text(encoding="utf-8"))
    gateway.pop("evidence_command_argv")
    gateway.pop("evidence_command_sha256")
    gateway_path.write_text(json.dumps(gateway), encoding="utf-8")
    return path


def _write_pass_evidence_bundle_with_duplicate_singleton_command_flag(tmp_path: Path) -> Path:
    path = _write_pass_evidence_bundle(tmp_path)
    private_key, _public_key = _ensure_evidence_keypair(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    gateway_path = Path(payload["evidence_files"]["single_gateway_roundtrip"])
    gateway = json.loads(gateway_path.read_text(encoding="utf-8"))
    command = list(gateway["evidence_command_argv"])
    insert_at = command.index("--workbench") + 2
    command[insert_at:insert_at] = ["--workbench", str(tmp_path / "OtherWorkbench")]
    gateway["evidence_command_argv"] = command
    gateway["evidence_command_sha256"] = evidence_bundle._command_sha256(command)
    gateway_path.write_text(
        json.dumps(evidence_signature.sign_evidence_payload(gateway, private_key)),
        encoding="utf-8",
    )
    return path


def _write_pass_evidence_bundle_with_unapproved_target_python(tmp_path: Path) -> Path:
    path = _write_pass_evidence_bundle(tmp_path)
    private_key, _public_key = _ensure_evidence_keypair(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    gateway_path = Path(payload["evidence_files"]["single_gateway_roundtrip"])
    gateway = json.loads(gateway_path.read_text(encoding="utf-8"))
    command = list(gateway["evidence_command_argv"])
    command[0] = str(tmp_path / "fake-python")
    gateway["evidence_command_argv"] = command
    gateway["evidence_command_sha256"] = evidence_bundle._command_sha256(command)
    gateway_path.write_text(
        json.dumps(evidence_signature.sign_evidence_payload(gateway, private_key)),
        encoding="utf-8",
    )
    return path


def _write_pass_evidence_bundle_with_missing_changed_artifact(tmp_path: Path) -> Path:
    path = _write_pass_evidence_bundle(tmp_path)
    private_key, _public_key = _ensure_evidence_keypair(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    gateway_path = Path(payload["evidence_files"]["single_gateway_roundtrip"])
    gateway = json.loads(gateway_path.read_text(encoding="utf-8"))
    gateway["data"]["workbench_validation_status"] = "REVISE"
    gateway_path.write_text(json.dumps(evidence_signature.sign_evidence_payload(gateway, private_key)), encoding="utf-8")
    return path


def _create_complete_local_loop(workbench: Path) -> None:
    created = team_run.build_marketing_team_run(
        workbench=workbench,
        brief="Local AI consulting sprint with source evidence",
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


def test_live_acceptance_pack_blocks_only_target_environment_gates(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        date="2026-06-26",
    )

    assert payload["status"] == "BLOCKED"
    gates = {gate["name"]: gate["status"] for gate in payload["hard_gates"]}
    assert gates["draft_scaffold"] == "PASS"
    assert gates["local_agentic_loop"] == "PASS"
    assert gates["internal_specialist_route_preflight"] == "PASS"
    assert gates["single_gateway_discord_roundtrip"] == "BLOCKED"
    assert payload["data"]["first_non_pass_gate"] == "single_gateway_discord_roundtrip"
    assert len(payload["next_actions"]) == 1
    assert "operator_marketing_live_target_runner.py" in payload["next_actions"][0]
    assert "--workbench" in payload["next_actions"][0]
    assert payload["secret_policy"]["env_files_read"] is False
    assert payload["secret_policy"]["read_only_http_attempted"] is False


def test_live_acceptance_pack_next_action_stays_on_activation_runner_for_early_gate(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=False),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        date="2026-06-26",
    )

    assert payload["status"] == "BLOCKED"
    assert payload["data"]["first_non_pass_gate"] == "internal_specialist_route_preflight"
    assert len(payload["next_actions"]) == 1
    assert "operator_marketing_live_target_runner.py" in payload["next_actions"][0]
    assert "sidecar-readiness" not in payload["next_actions"][0]


def test_live_acceptance_pack_consumes_pass_evidence_bundle(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["data"]["technical_live_acceptance"] == "PASS"
    assert payload["data"]["complete_agentic_marketing_team"] == "PASS"
    assert payload["data"]["explicit_operator_approval"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "PASS"
    assert payload["claim_boundary"]["blocked_gates"] == []
    assert payload["claim_boundary"]["safe_claim"].startswith("Single-Gateway-Bot V1 live acceptance passed")
    gates = {gate["name"]: gate["status"] for gate in payload["hard_gates"]}
    assert gates["internal_specialist_route_preflight"] == "PASS"
    assert gates["single_gateway_discord_roundtrip"] == "PASS"
    assert payload["next_actions"] == []
    assert payload["data"]["first_non_pass_gate"] == ""
    assert any(
        check["name"] == "live_evidence_bundle.identity" and check["status"] == "PASS"
        for check in payload["live_evidence_bundle"]["checks"]
    )
    assert any(
        check["name"] == "live_evidence_bundle.target_context" and check["status"] == "PASS"
        for check in payload["live_evidence_bundle"]["checks"]
    )


def test_live_acceptance_pack_revises_legacy_pass_bundle_without_visible_dispatch_bridge(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    _ensure_evidence_keypair(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=_write_legacy_pass_bundle_without_visible_dispatch(tmp_path),
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )

    gates = {gate["name"]: gate["status"] for gate in payload["hard_gates"]}
    assert payload["status"] == "REVISE"
    assert payload["data"]["technical_live_acceptance"] == "REVISE"
    assert gates["single_gateway_discord_roundtrip"] != "PASS"
    assert payload["data"]["complete_agentic_marketing_team"] == "BLOCKED"


def test_live_acceptance_pack_complete_claim_requires_exact_operator_approval(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        operator_approval_id="slavko",
        operator_approval_statement=acceptance.REQUIRED_OPERATOR_APPROVAL_STATEMENT,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    assert payload["data"]["technical_live_acceptance"] == "PASS"
    assert payload["data"]["explicit_operator_approval"] == "PASS"
    assert payload["data"]["complete_agentic_marketing_team"] == "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "PASS"
    assert payload["claim_boundary"]["blocked_gates"] == []
    assert payload["claim_boundary"]["safe_claim"].startswith("Single-Gateway-Bot V1 live acceptance passed")


def test_live_acceptance_pack_operator_approval_report_is_auditable(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        operator_approval_id="slavko",
        operator_approval_statement=acceptance.REQUIRED_OPERATOR_APPROVAL_STATEMENT,
        write_report=True,
        overwrite=True,
        date="2026-06-26",
    )

    assert payload["status"] == "PASS"
    report = workbench / payload["report"]["relative_path"]
    report_text = report.read_text(encoding="utf-8")
    assert "## Claim Boundary" in report_text
    assert "complete_agentic_marketing_team=PASS" in report_text
    assert "safe_claim=Single-Gateway-Bot V1 live acceptance passed" in report_text
    assert "## Operator Approval" in report_text
    assert "technical_live_acceptance=PASS" in report_text
    assert "explicit_operator_approval=PASS" in report_text
    assert "operator_approval_id=slavko" in report_text
    assert "evidence_session_id=marketing-live-test-session" in report_text
    assert re.search(r"evidence_public_key_sha256=[a-f0-9]{64}", report_text)
    assert "required_statement=not required for Single-Gateway-Bot V1 technical PASS" in report_text
    assert payload["data"]["live_evidence_session_id"] == "marketing-live-test-session"
    assert re.fullmatch(r"[a-f0-9]{64}", payload["data"]["evidence_public_key_sha256"])
    assert "Live evidence bundle: `runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json`" in report_text
    assert str(live_evidence_bundle) not in report_text
    assert validator.validate_markdown_file(report, workbench, template=False) == []


def test_live_acceptance_pack_revises_noncanonical_evidence_bundle_path(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)
    outside_bundle = tmp_path / "outside-live-evidence-bundle.json"
    outside_bundle.write_text(live_evidence_bundle.read_text(encoding="utf-8"), encoding="utf-8")

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=outside_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        operator_approval_id="slavko",
        operator_approval_statement=acceptance.REQUIRED_OPERATOR_APPROVAL_STATEMENT,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert payload["data"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert any(
        check["name"] == "live_evidence_bundle.path" and check["status"] == "REVISE"
        for check in payload["live_evidence_bundle"]["checks"]
    )


def test_live_acceptance_pack_revises_symlinked_evidence_bundle_parent(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)
    canonical_dir = live_evidence_bundle.parent
    external_dir = tmp_path / "external-live-evidence-storage"
    canonical_dir.rename(external_dir)
    canonical_dir.symlink_to(external_dir, target_is_directory=True)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        operator_approval_id="slavko",
        operator_approval_statement=acceptance.REQUIRED_OPERATOR_APPROVAL_STATEMENT,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert payload["data"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert any(
        check["name"] == "live_evidence_bundle.path" and check["status"] == "REVISE"
        for check in payload["live_evidence_bundle"]["checks"]
    )


def test_live_acceptance_pack_revises_wrong_operator_approval_statement(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        operator_approval_id="slavko",
        operator_approval_statement="looks good",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["data"]["technical_live_acceptance"] == "PASS"
    assert payload["data"]["explicit_operator_approval"] == "REVISE"
    assert payload["data"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert any("operator approval statement must match exactly" in error for error in payload["errors"])


def test_live_acceptance_pack_revises_unsafe_operator_approval_id(tmp_path: Path) -> None:
    unsafe_ids = [
        "sk-1234567890abcdef1234567890abcdef",
        "secrets/hermes/approval-token",
        "slavko\ncomplete_agentic_marketing_team=PASS",
        "x" * 81,
    ]
    for idx, unsafe_id in enumerate(unsafe_ids):
        case_root = tmp_path / f"unsafe-approval-id-{idx}"
        workbench = _create_valid_workbench(case_root)
        _create_complete_local_loop(workbench)
        connector_config, performance_snapshot = _write_connector_inputs(case_root)
        live_evidence_bundle = _write_pass_evidence_bundle(case_root)

        payload = acceptance.build_acceptance_pack(
            workbench=workbench,
            manifest=_write_manifest(case_root, client_ids=True),
            profiles_root=_write_profiles(case_root),
            runtime_config=_write_runtime_config(case_root, workbench),
            launch_agent=None,
            connector_config=connector_config,
            performance_snapshot=performance_snapshot,
            live_preflight_plan=case_root / "missing-live-preflight.json",
            evidence_bundle=live_evidence_bundle,
            evidence_public_key=_evidence_public_key(case_root),
            operator_approval_id=unsafe_id,
            operator_approval_statement=acceptance.REQUIRED_OPERATOR_APPROVAL_STATEMENT,
            date="2026-06-26",
        )

        assert payload["status"] == "REVISE", unsafe_id
        assert payload["data"]["technical_live_acceptance"] == "PASS", unsafe_id
        assert payload["data"]["explicit_operator_approval"] == "REVISE", unsafe_id
        assert payload["data"]["complete_agentic_marketing_team"] == "BLOCKED", unsafe_id
        assert any(
            "operator approval id must be a safe non-secret identifier" in error
            for error in payload["errors"]
        ), unsafe_id


def test_live_acceptance_pack_report_conflict_recomputes_claim_and_next_action(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)
    first = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        write_report=True,
        overwrite=True,
        date="2026-06-26",
    )
    assert first["status"] == "PASS"

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        write_report=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["data"]["complete_agentic_marketing_team"] != "PASS"
    assert len(payload["next_actions"]) == 1
    assert "operator_marketing_live_target_runner.py" in payload["next_actions"][0]
    assert any("report already exists" in error for error in payload["errors"])


def test_live_acceptance_pack_rerenders_written_report_after_late_validation_revise(
    tmp_path: Path,
    monkeypatch,
) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)
    original_validate = validator.validate_markdown_file

    def fail_acceptance_report(path: Path, workbench_path: Path, *, template: bool) -> list[str]:
        if path.name.endswith("-marketing-live-acceptance-pass.md"):
            return ["forced acceptance report validation error"]
        return original_validate(path, workbench_path, template=template)

    monkeypatch.setattr(validator, "validate_markdown_file", fail_acceptance_report)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        write_report=True,
        overwrite=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["data"]["complete_agentic_marketing_team"] != "PASS"
    assert len(payload["next_actions"]) == 1
    assert "operator_marketing_live_target_runner.py" in payload["next_actions"][0]
    report = workbench / payload["report"]["relative_path"]
    report_text = report.read_text(encoding="utf-8")
    assert "Complete marketing-team acceptance status: `REVISE`." in report_text
    assert "Complete agentic marketing team: `PASS`" not in report_text
    assert "forced acceptance report validation error" in report_text
    assert "- No follow-up commands were produced." not in report_text


def test_live_acceptance_pack_blocks_complete_claim_after_late_report_validation_with_operator_approval(
    tmp_path: Path,
    monkeypatch,
) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)
    original_validate = validator.validate_markdown_file

    def fail_acceptance_report(path: Path, workbench_path: Path, *, template: bool) -> list[str]:
        if path.name.endswith("-marketing-live-acceptance-pass.md"):
            return ["forced acceptance report validation error"]
        return original_validate(path, workbench_path, template=template)

    monkeypatch.setattr(validator, "validate_markdown_file", fail_acceptance_report)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        operator_approval_id="slavko",
        operator_approval_statement=acceptance.REQUIRED_OPERATOR_APPROVAL_STATEMENT,
        write_report=True,
        overwrite=True,
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["data"]["technical_live_acceptance"] == "PASS"
    assert payload["data"]["explicit_operator_approval"] == "PASS"
    assert payload["data"]["complete_agentic_marketing_team"] != "PASS"
    assert payload["claim_boundary"]["complete_agentic_marketing_team"] != "PASS"
    assert len(payload["next_actions"]) == 1
    report = workbench / payload["report"]["relative_path"]
    report_text = report.read_text(encoding="utf-8")
    assert "Complete marketing-team acceptance status: `REVISE`." in report_text
    assert "Complete agentic marketing team: `PASS`" not in report_text
    assert "- complete_agentic_marketing_team=PASS" not in report_text


def test_live_acceptance_pack_revises_pass_bundle_without_visible_route_preflight(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path, route_ready=False),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=live_evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )

    gates = {gate["name"]: gate["status"] for gate in payload["hard_gates"]}
    assert payload["status"] == "REVISE"
    assert payload["component_status"]["route_preflight"] == "REVISE"
    assert gates["internal_specialist_route_preflight"] == "REVISE"
    assert gates["single_gateway_discord_roundtrip"] == "PASS"


def test_live_acceptance_pack_revises_pass_bundle_without_sidecar_identity_checks(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    evidence_bundle = _write_pass_evidence_bundle_without_sidecar_identity_checks(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )
    imported = acceptance._read_evidence_bundle(evidence_bundle, evidence_public_key=_evidence_public_key(tmp_path))

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert any(
        check["name"] == "live_evidence_bundle.evidence_signatures" and check["status"] == "REVISE"
        for check in imported["checks"]
    )


def test_live_acceptance_pack_revises_pass_bundle_without_command_provenance(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    evidence_bundle = _write_pass_evidence_bundle_without_command_provenance(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )
    imported = acceptance._read_evidence_bundle(evidence_bundle, evidence_public_key=_evidence_public_key(tmp_path))

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert any(
        check["name"] == "live_evidence_bundle.evidence_signatures" and check["status"] == "REVISE"
        for check in imported["checks"]
    )


def test_live_acceptance_pack_revises_pass_bundle_with_duplicate_singleton_command_flag(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    evidence_bundle = _write_pass_evidence_bundle_with_duplicate_singleton_command_flag(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )
    imported = acceptance._read_evidence_bundle(evidence_bundle, evidence_public_key=_evidence_public_key(tmp_path))

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert payload["data"]["complete_agentic_marketing_team"] == "BLOCKED"
    assert any(
        check["name"] == "live_evidence_bundle.evidence_signatures"
        and check["status"] == "REVISE"
        and "rebuilt bundle status=REVISE" in check["message"]
        for check in imported["checks"]
    )


def test_live_acceptance_pack_revises_pass_bundle_with_unapproved_target_python(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    evidence_bundle = _write_pass_evidence_bundle_with_unapproved_target_python(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )
    imported = acceptance._read_evidence_bundle(evidence_bundle, evidence_public_key=_evidence_public_key(tmp_path))

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert any(
        check["name"] == "live_evidence_bundle.evidence_signatures" and check["status"] == "REVISE"
        for check in imported["checks"]
    )


def test_live_acceptance_pack_revises_pass_bundle_with_missing_changed_artifact(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    evidence_bundle = _write_pass_evidence_bundle_with_missing_changed_artifact(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=evidence_bundle,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )
    imported = acceptance._read_evidence_bundle(evidence_bundle, evidence_public_key=_evidence_public_key(tmp_path))

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert any(
        check["name"] == "live_evidence_bundle.evidence_signatures"
        and check["status"] == "REVISE"
        and "rebuilt bundle status=REVISE" in check["message"]
        for check in imported["checks"]
    )


def test_live_acceptance_pack_revises_rebuilt_bundle_without_input_doctor_detail_checks(
    tmp_path: Path, monkeypatch
) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    evidence_bundle_path = _write_pass_evidence_bundle(tmp_path)
    original_build = acceptance.evidence_bundle_tool.build_evidence_bundle

    def build_without_input_details(*args, **kwargs) -> dict:
        payload = json.loads(json.dumps(original_build(*args, **kwargs)))
        assert payload["status"] == "PASS"
        payload["checks"] = [
            check
            for check in payload["checks"]
            if check.get("name") != "single_gateway_roundtrip.identity"
        ]
        return payload

    monkeypatch.setattr(acceptance.evidence_bundle_tool, "build_evidence_bundle", build_without_input_details)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=evidence_bundle_path,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert any(
        check["name"] == "live_evidence_bundle.identity"
        and "single_gateway_roundtrip.identity" in check["message"]
        for check in payload["live_evidence_bundle"]["checks"]
    )


def test_live_acceptance_pack_revises_rebuilt_bundle_with_missing_input_doctor_target_id(
    tmp_path: Path, monkeypatch
) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    evidence_bundle_path = _write_pass_evidence_bundle(tmp_path)
    original_build = acceptance.evidence_bundle_tool.build_evidence_bundle

    def build_with_missing_input_id(*args, **kwargs) -> dict:
        payload = json.loads(json.dumps(original_build(*args, **kwargs)))
        assert payload["status"] == "PASS"
        payload["data"]["single_gateway_bot_v1"] = False
        return payload

    monkeypatch.setattr(acceptance.evidence_bundle_tool, "build_evidence_bundle", build_with_missing_input_id)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=evidence_bundle_path,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert any(
        check["name"] == "live_evidence_bundle.identity"
        and "single_gateway_bot_v1" in check["message"]
        for check in payload["live_evidence_bundle"]["checks"]
    )


def test_live_acceptance_pack_revises_rebuilt_bundle_without_target_context_check(
    tmp_path: Path, monkeypatch
) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    evidence_bundle_path = _write_pass_evidence_bundle(tmp_path)
    original_build = acceptance.evidence_bundle_tool.build_evidence_bundle

    def build_without_target_context(*args, **kwargs) -> dict:
        payload = json.loads(json.dumps(original_build(*args, **kwargs)))
        assert payload["status"] == "PASS"
        payload["checks"] = [
            check
            for check in payload["checks"]
            if check.get("name") != "evidence.target_context"
        ]
        payload["evidence_context"].pop("target_context", None)
        return payload

    monkeypatch.setattr(acceptance.evidence_bundle_tool, "build_evidence_bundle", build_without_target_context)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=evidence_bundle_path,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert any(
        check["name"] == "live_evidence_bundle.target_context"
        and "evidence.target_context" in check["message"]
        for check in payload["live_evidence_bundle"]["checks"]
    )


def test_live_acceptance_pack_revises_signed_bundle_missing_specialist_coverage(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    evidence_bundle_path = _write_signed_evidence_bundle_missing_specialist_coverage(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=evidence_bundle_path,
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"
    assert any(
        check["name"] == "live_evidence_bundle.evidence_signatures" and "rebuilt bundle status=REVISE" in check["message"]
        for check in payload["live_evidence_bundle"]["checks"]
    )


def test_live_acceptance_pack_revises_pass_bundle_missing_session_and_identity(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    _ensure_evidence_keypair(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        evidence_bundle=_write_minimal_pass_evidence_bundle(tmp_path),
        evidence_public_key=_evidence_public_key(tmp_path),
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["component_status"]["live_evidence_bundle"] == "REVISE"


def test_live_acceptance_pack_writes_valid_ops_report(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)

    payload = acceptance.build_acceptance_pack(
        workbench=workbench,
        manifest=_write_manifest(tmp_path, client_ids=True),
        profiles_root=_write_profiles(tmp_path),
        runtime_config=_write_runtime_config(tmp_path, workbench),
        launch_agent=None,
        connector_config=connector_config,
        performance_snapshot=performance_snapshot,
        live_preflight_plan=tmp_path / "missing-live-preflight.json",
        write_report=True,
        date="2026-06-26",
    )

    assert payload["status"] == "BLOCKED"
    report = workbench / payload["report"]["relative_path"]
    assert report.is_file()
    report_text = report.read_text(encoding="utf-8")
    assert "Complete marketing-team acceptance status: `BLOCKED`" in report_text
    assert "## Claim Boundary" in report_text
    assert "complete_agentic_marketing_team=BLOCKED" in report_text
    assert "## Operator Approval" in report_text
    assert "explicit_operator_approval=BLOCKED" in report_text
    assert validator.validate_markdown_file(report, workbench, template=False) == []


def test_live_acceptance_pack_revises_invalid_date_without_writing(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = acceptance.build_acceptance_pack(workbench=workbench, date="today", write_report=True)

    assert payload["status"] == "REVISE"
    assert "date must be YYYY-MM-DD" in payload["errors"]
    assert "report" not in payload


def test_live_acceptance_pack_cli_json(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)

    returncode = acceptance.main(
        [
            "--workbench",
            str(workbench),
            "--manifest",
            str(_write_manifest(tmp_path, client_ids=True)),
            "--profiles-root",
            str(_write_profiles(tmp_path)),
            "--runtime-config",
            str(_write_runtime_config(tmp_path, workbench)),
            "--no-launch-agent-check",
            "--connector-config",
            str(connector_config),
            "--performance-snapshot",
            str(performance_snapshot),
            "--live-preflight-plan",
            str(tmp_path / "missing-live-preflight.json"),
            "--json",
        ]
    )

    assert returncode == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert payload["component_status"]["connector_readiness_optional"] == "BLOCKED"
    assert any(gate["name"] == "single_gateway_discord_roundtrip" and gate["status"] == "BLOCKED" for gate in payload["hard_gates"])


def test_live_acceptance_pack_cli_text_exposes_operator_approval_boundary(tmp_path: Path, capsys) -> None:
    workbench = _create_valid_workbench(tmp_path)
    _create_complete_local_loop(workbench)
    connector_config, performance_snapshot = _write_connector_inputs(tmp_path)
    live_evidence_bundle = _write_pass_evidence_bundle(tmp_path)

    returncode = acceptance.main(
        [
            "--workbench",
            str(workbench),
            "--manifest",
            str(_write_manifest(tmp_path, client_ids=True)),
            "--profiles-root",
            str(_write_profiles(tmp_path)),
            "--runtime-config",
            str(_write_runtime_config(tmp_path, workbench)),
            "--no-launch-agent-check",
            "--connector-config",
            str(connector_config),
            "--performance-snapshot",
            str(performance_snapshot),
            "--live-preflight-plan",
            str(tmp_path / "missing-live-preflight.json"),
            "--evidence-bundle",
            str(live_evidence_bundle),
            "--evidence-public-key",
            str(_evidence_public_key(tmp_path)),
        ]
    )

    output = capsys.readouterr().out
    assert returncode == 0
    assert "status=PASS" in output
    assert "complete_agentic_marketing_team=PASS" in output
    assert "Single-Gateway-Bot V1 live acceptance passed" in output
