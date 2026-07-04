# HermesAgent

Local project home for the Hermes + Discord + Codex integration on this Mac mini.

Current branch target: Discord Codex Orchestrator clean-start. Discord is the
UI/event source, `gateway.codex_orchestrator` is the deterministic router, and
Codex CLI is the worker. Qwen is disabled in the Discord critical path; the
legacy `qwen_codex_router` module remains only as an import compatibility shim.
Use [docs/DISCORD_CODEX_ORCHESTRATOR.md](/Users/slavkoklincov/Code/HermesAgent/docs/DISCORD_CODEX_ORCHESTRATOR.md)
for the binding runbook and verification commands.

Canonical paths:
- Project: `/Users/slavkoklincov/Code/HermesAgent`
- Hermes runtime: `/Users/slavkoklincov/Code/HermesAgent/runtime/hermes`
- Codex-for-Hermes runtime: `/Users/slavkoklincov/Code/HermesAgent/runtime/codex-hermes-discord`
- Tracked Hermes runtime overlays: `/Users/slavkoklincov/Code/HermesAgent/overlays/hermes-agent`
- Solo-operator workbench: `/Users/slavkoklincov/Code/HermesOperatorWorkbench`
- Private secrets: `/Users/slavkoklincov/Code/HermesAgent/secrets`

Compatibility paths:
- `~/.hermes` should be a symlink to `runtime/hermes`
- `~/.codex-hermes-discord` should be a symlink to `runtime/codex-hermes-discord`

Secrets are intentionally gitignored. Do not print, commit, or paste files from `secrets/`, `.env`, or `auth.json`.

Selected live Hermes runtime components execute from the ignored Hermes runtime,
but their durable source is tracked under `overlays/hermes-agent`. Use
`python3 scripts/apply_codex_bridge_overlay.py --check` before live smokes and
`python3 scripts/apply_codex_bridge_overlay.py --apply` after updating the
tracked overlay.

Solo-Operator OS V1 is a Single-Gateway-Bot system. The non-secret specialist
roster is tracked in `config/hermes-discord-agent-members.json`, but those
entries are internal Hermes/Codex profiles and `/agent ...` aliases, not a
requirement for separate visible Discord bots. Use
`python3 scripts/hermes_agent_factory.py preflight --require-profiles --json` to
verify that each specialist maps to a durable Hermes profile and installed
Hermes skills, and `python3 scripts/hermes_agent_factory.py apply --json` to
recreate those runtime profiles from the tracked manifest.

Visible Discord member bots are archived as a legacy/pilot diagnostic for V1.
`launchd/ai.hermes.discord-agent-members.plist` is checked in disabled and must
not be treated as a PASS gate. `sidecar-readiness`, visible dispatch, and the
15-bot token set are optional diagnostics only; do not start or rely on them
without a separate operator decision.

Before treating visible bot mentions as routed Hermes work, run
`python3 scripts/hermes_discord_agent_members.py route-preflight --json`. This
no-secret gate verifies that each Discord bot user ID maps to exactly one durable
Hermes profile, that the selected profile skills are installed, and that
synthetic cross-talk, bot-loop, and multi-mention guards fail closed. If
`--gateway-bot-user-id <id>` is supplied, it also verifies the main gateway bot
loop guard. It does not enable live runtime dispatch by itself.

After `route-preflight` passes with real client IDs, use
`python3 scripts/hermes_discord_agent_members.py dispatch-plan --message '<@CLIENT_ID> request' --json`
to build a no-secret profile handoff plan for a visible-agent mention. The plan
shows the redacted `hermes -p <profile> -z <profile-routed-prompt>` command
shape and keeps `runtime_dispatch_enabled=false` until a later live dispatcher
is explicitly wired and smoke-tested.

While real Discord bot applications are missing, use the explicit
Discord-native fallback gate:
`python3 scripts/hermes_discord_agent_members.py fallback-preflight --json`.
This verifies single-Gateway-bot aliases such as `/agent architect ...` and
`Hermes Reviewer: ...` against the same durable Hermes profiles and installed
skills without requiring `client_id` values or token reads. Use
`python3 scripts/hermes_discord_agent_members.py fallback-plan --gateway-bot-user-id <GATEWAY_BOT_USER_ID> --message '/agent architect request' --json`
to build the redacted fallback handoff plan. This fallback is functional routing,
not a right-sidebar member claim. The live Gateway path is enabled in
`runtime/hermes/config.yaml` under `codex_orchestrator.discord_agent_fallback`;
it routes `/agent ...` and `Hermes Reviewer: ...` through the deterministic
Discord Codex Orchestrator with specialist metadata and keeps
`right_sidebar_member=false`.

Solo-Operator OS V1 adds Gateway-fallback specialist aliases backed by the same
deterministic Codex worker boundary:

- `/agent capture ...` for Markdown knowledge capture into the operator
  workbench.
- `/agent local-ai ...` for local-AI, LLM serving, RAG, model, and eval
  research briefs.
- `/agent content ...` for LinkedIn/social/short-video/repurposing/newsletter/podcast draft packs, and for YouTube/video/Riverside/Tech-Toilet-Talk recording packages when the prompt is video-shaped.
- `/agent support ...` for customer-safe ticket triage, reply drafts, and KB
  update plans.
