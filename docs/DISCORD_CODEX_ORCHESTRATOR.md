# Discord Codex Orchestrator

Current product truth for branch `codex/hermes-orchestrator-cleanstart`:

- Discord is UI/event intake only.
- `gateway.codex_orchestrator` is the deterministic router.
- Normal chat, simple math, capability/status answers are rendered by the Gateway and do not start Codex.
- Worker tasks route to `codex_delegate` and the standalone Codex CLI through the local Codex Bridge.
- Existing Codex sessions can be resumed by configuring `codex_orchestrator.codex_session_map`, `thread_codex_sessions`, `channel_codex_sessions`, or `user_codex_sessions`.
- Discord/admin actions are held unless a scoped toolset and exact reversible `discord.server_actions` allowlist are present.
- `qwen_codex_router.enabled` must remain `false`; the compatibility shim exists only for old imports.
- Solo-Operator OS V1 work uses the same worker path. `capture`, `local-ai`,
  `content`, `support`, `hermes-operator`, `kb`, and the marketing specialist
  aliases map to the `/Users/slavkoklincov/Code/HermesOperatorWorkbench` Git
  workbench through `codex_orchestrator.project_workdirs`.
- Workbench delegates also use `codex_orchestrator.operator_workbench_validation`.
  A Codex success marker is accepted only when a changed Markdown artifact was
  registered and `scripts/operator_workbench_validate.py --json` reports `PASS`.
- Solo-Operator OS V1 uses one real Hermes Gateway Discord bot. The specialist
  roster remains internal Hermes/Codex profiles plus `/agent ...` aliases.
  Separate visible sidecar bots, their 15 tokens, `sidecar-readiness`, and the
  disabled `launchd/ai.hermes.discord-agent-members.plist` are archived
  diagnostics, not V1 PASS gates.

## Runtime Files

Durable source:

```sh
/Users/slavkoklincov/Code/HermesAgent/overlays/hermes-agent/gateway/codex_orchestrator.py
/Users/slavkoklincov/Code/HermesAgent/overlays/hermes-agent/tools/codex_delegate_tool.py
/Users/slavkoklincov/Code/HermesAgent/scripts/discord_codex_acceptance.py
/Users/slavkoklincov/Code/HermesAgent/scripts/codex_orchestrator_eval.py
/Users/slavkoklincov/Code/HermesAgent/scripts/discord_codex_live_preflight.py
/Users/slavkoklincov/Code/HermesAgent/scripts/discord_codex_worker_smoke.py
/Users/slavkoklincov/Code/HermesAgent/scripts/hermes_discord_setup_audit.py
/Users/slavkoklincov/Code/HermesAgent/scripts/operator_workbench_validate.py
```

Live runtime copy:

```sh
/Users/slavkoklincov/Code/HermesAgent/runtime/hermes/hermes-agent/gateway/codex_orchestrator.py
/Users/slavkoklincov/Code/HermesAgent/runtime/hermes/hermes-agent/tools/codex_delegate_tool.py
```

Apply and verify overlays:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/apply_codex_bridge_overlay.py --apply --json
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/apply_codex_bridge_overlay.py --check --json
```

Restart services after overlay or config changes:

```sh
launchctl kickstart -k gui/501/ai.hermes.codex-bridge
launchctl kickstart -k gui/501/ai.hermes.gateway
```

## Required Gates

Offline deterministic acceptance:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/discord_codex_acceptance.py --json
```

Deterministic route eval:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/codex_orchestrator_eval.py --json
```

No-secret live preflight with Codex auth marker probe:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/discord_codex_live_preflight.py \
  --channel-id 1519265058272575649 \
  --check-codex-bridge-health \
  --json
```

Real Single-Gateway-Bot V1 Discord roundtrip:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/discord_codex_single_gateway_smoke.py \
  --sender safari \
  --json
```

Real local worker smoke through router, bridge, and Codex CLI:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/discord_codex_worker_smoke.py \
  --channel-id 1519265058272575649 \
  --timeout 180 \
  --json
```

Sequenced setup audit:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/hermes_discord_setup_audit.py --json
```

Solo-Operator workbench validator:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_workbench_validate.py --json
```

Source-backed Workbench capture:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_workbench_capture.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --artifact-type research-brief \
  --title "vLLM serving notes" \
  --summary "Draft source-backed note for local-AI content and KB use." \
  --source "https://example.com/source" \
  --json
```

Karpathy-style LLM Wiki compilation:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_llm_wiki_compile.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --overwrite \
  --prune-stale \
  --json
```