- `/agent marketing-team ...` for a coordinated strategy -> audience ->
  campaign -> editorial calendar -> brand voice -> content -> short-video scripts -> repurposing -> distribution ->
  podcast -> newsletter -> analytics -> experiment -> customer insights -> SEO
  -> ads -> email -> community/PR -> RevOps -> handoff -> review team-run draft package, or for Mission-Control workday
  queues when the operator asks for help, coordination, panic triage, or next
  priorities, plus review/open-loop iteration requests for existing runs. Plain
  `mach gottmodus ...` or `/agent marketing-team mach gottmodus ...` runs the
  maximum local draft-autonomy path: capture, LLM Wiki, local RAG, mission
  queue, and marketing/video draft packages behind live-action gates.
- `/agent marketing-strategy ...`, `/agent audience-research ...`,
  `/agent campaign-planner ...`, `/agent copywriter ...`,
  `/agent social-distribution ...`, `/agent podcast-producer ...`,
  `/agent newsletter-editor ...`, `/agent growth-analytics ...`,
  `/agent customer-insights ...`, `/agent seo-content ...`,
  `/agent ads-planner ...`, `/agent email-lifecycle ...`,
  `/agent community-pr ...`, and `/agent revops-automation ...` for the
  broader solo-operator marketing loop.

The canonical V1 workbench is
`/Users/slavkoklincov/Code/HermesOperatorWorkbench`. It is a separate Git
worktree with `inbox/`, `kb/`, `wiki/`, `research/briefs/`, `content/`,
`support/drafts/`, `marketing/`, `ops/reports/`, and Markdown templates. The
live Gateway config maps `hermes-operator`, `kb`, `content`, `support`,
`local-ai`, and the marketing specialist aliases in
`codex_orchestrator.project_workdirs` to this workbench with `allow_dirty=true`.
Use `python3 scripts/operator_workbench_validate.py --json` to check the
workbench layout, templates, Markdown frontmatter, and no-secret artifact
policy. Runtime delegates for this workbench also carry
`codex_orchestrator.operator_workbench_validation`: a successful Codex marker is
not enough unless the run registers a changed Markdown artifact and the
workbench validator reports `PASS`. The validator also enforces the Approval-Pack
claim boundary: `marketing-approval-pack` Markdown must include `## Claim
Boundary`, keep `complete_agentic_marketing_team=BLOCKED`, keep
`explicit_operator_approval` blocked, and must not approve live actions.
To capture a source-backed note into the Workbench, run
`python3 scripts/operator_workbench_capture.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --artifact-type research-brief --title "<title>" --summary "<summary>" --source "<url>" --json`.
To compile the accumulated Workbench knowledge into a Karpathy-style LLM Wiki,
run:
`python3 scripts/operator_llm_wiki_compile.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --overwrite --prune-stale --json`.
This writes `wiki/index.md`, `wiki/concepts/*.md`, and
`wiki/sources/source-map.md`. `kb/` remains the curated knowledge layer;
`wiki/` is the interlinked navigation/synthesis layer Hermes should consult
before repeating research or content work.
To build the local RAG layer over the Workbench and LLM Wiki, run:
`python3 scripts/operator_knowledge_rag.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --query "<what should Hermes retrieve?>" --write-report --write-query-report --json`.
This writes a local SQLite FTS5 index under `.hermes/rag/` and validated
`rag-index-report` / `rag-query-report` Markdown. The SQLite cache is ignored
by Git; the reports are the reviewable evidence.
For the full Solo-Operator Godmode V1, run:
`python3 scripts/operator_godmode.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --brief "<brain dump>" --source "<optional url>" --overwrite --json`.
Godmode means maximum local draft autonomy: capture the brain dump, update the
LLM Wiki, rebuild RAG, create a Mission-Control queue, and prepare marketing or
video draft packages when the brief calls for them. It still holds live
publish/send/upload/export/auth/customer/model actions.
For current Local-AI research, run
`python3 scripts/operator_local_ai_research_brief.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --topic "<topic>" --source "<url>" --json`.
To turn source-backed Workbench notes into social, short-video, repurposing,
podcast, and newsletter draft artifacts, run:
`python3 scripts/operator_content_draft_pack.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --topic "<topic>" --require-sources --json`.
To turn a messy video idea, customer/project signal, benchmark note, or current
tech/news source into a one-hour recording package, run:
`python3 scripts/operator_video_content_autopilot.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --brief "<brain dump>" --source "<url>" --channel-mode both --recording-tool riverside --timebox-minutes 60 --json`.
It writes a `content/youtube/*.md` YouTube package with a main-channel
transcript, Tech Toilet Talk notes without a full transcript, `content/shorts/`
short scripts, a creator-review report, a Riverside/publishing automation plan,
and a one-hour editorial-calendar slot. It does not upload, publish, schedule,
authenticate connectors, read platform tokens, or mutate social channels.
To turn a redacted support ticket summary into a customer-safe reply draft, run:
`python3 scripts/operator_support_draft.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --ticket-summary "<redacted ticket summary>" --json`.
For a source-backed panic/workday draft pack, run:
`python3 scripts/operator_solo_operator_workday.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --brief "<messy operator brief>" --source "<url>" --json`.
For the full local draft-only deterministic marketing workflow, run:
`python3 scripts/operator_marketing_agentic_cycle.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --brief "<messy operator brief>" --source "<url>" --json`.
This one command runs Mission Control, the source-backed Workday pack, feedback
iteration, a human approval pack that can select short-video or repurposing lead assets, status review, and a final cycle `ops-report`.
Use `operator_marketing_approval_pack.py --source-run <marketing/team-runs/...-campaign-sprint.md>` when the approval pack must target a specific campaign instead of the latest Workbench run.
It still performs no live publish/send/schedule/export/auth/connector/CRM/ads
or customer-system mutation. Even when this local cycle returns `status=PASS`,
its JSON/report/CLI must expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED`,
`agentic_ai_method_proven=false`, `hermes_agents_executed=false`,
`agentic_loop_complete=false`, and the safe claim "Local deterministic draft
workflow completed for human review; no agentic AI method, live Hermes agents,
or external action is proven."
To prove the same local loop through the Discord fallback surface without
Discord/Codex credentials, run
`python3 scripts/operator_marketing_team_loop_smoke.py --json`. It routes three
`/agent marketing-team ...` messages on a temporary Workbench copy: campaign
sprint, review iteration, and approval pack. Only the Codex CLI boundary is
simulated; routing, workdir selection, artifact registry, Workbench validation,
and causal campaign -> iteration -> approval links are real. A PASS smoke still
exposes `claim_boundary.complete_agentic_marketing_team=BLOCKED` because it
does not start Discord clients, call Codex, or prove live visible agents.
To prove that redacted connector performance feedback can drive the next
agentic revision without live platform access, run
`python3 scripts/operator_marketing_feedback_loop_smoke.py --json`. It creates a
temporary Workbench copy, a source-backed campaign sprint, no-secret connector
metadata, redacted channel metrics, a local feedback contract PASS, and a
feedback-backed iteration while live connector auth and mutation gates remain
`BLOCKED`. A PASS result still exposes
`claim_boundary.complete_agentic_marketing_team=BLOCKED` because it proves only
the local redacted-feedback revision path, not connector auth, live agents, or
external action.
For a queue-only Mission-Control report, run:
`python3 scripts/operator_solo_operator_mission_control.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --brief "<messy operator brief>" --write-report --json`.
For individual marketing specialists, run:
`python3 scripts/operator_marketing_specialist_draft.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --profile seo-content --brief "<brief>" --source "<url>" --json`.
For a repeatable coordinated sprint scaffold, run
`python3 scripts/operator_marketing_team_run.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --brief "<brief>" --require-sources --source "<url>" --json`.
The scaffold writes a full solo-operator team package: strategy, audience,
campaign, editorial calendar, brand voice, social drafts, short-video scripts,
repurposing plan, distribution, podcast, newsletter, analytics, experiment plan, customer
insights, SEO, ads, email lifecycle, community/PR, RevOps, handoff-log,
team-review, and a `campaign-sprint-pack` manifest.
The handoff-log and team-review are semantic gates: handoff rows must name
owner/status, input artifact, output artifact, next owner, and live-action hold
with real artifact paths; review sections must use draft verdict tokens and may
not approve live action.
Post-delegate acceptance for campaign sprints also requires every support
artifact referenced by the `Artifact Manifest` to be registered as changed in
the same delegate run; a refreshed wrapper around stale role artifacts is held.
To turn an existing sprint's review queue and handoff open loops into the next
agentic revision cycle, run
`python3 scripts/operator_marketing_team_iteration.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --operator-note "<revision note>" --require-runs --write-artifact --json`.
Add `--performance-snapshot <redacted-json>` after
`operator_marketing_connector_readiness.py --connector-config ... --performance-snapshot ...`
passes its local contract checks; the iteration artifact will record the
snapshot path/date and convert redacted channel `decisions`/`followups` into
agent assignments without approving live connector work.
Add `--write-performance-analysis` when the same command should also write the
validated `marketing/analytics/*.md` `analytics-report` from that snapshot and
link it into the iteration. The flag requires `--performance-snapshot`; sample,
PII-like, secret-like, or incomplete snapshots revise without writing artifacts.
To prepare one selected lead asset for human review without approving live
publication, run
`python3 scripts/operator_marketing_approval_pack.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --operator-note "<approval note>" --require-runs --write-artifact --json`.
JSON, CLI, and written `marketing-approval-pack` Markdown must expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED`; Approval-Pack `PASS`
means a draft review packet exists, not that `explicit_operator_approval` or
any target/live action is granted. The Workbench validator rejects legacy or
manual approval packs that omit this `Claim Boundary` section or flip it to a
live/complete-team claim. It also requires the `Source Run` and `Selected
Asset` paths to reference existing Workbench Markdown files, requires the
selected asset type label to match the referenced artifact, and requires the
selected asset to be listed in the source run's `Artifact Manifest`.
To inspect existing campaign sprints as a team-lead dashboard, run
`python3 scripts/operator_marketing_team_status.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --require-runs --json`.
Its top-level `status=PASS` means the dashboard and local draft artifacts are
consistent, not that a complete live team exists; the JSON/report/CLI must
also expose `claim_boundary.complete_agentic_marketing_team=BLOCKED` with the
remaining visible-agent, live Codex/Gateway, connector, acceptance, and
operator-approval gates. Approval packs surfaced by the dashboard are
revalidated with the Workbench artifact validator; a broken source-run or
selected-asset reference makes the dashboard `REVISE`.
To audit the claim boundary between scaffold, local agentic loop, and a complete
live agentic marketing team, run
`python3 scripts/operator_marketing_team_readiness.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --json`.
This gate is intentionally fail-closed: deterministic builder artifacts count as
draft scaffold evidence only when they include `Agentic Provenance`, and
`local_agentic_loop=PASS` now requires the Team-Status dashboard itself to be
`PASS`, plus a source-backed complete campaign run with linked iteration and
approval artifacts whose frontmatter dates satisfy campaign run <= iteration <=
approval. The approval pack must also name the concrete iteration artifact for
that source run; a shared run reference alone is not enough for the causal loop
claim. If the dashboard reports a broken displayed approval pack, Readiness
keeps the local loop in `REVISE`. When `--target local-agentic-loop`
returns `status=PASS`, the CLI/JSON safe claim is still limited to a local
source-backed draft loop ready for human review; it must still expose
`local_draft_loop_complete=true`, `agentic_ai_method_proven=false`, and
`hermes_agents_executed=false`, and must not imply a live agentic marketing
team. A complete V1 claim remains `BLOCKED` until the one real Hermes Gateway
bot has proved a non-simulated Discord -> Codex -> Workbench roundtrip with
signed target evidence, internal specialist route-preflight, final acceptance,
and no live mutation approval. 15 visible sidecar bots, their tokens, and
`sidecar-readiness` are not V1 PASS gates.
To generate the Single-Gateway-Bot V1 target-environment acceptance matrix, run
`runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_acceptance_pack.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --write-report --overwrite --json`.
It writes a Workbench `ops-report` that imports the signed
`single-gateway-roundtrip` evidence bundle, validates internal specialist
route-preflight, and keeps social/customer/connector/model mutations held. When
it is not `PASS`, its `next_actions` point to the guarded target runner instead
of listing direct target-live commands.
If report writing or validation later changes a previously passing payload to
`REVISE`, the Acceptance Pack must recompute both the public
`complete_agentic_marketing_team` claim and the single operator-facing
guarded target-runner follow-up from the final status. Any `ops-report` written
before that late downgrade is re-rendered from the final payload so the
Markdown cannot preserve stale PASS status, a stale complete-team claim, or an
empty follow-up list.
The old activation runbook/runner for a 15-visible-bot team is archived for V1
and must not be used as a PASS gate. The V1 live target sequence is the guarded
target runner:
`runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --enable-live --evidence-signing-key secrets/hermes/marketing-live-evidence-ed25519-signing-key.pem --evidence-public-key config/hermes/marketing-live-evidence-ed25519-public.pem --bundle-output runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json --write-report --overwrite --json`.
It executes exactly the approved Single-Gateway smoke, writes signed redacted
evidence, imports the evidence bundle, and regenerates final acceptance. It must
not publish, send, close tickets, mutate connectors, export customer data, or
install/expose model services.
To bundle the remaining operator-supplied target inputs into one handoff
artifact, run
`python3 scripts/operator_marketing_live_handoff_pack.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --write-report --overwrite --json`.
It writes a Workbench `ops-report` listing the no-secret templates, private env
targets, current activation blocker, and exact next commands without reading
env/auth files or attempting live work. Each `required_inputs[]` item includes
`gate_kind`, `local_only`, `target_only`, `operator_supplied`, `sensitive`, and
`approval_required`, plus aggregate input id lists, so automation can distinguish
no-secret preparation from target-only live validation. Target-only inputs use
the guarded target runner as `next_command`; legacy sidecar, visible dispatch,
live Codex, and connector live-preflight commands are exposed only as optional
diagnostic subcommands and are not V1 PASS gates.
JSON, CLI, and written reports must expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED`; Handoff-Pack `PASS`
means only the no-secret operator input inventory passed, not target-input
readiness, signed evidence, final acceptance, or explicit operator approval.
The top-level `next_actions` list is deliberately sequential and contains only
the current Activation-Runner step; input-level follow-ups remain on
`required_inputs[].next_command` with a deferred count for UI/workflow planning.
The visible-agent client-ID input uses the idempotent
`operator_marketing_team_visible_agents.py --write-default-templates --json`
command without `--overwrite`; when that command is already the current
Activation-Runner step, it is not duplicated as a deferred follow-up.
If report writing or validation later downgrades a previously passing Handoff
payload to `REVISE`, the pack emits one safe `--write-report --overwrite --json`
self-rerun and re-renders the written Markdown so status and Follow-ups match
the final JSON response.
To create only missing no-secret target templates and a single bootstrap report,
run
`python3 scripts/operator_marketing_live_target_bootstrap.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --write-missing-templates --write-report --json`.
It preserves existing filled inputs unless `--overwrite` is explicit, writes no
secret values, and still stays `BLOCKED` until real target evidence exists. Its
top-level `next_actions` also stay sequential: template bootstrap when template
writing was not requested, input-doctor after templates are prepared, or the
guarded target runner only after input readiness is `PASS`.
JSON, CLI, and written reports must expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED`; Target-Bootstrap
`PASS` means only bootstrap plus target-input metadata readiness, not target
runner execution, signed evidence, final acceptance, or explicit operator
approval.
If report writing or validation later downgrades the Target-Bootstrap payload
to `REVISE`, it replaces any guarded target-runner handoff with one safe
`--write-report --overwrite --json` bootstrap self-rerun and re-renders the
written Markdown from the final payload.
After filling those target files, run the no-secret input doctor:
`python3 scripts/operator_marketing_live_input_doctor.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --write-report --overwrite --json`.
It validates no-secret client-ID, connector, redacted metrics, and read-only
preflight files plus private env-file metadata without reading env contents.
Private env paths must be real `chmod 600` files; final symlinks and
operator-controlled symlinked parent components are `REVISE` before metadata is
trusted. Trusted platform root aliases such as Darwin `/var -> /private/var`
do not count as private env redirects.
`PASS` means the inputs are ready for the Single-Gateway target runner, not that
the live marketing team is complete. Its `target_inputs[]` uses the same gate
taxonomy as the handoff pack and keeps private env checks as `private_metadata`,
never as target-live proof. The Single-Gateway smoke appears in
`data.diagnostic_subcommands`; legacy sidecar diagnostics must not become
operator-facing V1 actions. Operator-facing
`next_actions` contain exactly one current step: the next no-secret preparation
command while inputs are incomplete, or the guarded target runner after input
readiness is `PASS`; stale visible-agent setup commands with
`--write-default-templates --overwrite` must not appear in
`operator_next_command`, `next_actions`, or deferred machine actions. JSON, CLI,
and written reports must still expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED` because input metadata
readiness does not prove the real Gateway-bot Discord roundtrip, signed
evidence, final acceptance, or mutation holds.
If report writing or validation later downgrades the Input-Doctor payload to
`REVISE`, it replaces any guarded target-runner handoff with one safe
`--write-report --overwrite --json` self-rerun and re-renders the written
Markdown from the final payload.
After saving the signed redacted JSON output from
`discord_codex_single_gateway_smoke.py` as
`runtime/state/hermes-marketing-live-evidence/single-gateway-roundtrip.json`,
import it with
`runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_evidence_bundle.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --evidence-public-key config/hermes/marketing-live-evidence-ed25519-public.pem --require-signature --bundle-output runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json --write-report --overwrite --json`.
The Evidence-Bundle importer rejects protected or symlinked evidence input
paths and protected or symlinked bundle-output paths; a canonical-looking
evidence root or bundle-output parent may not redirect saved proof into external
storage.
When the bundle is not `PASS`, its operator-facing `next_actions` must stay on
the guarded target runner and preserve the selected `--bundle-output` and public
key; legacy sidecar, visible dispatch, live Codex, and connector live-preflight
commands are diagnostic-only and not V1 PASS gates.
When the bundle is `PASS`,
the single follow-up must preserve the same `--workbench`, bundle-output path,
and trusted public key for the final acceptance pack; if report or bundle-output
writing later changes the payload to `REVISE`, the follow-up must be recomputed
back to the guarded target runner and any written Evidence-Bundle `ops-report`
must be re-rendered from the final payload, including payload errors and the
guarded follow-up.
JSON, CLI, written reports, and optional bundle-output JSON must expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED`; Evidence-Bundle
`PASS` means saved redacted Single-Gateway target evidence is internally
consistent only, not final acceptance. The V1 live evidence must come from
`discord_codex_single_gateway_smoke.py` through
`operator_marketing_live_target_runner.py`. A PASS bundle is valid only when the
target JSON carries the fresh `evidence_session_id`, step id
`single_gateway_roundtrip`, parseable `captured_at`, approved
`evidence_command_argv`, matching `evidence_command_sha256`, and a valid Ed25519
`evidence_signature` verified by
`config/hermes/marketing-live-evidence-ed25519-public.pem`. The single-gateway
JSON must include concrete Discord user/bot message IDs, route `delegate_codex`,
routing reason `discord_agent_fallback`, an expected Codex marker, no Qwen
route, a PASS Workbench validation, and `single_gateway_bot_v1=true`,
`visible_sidecar_required=false`, and `internal_profiles_only=true`.
The final acceptance command can then consume that saved bundle only from the
canonical evidence location with
`--evidence-bundle runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json --evidence-public-key config/hermes/marketing-live-evidence-ed25519-public.pem`.
Any written complete-team `PASS` report may reference only a safe relative JSON
bundle path under `runtime/state/hermes-marketing-live-evidence/`; absolute
paths, `..` traversal, non-JSON files, env/auth/token/secrets paths, raw
customer-data paths, private/signing-key paths, symlinked evidence-path
components, and non-canonical bundle input paths are `REVISE`.
If report validation later downgrades the acceptance payload to `REVISE`, the
written report must be re-rendered with `complete_agentic_marketing_team`
blocked even when technical evidence and the operator statement were otherwise
valid.
Only an `ops-report` at
`ops/reports/YYYY-MM-DD-marketing-live-acceptance-{pass|blocked|revise}.md`
with an exact `live-acceptance` frontmatter tag may carry the live-acceptance
claim surface. Its Markdown frontmatter status must remain `draft`; `blocked`
and `revise` live-acceptance filenames must not contain
`complete_agentic_marketing_team=PASS`. No other Workbench artifact type may
carry a complete-team `PASS` claim in body text, frontmatter, or
`claim_boundary.*` metadata; status, readiness, activation, evidence, handoff,
mission-control, daily-brief, and draft reports must keep that claim blocked.
Complete-team `PASS` reports must also bind approval to the exact imported
target evidence with `evidence_session_id=<session>` and
`evidence_public_key_sha256=<64-hex-fingerprint>` in `Operator Approval`.
Final acceptance also verifies that the bundle contains PASS command-provenance,
target-context, and signature checks for `single_gateway_roundtrip`, and
independently rebuilds the evidence import from the bundle's referenced target
JSON file. It re-runs no-secret internal specialist route-preflight without
requiring visible member client IDs. An old, minimal, or hand-built PASS bundle
without verifiable signed Single-Gateway evidence, approved target Python
provenance, imported target-context coverage, or internal route-preflight
coverage remains `REVISE`.
Final acceptance `status=PASS` is the V1 technical PASS claim: one real Gateway
bot, internal specialist profiles, Codex delegation, Workbench validation, and
no external mutation. Any written live-acceptance `ops-report` must include
auditable `Claim Boundary` and `Operator Approval` sections; a complete-team
`PASS` report is invalid unless those sections bind the imported
`evidence_session_id`, verified `evidence_public_key_sha256`, and a named
technical `required_statement`. A human operator id may be present, but it is
not a V1 hard gate.
The `Operator Approval` section must also keep live actions out of scope:
publish, schedule, send, export, connector auth, ads, CRM, support,
customer-data, model-install, and model-exposure mutation must be explicitly
negated or held. A complete-team `PASS` report must also reference a live
evidence bundle and show every final hard gate as `PASS` in its `Checks`
section.
In the real target environment, the guarded one-command runner can execute the
target-only sequence, capture redacted JSON, import the bundle, and regenerate
acceptance:
`runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_evidence_signature.py --create-keypair --private-key secrets/hermes/marketing-live-evidence-ed25519-signing-key.pem --public-key config/hermes/marketing-live-evidence-ed25519-public.pem --json`, then
`runtime/hermes/hermes-agent/.venv/bin/python scripts/operator_marketing_live_target_runner.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --enable-live --evidence-signing-key secrets/hermes/marketing-live-evidence-ed25519-signing-key.pem --evidence-public-key config/hermes/marketing-live-evidence-ed25519-public.pem --bundle-output runtime/state/hermes-marketing-live-evidence/marketing-live-evidence-bundle.json --write-report --overwrite --json`.
The keypair helper and target runner allow only dedicated
`marketing-live-evidence*signing-key.pem` / `marketing-live-evidence*public.pem`
paths. Protected auth/env/secret paths such as `.env`, `auth.json`, token
files, generic private-key files, or non-dedicated `secrets/` files block before
key creation, key read, or live target subcommands. Final symlink key paths and
operator-controlled symlinked parent components in the private/public key path
are also rejected, so a canonical-looking `secrets/hermes/` or `config/hermes/`
path cannot redirect trusted signing material into external storage. Trusted
platform root aliases such as Darwin `/var -> /private/var` do not count as key
or evidence redirects. The target runner also rejects protected or
operator-controlled symlinked evidence output paths before the first live target
subcommand, so a canonical-looking evidence root cannot redirect target evidence
into external storage.
Once `operator_marketing_live_input_doctor.py` returns `PASS`, this guarded
runner is the primary operator command for the live proof path; individual
sidecar, visible dispatch, Codex smoke, and connector preflight commands are
legacy diagnostic subcommands, not the Single-Gateway V1 claim path. Target-Runner
`next_actions`
are also sequential: signing errors expose only the default keypair command,
clear/stale-evidence errors expose only the guarded runner rerun, and raw
sidecar/visible-dispatch/Codex/connector step commands remain under
`target_steps` or `data.diagnostic_subcommands`. JSON, CLI, and written report
output must expose
`claim_boundary.complete_agentic_marketing_team=PASS` only when the signed
Single-Gateway evidence bundle and final acceptance both pass. If
Target-Runner report writing or Markdown
validation downgrades a previously passing payload to `REVISE`, the
operator-facing follow-up is recomputed back to the guarded target runner and
any already written `ops-report` is re-rendered from the final payload, including
the final status, payload errors, and follow-up command.
Without `--enable-live` it only reports the blocked sequence; with
`--enable-live` it first rejects unapproved `--python` values, then captures raw
stdout/stderr internally, scans for secret-like output, rejects non-JSON stdout
including JSON with prefix/suffix noise, clears stale expected evidence files
before the run, writes only redacted
JSON evidence, reads each written evidence file back, verifies the expected
session id, step id, source stamp, timestamp, command argv, and command hash,
verifies the Ed25519 signature, skips all later target steps after any current
target step returns non-PASS, and does not approve
publish/send/export/CRM/ads/support mutations.
Legacy only: for the archived visible Discord marketing-agent setup bridge, run
`python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json`.
It writes no-secret templates for the 15 marketing agents and prints scoped
`hermes_discord_agent_members.py --agent-id ...` commands for applying client
IDs, route-preflight, and sidecar-readiness. It is not part of the V1 PASS path.
The checked-in `launchd/ai.hermes.discord-agent-members.plist` is disabled for
V1. JSON and CLI must still expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED` because setup
templates and metadata checks are not proof of live visible agents.
For a local no-secret proof that each visible marketing mention would hand off
to the matching Hermes profile, run
`python3 scripts/operator_marketing_visible_dispatch_smoke.py --simulate-client-ids --json`.
This starts no Discord client and calls no Codex worker; it only validates the
mention-to-profile plan shape and fail-closed guards until real client IDs exist.
It must still expose `claim_boundary.complete_agentic_marketing_team=BLOCKED`
because synthetic dispatch-plan evidence is not proof of live visible agents.
To rehearse the full marketing visible-agent pilot without real Discord apps,
run `python3 scripts/operator_marketing_visible_pilot_drill.py --json`. It
creates a temporary synthetic 15-agent manifest, private dummy env file, and
scoped LaunchAgent, then runs launchd preflight, route-preflight,
dispatch-plan, and the visible dispatch smoke. It expects `sidecar-readiness`
to stay blocked without an explicit env-file/live credential run. Even when
the synthetic drill returns `status=PASS`, JSON and CLI must expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED` because generated
client IDs and dummy env metadata are not proof of live visible agents.
For connector and performance-feedback readiness, run
`python3 scripts/operator_marketing_connector_readiness.py --write-default-templates --json`.
It writes no-secret connector and redacted-metrics templates, validates only
`read_only`/`draft_only`/`approval_required` metadata, and remains `BLOCKED`
until real connector auth/read checks and redacted channel feedback are supplied.
The command is idempotent: existing safe connector and performance JSON files
are accepted without `--overwrite`, so filled no-secret metadata is preserved
instead of being replaced by fresh templates.
After those canonical files exist under
`runtime/state/hermes-marketing-connectors/`, the shorter
`python3 scripts/operator_marketing_connector_readiness.py --json` command
auto-discovers them; pass explicit `--connector-config`/`--performance-snapshot`
or `--no-default-inputs` only for alternate fixtures and negative checks.
When connector metadata and the redacted snapshot pass locally, the report
includes `local_feedback.contract=PASS`; the aggregate status still remains
`BLOCKED` until live preflights exist.
It never publishes, schedules, sends, exports, authenticates connectors, changes
ad budgets, mutates CRM/support systems, or reads env/auth files.
If the redacted metrics are available as CSV, import them into the canonical
snapshot first. Create the fillable no-secret template with
`python3 scripts/operator_marketing_performance_snapshot_import.py --write-default-template --json`,
then import the filled CSV with
`python3 scripts/operator_marketing_performance_snapshot_import.py --csv /path/to/redacted-performance.csv --output runtime/state/hermes-marketing-connectors/marketing-performance-snapshot.json --snapshot-date YYYY-MM-DD --json`.
The CSV must contain one aggregate row per required channel with `channel`,
`window`, `impressions`, `engagements`, `clicks`, `leads`, `decisions`, and
`followups`; emails, phone numbers, tokens, protected paths, and incomplete
channels are rejected before writing JSON.
To convert a valid redacted snapshot into a draft-only Workbench analytics
artifact, run
`python3 scripts/operator_marketing_performance_analysis.py --performance-snapshot runtime/state/hermes-marketing-connectors/marketing-performance-snapshot.json --json`.
It writes `marketing/analytics/*.md` only for non-sample, channel-complete,
redacted aggregate metrics and keeps connector auth, HTTP, publishing, sending,
ads, CRM, support, and customer-data actions blocked.
To rehearse connector feedback plus the read-only live-preflight path without
real platforms, run `python3 scripts/operator_marketing_connector_pilot_drill.py --json`.
It uses temporary no-secret connector metadata, redacted metrics, a localhost
read target, and a private dummy env file; no external HTTP or live mutation is
attempted. Even when the localhost drill returns `status=PASS`, JSON and CLI
must expose `claim_boundary.complete_agentic_marketing_team=BLOCKED` because
dummy env values and localhost read checks are not proof of live external
connector feedback or a complete marketing team.
For the explicit read-only live connector preflight, first generate the
no-secret endpoint plan with
`python3 scripts/operator_marketing_connector_live_preflight.py --write-default-template --json`.
This command also accepts an existing safe `marketing-live-preflight.json`
without `--overwrite` and validates that plan immediately.
After the operator fills official read-only `GET`/`HEAD` endpoints and creates
the private `secrets/hermes/marketing-connectors.env` file, rerun with
`--preflight-plan runtime/state/hermes-marketing-connectors/marketing-live-preflight.json --env-file secrets/hermes/marketing-connectors.env --enable-live --json`.
The private env path must be the dedicated real `chmod 600` file; final symlinks
and operator-controlled symlinked parent components are `REVISE` before token
values are read or HTTP is attempted. Trusted platform root aliases such as
Darwin `/var -> /private/var` do not count as connector env symlinks. Without
`--enable-live`, the gate stays `BLOCKED` and reads no env file.
When enabled, expected statuses must be numeric 2xx values only; redirects are
not followed, redirect responses revise the gate, and any off-target final URL
is `REVISE`. Even when read-only connector live preflight returns `status=PASS`,
JSON and CLI must expose `claim_boundary.complete_agentic_marketing_team=BLOCKED`
because connector checks alone do not prove visible Discord agents,
non-simulated Codex/Gateway execution, signed evidence, final acceptance, or
operator approval.
To turn Workbench knowledge, current research, and open sprint review items into
a draft-only daily content queue, run
`python3 scripts/operator_marketing_daily_brief.py --workbench /Users/slavkoklincov/Code/HermesOperatorWorkbench --require-sources --json`.
Add `--write-report` to create a validated `ops-report` under `ops/reports/`.
Through Discord, `/agent marketing-team Ich brauche Hilfe, koordiniere meinen
Workday ...` routes to the queue-only Mission-Control helper when no URL source
is present, and expects a changed `ops/reports/*.md` report. When the request
contains an `https://...` source, it routes to the source-backed Workday helper
with that URL and expects a changed `ops/reports/*.md` report plus local draft
artifacts.
Through Discord, `/agent marketing-team starte den kompletten agentischen
Marketing-Zyklus ...` routes to the Agentic-Cycle helper. It requires replacing
`SOURCE_URL` with a safe URL source and expects a changed `ops/reports/*.md`
report plus linked campaign/iteration/approval artifacts.
Through Discord, `mach gottmodus ...` or `/agent marketing-team mach
gottmodus ...` routes to the Godmode helper. It expects changed
`godmode-control-report`, `rag-index-report`, `llm-wiki-*`, and
`knowledge-entry` artifacts. Current/news/benchmark video requests without a
URL source are source-gated instead of answered from stale local text.
Through Discord, use `/agent marketing-team erstelle den Tagesplan und die
Content Queue`; that path now uses the Daily-Brief helper and expects a changed
`ops/reports/*.md` report, while campaign-sprint requests require
`--require-sources --source "<url>"` and a changed `marketing/team-runs/*.md`
team-run artifact.
Through Discord, `/agent marketing-team ueberarbeite die Review Queue ...`
routes to the Iteration helper and expects a changed `marketing/team-runs/*.md`
`marketing-team-iteration` artifact.
Through Discord, `/agent marketing-team erstelle ein Freigabe-Paket ...` routes
to the Approval-Pack helper and expects a changed `marketing/approvals/*.md`
`marketing-approval-pack` artifact. It does not approve or perform live actions.
The `/agent` fallback distinguishes draft nouns from live verbs: `/agent content
Erstelle einen LinkedIn Post Draft ...` delegates to the draft helper, while
`/agent ... poste/publish/sende/exportiere/schedule/live/auth/connect ...` holds
for human approval.
Use `/agent content ...` for source-backed social/short-video/repurposing/podcast/newsletter
draft packs; that path now names `operator_content_draft_pack.py` as its primary
local helper.
Use `/agent local-ai ...` for current vLLM/Ollama/llama.cpp/MLX/RAG/model/eval
research; that path now names `operator_local_ai_research_brief.py` as its
primary local helper and expects a changed `research/briefs/*.md`
`research-brief` artifact with URL sources.
Use `/agent support ...` for customer-safe support triage and reply drafts; that
path now names `operator_support_draft.py` as its primary local helper and
expects a changed `support/drafts/*.md` `support-draft` artifact.
Use `/agent marketing-strategy ...`, `/agent audience-research ...`,
`/agent campaign-planner ...`, `/agent seo-content ...`, `/agent ads-planner ...`
and the other marketing specialist aliases for one role-specific draft artifact;
those paths now name `operator_marketing_specialist_draft.py` and require the
matching artifact type, for example `seo-content-brief` for `seo-content`.
To prove the full local `/agent marketing-team ...` campaign-sprint path without
Discord/Codex credentials, run `python3 scripts/operator_marketing_team_smoke.py
--json`. Its top-level `status=PASS` proves only the one-shot campaign scaffold:
fallback routing, generated builder command, artifact registry, and Workbench
validation on a temporary copy. It must still expose
`claim_boundary.complete_agentic_marketing_team=BLOCKED` with a safe claim that
no feedback loop, approval loop, live agents, or external action is proven. To
prove the local Discord-facing campaign -> iteration -> approval
loop, run `python3 scripts/operator_marketing_team_loop_smoke.py --json`. To
prove the source-backed Workday panic/help path, run
`python3 scripts/operator_solo_operator_workday_smoke.py --json`; its PASS
result must still expose `claim_boundary.complete_agentic_marketing_team=BLOCKED`
because it proves only the local Workday draft pack through simulated Codex, not
an autonomous live marketing team. No-source help/coordination routes stay on
Mission-Control queue reports instead of forcing a `SOURCE_URL` placeholder. To prove the
Tagesplan/Content-Queue Discord fallback path, run
`python3 scripts/operator_marketing_daily_brief_smoke.py --json`; its PASS
result must still expose `claim_boundary.complete_agentic_marketing_team=BLOCKED`
because it proves only the local daily queue/report through simulated Codex, not
an autonomous live marketing team.
Those smokes intentionally fake only the Codex CLI boundary. To test the same
router path with the real Codex delegate, use
`python3 scripts/operator_marketing_team_live_codex_smoke.py --enable-live --require-loop --json`;
without `--enable-live` it returns `BLOCKED` and performs no Codex/auth/network
work. The `--require-loop` form requires changed campaign, iteration, approval,
and ops-report artifacts. Even when it passes, its JSON/CLI must keep
`claim_boundary.complete_agentic_marketing_team=BLOCKED` because visible
Discord agents, connector preflight, signed final evidence, explicit approval,
and external actions are still separate gates.
V1 is draft/analyze only: public posting, scheduling, replies, customer sends,
ticket closure, account changes, connector auth, customer-data export,
KB/public sharing, and model-service install/exposure remain held until a
separately approved workflow exists.

Use `python3 scripts/hermes_discord_agent_members.py provision-template --write-env-template secrets/hermes/discord-agent-members.env.template --write-client-ids-template runtime/state/hermes-discord-agent-members/client-ids.json --json`
to generate the no-secret operator checklist and local templates, then
`python3 scripts/hermes_discord_agent_members.py apply-client-ids --client-ids-file runtime/state/hermes-discord-agent-members/client-ids.json --json`
to update the manifest after the Discord applications exist.
Legacy only: for the marketing pilot, `python3 scripts/operator_marketing_team_visible_agents.py --write-default-templates --json`
is intentionally idempotent: if the marketing env template or
`runtime/state/hermes-discord-agent-members/marketing-client-ids.json` already
exists, the command must not downgrade to `REVISE` merely because templates are
present. It remains outside the V1 PASS gate; a filled client-ID template is
accepted without `--overwrite` as long as it keeps the marketing agent keys and
Discord snowflake-shaped values.