Discord fallback requests such as `/agent capture baue ein Karpathy LLM Wiki
aus meiner Knowledge Base` name this helper as the primary local step and must
change `wiki/index.md` `llm-wiki-index`, at least one `wiki/concepts/*.md`
`llm-wiki-concept`, and `wiki/sources/source-map.md`
`llm-wiki-source-map`. `kb/` stays the curated knowledge layer; `wiki/` is the
compiled navigation/synthesis layer. No external connector mutation is allowed.

Current Local-AI research brief:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_local_ai_research_brief.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --topic "latest vLLM and Ollama serving changes" \
  --source "https://example.com/current-source" \
  --json
```

Discord fallback requests such as `/agent local-ai recherchiere die neuesten
vLLM und Ollama Aenderungen` name this helper as the primary local step and must
change a valid `research/briefs/*.md` `research-brief` artifact. Current/latest
claims require URL sources; model install, service exposure, connector auth, and
customer-system mutation remain held for approval.

Marketing specialist draft:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_specialist_draft.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --profile seo-content \
  --brief "SEO brief for local AI consulting" \
  --source "https://example.com/source" \
  --json
```

Discord fallback requests such as `/agent seo-content erstelle einen SEO Brief`
name this helper as the primary local step and must change the matching
validated artifact type, for example `seo-content-brief` for `seo-content` or
`ads-campaign-plan` for `ads-planner`. Publish, schedule, send, export,
connector auth, ad launch/budget mutation, and CRM activation remain held.

Marketing-team workday and run scaffolds:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_solo_operator_workday.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --brief "Ich brauche Hilfe: LinkedIn, Toilet Talk, aktuelle Local-AI News und eine Kundenfrage" \
  --source "https://example.com/source" \
  --json
```

Use the queue-only Mission-Control helper for `/agent marketing-team ...`
workday, panic, help, coordination, or next-priority requests when no URL source
is present. If the operator message includes an `https://...` source, the router
uses the source-backed Workday helper and writes a draft `ops-report` under
`ops/reports/` plus local research, campaign, content, and support drafts where
needed.

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_run.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --brief "Campaign sprint for local AI consulting" \
  --require-sources \
  --source "https://example.com/source" \
  --slug local-ai-consulting \
  --json
```

The scaffold is draft-only and writes strategy, audience, campaign, editorial
calendar, brand voice, social, short-video, repurposing, distribution, podcast, newsletter, analytics,
experiment, customer-insight, SEO, ads, email, community/PR, RevOps,
`marketing-handoff-log`, `marketing-team-review`, and the final
`campaign-sprint-pack` manifest. The
post-delegate Workbench gate rejects marketing-team runs that do not change a
valid `marketing/team-runs/*.md` team-run artifact.
For campaign sprints, the same gate also requires every support artifact named
in the team-run `Artifact Manifest` to be registered as changed in that delegate
run; stale pre-existing strategy/content/review artifacts do not satisfy the
freshness gate.
The Workbench validator also checks handoff/review semantics: handoff rows must
include owner/status, input artifact, output artifact, next owner, and a live
hold using real Workbench artifact paths; team review sections must include
`PASS_DRAFT`, `REVISE`, or `HOLD` verdict tokens and must not approve live
actions. Builder-generated role artifacts also include an `Agentic Provenance`
section with `generation_mode` and `live_codex_worker` fields, so deterministic
draft scaffolds cannot be mistaken for non-simulated live-agent output.

Full offline marketing-team path smoke:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_smoke.py --json
```

Workday panic/help Discord fallback smoke:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_solo_operator_workday_smoke.py --json
```

Daily brief Discord fallback smoke:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_daily_brief_smoke.py --json
```

Non-simulated Codex delegate gate for the campaign-sprint path:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_live_codex_smoke.py --json
```

The default result is `BLOCKED`; this is correct because no live Codex run is
authorized. Add `--enable-live` only after explicit operator intent. A PASS
requires the real delegate path, `simulated_codex_cli=false`, marker
verification, Workbench validation PASS, and the full changed campaign artifact
set.

Marketing-team dashboard/status:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_status.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --require-runs \
  --json
```

Marketing-team claim-boundary readiness:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_readiness.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --json
```

Use this before saying the team is "complete". In V1, "complete" means the
Single-Gateway-Bot proof passed: `draft_scaffold`, `local_agentic_loop`,
internal specialist route-preflight, signed `single_gateway_roundtrip`
evidence, final acceptance, and no live mutation approval are all PASS. It does
not require 15 visible sidecar bots, sidecar tokens, or `sidecar-readiness`.
Final Acceptance `status=PASS` is the technical V1 acceptance claim and must
reference the live evidence bundle as a safe relative JSON path under
`runtime/state/hermes-marketing-live-evidence/`. The bundle must prove one
shared target context for `discord_codex_single_gateway_smoke.py`, the selected
Workbench, route `delegate_codex`, reason `discord_agent_fallback`, a Codex
marker, Workbench validation PASS, and no Qwen route. Final Acceptance must
reject copied, symlinked, or non-canonical bundle input paths outside the real
evidence tree. A Workbench artifact is live-acceptance only when it is
an `ops-report` at
`ops/reports/YYYY-MM-DD-marketing-live-acceptance-{pass|blocked|revise}.md`
with an exact `live-acceptance` frontmatter tag. Its Markdown frontmatter status
must remain `draft`; `blocked` and `revise` live-acceptance filenames must not
contain `complete_agentic_marketing_team=PASS`. No other Workbench artifact may
claim complete-team `PASS` in body text, frontmatter, or `claim_boundary.*`
metadata; all local dashboards, readiness reports, activation reports, evidence
imports, handoffs, and drafts remain non-final.

Legacy visible marketing-agent pilot bridge:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_visible_agents.py \
  --write-default-templates \
  --json
```

This produces no-secret templates for the marketing agents only and returns
scoped `hermes_discord_agent_members.py --agent-id ...` commands for client-ID
application, route-preflight, and sidecar-readiness. A scoped pilot is legacy
evidence for selected visible members only, never a V1 PASS gate.
The command is repeatable: existing safe template files, including a 15-key
client-ID JSON already filled with Discord snowflake IDs, must keep the bridge
`BLOCKED` on real target inputs rather than turning into `REVISE` just because
`--overwrite` was omitted.

Connector and performance-feedback bridge:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_connector_readiness.py \
  --write-default-templates \
  --json
```

This writes no-secret connector metadata and redacted metrics templates. It
accepts only read-only, draft-only, or approval-required connector contracts and
keeps publish, schedule, send, export, connector auth, ad budget, CRM/support,
and customer-data mutations blocked until a separate approved live preflight
exists. The command is repeatable: existing safe connector and performance JSON
are accepted without `--overwrite`, preserved, and evaluated by the same
schema/redaction gates instead of being replaced.

The matching live-preflight template command is repeatable too:
`python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_connector_live_preflight.py --write-default-template --json`
accepts an existing safe `marketing-live-preflight.json` and validates that
no-secret plan in the same run while keeping live reads `BLOCKED` until explicit
operator enablement and private credentials exist.

Marketing-team review/open-loop iteration:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_team_iteration.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --operator-note "Ueberarbeite die Review Queue" \
  --require-runs \
  --write-artifact \
  --json
```

Use this for `/agent marketing-team ...` review-queue, open-loop, handoff, or
revision requests. It writes a draft `marketing-team-iteration` artifact under
`marketing/team-runs/`; the post-delegate gate rejects runs without that changed
artifact type.

Marketing-team human approval pack:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_approval_pack.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --operator-note "Bereite den besten Lead Asset als Freigabe-Paket vor." \
  --require-runs \
  --write-artifact \
  --json
```

Use this for `/agent marketing-team ... Freigabe-Paket ...` requests. It writes
a draft `marketing-approval-pack` under `marketing/approvals/`; the
post-delegate gate rejects runs without that changed artifact type. The helper
prefers `short-video-script-pack` as the default Solo Operator lead asset and can
select `repurposing-plan` via `--asset repurposing`; use `--source-run` when the
operator names a concrete campaign sprint. It never approves or performs live
actions.
The helper output and written artifact must expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED`; a prepared approval
pack is not `explicit_operator_approval`. The Workbench validator also rejects a
changed approval pack that lacks `## Claim Boundary`, flips the complete-team or
operator-approval gates to `PASS`, or uses live-approval language.

Fallback safety gate:

Explicit `/agent ...` commands include alias/profile context in the live-action
hold boundary. Draft nouns such as `/agent content Erstelle einen LinkedIn Post
Draft ...` may delegate, but live verbs and connector actions such as
`poste`, `publish`, `sende`, `exportiere`, `schedule`, `live`, `auth`,
`connect`, Buffer/Mailchimp/HubSpot activation, ads launch, or CRM/CMS mutation
must return `hold_for_human`.

Daily marketing operator brief:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_marketing_daily_brief.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --require-sources \
  --json
```

This turns source-backed Workbench notes and open sprint review items into a
draft-only channel queue. It keeps publish, schedule, send, export, auth,
install, and expose actions blocked.

Content specialist draft pack:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_content_draft_pack.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --topic "local AI serving proof loop" \
  --require-sources \
  --json
```

Discord fallback requests such as `/agent content erstelle LinkedIn Shorts
Repurposing Podcast und Newsletter Drafts` name this helper as the primary local step and
must stay draft-only.

Video content autopilot:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_video_content_autopilot.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --brief "vLLM benchmark from a redacted customer project" \
  --source "https://example.com/source" \
  --channel-mode both \
  --recording-tool riverside \
  --timebox-minutes 60 \
  --json
```

Discord fallback requests such as `/agent content bereite ein YouTube Video,
Riverside Shorts und Tech Toilet Talk Notizen aus meinem Benchmark vor` name
this helper as the primary local step. It writes `youtube-video-package`,
`short-video-script-pack`, `creator-review-report`,
`publishing-automation-plan`, and `editorial-calendar` artifacts. Main-channel
videos get a transcript; Tech Toilet Talk gets notes, not a full transcript.
Uploads, publishing, scheduling, platform connector auth, comments, DMs, and
cross-platform mutations remain held for separate approval.

Local RAG and Godmode:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_knowledge_rag.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --query "local ai rag video" \
  --write-report \
  --write-query-report \
  --json
```

This builds a local SQLite FTS5 index under `.hermes/rag/` from
validator-approved Workbench Markdown and writes `rag-index-report` /
`rag-query-report` evidence. The database cache is not a Git artifact; the
Markdown reports are the reviewable trail.

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_godmode.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --brief "brain dump about local AI, marketing, YouTube, support, and RAG" \
  --source "https://example.com/source" \
  --overwrite \
  --json
```

Discord fallback requests such as `mach gottmodus ...` or `/agent
marketing-team mach gottmodus ...` name this helper as the primary local step.
It captures the operator brain dump, updates the LLM Wiki, rebuilds local RAG,
creates a Mission-Control queue, and prepares marketing/video drafts when the
brief calls for them. Acceptance requires changed `godmode-control-report`,
`knowledge-entry`, `llm-wiki-*`, and `rag-index-report` artifacts. It is
maximum local draft autonomy only; publish, send, upload, export, connector
auth, customer mutation, model install, and service exposure remain held.

Support specialist draft:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/operator_support_draft.py \
  --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench \
  --ticket-summary "customer reports RAG answers without source citations" \
  --json
```

Discord fallback requests such as `/agent support analysiere dieses Ticket und
erstelle eine Kundenantwort als Entwurf` name this helper as the primary local
step and must change a valid `support/drafts/*.md` `support-draft` artifact.
Sending replies, closing tickets, exporting customer data, reading auth/env
files, installing services, and exposing endpoints remain held for approval.
Discord fallback requests such as `/agent marketing-team erstelle den Tagesplan
und die Content Queue` use this helper and must change a valid
`ops/reports/*.md` `ops-report`; campaign-sprint requests still must change a
valid `marketing/team-runs/*.md` team-run artifact.

Post-delegate Workbench gate:

```yaml
codex_orchestrator:
  operator_workbench_validation:
    enabled: true
    workbench: /Users/slavkoklincov/Code/HermesOperatorWorkbench
    require_artifacts: true
    require_changed_artifacts: true
```

Live Discord message testing remains blocked unless a live Gateway process has a valid Discord token and the operator intentionally sends test messages. To require the current shell token before attempting live Discord send/receive:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/discord_codex_live_preflight.py \
  --channel-id 1519265058272575649 \
  --check-codex-bridge-health \
  --require-discord-token \
  --json
```

Live reversible Discord action smoke, only with operator intent and credentials:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/discord_codex_discord_action_smoke.py \
  --channel-id 1519265058272575649 \
  --guild-id 1516381327212019722 \
  --skip-codex-auth-probe \
  --json
```

## Codex CLI Policy

Verified local CLI:

```sh
codex --version
codex --help
codex exec --help
codex exec resume --help
```

The delegate builds new worker commands as:

```sh
codex --ask-for-approval never exec --cd <workdir> --sandbox workspace-write --model <model> --config model_reasoning_effort="<effort>" <prompt>
```

Resumed worker commands use only verified resume flags:

```sh
codex --ask-for-approval never exec resume --model <model> --config model_reasoning_effort="<effort>" <session_id> <prompt>
```

Do not put Qwen, `openai-codex`, or `codex_app_server` into the Discord critical path.
Do not treat Solo-Operator V1 drafts as permission to publish, schedule, send,
close, export, authenticate, launch ads, change analytics/CMS settings, install,
or expose external services; those remain separate operator-gated workflows.
